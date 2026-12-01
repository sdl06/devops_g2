"""One service down: the other one keeps working, and the affected requests fail
fast with a clear message instead of a stack trace or a hang."""

import socket
import threading
import time

import httpx
import pytest
from conftest import Guest, Staff, start_split

# The Split Service waits 3 s for the Bill Service. Give it some margin.
MAX_SECONDS = 6


def timed_get(url):
    start = time.monotonic()
    r = httpx.get(url, timeout=30)
    return r, time.monotonic() - start


def test_bill_service_down(fresh_stack):
    bill_svc, split_svc = fresh_stack
    staff = Staff(bill_svc.url, split_svc.url)
    bill = staff.open_bill([(1000, 1)])
    ana = Guest(split_svc.url, bill["id"], "Ana")

    bill_svc.stop()

    # Split Service itself is still up
    assert httpx.get(f"{split_svc.url}/health").status_code == 200

    # guest pages that need the bill get a 503 with a readable message
    for path in ("", "/allocations", "/balance"):
        r = ana.http.get(f"/api/bills/{bill['id']}{path}")
        assert r.status_code == 503
        assert r.json()["error"].startswith("Bill Service is unavailable")
        assert "Traceback" not in r.text

    r = ana.claim(bill["items"][0]["id"], 1, {"split_version": 0, "bill_version": "1"})
    assert r.status_code == 503
    assert "Bill Service is unavailable" in r.json()["error"]

    # staff progress also says so clearly
    r = httpx.get(
        f"{split_svc.url}/api/bills/{bill['id']}/progress",
        headers={"Authorization": "Bearer integration-test-token"},
    )
    assert r.status_code == 503


def test_split_service_down(fresh_stack):
    bill_svc, split_svc = fresh_stack
    staff = Staff(bill_svc.url, split_svc.url)
    bill = staff.open_bill([(1000, 1)])

    split_svc.stop()

    # staff can keep working on tables, bills and the menu
    assert httpx.get(f"{bill_svc.url}/health").status_code == 200
    assert httpx.get(f"{bill_svc.url}/menu").status_code == 200
    assert staff.bill(bill["id"])["status"] == "open"
    r = staff.http.put(f"/bills/{bill['id']}/items/{bill['items'][0]['id']}", json={"quantity": 2})
    assert r.status_code == 200
    assert staff.http.post(f"/bills/{bill['id']}/close").status_code == 200


@pytest.fixture
def hanging_server():
    """A server that accepts connections but never answers, like a stuck container."""
    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen(50)
    connections = []
    stop = threading.Event()

    def accept():
        server.settimeout(0.2)
        while not stop.is_set():
            try:
                conn, _ = server.accept()
                connections.append(conn)
            except OSError:
                pass

    thread = threading.Thread(target=accept, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.getsockname()[1]}"
    stop.set()
    thread.join()
    for conn in connections:
        conn.close()
    server.close()


def test_bill_service_hangs(tmp_path, hanging_server):
    split_svc = start_split(tmp_path, hanging_server)
    try:
        r, seconds = timed_get(f"{split_svc.url}/api/bills/1")
        assert r.status_code == 503
        assert r.json() == {"error": "Bill Service is unavailable. Try again shortly."}
        assert seconds < MAX_SECONDS, f"took {seconds:.1f}s"

        # health does not depend on the Bill Service
        r, seconds = timed_get(f"{split_svc.url}/health")
        assert r.status_code == 200
        assert seconds < 1
    finally:
        split_svc.stop()
