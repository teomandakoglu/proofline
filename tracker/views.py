"""HTTP routes: HTML pages for people, a small JSON API for the live board and for tests.

Every route loads its object (404 if it does not exist), then asks `guard(project, action)`:
403 unless the logged-in user's role in that project allows the action (see permissions.py).
"""
from datetime import date

from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for
from pydantic import ValidationError
from sqlalchemy import func, select

from tracker import ai, db
from tracker import status as st
from tracker.auth import guard
from tracker.files import UploadError, read_uploads
from tracker.models import (
    PRIORITIES,
    SPRINT_STATES,
    STEP_RESULTS,
    AcceptanceCriterion,
    Attachment,
    Epic,
    Membership,
    Project,
    Requirement,
    Sprint,
    StepResult,
    TestCase,
    TestRun,
    TestStep,
)
from tracker.permissions import PM

bp = Blueprint("tracker", __name__)


# --- helpers --------------------------------------------------------------------

def project_of(obj) -> Project:
    if isinstance(obj, Project):
        return obj
    if isinstance(obj, Requirement):
        return obj.epic.project
    if isinstance(obj, (TestStep, TestRun)):
        return obj.test_case.project
    return obj.project  # Epic, TestCase, Sprint


def load(model, obj_id: int, action: str = "view"):
    """The object, or 404; then 403 unless the user may do `action` in its project."""
    obj = db().get(model, obj_id)
    if obj is None:
        abort(404)
    guard(project_of(obj), action)
    return obj


def text_field(name: str, required: bool = False, max_len: int = 5000) -> str:
    value = (request.form.get(name) or "").strip()
    if required and not value:
        abort(400, f"'{name}' is required.")
    if len(value) > max_len:
        abort(400, f"'{name}' is too long.")
    return value


def choice_field(name: str, allowed: tuple, default: str) -> str:
    value = request.form.get(name) or default
    if value not in allowed:
        abort(400, f"'{name}' must be one of: {', '.join(allowed)}.")
    return value


def date_field(name: str) -> date | None:
    value = request.form.get(name)
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        abort(400, f"'{name}' must be a date (YYYY-MM-DD).")


def ids_from(name: str) -> list[int]:
    raw = request.form.getlist(name)
    if not all(v.isdigit() for v in raw):
        abort(400, f"'{name}' must be numbers.")
    return [int(v) for v in raw]


def project_requirements(project: Project, ids: list[int]) -> list[Requirement]:
    """Requirements chosen in a form, refusing anything that is not in this project."""
    chosen = []
    for rid in ids:
        req = db().get(Requirement, rid)
        if req is None or req.project_id != project.id:
            abort(400, "Unknown requirement for this project.")
        chosen.append(req)
    return chosen


def step_criteria(test: TestCase, ids: list[int]) -> list[AcceptanceCriterion]:
    """Acceptance criteria a step checks: only criteria of requirements this test is linked to."""
    allowed = {c.id: c for r in test.requirements for c in r.criteria}
    if any(i not in allowed for i in ids):
        abort(400, "A step can only check criteria of the requirements its test case is linked to.")
    return [allowed[i] for i in ids]


def commit():
    db().commit()


# --- projects (FR-01, FR-02) and the overview ------------------------------------------------------

@bp.get("/")
def index():
    archived = request.args.get("archived") == "1"
    projects = db().scalars(
        select(Project)
        .join(Membership)
        .where(Membership.user_id == g.user.id, Project.archived == archived)
        .order_by(Project.id.desc())
    ).all()
    return render_template("index.html", projects=projects, archived=archived)


@bp.post("/projects")
def create_project():
    """Anyone logged in may start a project; they become its PM."""
    project = Project(name=text_field("name", True, 120), description=text_field("description"))
    project.members.append(Membership(user=g.user, role=PM))
    db().add(project)
    commit()
    return redirect(url_for(".project", pid=project.id))


@bp.get("/projects/<int:pid>")
def project(pid):
    return render_template("project.html", project=load(Project, pid), priorities=PRIORITIES)


