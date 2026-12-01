"""Two guests going for the same share. One must win, the other gets a 409 and
is asked to refresh. Totals must never go over the bill."""

from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

from conftest import Guest


def remaining(guest, item_id):
    items = guest.state()["items"]
    return Decimal(next(i["remaining"] for i in items if i["item_id"] == str(item_id)))


def test_same_item_claimed_from_the_same_screen(stack, staff):
    """Both guests loaded the page at the same moment (same split version)."""
    _, split = stack
    bill = staff.open_bill([(1800, 1)])
    item = bill["items"][0]
    ana = Guest(split.url, bill["id"], "Ana")
    ben = Guest(split.url, bill["id"], "Ben")

    seen_by_both = ana.versions()
    assert ben.versions() == seen_by_both

    first = ana.claim(item["id"], 1, seen_by_both)
    second = ben.claim(item["id"], 1, seen_by_both)

    assert first.status_code == 201
    assert second.status_code == 409
    assert "Refresh" in second.json()["error"]
    assert remaining(ana, item["id"]) == 0
    assert len(ben.my_claims()) == 0


def test_refresh_shows_nothing_left(stack, staff):
    """After the refresh the loser has the new version, but the share is gone."""
    _, split = stack
    bill = staff.open_bill([(1800, 1)])
    item = bill["items"][0]
    ana = Guest(split.url, bill["id"], "Ana")
    ben = Guest(split.url, bill["id"], "Ben")

    assert ana.claim(item["id"], 1).status_code == 201
    r = ben.claim(item["id"], 1)  # uses fresh versions
    assert r.status_code == 409
    assert r.json()["error"] == "This share is no longer available. Refresh and choose again."


def test_shared_item_can_still_be_split_after_a_conflict(stack, staff):
    _, split = stack
    bill = staff.open_bill([(3000, 1)])
    item = bill["items"][0]
    ana = Guest(split.url, bill["id"], "Ana")
    ben = Guest(split.url, bill["id"], "Ben")

    seen = ana.versions()
    assert ana.claim(item["id"], "0.5", seen).status_code == 201
    assert ben.claim(item["id"], "0.5", seen).status_code == 409
    # Ben refreshes and tries again: half is still free
    assert ben.claim(item["id"], "0.5").status_code == 201
    assert remaining(ana, item["id"]) == 0
    assert ana.balance().json()["subtotal_cents"] + ben.balance().json()["subtotal_cents"] == 3000


def test_many_guests_claiming_at_the_same_time(stack, staff):
    """Five phones send their claim for the last unit at once. Exactly one wins."""
    _, split = stack
    bill = staff.open_bill([(1000, 1)])
    item = bill["items"][0]
    guests = [Guest(split.url, bill["id"], f"Guest {n}") for n in range(5)]
    seen = guests[0].versions()

    with ThreadPoolExecutor(max_workers=5) as pool:
        results = list(pool.map(lambda g: g.claim(item["id"], 1, seen), guests))

    codes = sorted(r.status_code for r in results)
    assert codes.count(201) == 1, codes
    assert all(code == 409 for code in codes if code != 201), codes
    assert remaining(guests[0], item["id"]) == 0
    claims = guests[0].state()["claims"]
    assert len(claims) == 1
    assert Decimal(claims[0]["quantity"]) == 1


def test_claim_more_than_the_bill_is_rejected(stack, staff):
    _, split = stack
    bill = staff.open_bill([(1000, 2)])
    item = bill["items"][0]
    ana = Guest(split.url, bill["id"], "Ana")

    assert ana.claim(item["id"], 3).status_code == 409
    assert ana.claim(item["id"], 0).status_code == 400
    assert ana.claim(item["id"], -1).status_code == 400
    assert remaining(ana, item["id"]) == 2
