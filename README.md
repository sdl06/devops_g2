# EasyPay

Group 2, DevOps group assignment.

EasyPay lets a restaurant table split its bill from their phones. Staff create the bill
and open it. Guests scan the QR code on the table, join with their name, claim what they
ate (or part of a shared dish), add a tip and see what they owe. When everyone has
settled, the staff dashboard shows the table as ready to close.

Settlement is only simulated. No real payments are taken.

There is also a small recommendation feature: the guest menu shows dishes that use
ingredients we have too much of in stock first (for example chicken curry when there is
a lot of chicken).

**Live app:** https://black-field-042caaf03.6.azurestaticapps.net

| | URL |
|---|---|
| UI | https://black-field-042caaf03.6.azurestaticapps.net |
| Split Service | https://easypay-split-service.gentlesea-f8a126dc.westeurope.azurecontainerapps.io |
| Bill Service | https://easypay-bill-service.internal.gentlesea-f8a126dc.westeurope.azurecontainerapps.io (internal ingress for now, only reachable from inside the Container Apps environment) |

## Architecture

```mermaid
flowchart LR
    browser["Browser<br/>(staff dashboard and guest page)"]
    ui["Static Web App<br/>React build"]
    subgraph aca["Azure Container Apps environment"]
        split["Split Service<br/>Flask container<br/>(external ingress)"]
        bill["Bill Service<br/>FastAPI container<br/>(internal ingress)"]
    end
    billdb[("Azure SQL<br/>bill db")]
    splitdb[("Azure SQL<br/>split db")]
    logs["Log Analytics"]

    browser -->|loads static files| ui
    browser -->|HTTPS + CORS| split
    split -->|"GET /bills/{id}<br/>3 s timeout<br/>inside Azure"| bill
    bill --> billdb
    split --> splitdb
    bill -.->|stdout logs| logs
    split -.->|stdout logs| logs
```

- **Bill Service** (`services/bill_service`): tables, bills, bill items, dishes,
  ingredients and stock, and the `/menu` ranking. Full CRUD lives here.
- **Split Service** (`services/split_service`): guest sessions, claims, tips, balances,
  simulated settlement and the staff progress view. It does not copy bills. It asks the
  Bill Service for the current bill every time it needs it.
- Each service has its own database and its own migrations, run on startup.
- Both run on Azure Container Apps (scale to zero, max 1 replica) with images from GHCR.
  The UI is on Azure Static Web Apps.
- Only the Split Service is reachable from the internet. The Bill Service has internal
  ingress, so the browser never calls it: the Split Service calls it inside the Container
  Apps environment.
- Known issue: the staff screens (tables, menu, stock, bills) still call the Bill Service
  directly (`VITE_BILL_URL` in `frontend/src/api.js`), so they don't work on the live site
  yet. Those calls need to go through the Split Service, like the guest ones do, or the Bill
  Service needs external ingress.

Why two services and how they work inside is explained in [docs/decisions.md](docs/decisions.md).
The tables are in [docs/data-model.md](docs/data-model.md). The APIs are in
[docs/api](docs/api).

## Run it locally

You need Docker, and Node 20+ for the UI.

```bash
cp .env.example .env
```

Fill in `.env`: `MSSQL_SA_PASSWORD` (any strong password) and `SPLIT_SECRET_KEY` (any
long random string). Then:

```bash
docker compose up --build
```

This starts SQL Server, the Bill Service on http://localhost:8000 and the Split Service on
http://localhost:18003. Migrations run when each service starts. Check with:

```bash
curl http://localhost:8000/health
curl http://localhost:18003/health
```

The Bill Service has an API page at http://localhost:8000/docs which is the quickest way
to create test data (a table, a dish, a bill with items, then `POST /bills/{id}/open`).

UI:

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:8080. The guest page is `http://localhost:8080/?table_id=<id>`.

## Tests

Each service has its own unit tests. CI fails if coverage of the core logic is under 70%.

```bash
cd services/bill_service
pip install -r requirements-dev.txt
pytest --cov=app --cov-fail-under=70
```

```bash
cd services/split_service
pip install -r requirements.txt -r requirements-dev.txt
coverage run --source=split_app -m unittest discover -s tests
coverage report --fail-under=70
```

### Cross-service tests

`tests/integration` starts the real Bill Service and Split Service as two processes, each
with its own SQLite database and its migrations applied, and tests them together over
HTTP. Nothing is mocked. They cover:

- the whole flow from opening a bill to closing it, with totals checked at each step
- two or more guests claiming the same item at the same time (only one wins, the others
  get a 409 and are asked to refresh)
- staff editing the bill while guests are splitting it (old claims are refused, totals
  still add up, removed items block checkout until fixed)
- odd amounts split in fractions still add up to the exact cent
- partial failure: Bill Service down, Split Service down, and Bill Service hanging
  (Split Service answers 503 with a clear message in under 6 seconds)

From the repo root:

```bash
pip install -r services/bill_service/requirements-dev.txt -r services/split_service/requirements.txt
pytest tests/integration -v
```

These run in CI on every pull request (the `integration` job).

### Smoke test

`tests/smoke/smoke_test.py` checks a deployed system: both `/health` endpoints, the menu,
a clean JSON error from the Split Service, the UI page and the CORS header for the UI
origin. It only reads, so it is safe to run against production. It waits for cold starts
(scale to zero and the paused database).

