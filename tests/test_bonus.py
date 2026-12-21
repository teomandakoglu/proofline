"""Bonus features over HTTP: login, roles and permissions, evidence files, acceptance-criterion
coverage and the release gate."""
import io

from conftest import PASSWORD, WRONG_PASSWORD, login, register

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


def setup_project(make):
    pid = make.project()
    rid = make.requirement(pid, make.epic(pid))
    return pid, rid


# --- login ----------------------------------------------------------------------------------------

def test_pages_and_api_need_login(app):
    anonymous = app.test_client()
    page = anonymous.get("/projects/1")
    assert page.status_code == 302 and "/login" in page.headers["Location"]
    api = anonymous.get("/api/tests/1")
    assert api.status_code == 401 and api.get_json()["error"]
    assert anonymous.get("/healthz").status_code == 200  # health checks stay open


def test_wrong_password_is_refused(app):
    c = app.test_client()
    register(c, "pam")
    c.post("/logout")
    assert c.post("/login", data={"username": "pam", "password": WRONG_PASSWORD}).status_code == 401
    assert c.post("/login", data={"username": "nobody", "password": PASSWORD}).status_code == 401
    assert c.post("/login", data={"username": "pam", "password": PASSWORD}).status_code == 302


def test_account_locks_after_five_wrong_passwords(app):
    c = app.test_client()
    register(c, "pam")
    c.post("/logout")
    for _ in range(5):
        c.post("/login", data={"username": "pam", "password": WRONG_PASSWORD})
    r = c.post("/login", data={"username": "pam", "password": PASSWORD})
    assert r.status_code == 401 and b"Too many wrong passwords" in r.data


def test_weak_password_and_taken_name_are_refused(app):
    c = app.test_client()
    assert register(c, "pam", "short").status_code == 400
    assert register(c, "pam").status_code == 302
    assert register(app.test_client(), "pam").status_code == 400


def test_login_redirect_stays_on_this_site(app):
    c = app.test_client()
    register(c, "pam")
    c.post("/logout")
    r = c.post("/login", data={"username": "pam", "password": PASSWORD, "next": "//evil.example/x"})
    assert r.headers["Location"] == "/"


def test_password_is_not_stored(app):
    from sqlalchemy import select

    from tracker.models import User

    register(app.test_client(), "pam")
    with app.extensions["db_sessionmaker"]() as s:
        user = s.scalar(select(User))
        assert PASSWORD not in user.password_hash and user.password_hash.startswith("scrypt:")


# --- roles and permissions -------------------------------------------------------------------------

def test_creator_is_pm_and_others_cannot_see_the_project(app, client, make):
    pid, _ = setup_project(make)
    other = app.test_client()
    register(other, "eve")
    assert other.get(f"/projects/{pid}").status_code == 403
    assert other.get(f"/api/projects/{pid}/status").status_code == 403
    assert b"Webshop" not in other.get("/").data


def test_qa_cannot_delete_a_requirement_and_the_api_says_403(client, make, team):
    join, as_user = team
    pid, rid = setup_project(make)
    join(pid)
    as_user("quinn")
    assert client.post(f"/requirements/{rid}/delete").status_code == 403
    api = client.delete(f"/api/requirements/{rid}")
    assert api.status_code == 403 and "QA analyst" in api.get_json()["error"]
    assert client.get(f"/requirements/{rid}").status_code == 200  # still there


def test_analyst_can_delete_a_requirement(client, make, team):
    join, as_user = team
    pid, rid = setup_project(make)
    join(pid)
    as_user("ana")
    assert client.delete(f"/api/requirements/{rid}").status_code == 204
    assert client.get(f"/requirements/{rid}").status_code == 404


def test_qa_runs_tests_but_analyst_does_not(client, make, team):
    join, as_user = team
    pid, rid = setup_project(make)
    tid = make.test_case(pid, [rid])
    join(pid)
    as_user("ana")
    assert client.get(f"/tests/{tid}/run").status_code == 403
    assert make.run(tid, ["passed", "passed"]).status_code == 403
    as_user("quinn")
    assert make.run(tid, ["passed", "passed"]).status_code == 302
    assert client.get(f"/api/tests/{tid}").get_json()["runs"][0]["executed_by"] == "Quinn"


