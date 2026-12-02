"""Start the real Bill Service and Split Service for the cross-service tests.

Each service runs as its own process on a free local port, with its own SQLite
file, and its migrations are applied first (like start.sh does in the container).
The Split Service is pointed at the Bill Service over HTTP, the same way it is in
docker compose and on Azure. Nothing is mocked.
"""

import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest
from werkzeug.security import generate_password_hash

ROOT = Path(__file__).resolve().parents[2]
BILL_DIR = ROOT / "services" / "bill_service"
SPLIT_DIR = ROOT / "services" / "split_service"
BIN = Path(sys.executable).parent
STAFF_TOKEN = "integration-test-token"
# The staff login the dashboard uses (HTTP Basic), for the staff routes on the Split Service.
STAFF_USER = "staff"
STAFF_PASSWORD = "integration-test-password"


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def wait_for_health(url, process, seconds=30):
    deadline = time.time() + seconds
    while time.time() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"{url} exited early with code {process.returncode}")
        try:
            if httpx.get(f"{url}/health", timeout=1).status_code == 200:
                return
        except httpx.HTTPError:
            pass
        time.sleep(0.2)
    raise RuntimeError(f"{url} did not become healthy in {seconds}s")


class Service:
    """One running service process."""

    def __init__(self, name, cwd, env, migrate_cmd, run_cmd, log_dir):
        self.name = name
        self.cwd = cwd
        self.env = {**os.environ, **env}
        self.run_cmd = run_cmd
        self.log = open(log_dir / f"{name}.log", "a")  # noqa: SIM115
        subprocess.run(
            migrate_cmd, cwd=cwd, env=self.env, check=True, stdout=self.log, stderr=self.log
        )
        self.process = None
        self.url = None

    def start(self, port):
        self.url = f"http://127.0.0.1:{port}"
        self.process = subprocess.Popen(
            self.run_cmd(port), cwd=self.cwd, env=self.env, stdout=self.log, stderr=self.log
        )
        wait_for_health(self.url, self.process)
        return self

    def stop(self):
        if self.process and self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()


def start_bill(tmp):
    service = Service(
        "bill",
        BILL_DIR,
        {"DATABASE_URL": f"sqlite:///{tmp / 'bill.db'}", "CORS_ORIGINS": "http://ui.test"},
        [str(BIN / "alembic"), "upgrade", "head"],
        lambda port: [
            str(BIN / "uvicorn"),
            "app.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
        ],
        tmp,
    )
    return service.start(free_port())


def start_split(tmp, bill_url):
    service = Service(
        "split",
        SPLIT_DIR,
        {
            "DATABASE_URL": f"sqlite:///{tmp / 'split.db'}",
            "BILL_SERVICE_URL": bill_url,
            "SECRET_KEY": "integration-test-secret",
            "STAFF_API_TOKEN": STAFF_TOKEN,
            "STAFF_USERNAME": STAFF_USER,
            "STAFF_PASSWORD_HASH": generate_password_hash(STAFF_PASSWORD),
        },
        [str(BIN / "flask"), "--app", "split_app", "db", "upgrade"],
        # Same server as start.sh, with a few threads so the race test really
        # sends the claims at the same time.
        lambda port: [
            str(BIN / "gunicorn"),
            "--bind",
            f"127.0.0.1:{port}",
            "--threads",
            "4",
            "wsgi:app",
        ],
        tmp,
    )
    return service.start(free_port())


@pytest.fixture(scope="module")
def stack(tmp_path_factory):
    """Both services, shared by all tests in one test file."""
    tmp = tmp_path_factory.mktemp("stack")
    bill = start_bill(tmp)
    split = start_split(tmp, bill.url)
    yield bill, split
    split.stop()
    bill.stop()


@pytest.fixture
def fresh_stack(tmp_path):
    """Both services just for one test, so the test can stop one of them."""
    bill = start_bill(tmp_path)
    split = start_split(tmp_path, bill.url)
    yield bill, split
    split.stop()
    bill.stop()


# ---------- small clients used by the tests ----------


class Staff:
    """Talks to the Bill Service like the staff dashboard does."""

    def __init__(self, bill_url, split_url):
        self.http = httpx.Client(base_url=bill_url, timeout=10)
        self.split_url = split_url
        self._n = 0

    def _unique(self, name):
        self._n += 1
        return f"{name} {time.time_ns()}-{self._n}"

    def dish(self, name, price_cents):
        r = self.http.post("/dishes", json={"name": self._unique(name), "price_cents": price_cents})
        assert r.status_code == 201, r.text
        return r.json()

    def open_bill(self, items):
        """items: list of (price_cents, quantity). Returns the open bill."""
        table = self.http.post("/tables", json={"name": self._unique("Table")}).json()
        bill = self.http.post("/bills", json={"table_id": table["id"]}).json()
        for price, quantity in items:
            dish = self.dish("Dish", price)
            r = self.http.post(
                f"/bills/{bill['id']}/items", json={"dish_id": dish["id"], "quantity": quantity}
            )
            assert r.status_code == 201, r.text
        r = self.http.post(f"/bills/{bill['id']}/open")
        assert r.status_code == 200, r.text
        return r.json()

    def bill(self, bill_id):
        return self.http.get(f"/bills/{bill_id}").json()

    def progress(self, bill_id):
        r = httpx.get(
            f"{self.split_url}/api/bills/{bill_id}/progress",
            headers={"Authorization": f"Bearer {STAFF_TOKEN}"},
            timeout=10,
        )
        assert r.status_code == 200, r.text
        return r.json()


class Guest:
    """One phone that scanned the QR code. Has its own cookies, like a real browser."""

    def __init__(self, split_url, bill_id, name):
        self.http = httpx.Client(base_url=split_url, timeout=10)
        self.bill_id = str(bill_id)
        r = self.http.get(f"/api/bills/{self.bill_id}")
        assert r.status_code == 200, r.text
        self.http.headers["X-CSRFToken"] = r.json()["csrf_token"]
        r = self.http.post(f"/api/bills/{self.bill_id}/participants", json={"display_name": name})
        assert r.status_code == 200, r.text
        self.id = r.json()["participant_id"]

    def state(self):
        r = self.http.get(f"/api/bills/{self.bill_id}/allocations")
        assert r.status_code == 200, r.text
        return r.json()

    def versions(self):
        s = self.state()
        return {"split_version": s["split_version"], "bill_version": s["bill_version"]}

    def claim(self, item_id, quantity, versions=None):
        body = {"item_id": str(item_id), "quantity": str(quantity), **(versions or self.versions())}
        return self.http.post(f"/api/bills/{self.bill_id}/claims", json=body)

    def my_claims(self):
        return [c for c in self.state()["claims"] if c["participant_id"] == self.id]

    def drop_claim(self, allocation_id):
        return self.http.request(
            "DELETE",
            f"/api/bills/{self.bill_id}/claims/{allocation_id}",
            json=self.versions(),
        )

    def tip_percent(self, percent):
        # The API takes basis points: 10% = 1000.
        return self.http.post(
            f"/api/bills/{self.bill_id}/tip", json={"kind": "percent", "value": percent * 100}
        )

    def balance(self):
        return self.http.get(f"/api/bills/{self.bill_id}/balance")

    def settle(self):
        total = self.balance().json()["total_cents"]
        return self.http.post(
            f"/api/bills/{self.bill_id}/settlement",
            json={"amount_cents": total, **self.versions()},
        )


@pytest.fixture
def staff(stack):
    bill, split = stack
    return Staff(bill.url, split.url)