@bp.post("/projects/<int:pid>/edit")
def edit_project(pid):
    project = load(Project, pid, "project.edit")
    project.name = text_field("name", True, 120)
    project.description = text_field("description")
    commit()
    return redirect(url_for(".project", pid=pid))


@bp.post("/projects/<int:pid>/archive")
def archive_project(pid):
    project = load(Project, pid, "project.edit")
    project.archived = not project.archived
    commit()
    return redirect(url_for(".index"))


# --- epics (FR-03, FR-04) -----------------------------------------------------------

@bp.post("/projects/<int:pid>/epics")
def create_epic(pid):
    project = load(Project, pid, "epic.write")
    db().add(
        Epic(
            project=project,
            title=text_field("title", True, 200),
            description=text_field("description"),
            priority=choice_field("priority", PRIORITIES, "medium"),
        )
    )
    commit()
    return redirect(url_for(".project", pid=pid))


@bp.post("/epics/<int:eid>/edit")
def edit_epic(eid):
    epic = load(Epic, eid, "epic.write")
    epic.title = text_field("title", True, 200)
    epic.description = text_field("description")
    epic.priority = choice_field("priority", PRIORITIES, epic.priority)
    commit()
    return redirect(url_for(".project", pid=epic.project_id))


@bp.post("/epics/<int:eid>/archive")
def archive_epic(eid):
    epic = load(Epic, eid, "epic.write")
    epic.archived = not epic.archived
    commit()
    return redirect(url_for(".project", pid=epic.project_id))


# --- requirements (FR-05 .. FR-08) -----------------------------------------------------

@bp.get("/projects/<int:pid>/requirements")
def requirements(pid):
    project = load(Project, pid)
    f = {k: request.args.get(k, "") for k in ("q", "epic", "status", "priority", "sprint", "archived")}
    items = [r for r in project.requirements if r.archived == (f["archived"] == "1")]
    if f["q"]:
        q = f["q"].lower()
        items = [r for r in items if q in r.title.lower() or q in r.description.lower() or q == r.code.lower()]
    if f["epic"].isdigit():
        items = [r for r in items if r.epic_id == int(f["epic"])]
    if f["priority"]:
        items = [r for r in items if r.priority == f["priority"]]
    if f["sprint"].isdigit():
        items = [r for r in items if any(s.id == int(f["sprint"]) for s in r.sprints)]
    if f["status"]:
        items = [r for r in items if r.status == f["status"]]
    return render_template(
        "requirements.html",
        project=project,
        items=items,
        f=f,
        priorities=PRIORITIES,
        statuses=st.REQUIREMENT_STATUSES,
    )


def epic_from_form(project: Project) -> Epic:
    raw = request.form.get("epic_id") or ""
    epic = db().get(Epic, int(raw)) if raw.isdigit() else None
    if epic is None or epic.project_id != project.id:
        abort(400, "Choose an epic of this project.")
    return epic


@bp.post("/projects/<int:pid>/requirements")
def create_requirement(pid):
    project = load(Project, pid, "requirement.write")
    epic = epic_from_form(project)
    last = db().scalar(select(func.max(Requirement.number)).where(Requirement.project_id == pid)) or 0
    req = Requirement(
        project_id=pid,
        epic=epic,
        number=last + 1,
        title=text_field("title", True, 200),
        description=text_field("description"),
        priority=choice_field("priority", PRIORITIES, "medium"),
    )
    req.set_criteria(text_field("acceptance_criteria"))
    db().add(req)
    commit()
    return redirect(url_for(".requirement", rid=req.id))


def requirement_page(req: Requirement, status: int = 200, **extra):
    runs = sorted((run for t in req.test_cases for run in t.runs), key=lambda r: r.id, reverse=True)
    return render_template("requirement.html", req=req, runs=runs, priorities=PRIORITIES,
                           project=req.epic.project, **extra), status


@bp.get("/requirements/<int:rid>")
def requirement(rid):
    return requirement_page(load(Requirement, rid))


@bp.post("/requirements/<int:rid>/edit")
def edit_requirement(rid):
    req = load(Requirement, rid, "requirement.write")
    req.title = text_field("title", True, 200)
    req.description = text_field("description")
    req.set_criteria(text_field("acceptance_criteria"))
    req.priority = choice_field("priority", PRIORITIES, req.priority)
    if request.form.get("epic_id"):
        req.epic = epic_from_form(req.epic.project)
    commit()
    return redirect(url_for(".requirement", rid=rid))


