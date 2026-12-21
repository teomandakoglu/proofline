"""End-to-end flows through the HTTP routes, one or more tests per required feature (FR-01 .. FR-24)."""
from conftest import PASSWORD


def status_of(client, pid):
    return client.get(f"/api/projects/{pid}/status").get_json()


def req_status(client, pid, rid):
    return next(r["status"] for r in status_of(client, pid)["requirements"] if r["id"] == rid)


# --- health ---------------------------------------------------------------------

def test_health_and_ready(client):
    assert client.get("/healthz").get_json() == {"status": "ok"}
    assert client.get("/readyz").get_json() == {"status": "ready"}


def test_pages_send_security_headers(client):
    r = client.get("/")
    assert r.headers["X-Content-Type-Options"] == "nosniff"
    assert "default-src 'self'" in r.headers["Content-Security-Policy"]


def test_pages_ask_proxies_not_to_rewrite_them(client):
    # A CDN in front of the app may inject scripts into HTML; the strict CSP
    # would block them and log errors. no-transform tells the proxy to leave
    # the page as the app sent it.
    assert "no-transform" in client.get("/login").headers["Cache-Control"]
    assert "no-transform" in client.get("/healthz").headers["Cache-Control"]


# --- FR-01..04: projects and epics ------------------------------------------------

def test_fr01_create_project_and_list_it(client, make):
    pid = make.project("Webshop")
    assert b"Webshop" in client.get("/").data
    assert client.get(f"/projects/{pid}").status_code == 200


def test_fr01_project_needs_a_name(client):
    assert client.post("/projects", data={"name": "  "}).status_code == 400


def test_fr02_edit_and_archive_project(client, make):
    pid = make.project("Old name")
    client.post(f"/projects/{pid}/edit", data={"name": "New name", "description": "x"})
    assert b"New name" in client.get(f"/projects/{pid}").data
    client.post(f"/projects/{pid}/archive")
    assert b"New name" not in client.get("/").data
    assert b"New name" in client.get("/?archived=1").data


def test_fr03_epic_with_priority(client, make):
    pid = make.project()
    make.epic(pid, "Checkout", "critical")
    epic = status_of(client, pid)["epics"][0]
    assert (epic["title"], epic["priority"]) == ("Checkout", "critical")


def test_fr03_epic_rejects_unknown_priority(client, make):
    pid = make.project()
    assert client.post(f"/projects/{pid}/epics", data={"title": "X", "priority": "urgent!"}).status_code == 400


def test_fr04_edit_and_archive_epic(client, make):
    pid = make.project()
    eid = make.epic(pid, "Checkout")
    client.post(f"/epics/{eid}/edit", data={"title": "Payment", "priority": "low"})
    assert status_of(client, pid)["epics"][0]["title"] == "Payment"
    client.post(f"/epics/{eid}/archive")
    assert status_of(client, pid)["epics"][0]["archived"] is True


# --- FR-05..08: requirements --------------------------------------------------------

def test_fr05_requirement_gets_a_code_and_acceptance_criteria(client, make):
    pid = make.project()
    rid = make.requirement(pid, make.epic(pid))
    page = client.get(f"/requirements/{rid}").data
    assert b"FR-01" in page
    assert b"Receipt is sent" in page


def test_fr05_codes_count_up_per_project(client, make):
    pid = make.project()
    eid = make.epic(pid)
    make.requirement(pid, eid, "A")
    rid = make.requirement(pid, eid, "B")
    assert b"FR-02" in client.get(f"/requirements/{rid}").data


def test_fr06_edit_requirement(client, make):
    pid = make.project()
    rid = make.requirement(pid, make.epic(pid))
    client.post(
        f"/requirements/{rid}/edit",
        data={"title": "Pay by card or wallet", "acceptance_criteria": "Wallet works", "priority": "medium"},
    )
    page = client.get(f"/requirements/{rid}").data
    assert b"Pay by card or wallet" in page
    assert b"Wallet works" in page


def test_fr07_filter_requirements(client, make):
    pid = make.project()
    eid = make.epic(pid)
    good = make.requirement(pid, eid, "Login works")
    make.requirement(pid, eid, "Search works")
    make.run(make.test_case(pid, [good]), ["passed", "passed"])
    by_text = client.get(f"/projects/{pid}/requirements?q=login").data
    assert b"Login works" in by_text and b"Search works" not in by_text
    by_status = client.get(f"/projects/{pid}/requirements?status=no_tests").data
    assert b"Search works" in by_status and b"Login works" not in by_status


def test_fr08_requirement_shows_linked_tests(client, make):
    pid = make.project()
    rid = make.requirement(pid, make.epic(pid))
    make.test_case(pid, [rid], title="Card payment works")
    assert b"Card payment works" in client.get(f"/requirements/{rid}").data


# --- FR-09..13: test cases -------------------------------------------------------------

