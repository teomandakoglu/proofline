# Proofline: a tracker for requirements, sprints and tests

CENG413 Software Quality Standards, term project. One web app where a team writes requirements,
links test cases to them, plans sprints and runs the tests. When QA saves a result, the requirement,
the sprint board and the project overview change right away.

**Live on VibeHub:** https://ceng413-220218002-proofline.okan-uni.atptech.services
Create an account and start a project: you become its manager and can try every step yourself.

Traceability: **epic → requirement → test case → step → result**.

## Screenshots

The demo project is **Encore**, ticket sales for a 2,000-seat concert hall.

**Sprint board and release gate.** Each requirement sits in the column its test results put it in.
Critical and high requirements that are not verified block the release.

![Sprint 2 board: not ready to release, 3 blockers](docs/screenshots/sprint-board.png)

**Project overview.** One bar per requirement, coloured by status; acceptance criteria that no test
step checks are listed as coverage gaps.

![Encore overview with status bar and coverage gaps](docs/screenshots/overview.png)

**A requirement.** Every acceptance criterion shows the test step that checks it and that step's
last result.

![FR-03 with one criterion verified and one failed](docs/screenshots/requirement.png)

**Traceability matrix** and **a saved test run** with per-step results and evidence.

![Traceability matrix](docs/screenshots/traceability.png)