def test_qa_cannot_write_requirements_and_analyst_cannot_open_sprints(client, make, team):
    join, as_user = team
    pid, _ = setup_project(make)
    eid = client.get(f"/api/projects/{pid}/status").get_json()["epics"][0]["id"]
    join(pid)
    as_user("quinn")
    assert client.post(f"/projects/{pid}/requirements", data={"epic_id": eid, "title": "X"}).status_code == 403
    as_user("ana")
    assert client.post(f"/projects/{pid}/sprints", data={"name": "S"}).status_code == 403
    assert client.post(f"/projects/{pid}/members", data={"username": "quinn", "role": "pm"}).status_code == 403


def test_members_page_change_and_last_pm(client, make, team):
    join, _ = team
    pid = make.project()
    join(pid)
    assert b"quinn" in client.get(f"/projects/{pid}/members").data
    users = {"pam": 1, "ana": 2, "quinn": 3}  # ids in sign-up order
    client.post(f"/projects/{pid}/members/{users['quinn']}", data={"role": "analyst"})
    assert b"Business analyst" in client.get(f"/projects/{pid}/members").data
    assert client.post(f"/projects/{pid}/members/{users['pam']}", data={"role": "qa"}).status_code == 400
    assert client.post(f"/projects/{pid}/members", data={"username": "ghost", "role": "qa"}).status_code == 400


# --- evidence files ---------------------------------------------------------------------------------

def run_with_file(client, tid, filename, data, result="failed"):
    step = client.get(f"/api/tests/{tid}").get_json()["steps"][0]
    form = {f"result_{step['id']}": result, f"file_{step['id']}": (io.BytesIO(data), filename)}
    return client.post(f"/tests/{tid}/run", data=form, content_type="multipart/form-data")


def test_screenshot_is_kept_with_the_result(client, make):
    pid, rid = setup_project(make)
    tid = make.test_case(pid, [rid], steps=("Pay",))
    r = run_with_file(client, tid, "error.png", PNG)
    assert r.status_code == 302
    page = client.get(r.headers["Location"]).data.decode()
    link = page.split('href="/attachments/', 1)[1].split('"', 1)[0]
    file = client.get(f"/attachments/{link}")
    assert file.data == PNG and file.mimetype == "image/png"
    assert "sandbox" in file.headers["Content-Security-Policy"]
    assert file.headers["Cache-Control"] == "private, max-age=300, no-transform"


def test_file_type_is_checked_by_content_not_name(client, make):
    pid, rid = setup_project(make)
    tid = make.test_case(pid, [rid], steps=("Pay",))
    assert run_with_file(client, tid, "evil.png", b"<script>alert(1)</script>").status_code == 400
    assert run_with_file(client, tid, "x.svg", b'<svg xmlns="http://www.w3.org/2000/svg"/>').status_code == 400
    assert run_with_file(client, tid, "log.txt", b"step 2 timed out after 30 s").status_code == 302


def test_file_size_limit(client, make):
    pid, rid = setup_project(make)
    tid = make.test_case(pid, [rid], steps=("Pay",))
    big = PNG + b"\x00" * (2 * 1024 * 1024)
    r = run_with_file(client, tid, "big.png", big)
    assert r.status_code == 400 and b"larger than 2 MB" in r.data


def test_file_needs_a_step_result(client, make):
    pid, rid = setup_project(make)
    tid = make.test_case(pid, [rid], steps=("Pay",))
    assert run_with_file(client, tid, "a.png", PNG, result="").status_code == 400


def test_strangers_cannot_download_evidence(app, client, make):
    pid, rid = setup_project(make)
    tid = make.test_case(pid, [rid], steps=("Pay",))
    run_with_file(client, tid, "error.png", PNG)
    other = app.test_client()
    register(other, "eve")
    assert other.get("/attachments/1").status_code == 403


# --- acceptance-criterion coverage ------------------------------------------------------------------

def criteria_of(client, pid, rid):
    reqs = client.get(f"/api/projects/{pid}/status").get_json()["requirements"]
    return next(r["criteria"] for r in reqs if r["id"] == rid)


