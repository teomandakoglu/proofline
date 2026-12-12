# İzlek: a tracker for requirements, sprints and tests

CENG413 Software Quality Standards, term project. One web app where a team writes requirements,
links test cases to them, plans sprints and runs the tests. When QA saves a result, the requirement,
the sprint board and the project overview change right away.

Traceability: **epic → requirement → test case → step → result**.

## Roles and flow

| Role | Does |
|---|---|
| Manager / PM | creates the project, enters epics, opens sprints and puts requirements in them |
| Business analyst | writes functional requirements under epics, with acceptance criteria |
| QA analyst | writes test cases linked to requirements, with ordered steps; runs them and saves results with evidence |

Status rules (`tracker/status.py`, unit-tested in `tests/test_status.py`):

- a run: any step failed → **failed**; all steps passed → **passed**; otherwise **not run**
- a requirement: no tests → **no tests**; any test failed → **failed**; all passed → **verified**; else **waiting for tests**
- a sprint: counts of each requirement status and the % verified

## Features (FR-01 … FR-24)

| Block | Features | Where |
|---|---|---|
| Project and epic | create, edit, archive projects; epics with priority, edit, archive (FR-01–04) | `/`, `/projects/<id>` |
| Requirements | create, edit, filter (text, epic, status, priority, sprint, archived), linked tests (FR-05–08) | `/projects/<id>/requirements`, `/requirements/<id>` |
| Test cases | link to requirements, ordered steps (add, edit, delete, move), copy (FR-09–13) | `/projects/<id>/tests`, `/tests/<id>` |
| Sprint | create, add/remove requirements, states planned → active → closed (FR-14–17) | `/projects/<id>/sprints`, `/sprints/<id>` |
| Execution and live status | step results with actual result and evidence, derived status, live sprint board, history (FR-18–24) | `/tests/<id>/run`, `/runs/<id>`, `/sprints/<id>` |
| Traceability | the whole chain in one table | `/projects/<id>/traceability` |

JSON API (used by the tests, handy for checks): `/api/projects/<id>/status`, `/api/tests/<id>`,
`/api/sprints/<id>/board`. Health: `/healthz` (process up) and `/readyz` (database answers).

## Stack and design

Python 3.13 · Flask 3.1 · SQLAlchemy 2.1 · PostgreSQL (psycopg 3) · gunicorn · server-rendered HTML,
one small script (`tracker/static/board.js`) that refreshes the sprint board every 4 seconds.

- **Stateless:** no files, no in-memory state; all data is in PostgreSQL. Any number of copies can run.
- **Config from the environment only:** `DATABASE_URL`, `SECRET_KEY`, `PORT` (default 8080),
  `WEB_CONCURRENCY` (default 2). See `.env.example`.
- **Security:** CSRF token on every form, security headers (CSP without inline scripts,
  `X-Frame-Options: DENY`, `nosniff`), input length and choice checks, 1 MB request limit,
  ORM queries only (no SQL strings built from input).
- **Graceful stop:** on SIGTERM gunicorn finishes running requests for up to 20 seconds.
- **Container:** multi-stage Dockerfile, base image pinned by version and digest, the tests run
  inside the build (a failing test means no image), runs as non-root user 10001, `HEALTHCHECK`
  on `/healthz`, read-only root filesystem in compose, CPU and memory limits.

## Run it

### With Docker (app + PostgreSQL)

```bash
cp .env.example .env        # then put long random values in .env (never commit it)
docker compose up -d --build --wait
open http://localhost:8080
docker compose down          # add -v to also delete the database volume
```

### Without Docker (development, SQLite file)

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
flask --app wsgi run --port 8080
```

### Tests and the pipeline

```bash
python -m pytest --cov=tracker          # 44 tests: status rules + every feature over HTTP
./pipeline.sh                           # lint, test (coverage ≥ 80%), sast, secrets, deps, docker
./pipeline.sh lint test                 # only some stages
```

`pipeline.sh` has the same stages as the Week 8 lab and ends with a quality gate.
`.github/workflows/ci.yml` runs the same stages on GitHub Actions and builds the image only when
they pass.

| Stage | Tool | Fails when |
|---|---|---|
| lint | ruff | style or bug patterns |
| test | pytest + pytest-cov | a test fails or coverage < 80% |
| sast | bandit | medium or high finding |
| secrets | detect-secrets | anything that looks like a secret in any file |
| deps | pip-audit | a known vulnerability in a runtime dependency |
| docker | rules in `pipeline.sh` | base image not pinned, no non-root USER, no HEALTHCHECK, secret in ENV/ARG |

## Demo (5 minutes)

1. Create a project and an epic with a priority.
2. Write a requirement with acceptance criteria → it shows **No tests**.
3. Write a test case linked to it, add three steps → **Waiting for tests**.
4. Open a sprint, add the requirement, set it **active**. Keep the sprint page open.
5. In a second tab run the test: pass step 1, **fail step 2** with an actual result and evidence.
6. Back on the sprint page, without reloading: the requirement moves to **Failed**.
7. Fix and run again with all steps passed → **Verified**, progress goes up.
8. Show the history on the requirement page and the traceability table.

## Project layout

```
tracker/__init__.py   app factory, config, CSRF, security headers, /healthz, /readyz
tracker/status.py     the status rules (pure functions)
tracker/models.py     database tables (SQLAlchemy)
tracker/views.py      pages, forms and the JSON API
tracker/templates/    HTML
tests/                unit and HTTP tests
pipeline.sh           local pipeline + quality gate
Dockerfile, compose.yaml, gunicorn.conf.py
docs/AI-LOG.md        how AI was used
```

## AI use

See [docs/AI-LOG.md](docs/AI-LOG.md).