def test_fr09_test_case_linked_to_requirements(client, make):
    pid = make.project()
    eid = make.epic(pid)
    r1, r2 = make.requirement(pid, eid, "A"), make.requirement(pid, eid, "B")
    tid = make.test_case(pid, [r1, r2])
    assert [r["code"] for r in client.get(f"/api/tests/{tid}").get_json()["requirements"]] == ["FR-01", "FR-02"]


def test_fr10_edit_test_case_and_links(client, make):
    pid = make.project()
    eid = make.epic(pid)
    r1, r2 = make.requirement(pid, eid, "A"), make.requirement(pid, eid, "B")
    tid = make.test_case(pid, [r1])
    client.post(f"/tests/{tid}/edit", data={"title": "Renamed", "requirement_ids": [r2]})
    data = client.get(f"/api/tests/{tid}").get_json()
    assert data["title"] == "Renamed"
    assert [r["code"] for r in data["requirements"]] == ["FR-02"]


def test_fr11_ordered_steps_add_edit_delete(client, make):
    pid = make.project()
    tid = make.test_case(pid, [make.requirement(pid, make.epic(pid))], steps=("One", "Two", "Three"))
    steps = client.get(f"/api/tests/{tid}").get_json()["steps"]
    assert [s["action"] for s in steps] == ["One", "Two", "Three"]
    client.post(f"/steps/{steps[1]['id']}/edit", data={"action": "Two!", "expected": "ok"})
    client.post(f"/steps/{steps[0]['id']}/delete")
    assert [s["action"] for s in client.get(f"/api/tests/{tid}").get_json()["steps"]] == ["Two!", "Three"]


def test_fr12_reorder_steps(client, make):
    pid = make.project()
    tid = make.test_case(pid, [make.requirement(pid, make.epic(pid))], steps=("One", "Two", "Three"))
    steps = client.get(f"/api/tests/{tid}").get_json()["steps"]
    client.post(f"/steps/{steps[2]['id']}/move", data={"direction": "up"})
    assert [s["action"] for s in client.get(f"/api/tests/{tid}").get_json()["steps"]] == ["One", "Three", "Two"]


def test_fr13_copy_test_case_with_steps_and_links(client, make):
    pid = make.project()
    rid = make.requirement(pid, make.epic(pid))
    tid = make.test_case(pid, [rid], title="Card payment works")
    make.run(tid, ["passed", "passed"])
    copy_id = int(client.post(f"/tests/{tid}/copy").headers["Location"].rsplit("/", 1)[1])
    copy = client.get(f"/api/tests/{copy_id}").get_json()
    assert copy["title"] == "Card payment works (copy)"
    assert [s["action"] for s in copy["steps"]] == ["Open cart", "Pay"]
    assert [r["id"] for r in copy["requirements"]] == [rid]
    assert copy["status"] == "not_run"  # results are not copied


# --- FR-14..17: sprints -------------------------------------------------------------------

def test_fr14_create_sprint(client, make):
    pid = make.project()
    sid = make.sprint(pid, "Sprint 1")
    assert b"Sprint 1" in client.get(f"/sprints/{sid}").data


def test_fr15_fr16_add_and_remove_requirement(client, make):
    pid = make.project()
    rid = make.requirement(pid, make.epic(pid))
    sid = make.sprint(pid)
    client.post(f"/sprints/{sid}/requirements", data={"requirement_id": rid})
    assert client.get(f"/api/sprints/{sid}/board").get_json()["summary"]["total"] == 1
    client.post(f"/sprints/{sid}/requirements/{rid}/remove")
    assert client.get(f"/api/sprints/{sid}/board").get_json()["summary"]["total"] == 0


def test_fr15_requirement_from_another_project_is_refused(client, make):
    p1, p2 = make.project("A"), make.project("B")
    other = make.requirement(p2, make.epic(p2))
    sid = make.sprint(p1)
    assert client.post(f"/sprints/{sid}/requirements", data={"requirement_id": other}).status_code == 400


def test_fr17_sprint_states(client, make):
    pid = make.project()
    sid = make.sprint(pid)
    assert client.get(f"/api/sprints/{sid}/board").get_json()["state"] == "planned"
    client.post(f"/sprints/{sid}/state", data={"state": "active"})
    assert client.get(f"/api/sprints/{sid}/board").get_json()["state"] == "active"
    assert client.post(f"/sprints/{sid}/state", data={"state": "done?"}).status_code == 400


# --- FR-18..24: execution and live status ----------------------------------------------------

def test_fr18_fr19_run_a_test_and_save_step_results(client, make):
    pid = make.project()
    tid = make.test_case(pid, [make.requirement(pid, make.epic(pid))])
    assert client.get(f"/tests/{tid}/run").status_code == 200
    r = make.run(tid, ["passed", "failed"])
    run_id = int(r.headers["Location"].rsplit("/", 1)[1])
    page = client.get(f"/runs/{run_id}").data
    assert b"broken" in page and b"screenshot-1.png" in page


