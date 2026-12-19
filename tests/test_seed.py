"""The demo data command builds a project that shows every board state."""
from conftest import PASSWORD, login


def test_seed_demo_builds_the_encore_project(app, monkeypatch):
    runner = app.test_cli_runner()
    monkeypatch.delenv("DEMO_PASSWORD", raising=False)
    assert runner.invoke(args=["seed-demo"]).exit_code != 0  # no password: refused, nothing created

    monkeypatch.setenv("DEMO_PASSWORD", PASSWORD)
    result = runner.invoke(args=["seed-demo"])
    assert result.exit_code == 0, result.output
    assert PASSWORD not in result.output  # the password is never printed

    client = app.test_client()
    assert login(client, "mert").status_code == 302
    status = client.get("/api/projects/1/status").get_json()
    by_code = {r["code"]: r["status"] for r in status["requirements"]}
    assert by_code == {"FR-01": "verified", "FR-02": "failed", "FR-03": "failed",
                       "FR-04": "waiting", "FR-05": "no_tests", "FR-06": "verified"}
    board = client.get("/api/sprints/2/board").get_json()
    assert board["readiness"]["ready"] is False and len(board["readiness"]["blockers"]) == 3
    assert any("not covered" in w for w in board["readiness"]["warnings"])

    again = runner.invoke(args=["seed-demo"])
    assert again.exit_code != 0 and "already exist" in again.output


def test_seed_demo_on_start_runs_once(monkeypatch):
    """SEED_DEMO=1 (no shell on the platform) builds the demo at start-up, and only once."""
    from tracker import create_app
    from tracker.seed import seed_on_start

    monkeypatch.setenv("SEED_DEMO", "1")
    monkeypatch.setenv("DEMO_PASSWORD", "short")
    app = create_app({"DATABASE_URL": "sqlite://", "CSRF_ENABLED": False, "TESTING": True})
    engine = app.extensions["db_engine"]
    assert app.test_client().get("/api/projects/1/status").status_code in (302, 401, 404)  # nothing seeded

    monkeypatch.setenv("DEMO_PASSWORD", PASSWORD)
    assert seed_on_start(engine) is True
    assert seed_on_start(engine) is False  # second start: users exist, nothing added
    client = app.test_client()
    assert login(client, "deniz").status_code == 302
    assert len(client.get("/api/projects/1/status").get_json()["requirements"]) == 6

    monkeypatch.delenv("SEED_DEMO")
    assert seed_on_start(engine) is False
    engine.dispose()
