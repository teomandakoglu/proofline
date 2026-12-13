# Notes for coding agents

- Read `README.md` first. Keep `README.md`, `PRODUCT.md` and `docs/AI-LOG.md` in sync with the code.
- Status rules live only in `tracker/status.py`; change them with their tests in `tests/test_status.py` / `tests/test_rules.py`.
- Who may do what lives only in `tracker/permissions.py`; every route calls `load(..., action)` or `guard(...)`.
- Every new route gets an HTTP test (`tests/test_flows.py`, `tests/test_bonus.py`, `tests/test_ai.py`).
- Tests never call the real AI API: `tracker.ai.client` is replaced by a fake.
- Config comes only from environment variables (`DATABASE_URL`, `SECRET_KEY`, `PORT`, `ANTHROPIC_API_KEY`, `DEMO_PASSWORD` …). No secrets in files.
- `/healthz` and `/readyz` need no login and must stay cheap.
- Run `./pipeline.sh` before any commit; it must end with `QUALITY GATE: PASSED`.
- Ask the owner before every commit, push, build or deploy. Never print tokens or `.env` / `.local.env`.