@bp.post("/requirements/<int:rid>/archive")
def archive_requirement(rid):
    req = load(Requirement, rid, "requirement.write")
    req.archived = not req.archived
    commit()
    return redirect(url_for(".requirement", rid=rid))


def delete_requirement_now(req: Requirement) -> int:
    pid = req.project_id
    db().delete(req)  # links to tests and sprints go with it; the test cases stay
    commit()
    return pid


@bp.post("/requirements/<int:rid>/delete")
def delete_requirement(rid):
    req = load(Requirement, rid, "requirement.delete")
    code = req.code
    pid = delete_requirement_now(req)
    flash(f"{code} deleted.")
    return redirect(url_for(".requirements", pid=pid))


# --- test cases and steps (FR-09 .. FR-13) ----------------------------------------------------

@bp.get("/projects/<int:pid>/tests")
def tests(pid):
    project = load(Project, pid)
    archived = request.args.get("archived") == "1"
    items = [t for t in project.test_cases if t.archived == archived]
    return render_template("tests.html", project=project, items=items, archived=archived)


@bp.post("/projects/<int:pid>/tests")
def create_test(pid):
    project = load(Project, pid, "test.write")
    test = TestCase(
        project=project,
        title=text_field("title", True, 200),
        preconditions=text_field("preconditions"),
        requirements=project_requirements(project, ids_from("requirement_ids")),
    )
    db().add(test)
    commit()
    return redirect(url_for(".test_case", tid=test.id))


@bp.get("/tests/<int:tid>")
def test_case(tid):
    test = load(TestCase, tid)
    return render_template("test_case.html", test=test, project=test.project)


@bp.post("/tests/<int:tid>/edit")
def edit_test(tid):
    test = load(TestCase, tid, "test.write")
    test.title = text_field("title", True, 200)
    test.preconditions = text_field("preconditions")
    test.requirements = project_requirements(test.project, ids_from("requirement_ids"))
    linked = {r.id for r in test.requirements}
    for step in test.steps:  # a step cannot keep checking a requirement the test no longer covers
        step.criteria = [c for c in step.criteria if c.requirement_id in linked]
    commit()
    return redirect(url_for(".test_case", tid=tid))


@bp.post("/tests/<int:tid>/archive")
def archive_test(tid):
    test = load(TestCase, tid, "test.write")
    test.archived = not test.archived
    commit()
    return redirect(url_for(".test_case", tid=tid))


@bp.post("/tests/<int:tid>/copy")
def copy_test(tid):
    test = load(TestCase, tid, "test.write")
    copy = TestCase(
        project=test.project,
        title=f"{test.title} (copy)"[:200],
        preconditions=test.preconditions,
        requirements=list(test.requirements),
        steps=[
            TestStep(position=s.position, action=s.action, expected=s.expected, criteria=list(s.criteria))
            for s in test.steps
        ],
    )
    db().add(copy)
    commit()
    return redirect(url_for(".test_case", tid=copy.id))


@bp.post("/tests/<int:tid>/steps")
def add_step(tid):
    test = load(TestCase, tid, "test.write")
    position = max((s.position for s in test.steps), default=0) + 1
    test.steps.append(
        TestStep(
            position=position,
            action=text_field("action", True),
            expected=text_field("expected"),
            criteria=step_criteria(test, ids_from("criterion_ids")),
        )
    )
    commit()
    return redirect(url_for(".test_case", tid=tid))


@bp.post("/steps/<int:sid>/edit")
def edit_step(sid):
    step = load(TestStep, sid, "test.write")
    step.action = text_field("action", True)
    step.expected = text_field("expected")
    step.criteria = step_criteria(step.test_case, ids_from("criterion_ids"))
    commit()
    return redirect(url_for(".test_case", tid=step.test_case_id))


