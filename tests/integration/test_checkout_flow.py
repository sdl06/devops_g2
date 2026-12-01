"""The main demo path, across both services: staff opens a bill, guests split it,
everyone settles, staff sees "ready to close" and closes the table."""

import httpx
from conftest import Guest


def test_bill_goes_from_open_to_closed(stack, staff):
    _, split = stack
    # 2 x 12.50 curry + 1 x 20.00 wine = 45.00
    bill = staff.open_bill([(1250, 2), (2000, 1)])
    curry, wine = bill["items"]
    assert bill["total_cents"] == 4500

    ana = Guest(split.url, bill["id"], "Ana")
    ben = Guest(split.url, bill["id"], "Ben")

    assert ana.claim(curry["id"], 1).status_code == 201
    assert ben.claim(curry["id"], 1).status_code == 201
    assert ana.claim(wine["id"], "0.5").status_code == 201
    assert ben.claim(wine["id"], "0.5").status_code == 201

    # not ready yet: nobody has settled
    progress = staff.progress(bill["id"])
    assert progress["unallocated_subtotal_cents"] == 0
    assert progress["ready_to_close"] is False

    assert ana.tip_percent(10).status_code == 200
    a = ana.balance().json()
    b = ben.balance().json()
    assert (a["subtotal_cents"], a["tip_cents"], a["total_cents"]) == (2250, 225, 2475)
    assert (b["subtotal_cents"], b["tip_cents"], b["total_cents"]) == (2250, 0, 2250)
    # the guests' subtotals add up to exactly the bill
    assert a["subtotal_cents"] + b["subtotal_cents"] == staff.bill(bill["id"])["total_cents"]

    assert ana.settle().status_code == 201
    assert staff.progress(bill["id"])["ready_to_close"] is False
    assert ben.settle().status_code == 201

    progress = staff.progress(bill["id"])
    assert progress["ready_to_close"] is True
    assert progress["allocated_unsettled_subtotal_cents"] == 0

    r = staff.http.post(f"/bills/{bill['id']}/close")
    assert r.status_code == 200
    assert r.json()["status"] == "closed"

    # once closed, guests can't change anything
    r = ana.http.post(
        f"/api/bills/{bill['id']}/claims",
        json={"item_id": str(curry["id"]), "quantity": "1", "split_version": 0, "bill_version": 0},
    )
    assert r.status_code == 409


def test_guest_cannot_join_a_draft_bill(stack, staff):
    _, split = stack
    table = staff.http.post("/tables", json={"name": "Draft table"}).json()
    draft = staff.http.post("/bills", json={"table_id": table["id"]}).json()

    r = httpx.get(f"{split.url}/api/bills/{draft['id']}")
    assert r.status_code == 409
    assert r.json() == {"error": "This bill is not open."}


def test_unknown_bill_is_a_clear_error(stack):
    _, split = stack
    r = httpx.get(f"{split.url}/api/bills/999999")
    assert r.status_code in (404, 503)
    assert "error" in r.json()