```bash
python tests/smoke/smoke_test.py --bill <bill url> --split <split url> --ui <ui url>
```

`--bill` can be left out while the Bill Service is internal. Then only the Split Service and
the UI are checked.

It also runs in GitHub Actions after every CD run on `main` (`.github/workflows/smoke.yml`),
using the `BILL_URL`, `SPLIT_URL` and `UI_URL` repository variables. `SPLIT_URL` and
`UI_URL` default to the live Split Service and UI, so the variables are only needed to
point it somewhere else.

## CI/CD

- **CI** (`.github/workflows/ci.yml`, every pull request and push to `main`): ruff lint and
  format check, unit tests with the 70% coverage gate, Docker image build for each
  service, cross-service tests, gitleaks secret scan, Semgrep and pip-audit.
- **CD** (`.github/workflows/cd.yml`, after CI passes on `main`): builds and pushes both
  images to GHCR tagged with the commit SHA, logs in to Azure with OIDC, deploys both
  images to their Container Apps (`az containerapp update`), then checks the Split
  Service's `/health` (up to 12 tries, 10 s apart) and fails if it never answers 200.
- **Frontend** (`.github/workflows/deploy-frontend.yml`, every push to `main`): builds the
  React app and deploys it to Azure Static Web Apps.
- **Smoke test** (`.github/workflows/smoke.yml`): after CD.

`main` is protected. Every change goes through a pull request approved by another member.

## Azure setup

Everything runs in the resource group `rg-sdd-3a-g2` (West Europe).

| Resource | Name | Notes |
|---|---|---|
| Container Apps environment | `gentlesea-f8a126dc` (West Europe) | Sends container stdout to Log Analytics |
| Container App | `easypay-split-service` | External ingress, the only service the browser calls |
| Container App | `easypay-bill-service` | Internal ingress, only reachable from inside the environment |
| Azure SQL | one serverless database per service | Auto-pause, so the first request after a pause is slow |
| Static Web App | `black-field-042caaf03` | The React build in `frontend` |
| Log Analytics workspace | of the Container Apps environment | Queries and dashboard in [docs/monitoring.md](docs/monitoring.md) |

To set it up again:

1. Create the resource group, a Container Apps environment and an Azure SQL server with
   two serverless databases (one for each service, auto-pause on).
2. Create the two Container Apps from the GHCR images
   (`ghcr.io/sdl06/devops_g2/bill-service` and `.../split-service`). Give the Split Service
   external ingress and the Bill Service internal ingress, max 1 replica, scale to zero.
3. Set their environment variables (values as secrets, never in the repo):
   - Bill Service: `DATABASE_URL`, `CORS_ORIGINS`
   - Split Service: `DATABASE_URL`, `BILL_SERVICE_URL` (the Bill Service's internal URL),
     `SECRET_KEY`, `CORS_ORIGIN` (the UI URL), `STAFF_USERNAME`, `STAFF_PASSWORD_HASH`,
     and `COOKIE_SECURE=true` with `COOKIE_SAMESITE=None` (the UI is on another domain,
     so the guest cookie has to be sent cross-site)
4. Create the Static Web App and copy its deployment token.
5. Let GitHub Actions log in without a password: an Entra app registration with a
   federated credential for this repository (OIDC), allowed to update the two Container
   Apps.
6. Add these to the repository (Settings > Secrets and variables > Actions):
   - Variables: `AZURE_CLIENT_ID`, `AZURE_TENANT_ID`, `AZURE_SUBSCRIPTION_ID` (used by
     `cd.yml`)
   - Secret: `AZURE_STATIC_WEB_APPS_API_TOKEN` (used by `deploy-frontend.yml`)

After that, every merge to `main` builds, deploys and checks everything on its own (see
[CI/CD](#cicd)).

## Monitoring

Both services write one log line per request to stdout, which Container Apps sends to Log
Analytics. The queries for request count, error rate and response time, and our SLO with
the query that measures it, are in [docs/monitoring.md](docs/monitoring.md).

**SLO:** 99% of `GET /bills/{id}` requests to the Bill Service succeed in under 500 ms,
over 7 days.

Dashboard: [EasyPay Monitoring Dashboard](https://portal.azure.com/#@teciehst.onmicrosoft.com/dashboard/arm/subscriptions/e0b9cada-61bc-4b5a-bd7a-52c606726b3b/resourcegroups/rg-sdd-3a/providers/microsoft.portal/dashboards/4de6359f-adb0-4ccf-8368-2734288b326c)
in the Azure portal.

## Scrum

Definition of Done: [docs/scrum/definition-of-done.md](docs/scrum/definition-of-done.md).
Sprint notes: [docs/scrum](docs/scrum). Backlog: TODO link to the GitHub Project.

## Team

| Name | Role | GitHub |
|---|---|---|
| Nini Gonjilashvili | Bill Service | [@NiniGonjilashvili28](https://github.com/NiniGonjilashvili28) |
| Sergio | Split Service | [@sdl06](https://github.com/sdl06) |
| Hari | Guest UI | [@Harim2006](https://github.com/Harim2006) |
| Meg | Staff UI | [@megha368](https://github.com/megha368) |
| Ayomide Adeakin | Cloud and monitoring | [@Ayomidedave](https://github.com/Ayomidedave) |
| Robel Wondwosen | CI/CD | [@RobW321](https://github.com/RobW321) |
| Owen Hamdan | QA and documentation | [@owenhamdan](https://github.com/owenhamdan) |