def test_criteria_are_covered_by_steps(client, make):
    pid, rid = setup_project(make)  # criteria: "Card is charged", "Receipt is sent"
    charged, receipt = criteria_of(client, pid, rid)
    assert [c["status"] for c in (charged, receipt)] == ["no_tests", "no_tests"]
    tid = make.test_case(pid, [rid], steps=())
    client.post(f"/tests/{tid}/steps", data={"action": "Pay", "criterion_ids": [charged["id"]]})
    client.post(f"/tests/{tid}/steps", data={"action": "Open mail"})
    make.run(tid, ["passed", "failed"])
    charged, receipt = criteria_of(client, pid, rid)
    assert charged["status"] == "verified"  # its step passed, even though the test failed
    assert receipt["status"] == "no_tests"  # still a gap: no step checks it
    assert b"Coverage gaps" in client.get(f"/projects/{pid}").data


def test_failed_step_fails_its_criterion(client, make):
    pid, rid = setup_project(make)
    charged = criteria_of(client, pid, rid)[0]
    tid = make.test_case(pid, [rid], steps=())
    client.post(f"/tests/{tid}/steps", data={"action": "Pay", "criterion_ids": [charged["id"]]})
    make.run(tid, ["failed"])
    assert criteria_of(client, pid, rid)[0]["status"] == "failed"


def test_step_cannot_check_criteria_of_unlinked_requirements(client, make):
    pid = make.project()
    eid = make.epic(pid)
    r1, r2 = make.requirement(pid, eid, "A"), make.requirement(pid, eid, "B")
    other = criteria_of(client, pid, r2)[0]
    tid = make.test_case(pid, [r1], steps=())
    r = client.post(f"/tests/{tid}/steps", data={"action": "Pay", "criterion_ids": [other["id"]]})
    assert r.status_code == 400


def test_editing_criteria_keeps_links_of_unchanged_lines(client, make):
    pid, rid = setup_project(make)
    charged = criteria_of(client, pid, rid)[0]
    tid = make.test_case(pid, [rid], steps=())
    client.post(f"/tests/{tid}/steps", data={"action": "Pay", "criterion_ids": [charged["id"]]})
    client.post(f"/requirements/{rid}/edit", data={"title": "Pay by card", "priority": "high",
                                                   "acceptance_criteria": "Amount is shown\nCard is charged"})
    texts = {c["text"]: c["id"] for c in criteria_of(client, pid, rid)}
    assert list(texts) == ["Amount is shown", "Card is charged"]
    assert texts["Card is charged"] == charged["id"]
    assert client.get(f"/api/tests/{tid}").get_json()["steps"][0]["criteria"] == [charged["id"]]


# --- release gate -----------------------------------------------------------------------------------

def test_sprint_with_blockers_closes_only_with_a_reason(client, make):
    pid, rid = setup_project(make)  # a high-priority requirement with no tests
    sid = make.sprint(pid)
    client.post(f"/sprints/{sid}/requirements", data={"requirement_id": rid})
    board = client.get(f"/api/sprints/{sid}/board").get_json()
    assert board["readiness"] == {"ready": False, "blockers": ["FR-01 (high): no tests"],
                                  "warnings": []}  # "no tests" already says the criteria are not covered
    r = client.post(f"/sprints/{sid}/state", data={"state": "closed"})
    assert r.status_code == 409 and b"FR-01 (high): no tests" in r.data
    client.post(f"/sprints/{sid}/state", data={"state": "closed", "close_note": "Moved to Sprint 2"})
    assert client.get(f"/api/sprints/{sid}/board").get_json()["state"] == "closed"
    assert b"Moved to Sprint 2" in client.get(f"/sprints/{sid}").data


def test_sprint_closes_when_everything_important_is_verified(client, make):
    pid, rid = setup_project(make)
    tid = make.test_case(pid, [rid])
    sid = make.sprint(pid)
    client.post(f"/sprints/{sid}/requirements", data={"requirement_id": rid})
    make.run(tid, ["passed", "passed"], sprint_id=sid)
    assert client.get(f"/api/sprints/{sid}/board").get_json()["readiness"]["ready"]
    client.post(f"/sprints/{sid}/state", data={"state": "closed"})
    assert client.get(f"/api/sprints/{sid}/board").get_json()["state"] == "closed"


def test_error_pages_do_not_leak_details(client):
    r = client.get("/projects/999")
    assert r.status_code == 404 and b"Traceback" not in r.data
    assert client.get("/api/tests/999").get_json() == {"error": "Not found.", "status": 404}


def test_logout(client):
    client.post("/logout")
    assert client.get("/").status_code == 302
    login(client, "pam")
    assert client.get("/").status_code == 200
