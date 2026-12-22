# AI use log

Tool: **Claude (Claude Code, model Claude Opus 5.5)**, in the terminal, on this repository.
Rule I kept: every AI change goes through the same tests and pipeline as my own code, and no keys or
passwords are written in the chat or the repo (the database password is generated into `.env`,
which is git-ignored).

| Date | Task | What changed | Mistake the AI made, and how it was caught |
|---|---|---|---|
| 2026-12-12 | Read the term project briefing and turn it into a plan | 24 features mapped to routes; stack chosen (Flask, PostgreSQL) | – |
| 2026-12-12 | Status rules first, tests first | `tracker/status.py`, `tests/test_status.py` (12 tests) | – |
| 2026-12-12 | Data model and app setup | `tracker/models.py`, `tracker/__init__.py` | – |
| 2026-12-12 | HTTP tests for every feature, then the pages | `tests/test_flows.py`, `tracker/views.py`, templates | Template macros were imported without `with context`, so `csrf_token()` was undefined on every page. The first test run caught it. |
| 2026-12-12 | Saving a test run | `save_run` in `views.py` | Its first fix for a SQLAlchemy warning broke 9 tests (a run was saved without its test case: IntegrityError). The tests caught it and the change was undone; the real cause was test databases left open, fixed in `conftest.py`. |
| 2026-12-12 | Pipeline and CI | `pipeline.sh`, `.github/workflows/ci.yml` | The Dockerfile rule first called `FROM deps` (a build stage, not an image) "not pinned", and a `case` inside `$( )` did not run on macOS bash 3.2. Both found by running the pipeline. |
| 2026-12-12 | Example settings | `.env.example` | A comment showing the URL format looked like a password to the secret scan. Reworded; the scan now passes. |
| 2026-12-12 | Docker and compose | `Dockerfile`, `compose.yaml`, `gunicorn.conf.py` | gunicorn 27 tries to create a control socket in the home folder, which fails on a read-only container. Seen in the logs; turned off with `control_socket_disable`. |
| 2026-12-12 | Checking the live board in a browser | `_live.html`, `board.js` | In the first version only the board was live: the table under it still showed the old status. Found while running the demo; now both refresh together. |
| 2026-12-13 | Bonus 1: login, roles and permissions | `tracker/auth.py`, `tracker/permissions.py`, `tests/test_bonus.py` | It first checked the member role by overriding `__init__`; replaced by SQLAlchemy `@validates`, which also checks later changes. The error page had a `javascript:` back link that our own CSP blocks; found in review, now a normal link. |
| 2026-12-13 | Bonus 2: evidence files | `tracker/files.py`, run form and run page | – (a mutation check: letting HTML through the type check made a test fail, as it should) |
| 2026-12-13 | Acceptance-criterion coverage and the release gate | `models.py`, `status.py`, `tests/test_rules.py` | Its first readiness text read "FR-03 (low) is no tests"; reworded. Later it warned twice for a requirement with no tests ("no tests" and "criterion not covered"); seen on the demo board, the second warning is now skipped. |
| 2026-12-13 | Bonus 3: AI suggestions | `tracker/ai.py`, `tests/test_ai.py` | Accepting a draft first added steps before the test case was in the database session (SQLAlchemy warning in the test run); fixed by adding it first. Tests use a fake client, so no key and no cost. |
| 2026-12-13 | Demo data | `tracker/seed.py`, `tests/test_seed.py` | The command ran outside the Flask app context in the CLI test; fixed with `with_appcontext`. |
| 2026-12-13 | Pipeline after the bonuses | test files | The secret scan flagged test passwords written in three places; they now come from one test constant marked for the scanner. |
| 2026-12-13 | Browser check of the new pages | `run.html` | A 300-byte log file showed as "0 KB"; small files now show bytes. |
| 2026-12-15 | Start on another computer | `start.sh`, `create_tables` in `tracker/__init__.py` | A clean install (empty folder, no `.env`, empty database) showed a bug the earlier runs missed: two gunicorn workers created the tables at the same moment and one crashed. Found by testing a fresh install; now one worker creates them under a PostgreSQL lock. Checked with three clean installs in a row. |
| 2026-12-18 | Interface pass: wording, colours, logo | `app.css`, templates, `favicon.svg` | Its first purple login panel was dull grey-violet; seen on a screenshot and brightened. A leftover template expression on the board was found in review and removed. |
| 2026-12-19 | Check other teams' builds on VibeHub before publishing | `Dockerfile` (Debian security updates), README screenshots | It did not know the platform scans the image again after deploy; reading other projects' build logs showed a `passwd` package flaw in the same Debian base image. Our image had it too; it now installs the fixed version. |
| 2026-12-21 | First release on VibeHub | `Dockerfile` | It left pip in the runtime image; the platform scan blocked the release on pip's bundled packages. pip is only needed to build, so the runtime stage now removes it. |
| 2026-12-21 | Platform image scan, second pass | `Dockerfile`, Python 3.15.3 | Its first fix did not clear the scan (11 findings left). A local Trivy run showed they were example text in the anthropic SDK's docstrings matched as a cloud key, not a real secret; the build now rewrites that example and Trivy reports 0. |
| 2026-12-21 | Console check on the live site | `tracker/__init__.py` | A CSP error showed only on the live site, never locally: the hosting proxy injects its own script. Found in the browser console; responses now ask the proxy not to rewrite them, and the CSP stays strict. |
| 2026-12-22 | AI on the live site, new screenshots | VibeHub secret, `requirement.html`, `app.css`, README | The key is a VibeHub secret, never in the repo. On the new screenshot the second "Ask AI" button sat indented when it wrapped to a new line; the buttons now wrap as one row group. |
| 2026-12-22 | Last wording pass before hand-in | `auth.py`, `requirement.html`, `sprint.html`, `app.css`, three README screenshots | I found "Wrong user name or password." on the login page; the AI then searched every message and fixed all five "user name" spellings. Looking at the screenshots it also found the close-sprint example still said "moves to Sprint 2" on the Sprint 2 page, and step labels cut off as "Two purchases for one..., step 1". 99 tests pass. |
