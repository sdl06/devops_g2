# AI usage

One row per significant piece of AI-assisted work.

| Date | Member | Work | Tool | How AI was used | What the member did / checked |
|---|---|---|---|---|---|
| 2026-11-20 | Nini | Bill Service API contract (`docs/api/bill-service.md`) | Claude | Drafted the endpoint list and response formats from our proposal and the Split Service code | Agreed field names, integer cents and the version rule with the Split Service owner; adjusted to match his code |
| 2026-11-20 | Nini | Bill Service skeleton (`/health`, request logging) | Claude | Generated and explained the FastAPI app and logging middleware | Set up the environment, ran it locally, checked the log line format |
| 2026-11-20 | Nini | Database models and first migration | Claude | Generated the SQLAlchemy models and explained the Alembic setup | Ran SQL Server in Docker, generated and applied the migration, verified the tables |
| 2026-11-21 | Nini | Endpoints: tables, bills, items, dishes, ingredients, `/menu` | Claude | Helped with writing the routers, schemas and the menu ranking rule | Tested every flow through `/docs` against the local database |
| 2026-11-22 | Nini | Bill Service tests (43 tests, 99% coverage) | Claude | Helped in writing the pytest suite and test fixtures | Ran the suite locally, reviewed what each test covers |
| 2026-11-22 | Nini | Dockerfile, startup script, CORS, compose entry | Claude | Wrote the Dockerfile, `start.sh`, `wait_for_db.py` and CORS config | Built and ran the container with `docker compose`, checked startup logs and `/health` |
| 2026-11-22 | Nini | Ruff lint/format fixes | Claude | Applied the team `ruff.toml` rules and the `DbSession` dependency style | Ran `ruff check`, `ruff format --check` and the tests |
| 2026-11-22 | Nini | Bill Service docs (`docs/data-model.md`, decision records) | Claude | Helped with drafting the diagram and decision records from the code | Checked the diagram against the migration, edited the wording |
| 2026-11-18 | Sergio | Split Service models and initial migration | Codex | Drafted the schema for sessions, guests, allocations, tips, and simulated settlements | Created the Split Service scaffold and provided the role notes and agreed workflow |
| 2026-11-19 | Sergio | Guest entry, claims, and concurrency design | Codex | Compared concurrency approaches and drafted views with a conditional version update, guest resume cookies, and CSRF checks | Chose the conditional update and asked to stage handlers for review before enabling their URLs |
| 2026-11-19 | Sergio | Split Service flowchart handbook | Codex | Turned the draft functions into diagrams and explanations for review | Asked for a function-by-function walkthrough, then a handbook to use while reviewing the code |
| 2026-11-20 | Sergio | Flask and Alembic migration | Codex | Ported the Django implementation to Flask and SQLAlchemy, generated the initial Alembic migration, and checked request paths against Bill Service | Identified Flask as the required direction and supplied Nini's no-trailing-slash convention |
| 2026-11-22 | Sergio | Claim editing, balances, settlement, and staff progress | Codex | Implemented and tested the remaining routes, including claim ownership, stale versions, settlement retries, and checkout readiness | Approved the endpoint list and asked for an explanation of each view and its behavior |
| 2026-11-22 | Sergio | API references and Flask router refactor | Codex | Drafted the frontend handoff with request examples and grouped routes into participant, allocation, and checkout modules | Requested a frontend-focused guide and chose the router refactor as the first reviewable change |
| 2026-11-22 | Sergio | Split Service Dockerfile, ignore rules, and startup script | Codex | Drafted the container files, aligned them with Bill Service, and checked that startup applied migrations and served `/health` | Requested the Bill Service comparison and authorized the Docker PR after reviewing the approach |
| 2026-11-22 | Sergio | Ruff lint and formatting | Codex | Ran the team's Ruff version, explained the findings, and provided scoped fix and verification commands | Applied the fixes and committed the lint cleanup |
| 2026-11-25 | Sergio | Staff-authenticated progress route | Codex | Added the browser-facing endpoint and tests, then reapplied the change on current `main` | Requested the route, identified the stale base branch, and committed the rebuilt change for review |
| 2026-11-29 | Sergio | Split Service decision records and AI usage log | Codex | Checked the assignment's documentation rules against the implementation and drafted records and a summary of AI-assisted work | Supplied the assignment brief and asked for a summary of the work in original wording |