def test_fr20_failed_step_fails_the_test(client, make):
    pid = make.project()
    tid = make.test_case(pid, [make.requirement(pid, make.epic(pid))])
    make.run(tid, ["passed", "failed"])
    assert client.get(f"/api/tests/{tid}").get_json()["status"] == "failed"


def test_fr21_requirement_status_follows_its_tests(client, make):
    pid = make.project()
    rid = make.requirement(pid, make.epic(pid))
    assert req_status(client, pid, rid) == "no_tests"
    t1 = make.test_case(pid, [rid], title="T1")
    t2 = make.test_case(pid, [rid], title="T2")
    assert req_status(client, pid, rid) == "waiting"
    make.run(t1, ["passed", "passed"])
    assert req_status(client, pid, rid) == "waiting"
    make.run(t2, ["passed", "passed"])
    assert req_status(client, pid, rid) == "verified"
    make.run(t2, ["failed", ""])
    assert req_status(client, pid, rid) == "failed"


def test_fr21_archived_test_no_longer_counts(client, make):
    pid = make.project()
    rid = make.requirement(pid, make.epic(pid))
    ok, bad = make.test_case(pid, [rid], title="ok"), make.test_case(pid, [rid], title="bad")
    make.run(ok, ["passed", "passed"])
    make.run(bad, ["failed", "failed"])
    client.post(f"/tests/{bad}/archive")
    assert req_status(client, pid, rid) == "verified"


def test_fr22_fr23_sprint_board_changes_right_away(client, make):
    pid = make.project()
    eid = make.epic(pid)
    r1, r2 = make.requirement(pid, eid, "A"), make.requirement(pid, eid, "B")
    t1, t2 = make.test_case(pid, [r1]), make.test_case(pid, [r2])
    sid = make.sprint(pid)
    for rid in (r1, r2):
        client.post(f"/sprints/{sid}/requirements", data={"requirement_id": rid})
    make.run(t1, ["passed", "passed"], sprint_id=sid)
    board = client.get(f"/api/sprints/{sid}/board").get_json()
    assert board["summary"]["progress"] == 50
    make.run(t2, ["passed", "failed"], sprint_id=sid)
    board = client.get(f"/api/sprints/{sid}/board").get_json()
    assert board["summary"]["counts"] == {"verified": 1, "failed": 1, "waiting": 0, "no_tests": 0}
    columns = {c["status"]: [r["code"] for r in c["requirements"]] for c in board["columns"]}
    assert columns["failed"] == ["FR-02"]
    assert b"FR-02" in client.get(f"/sprints/{sid}/board").data  # the live HTML fragment


def test_fr24_history_of_runs(client, make):
    pid = make.project()
    rid = make.requirement(pid, make.epic(pid))
    tid = make.test_case(pid, [rid])
    make.run(tid, ["failed", ""])
    make.run(tid, ["passed", "passed"])
    runs = client.get(f"/api/tests/{tid}").get_json()["runs"]
    assert [r["status"] for r in runs] == ["passed", "failed"]  # newest first
    assert client.get(f"/requirements/{rid}").data.count(b"run-row") == 2


def test_run_rejects_unknown_result(client, make):
    pid = make.project()
    tid = make.test_case(pid, [make.requirement(pid, make.epic(pid))], steps=("One",))
    step = client.get(f"/api/tests/{tid}").get_json()["steps"][0]
    assert client.post(f"/tests/{tid}/run", data={f"result_{step['id']}": "maybe"}).status_code == 400


def test_traceability_page(client, make):
    pid = make.project()
    rid = make.requirement(pid, make.epic(pid, "Checkout"))
    make.run(make.test_case(pid, [rid], title="Card payment works"), ["passed", "failed"])
    page = client.get(f"/projects/{pid}/traceability").data
    for text in (b"Checkout", b"FR-01", b"Card payment works", b"Failed"):
        assert text in page


def test_unknown_ids_give_404(client):
    for url in ("/projects/99", "/requirements/99", "/tests/99", "/sprints/99", "/runs/99", "/api/tests/99"):
        assert client.get(url).status_code == 404, url


# --- CSRF ---------------------------------------------------------------------------------------

def test_forms_without_token_are_refused():
    from tracker import create_app

    app = create_app({"DATABASE_URL": "sqlite://", "TESTING": True})
    client = app.test_client()
    form = {"username": "pam", "display_name": "Pam", "password": PASSWORD, "password2": PASSWORD}
    assert client.post("/register", data=form).status_code == 400  # no token
    page = client.get("/register").data.decode()
    token = page.split('name="csrf_token" value="', 1)[1].split('"', 1)[0]
    assert client.post("/register", data={**form, "csrf_token": token}).status_code == 302
    app.extensions["db_engine"].dispose()
