"""Staff corrects a bill while guests are splitting it. The totals the guests
see must still add up to the real bill, and old claims must not slip through."""

from decimal import Decimal

from conftest import Guest


def subtotals(*guests):
    return sum(g.balance().json()["subtotal_cents"] for g in guests)


def test_quantity_change_bumps_version_and_old_claims_are_refused(stack, staff):
    _, split = stack
    bill = staff.open_bill([(1250, 2)])
    curry = bill["items"][0]
    ana = Guest(split.url, bill["id"], "Ana")
    ben = Guest(split.url, bill["id"], "Ben")
    assert ana.claim(curry["id"], 1).status_code == 201
    assert ben.claim(curry["id"], 1).status_code == 201
    assert subtotals(ana, ben) == 2500

    old = ana.versions()
    # the table orders one more curry
    r = staff.http.put(f"/bills/{bill['id']}/items/{curry['id']}", json={"quantity": 3})
    assert r.status_code == 200
    edited = staff.bill(bill["id"])
    assert edited["version"] == bill["version"] + 1
    assert edited["total_cents"] == 3750

    state = ana.state()
    assert state["bill_changed"] is True
    assert Decimal(state["items"][0]["remaining"]) == 1

    # a claim made with the old bill version is refused
    r = ana.claim(curry["id"], 1, old)
    assert r.status_code == 409
    assert r.json()["error"] == "Bill changed. Refresh and choose again."

    # after refreshing, the extra curry can be claimed and totals match the new bill
    cleo = Guest(split.url, bill["id"], "Cleo")
    assert cleo.claim(curry["id"], 1).status_code == 201
    assert subtotals(ana, ben, cleo) == edited["total_cents"]
    assert staff.progress(bill["id"])["unallocated_subtotal_cents"] == 0


def test_new_item_shows_up_as_unallocated(stack, staff):
    _, split = stack
    bill = staff.open_bill([(1000, 1)])
    ana = Guest(split.url, bill["id"], "Ana")
    assert ana.claim(bill["items"][0]["id"], 1).status_code == 201
    assert staff.progress(bill["id"])["unallocated_subtotal_cents"] == 0

    dessert = staff.dish("Tiramisu", 650)
    r = staff.http.post(
        f"/bills/{bill['id']}/items", json={"dish_id": dessert["id"], "quantity": 1}
    )
    assert r.status_code == 201

    progress = staff.progress(bill["id"])
    assert progress["unallocated_subtotal_cents"] == 650
    assert progress["ready_to_close"] is False


def test_removed_item_blocks_checkout_until_claims_are_fixed(stack, staff):
    _, split = stack
    bill = staff.open_bill([(1250, 1), (2000, 1)])
    curry, wine = bill["items"]
    ana = Guest(split.url, bill["id"], "Ana")
    ben = Guest(split.url, bill["id"], "Ben")
    assert ana.claim(curry["id"], 1).status_code == 201
    assert ana.claim(wine["id"], "0.5").status_code == 201
    assert ben.claim(wine["id"], "0.5").status_code == 201

    # the wine was a mistake, staff removes it
    assert staff.http.delete(f"/bills/{bill['id']}/items/{wine['id']}").status_code == 204

    # balances can't be trusted now, so they are not shown and checkout is blocked
    r = ana.balance()
    assert r.status_code == 409
    assert r.json()["error"] == "Bill corrections need review."
    progress = staff.progress(bill["id"])
    assert progress["needs_review"] is True
    assert progress["ready_to_close"] is False

    # each guest drops the wine claim, then everything adds up again
    for guest in (ana, ben):
        wine_claim = next(c for c in guest.my_claims() if c["item_id"] == str(wine["id"]))
        assert guest.drop_claim(wine_claim["allocation_id"]).status_code == 200

    assert subtotals(ana, ben) == staff.bill(bill["id"])["total_cents"] == 1250
    assert staff.progress(bill["id"])["needs_review"] is False


def test_odd_cents_are_not_lost_when_splitting(stack, staff):
    """9.99 split 50/25/25 can't be split evenly. The cents still add up to 999."""
    _, split = stack
    bill = staff.open_bill([(999, 1)])
    item = bill["items"][0]
    guests = [Guest(split.url, bill["id"], name) for name in ("Ana", "Ben", "Cleo")]
    for guest, share in zip(guests, ("0.5", "0.25", "0.25")):
        assert guest.claim(item["id"], share).status_code == 201

    amounts = [g.balance().json()["subtotal_cents"] for g in guests]
    assert sum(amounts) == 999
    assert max(amounts) - min(amounts[1:]) <= 252  # nobody is charged a strange amount
    assert staff.progress(bill["id"])["unallocated_subtotal_cents"] == 0


def test_settlement_after_a_bill_change_must_be_redone(stack, staff):
    _, split = stack
    bill = staff.open_bill([(1000, 1)])
    item = bill["items"][0]
    ana = Guest(split.url, bill["id"], "Ana")
    assert ana.claim(item["id"], 1).status_code == 201
    assert ana.settle().status_code == 201
    assert staff.progress(bill["id"])["ready_to_close"] is True

    # staff fixes the price by changing the quantity, the old settlement is now wrong
    r = staff.http.put(f"/bills/{bill['id']}/items/{item['id']}", json={"quantity": 2})
    assert r.status_code == 200
    progress = staff.progress(bill["id"])
    assert progress["ready_to_close"] is False