@bp.post("/steps/<int:sid>/delete")
def delete_step(sid):
    step = load(TestStep, sid, "test.write")
    test = step.test_case
    test.steps.remove(step)
    for i, s in enumerate(test.steps, start=1):
        s.position = i
    commit()
    return redirect(url_for(".test_case", tid=test.id))


@bp.post("/steps/<int:sid>/move")
def move_step(sid):
    step = load(TestStep, sid, "test.write")
    steps = step.test_case.steps
    i = steps.index(step)
    j = i - 1 if request.form.get("direction") == "up" else i + 1
    if 0 <= j < len(steps):
        steps[i].position, steps[j].position = steps[j].position, steps[i].position
    commit()
    return redirect(url_for(".test_case", tid=step.test_case_id))


# --- sprints (FR-14 .. FR-17, FR-22, FR-23) ------------------------------------------------------

@bp.get("/projects/<int:pid>/sprints")
def sprints(pid):
    return render_template("sprints.html", project=load(Project, pid))


@bp.post("/projects/<int:pid>/sprints")
def create_sprint(pid):
    project = load(Project, pid, "sprint.write")
    start, end = date_field("start_date"), date_field("end_date")
    if start and end and end < start:
        abort(400, "The sprint cannot end before it starts.")
    sprint = Sprint(project=project, name=text_field("name", True, 120), goal=text_field("goal"),
                    start_date=start, end_date=end)
    db().add(sprint)
    commit()
    return redirect(url_for(".sprint", sid=sprint.id))


def sprint_page(sprint: Sprint, status: int = 200, **extra):
    in_sprint = {r.id for r in sprint.requirements}
    candidates = [r for r in sprint.project.requirements if not r.archived and r.id not in in_sprint]
    return render_template("sprint.html", sprint=sprint, board=board_data(sprint), candidates=candidates,
                           states=SPRINT_STATES, project=sprint.project, **extra), status


@bp.get("/sprints/<int:sid>")
def sprint(sid):
    return sprint_page(load(Sprint, sid))


@bp.get("/sprints/<int:sid>/board")
def sprint_board(sid):
    """The live parts of the sprint page as an HTML fragment: the page reloads it every few seconds."""
    sprint = load(Sprint, sid)
    return render_template("_live.html", sprint=sprint, board=board_data(sprint), project=sprint.project)


@bp.post("/sprints/<int:sid>/edit")
def edit_sprint(sid):
    sprint = load(Sprint, sid, "sprint.write")
    sprint.name = text_field("name", True, 120)
    sprint.goal = text_field("goal")
    sprint.start_date, sprint.end_date = date_field("start_date"), date_field("end_date")
    if sprint.start_date and sprint.end_date and sprint.end_date < sprint.start_date:
        abort(400, "The sprint cannot end before it starts.")
    commit()
    return redirect(url_for(".sprint", sid=sid))


@bp.post("/sprints/<int:sid>/state")
def sprint_state(sid):
    """Release gate: a sprint with blockers closes only with a written reason, which is kept."""
    sprint = load(Sprint, sid, "sprint.write")
    state = choice_field("state", SPRINT_STATES, sprint.state)
    if state == "closed" and sprint.state != "closed":
        readiness = sprint.readiness
        reason = text_field("close_note", max_len=1000)
        if not readiness["ready"] and not reason:
            abort(409, "Not ready to release: " + "; ".join(readiness["blockers"])
                  + ". Fix them, or close with a written reason.")
        sprint.close_note = reason
    sprint.state = state
    commit()
    return redirect(url_for(".sprint", sid=sid))


@bp.post("/sprints/<int:sid>/requirements")
def add_to_sprint(sid):
    sprint = load(Sprint, sid, "sprint.write")
    for req in project_requirements(sprint.project, ids_from("requirement_id")):
        if req not in sprint.requirements:
            sprint.requirements.append(req)
    commit()
    return redirect(url_for(".sprint", sid=sid))


@bp.post("/sprints/<int:sid>/requirements/<int:rid>/remove")
def remove_from_sprint(sid, rid):
    sprint = load(Sprint, sid, "sprint.write")
    req = db().get(Requirement, rid)
    if req is None:
        abort(404)
    if req in sprint.requirements:
        sprint.requirements.remove(req)
    commit()
    return redirect(url_for(".sprint", sid=sid))


