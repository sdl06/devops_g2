"""The staff dashboard through the Split Service, the way it runs on Azure.

On Azure the Bill Service has internal ingress, so the browser only reaches the
Split Service. The staff screens call /api/staff/bill/... on the Split Service,
which checks the staff login and passes the request on to the real Bill Service.
"""

import httpx
from conftest import STAFF_PASSWORD, STAFF_USER, Guest

STAFF_HEADER = {"X-EasyPay-Staff": "1"}


def dashboard(split_url, password=STAFF_PASSWORD):
    """A browser signed in to the staff dashboard."""
    return httpx.Client(
        base_url=f"{split_url}/api/staff/bill", auth=(STAFF_USER, password), timeout=10
    )


def test_staff_sets_up_and_opens_a_bill_through_the_split_service(stack):
    _, split = stack
    staff = dashboard(split.url)

    chicken = staff.post(
        "/ingredients",
        json={"name": "Chicken", "unit": "g", "stock": 5000, "surplus_level": 1000},
        headers=STAFF_HEADER,
    )
    assert chicken.status_code == 201, chicken.text
    curry = staff.post(
        "/dishes", json={"name": "Chicken curry", "price_cents": 1450}, headers=STAFF_HEADER
    )
    assert curry.status_code == 201, curry.text
    recipe = staff.put(
        f"/dishes/{curry.json()['id']}/ingredients",
        json=[{"ingredient_id": chicken.json()["id"], "amount": 200}],
        headers=STAFF_HEADER,
    )
    assert recipe.status_code == 200, recipe.text

    table = staff.post("/tables", json={"name": "Table 1"}, headers=STAFF_HEADER).json()
    bill = staff.post("/bills", json={"table_id": table["id"]}, headers=STAFF_HEADER).json()
    item = staff.post(
        f"/bills/{bill['id']}/items",
        json={"dish_id": curry.json()["id"], "quantity": 2},
        headers=STAFF_HEADER,
    )
    assert item.status_code == 201, item.text
    opened = staff.post(f"/bills/{bill['id']}/open", headers=STAFF_HEADER)
    assert opened.status_code == 200, opened.text
    assert opened.json()["total_cents"] == 2900

    # the screens' lists, with the same query strings the dashboard sends
    assert any(t["id"] == table["id"] for t in staff.get("/tables").json())
    open_bills = staff.get("/bills", params={"status": "open"}).json()
    assert [b["id"] for b in open_bills] == [bill["id"]]

    # a guest scanning the table's QR code gets that bill, and can join it
    current = httpx.get(f"{split.url}/api/tables/{table['id']}/current-bill", timeout=10)
    assert current.json()["id"] == bill["id"]
    Guest(split.url, bill["id"], "Ana")

    # the public guest menu, surplus dishes first, without a login
    menu = httpx.get(f"{split.url}/api/menu", timeout=10)
    assert menu.status_code == 200, menu.text
    assert menu.json()[0]["name"] == "Chicken curry"


def test_staff_routes_need_the_login_and_the_staff_header(stack):
    _, split = stack
    assert httpx.get(f"{split.url}/api/staff/bill/tables", timeout=10).status_code == 401
    wrong = dashboard(split.url, password="wrong")
    assert wrong.get("/tables").status_code == 401

    staff = dashboard(split.url)
    # a write without the staff header (what a form on another site would send)
    assert staff.post("/tables", json={"name": "Sneaky"}).status_code == 403
    # only the dashboard's resources, not the rest of the Bill Service
    assert staff.get("/health").status_code == 404


def test_staff_screens_get_a_clear_error_when_the_bill_service_is_down(fresh_stack):
    bill, split = fresh_stack
    bill.stop()
    response = dashboard(split.url).get("/tables")
    assert response.status_code == 503
    assert "error" in response.json()