![Run #4: step 2 failed, with a log file as evidence](docs/screenshots/test-run.png)

**AI suggestions (live on the site).** Claude only suggests; nothing is saved until a person accepts it.
A priority with its reason, test drafts written from the acceptance criteria (each step names the
criterion it checks, and one draft is a negative case), and a sprint summary that can become the
close reason.

![AI suggests a priority for FR-03, with its reason](docs/screenshots/ai-priority.png)

![AI test drafts for FR-03, each step tagged with the criterion it checks](docs/screenshots/ai-tests.png)

![AI summary of Sprint 2 next to the release gate](docs/screenshots/ai-summary.png)

## Roles and flow

Everyone logs in. Each person has one role per project, and the app enforces it (403 otherwise,
in the JSON API too). The table is in `tracker/permissions.py` and on the project's Members page.

| Role | Does | Cannot |
|---|---|---|
| Manager / PM | creates the project, epics, sprints and members; may do everything | – |
| Business analyst | writes and deletes requirements with their acceptance criteria | write or run tests, plan sprints |
| QA analyst | writes test cases with ordered steps; runs them and saves results with evidence files | change or delete requirements |

Status rules (`tracker/status.py`, unit-tested in `tests/test_status.py`):

- a run: any step failed → **failed**; all steps passed → **passed**; otherwise **not run**
- a requirement: no tests → **no tests**; any test failed → **failed**; all passed → **verified**; else **waiting for tests**
- a sprint: counts of each requirement status and the % verified
- an acceptance criterion: the same rule as a requirement, over the test steps that check it
- release readiness: a critical or high requirement that is not verified **blocks** the sprint;
  medium/low ones and criteria that no step checks are **warnings**

## Features (FR-01 … FR-24)

| Block | Features | Where |
|---|---|---|
| Project and epic | create, edit, archive projects; epics with priority, edit, archive (FR-01–04) | `/`, `/projects/<id>` |
| Requirements | create, edit, filter (text, epic, status, priority, sprint, archived), linked tests (FR-05–08) | `/projects/<id>/requirements`, `/requirements/<id>` |
| Test cases | link to requirements, ordered steps (add, edit, delete, move), copy (FR-09–13) | `/projects/<id>/tests`, `/tests/<id>` |
| Sprint | create, add/remove requirements, states planned → active → closed (FR-14–17) | `/projects/<id>/sprints`, `/sprints/<id>` |
| Execution and live status | step results with actual result and evidence, derived status, live sprint board, history (FR-18–24) | `/tests/<id>/run`, `/runs/<id>`, `/sprints/<id>` |
| Traceability | the whole chain in one table | `/projects/<id>/traceability` |

Optional bonuses (all three) and what makes Proofline different:

| Feature | What it does | Where |
|---|---|---|
| Login, roles, permissions | accounts with scrypt-hashed passwords, lockout after 5 wrong passwords, PM / analyst / QA per project, member management | `/login`, `/projects/<id>/members` |
| Evidence files | screenshots, PDFs or logs on a failed step; type checked from the file's bytes, 2 MB each, served with a sandbox CSP | run form, `/runs/<id>` |
| AI suggestions | Claude suggests a requirement's priority, drafts test cases from the acceptance criteria, writes a sprint summary; a person accepts or ignores each one | requirement and sprint pages |
| Criterion coverage | each acceptance criterion shows which test steps check it; uncovered criteria are listed as gaps | requirement and project pages |
| Release gate | a sprint with blockers closes only with a written reason, which is kept | sprint page |

JSON API (used by the tests, handy for checks): `/api/projects/<id>/status`, `/api/tests/<id>`,
`/api/sprints/<id>/board`. Health: `/healthz` (process up) and `/readyz` (database answers).

## Stack and design

Python 3.15 · Flask 3.1 · SQLAlchemy 2.1 · PostgreSQL (psycopg 3) · gunicorn · server-rendered HTML,
one small script (`tracker/static/board.js`) that refreshes the sprint board every 4 seconds.

- **Stateless:** no files, no in-memory state; all data is in PostgreSQL. Any number of copies can run.
- **Config from the environment only:** `DATABASE_URL`, `SECRET_KEY`, `PORT` (default 8080),
  `WEB_CONCURRENCY` (default 2), `COOKIE_SECURE=1` behind HTTPS, `SEED_DEMO=1` with `DEMO_PASSWORD`
  to create the demo at start-up where there is no shell (VibeHub), and optionally
  `ANTHROPIC_API_KEY` / `ANTHROPIC_BASE_URL` / `AI_MODEL` for the AI suggestions. See `.env.example`.
- **Security:** login on every page (health checks excepted), role check on every route,
  CSRF token on every form, security headers (CSP without inline scripts,
  `X-Frame-Options: DENY`, `nosniff`), input length and choice checks, 8 MB request limit,
  ORM queries only (no SQL strings built from input). Uploaded files are recognised by their bytes,
  never by name; HTML and SVG are refused.
- **AI safely:** off without a key; user text goes to the model as data inside tags; the answer must
  match a JSON schema; nothing is saved until a person clicks Accept, and accepted test drafts
  record who accepted them.
- **Graceful stop:** on SIGTERM gunicorn finishes running requests for up to 20 seconds.
- **Container:** multi-stage Dockerfile, base image pinned by version and digest, the tests run
  inside the build (a failing test means no image), runs as non-root user 10001, `HEALTHCHECK`
  on `/healthz`, read-only root filesystem in compose, CPU and memory limits.

## Run it

### On any computer, one command

Needs only [Docker Desktop](https://www.docker.com/products/docker-desktop/), running. Works on macOS,
Linux and Windows (in Git Bash or WSL). The first run needs internet to download the images.

```bash
./start.sh
```

It creates `.env` with new random secrets if there is none, builds the image (the tests run inside
the build), starts the app and PostgreSQL, loads the demo data and prints the address. If port 8080
is taken, put `HOST_PORT=8090` in `.env`.

On Windows without Git Bash: copy `.env.example` to `.env`, put long random values in it, then run
the two `docker compose` commands below.

### With Docker, step by step (app + PostgreSQL)

```bash
cp .env.example .env        # then put long random values in .env (never commit it)
docker compose up -d --build --wait
docker compose exec app flask --app wsgi seed-demo   # optional demo data (needs DEMO_PASSWORD in .env)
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
python -m pytest --cov=tracker          # 99 tests: rules, every feature over HTTP, bonuses, AI (mocked)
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

`seed-demo` creates **Encore**, a concert hall's ticket sales app, with users `deniz` (PM),
`elif` (analyst) and `mert` (QA); the password is `DEMO_PASSWORD` from `.env`.

1. As `deniz`: the project page (status counts, criterion coverage, coverage gaps) and the
   Sprint 2 board: **Not ready to release**, 3 blockers.
2. As `elif`: write a requirement with acceptance criteria → **No tests**. Try to run a test: 403.
3. As `mert`: write a test case for it, tick which criterion each step checks → **Waiting for tests**.
4. Keep the sprint board open in a second window. Run the test: pass step 1, **fail step 2** with an
   actual result and a screenshot → the board moves the requirement to **Failed** without a reload.
5. Run again with all steps passed → **Verified**, the criteria turn green, progress goes up.
6. As `deniz`: try to close Sprint 2 → refused with the blockers; close it with a reason → the reason is kept.
7. Show the history, an evidence file, the traceability table and the Members page.

## Project layout

```
tracker/__init__.py   app factory, config, CSRF, security headers, /healthz, /readyz
tracker/status.py     the status rules (pure functions): run, requirement, criterion, readiness
tracker/permissions.py who may do what (PM / analyst / QA)
tracker/models.py     database tables (SQLAlchemy)
tracker/auth.py       register, login, logout, lockout, members
tracker/files.py      evidence uploads and downloads
tracker/ai.py         AI suggestions (Claude), off without a key
tracker/seed.py       `flask seed-demo`: the Encore demo data
tracker/views.py      pages, forms and the JSON API
tracker/templates/    HTML
tests/                unit and HTTP tests
pipeline.sh           local pipeline + quality gate
Dockerfile, compose.yaml, gunicorn.conf.py
docs/AI-LOG.md        how AI was used
```

## AI use

See [docs/AI-LOG.md](docs/AI-LOG.md).