def board_data(sprint: Sprint) -> dict:
    reqs = sprint.active_requirements
    columns = [
        {"status": status, "label": st.LABELS[status], "requirements": [r for r in reqs if r.status == status]}
        for status in (st.WAITING, st.FAILED, st.VERIFIED, st.NO_TESTS)
    ]
    return {"summary": sprint.summary, "columns": columns, "readiness": sprint.readiness}


# --- AI suggestions (bonus 3): Claude suggests, a person accepts -----------------------------

def ai_guard(project: Project) -> None:
    if not ai.enabled():
        abort(404)
    guard(project, "ai.use")


@bp.post("/requirements/<int:rid>/ai/priority")
def ai_priority(rid):
    req = load(Requirement, rid, "requirement.write")
    ai_guard(req.epic.project)
    try:
        return requirement_page(req, ai_priority=ai.suggest_priority(req))
    except ai.AIError as e:
        return requirement_page(req, 503, ai_error=str(e))


@bp.post("/requirements/<int:rid>/priority")
def set_priority(rid):
    """Accepting the AI's suggestion is an ordinary edit by the person who clicks it."""
    req = load(Requirement, rid, "requirement.write")
    req.priority = choice_field("priority", PRIORITIES, req.priority)
    commit()
    flash(f"{req.code} priority set to {req.priority}.")
    return redirect(url_for(".requirement", rid=rid))


@bp.post("/requirements/<int:rid>/ai/tests")
def ai_tests(rid):
    req = load(Requirement, rid, "test.write")
    ai_guard(req.epic.project)
    try:
        drafts = ai.draft_tests(req)
    except ai.AIError as e:
        return requirement_page(req, 503, ai_error=str(e))
    return render_template("ai_tests.html", req=req, drafts=drafts.tests, project=req.epic.project)


@bp.post("/requirements/<int:rid>/ai/tests/accept")
def ai_tests_accept(rid):
    """Create only the drafts the person ticked; each records who accepted it."""
    req = load(Requirement, rid, "test.write")
    ai_guard(req.epic.project)
    created = []
    for raw in request.form.getlist("draft")[:10]:
        try:
            draft = ai.DraftTest.model_validate_json(raw)
        except ValidationError:
            abort(400, "A draft was damaged on the way. Ask for new drafts.")
        if not draft.title.strip() or not draft.steps:
            abort(400, "A draft needs a title and at least one step.")
        test = TestCase(project=req.epic.project, title=draft.title.strip()[:200],
                        preconditions=draft.preconditions.strip()[:5000], requirements=[req],
                        ai_accepted_by=g.user.display_name)
        db().add(test)
        for position, step in enumerate(draft.steps[:30], start=1):
            criteria = [req.criteria[n - 1] for n in sorted(set(step.criteria)) if 1 <= n <= len(req.criteria)]
            test.steps.append(TestStep(position=position, action=step.action.strip()[:5000] or "(no action)",
                                       expected=step.expected.strip()[:5000], criteria=criteria))
        created.append(test)
    if not created:
        abort(400, "Tick at least one draft to create it.")
    commit()
    flash(f"{len(created)} test case{'s' if len(created) != 1 else ''} created from AI drafts.")
    return redirect(url_for(".requirement", rid=rid))


@bp.post("/sprints/<int:sid>/ai/summary")
def ai_summary(sid):
    sprint = load(Sprint, sid)
    ai_guard(sprint.project)
    try:
        return sprint_page(sprint, ai_summary=ai.summarize_sprint(sprint, board_data(sprint)).summary)
    except ai.AIError as e:
        return sprint_page(sprint, 503, ai_error=str(e))


# --- execution (FR-18 .. FR-21, FR-24) and evidence files ------------------------------------------

@bp.get("/tests/<int:tid>/run")
def run_form(tid):
    test = load(TestCase, tid, "test.run")
    sprints_ = [s for s in test.project.sprints if s.state != "closed"]
    return render_template("run_form.html", test=test, sprints=sprints_, project=test.project,
                           sprint_id=request.args.get("sprint", type=int))


