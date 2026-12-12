# Notes for coding agents

- Read `README.md` first. Keep `README.md`, `PRODUCT.md` and `docs/AI-LOG.md` in sync with the code.
- Status rules live only in `tracker/status.py`; change them with their tests in `tests/test_status.py`.
- Every new route gets an HTTP test in `tests/test_flows.py`.
- Config comes only from environment variables (`DATABASE_URL`, `SECRET_KEY`, `PORT`). No secrets in files.
- `/healthz` and `/readyz` need no login and must stay cheap.
- Run `./pipeline.sh` before any commit; it must end with `QUALITY GATE: PASSED`.
- Ask the owner before every commit, push, build or deploy. Never print tokens or `.env` / `.local.env`.
