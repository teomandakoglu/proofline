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
