import re

import pytest

from tracker import create_app


@pytest.fixture()
def app():
    app = create_app({"DATABASE_URL": "sqlite://", "CSRF_ENABLED": False, "TESTING": True})
    yield app
    app.extensions["db_engine"].dispose()


PASSWORD = "test-password-123"  # pragma: allowlist secret  (test value, in-memory test database only)
WRONG_PASSWORD = PASSWORD[::-1]


def register(client, username, password=PASSWORD):
    return client.post(
        "/register",
        data={"username": username, "display_name": username.title(), "password": password, "password2": password},
    )


def login(client, username, password=PASSWORD):
    client.post("/logout")
    return client.post("/login", data={"username": username, "password": password})


@pytest.fixture()
def client(app):
    """A browser logged in as 'pam', who becomes PM of every project she creates."""
    c = app.test_client()
    assert register(c, "pam").status_code == 302
    return c


@pytest.fixture()
def team(client):
    """Adds 'ana' (business analyst) and 'quinn' (QA analyst) to a project; returns a function
    that logs the shared client in as one of them."""
    for name in ("ana", "quinn"):
        register(client, name)
    login(client, "pam")

    def join(pid):
        client.post(f"/projects/{pid}/members", data={"username": "ana", "role": "analyst"})
        client.post(f"/projects/{pid}/members", data={"username": "quinn", "role": "qa"})

    def as_user(name):
        login(client, name)

    return join, as_user


def new_id(response) -> int:
    """The id at the end of the Location header after a create (redirect to /things/<id>)."""
    assert response.status_code == 302, response.data
    return int(re.search(r"/(\d+)(?:[/?#].*)?$", response.headers["Location"]).group(1))


@pytest.fixture()
def make(client):
    """Small helpers that create things through the real HTTP routes."""

    class Make:
        def project(self, name="Webshop"):
            return new_id(client.post("/projects", data={"name": name, "description": "Demo"}))

        def epic(self, pid, title="Checkout", priority="high"):
            r = client.post(f"/projects/{pid}/epics", data={"title": title, "priority": priority})
            assert r.status_code == 302
            return client.get(f"/api/projects/{pid}/status").get_json()["epics"][-1]["id"]

        def requirement(self, pid, epic_id, title="Pay by card", criteria="Card is charged\nReceipt is sent"):
            return new_id(
                client.post(
                    f"/projects/{pid}/requirements",
                    data={"epic_id": epic_id, "title": title, "acceptance_criteria": criteria, "priority": "high"},
                )
            )

        def test_case(self, pid, requirement_ids, title="Card payment works", steps=("Open cart", "Pay")):
            tid = new_id(
                client.post(f"/projects/{pid}/tests", data={"title": title, "requirement_ids": requirement_ids})
            )
            for action in steps:
                client.post(f"/tests/{tid}/steps", data={"action": action, "expected": f"{action} ok"})
            return tid

        def sprint(self, pid, name="Sprint 1"):
            return new_id(client.post(f"/projects/{pid}/sprints", data={"name": name, "goal": "Checkout"}))

        def run(self, tid, results, sprint_id=""):
            """results: list of 'passed' / 'failed' / '' (not run), one per step, in step order."""
            steps = client.get(f"/api/tests/{tid}").get_json()["steps"]
            data = {"executed_by": "QA", "sprint_id": sprint_id}
            for step, result in zip(steps, results, strict=True):
                data[f"result_{step['id']}"] = result
                data[f"actual_{step['id']}"] = "as expected" if result == "passed" else "broken"
                data[f"evidence_{step['id']}"] = "screenshot-1.png" if result == "failed" else ""
            return client.post(f"/tests/{tid}/run", data=data)

    return Make()