@bp.post("/tests/<int:tid>/run")
def save_run(tid):
    test = load(TestCase, tid, "test.run")
    sprint_id = request.form.get("sprint_id", type=int)
    if sprint_id is not None:
        sprint = db().get(Sprint, sprint_id)
        if sprint is None or sprint.project_id != test.project_id:
            abort(400, "Unknown sprint for this project.")
    # Read and check every step result and file first; only then create the run.
    results = []
    for step in test.steps:
        result = request.form.get(f"result_{step.id}", "")
        try:
            uploads = read_uploads(request.files.getlist(f"file_{step.id}"))
        except UploadError as err:
            abort(400, str(err))
        if not result:
            if uploads:
                abort(400, f"Step {step.position}: set passed or failed before attaching evidence.")
            continue  # this step was not run
        if result not in STEP_RESULTS:
            abort(400, "A step result must be passed or failed.")
        results.append(
            StepResult(
                step=step,
                result=result,
                actual=text_field(f"actual_{step.id}"),
                evidence=text_field(f"evidence_{step.id}", max_len=1000),
                attachments=[
                    Attachment(filename=u.filename, content_type=u.content_type, size=len(u.data), data=u.data,
                               uploaded_by=g.user.display_name)
                    for u in uploads
                ],
            )
        )
    run = TestRun(test_case=test, sprint_id=sprint_id, executed_by=g.user.display_name,
                  note=text_field("note"), step_results=results)
    db().add(run)
    commit()
    return redirect(url_for(".run_detail", run_id=run.id))


@bp.get("/runs/<int:run_id>")
def run_detail(run_id):
    run = load(TestRun, run_id)
    return render_template("run.html", run=run, project=run.test_case.project)


# --- traceability ---------------------------------------------------------------------------

@bp.get("/projects/<int:pid>/traceability")
def traceability(pid):
    return render_template("traceability.html", project=load(Project, pid))


# --- JSON API ---------------------------------------------------------------------------------

def req_json(r: Requirement) -> dict:
    return {
        "id": r.id, "code": r.code, "title": r.title, "status": r.status, "priority": r.priority,
        "epic_id": r.epic_id, "archived": r.archived, "tests": len(r.test_cases),
        "criteria": [
            {"id": c.id, "text": c.text, "status": c.status,
             "steps": [{"test_case_id": s.test_case_id, "position": s.position} for s in c.active_steps]}
            for c in r.criteria
        ],
    }


@bp.get("/api/projects/<int:pid>/status")
def api_project_status(pid):
    project = load(Project, pid)
    return {
        "id": project.id,
        "name": project.name,
        "epics": [{"id": e.id, "title": e.title, "priority": e.priority, "archived": e.archived}
                  for e in project.epics],
        "requirements": [req_json(r) for r in project.requirements],
        "sprints": [{"id": s.id, "name": s.name, "state": s.state, "summary": s.summary} for s in project.sprints],
    }


@bp.delete("/api/requirements/<int:rid>")
def api_delete_requirement(rid):
    """The API checks roles too: a QA analyst gets 403 here."""
    req = load(Requirement, rid, "requirement.delete")
    delete_requirement_now(req)
    return "", 204


@bp.get("/api/tests/<int:tid>")
def api_test(tid):
    test = load(TestCase, tid)
    return {
        "id": test.id,
        "title": test.title,
        "status": test.status,
        "steps": [{"id": s.id, "position": s.position, "action": s.action, "expected": s.expected,
                   "criteria": [c.id for c in s.criteria]} for s in test.steps],
        "requirements": [req_json(r) for r in test.requirements],
        "runs": [{"id": r.id, "status": r.status, "executed_by": r.executed_by,
                  "created_at": r.created_at.isoformat()} for r in test.runs],
    }


@bp.get("/api/sprints/<int:sid>/board")
def api_board(sid):
    sprint = load(Sprint, sid)
    data = board_data(sprint)
    return {
        "id": sprint.id,
        "name": sprint.name,
        "state": sprint.state,
        "summary": data["summary"],
        "readiness": data["readiness"],
        "columns": [{"status": c["status"], "requirements": [req_json(r) for r in c["requirements"]]}
                    for c in data["columns"]],
    }
