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
