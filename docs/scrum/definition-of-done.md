# Definition of Done

A backlog item is done only when all of the following are true:

- It is merged to `main` through a pull request approved by another team member
- CI is green: lint, format check, tests with at least 70% coverage on core logic, image build, dependency scan (pip-audit), static analysis (Semgrep), secrets scan
- It is deployed to Azure by the pipeline, and `/health` returns 200
- The acceptance criteria of the user story are met and demonstrated
- Documentation is updated if behaviour or setup changed
- No secrets are committed