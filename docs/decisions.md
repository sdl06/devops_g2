# Decision records

Each record: context, decision, alternatives considered, consequences.

---

## Bill Service: FastAPI

**Context.** The brief allows Flask or FastAPI (or Express) for each service. The Bill Service
is mostly CRUD with many request bodies to validate, and the frontend developers needed a
reliable list of endpoints early.

**Decision.** Build the Bill Service with FastAPI, SQLAlchemy 2 and Alembic. The Split Service
uses Flask.

**Alternatives.** Flask for both services (one framework for the team), Express.

**Consequences.** Request bodies are validated from Pydantic schemas, so bad input is rejected
with `400` before our code runs. FastAPI generates an interactive API page at `/docs`, which the
frontend used for integration. The two services use different frameworks, which costs nothing
because they only communicate over HTTP/JSON; CI steps are the same for both (install,
`ruff`, `pytest`, Docker build).

---

## Bill data integrity: integer cents, copied prices and a version number

**Context.** Several guests split one bill while staff may still correct it. Totals must always
add up exactly, and the Split Service must notice when a bill changed under it.

**Decision.**
1. All money is stored and sent as integer cents (`price_cents`, `total_cents`).
2. A bill item copies the dish's `name` and `price_cents` when it is added.
3. Every change to a bill or its items increments `bills.version` (one `save()` helper in
   `app/routers/bills.py`), and bills follow `draft → open → closed`, with closed bills read-only.

**Alternatives.** Decimal or float amounts; bill items that reference the current dish price;
timestamps instead of a version counter; locking items once a guest claims them.

**Consequences.** No rounding errors, and old bills never change when the menu does. The Split
Service compares `version` to decide which claims to keep, so the Bill Service does not need to
know about claims (no calls from Bill to Split). A staff edit after guests claimed items is
allowed; the Split Service asks the affected guests to claim again.

---

## Split Service framework and data ownership

**Context.** The assignment calls for two independently deployable services that
communicate over HTTP and own separate databases. Bill Service manages the
restaurant's bills and prices. Split Service manages several guests' actions on
the same bill.

**Decision.** Build Split Service with Flask, SQLAlchemy, and Alembic. Group
participant, allocation, and checkout routes by responsibility. Store split
sessions, participant identities, allocations, tips, and simulated settlements in
the Split Service database. Store Bill Service IDs as references and fetch the
current bill over HTTP when validating claims and calculating balances.

**Alternatives.** Keep the initial Django scaffold, use FastAPI for both services,
or store copies of bill items and prices in Split Service. Flask fits the
assignment's allowed stack and the explicit request handlers used by the split
workflow. Fetching the bill keeps price and item ownership with Bill Service.

**Consequences.** Each service can change its internal schema independently as
long as it preserves the API contract. Split Service uses a three-second timeout
for Bill Service requests and returns `503` when it cannot fetch the bill.
Staff progress uses a simple staff login, and checkout records a simulation
without processing payments.

---

## Split Service concurrency and balance calculation

**Context.** Two guests can try to claim the same remaining share while staff
can edit the underlying bill. Fractional quantities can also produce fractions
of a cent when converted to money.

**Decision.** Check Bill Service's bill version for staff edits. In the Split
Service transaction, advance the split version only if it still matches the
version the guest saw, then verify and save the allocation in the same
transaction. Store fractional item quantities as decimals and calculate money
in integer cents. Round each claim down and assign any leftover cents to the
last changed claim when the item becomes fully allocated.

**Alternatives.** Use row locks to serialize claims, keep a remaining cents
counter per item, or round each guest's share independently. A conditional
update works with the existing split session, and the rounding rule makes
fully allocated item subtotals add up to the item's price.

**Consequences.** A stale request returns `409` so the guest can refresh before
trying again. Because the split version covers the whole bill, claims on
different items can also conflict. The Split Service transaction cannot prevent
an edit in the separate Bill Service database. Staff progress blocks checkout
when a correction leaves invalid allocations or stale settlements.
