"""HTTP routes: HTML pages for people, a small JSON API for the live board and for tests."""
from datetime import date

from flask import Blueprint, abort, redirect, render_template, request, url_for
from sqlalchemy import func, select

from tracker import db
from tracker import status as st
from tracker.models import (
    PRIORITIES,
    SPRINT_STATES,
    STEP_RESULTS,
    Epic,
    Project,
    Requirement,
    Sprint,
    StepResult,
    TestCase,
    TestRun,
    TestStep,
)

bp = Blueprint("tracker", __name__)


# --- helpers --------------------------------------------------------------------

def get_or_404(model, obj_id: int):
    obj = db().get(model, obj_id)
    if obj is None:
        abort(404)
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


def project_requirements(project: Project, ids: list[str]) -> list[Requirement]:
    """Requirements chosen in a form, refusing anything that is not in this project."""
    chosen = []
    for raw in ids:
        req = db().get(Requirement, int(raw)) if raw.isdigit() else None
        if req is None or req.project_id != project.id:
            abort(400, "Unknown requirement for this project.")
        chosen.append(req)
    return chosen


def commit():
    db().commit()


# --- projects (FR-01, FR-02) ------------------------------------------------------

@bp.get("/")
def index():
    archived = request.args.get("archived") == "1"
    projects = db().scalars(select(Project).where(Project.archived == archived).order_by(Project.id.desc())).all()
    return render_template("index.html", projects=projects, archived=archived)


@bp.post("/projects")
def create_project():
    project = Project(name=text_field("name", True, 120), description=text_field("description"))
    db().add(project)
    commit()
    return redirect(url_for(".project", pid=project.id))


@bp.get("/projects/<int:pid>")
def project(pid):
    return render_template("project.html", project=get_or_404(Project, pid), priorities=PRIORITIES)


@bp.post("/projects/<int:pid>/edit")
def edit_project(pid):
    project = get_or_404(Project, pid)
    project.name = text_field("name", True, 120)
    project.description = text_field("description")
    commit()
    return redirect(url_for(".project", pid=pid))


@bp.post("/projects/<int:pid>/archive")
def archive_project(pid):
    project = get_or_404(Project, pid)
    project.archived = not project.archived
    commit()
    return redirect(url_for(".index"))


# --- epics (FR-03, FR-04) -----------------------------------------------------------

@bp.post("/projects/<int:pid>/epics")
def create_epic(pid):
    project = get_or_404(Project, pid)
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
    epic = get_or_404(Epic, eid)
    epic.title = text_field("title", True, 200)
    epic.description = text_field("description")
    epic.priority = choice_field("priority", PRIORITIES, epic.priority)
    commit()
    return redirect(url_for(".project", pid=epic.project_id))


@bp.post("/epics/<int:eid>/archive")
def archive_epic(eid):
    epic = get_or_404(Epic, eid)
    epic.archived = not epic.archived
    commit()
    return redirect(url_for(".project", pid=epic.project_id))


# --- requirements (FR-05 .. FR-08) -----------------------------------------------------

@bp.get("/projects/<int:pid>/requirements")
def requirements(pid):
    project = get_or_404(Project, pid)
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


@bp.post("/projects/<int:pid>/requirements")
def create_requirement(pid):
    project = get_or_404(Project, pid)
    epic = db().get(Epic, int(request.form.get("epic_id") or 0))
    if epic is None or epic.project_id != project.id:
        abort(400, "Choose an epic of this project.")
    last = db().scalar(select(func.max(Requirement.number)).where(Requirement.project_id == pid)) or 0
    req = Requirement(
        project_id=pid,
        epic=epic,
        number=last + 1,
        title=text_field("title", True, 200),
        description=text_field("description"),
        acceptance_criteria=text_field("acceptance_criteria"),
        priority=choice_field("priority", PRIORITIES, "medium"),
    )
    db().add(req)
    commit()
    return redirect(url_for(".requirement", rid=req.id))


@bp.get("/requirements/<int:rid>")
def requirement(rid):
    req = get_or_404(Requirement, rid)
    runs = sorted((run for t in req.test_cases for run in t.runs), key=lambda r: r.id, reverse=True)
    return render_template("requirement.html", req=req, runs=runs, priorities=PRIORITIES, project=req.epic.project)


@bp.post("/requirements/<int:rid>/edit")
def edit_requirement(rid):
    req = get_or_404(Requirement, rid)
    req.title = text_field("title", True, 200)
    req.description = text_field("description")
    req.acceptance_criteria = text_field("acceptance_criteria")
    req.priority = choice_field("priority", PRIORITIES, req.priority)
    if request.form.get("epic_id"):
        epic = db().get(Epic, int(request.form["epic_id"]))
        if epic is None or epic.project_id != req.project_id:
            abort(400, "Choose an epic of this project.")
        req.epic = epic
    commit()
    return redirect(url_for(".requirement", rid=rid))


@bp.post("/requirements/<int:rid>/archive")
def archive_requirement(rid):
    req = get_or_404(Requirement, rid)
    req.archived = not req.archived
    commit()
    return redirect(url_for(".requirement", rid=rid))


# --- test cases and steps (FR-09 .. FR-13) ----------------------------------------------------

@bp.get("/projects/<int:pid>/tests")
def tests(pid):
    project = get_or_404(Project, pid)
    archived = request.args.get("archived") == "1"
    items = [t for t in project.test_cases if t.archived == archived]
    return render_template("tests.html", project=project, items=items, archived=archived)


@bp.post("/projects/<int:pid>/tests")
def create_test(pid):
    project = get_or_404(Project, pid)
    test = TestCase(
        project=project,
        title=text_field("title", True, 200),
        preconditions=text_field("preconditions"),
        requirements=project_requirements(project, request.form.getlist("requirement_ids")),
    )
    db().add(test)
    commit()
    return redirect(url_for(".test_case", tid=test.id))


@bp.get("/tests/<int:tid>")
def test_case(tid):
    test = get_or_404(TestCase, tid)
    return render_template("test_case.html", test=test, project=test.project)


@bp.post("/tests/<int:tid>/edit")
def edit_test(tid):
    test = get_or_404(TestCase, tid)
    test.title = text_field("title", True, 200)
    test.preconditions = text_field("preconditions")
    test.requirements = project_requirements(test.project, request.form.getlist("requirement_ids"))
    commit()
    return redirect(url_for(".test_case", tid=tid))


@bp.post("/tests/<int:tid>/archive")
def archive_test(tid):
    test = get_or_404(TestCase, tid)
    test.archived = not test.archived
    commit()
    return redirect(url_for(".test_case", tid=tid))


@bp.post("/tests/<int:tid>/copy")
def copy_test(tid):
    test = get_or_404(TestCase, tid)
    copy = TestCase(
        project=test.project,
        title=f"{test.title} (copy)"[:200],
        preconditions=test.preconditions,
        requirements=list(test.requirements),
        steps=[TestStep(position=s.position, action=s.action, expected=s.expected) for s in test.steps],
    )
    db().add(copy)
    commit()
    return redirect(url_for(".test_case", tid=copy.id))


@bp.post("/tests/<int:tid>/steps")
def add_step(tid):
    test = get_or_404(TestCase, tid)
    position = max((s.position for s in test.steps), default=0) + 1
    test.steps.append(TestStep(position=position, action=text_field("action", True), expected=text_field("expected")))
    commit()
    return redirect(url_for(".test_case", tid=tid))


@bp.post("/steps/<int:sid>/edit")
def edit_step(sid):
    step = get_or_404(TestStep, sid)
    step.action = text_field("action", True)
    step.expected = text_field("expected")
    commit()
    return redirect(url_for(".test_case", tid=step.test_case_id))


@bp.post("/steps/<int:sid>/delete")
def delete_step(sid):
    step = get_or_404(TestStep, sid)
    test = step.test_case
    test.steps.remove(step)
    for i, s in enumerate(test.steps, start=1):
        s.position = i
    commit()
    return redirect(url_for(".test_case", tid=test.id))


@bp.post("/steps/<int:sid>/move")
def move_step(sid):
    step = get_or_404(TestStep, sid)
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
    return render_template("sprints.html", project=get_or_404(Project, pid))


@bp.post("/projects/<int:pid>/sprints")
def create_sprint(pid):
    project = get_or_404(Project, pid)
    start, end = date_field("start_date"), date_field("end_date")
    if start and end and end < start:
        abort(400, "The sprint cannot end before it starts.")
    sprint = Sprint(project=project, name=text_field("name", True, 120), goal=text_field("goal"),
                    start_date=start, end_date=end)
    db().add(sprint)
    commit()
    return redirect(url_for(".sprint", sid=sprint.id))


@bp.get("/sprints/<int:sid>")
def sprint(sid):
    sprint = get_or_404(Sprint, sid)
    in_sprint = {r.id for r in sprint.requirements}
    candidates = [r for r in sprint.project.requirements if not r.archived and r.id not in in_sprint]
    return render_template("sprint.html", sprint=sprint, board=board_data(sprint), candidates=candidates,
                           states=SPRINT_STATES, project=sprint.project)


@bp.get("/sprints/<int:sid>/board")
def sprint_board(sid):
    """The live parts of the sprint page as an HTML fragment: the page reloads it every few seconds."""
    sprint = get_or_404(Sprint, sid)
    return render_template("_live.html", sprint=sprint, board=board_data(sprint))


@bp.post("/sprints/<int:sid>/edit")
def edit_sprint(sid):
    sprint = get_or_404(Sprint, sid)
    sprint.name = text_field("name", True, 120)
    sprint.goal = text_field("goal")
    sprint.start_date, sprint.end_date = date_field("start_date"), date_field("end_date")
    if sprint.start_date and sprint.end_date and sprint.end_date < sprint.start_date:
        abort(400, "The sprint cannot end before it starts.")
    commit()
    return redirect(url_for(".sprint", sid=sid))


@bp.post("/sprints/<int:sid>/state")
def sprint_state(sid):
    sprint = get_or_404(Sprint, sid)
    sprint.state = choice_field("state", SPRINT_STATES, sprint.state)
    commit()
    return redirect(url_for(".sprint", sid=sid))


@bp.post("/sprints/<int:sid>/requirements")
def add_to_sprint(sid):
    sprint = get_or_404(Sprint, sid)
    for req in project_requirements(sprint.project, request.form.getlist("requirement_id")):
        if req not in sprint.requirements:
            sprint.requirements.append(req)
    commit()
    return redirect(url_for(".sprint", sid=sid))


@bp.post("/sprints/<int:sid>/requirements/<int:rid>/remove")
def remove_from_sprint(sid, rid):
    sprint = get_or_404(Sprint, sid)
    req = get_or_404(Requirement, rid)
    if req in sprint.requirements:
        sprint.requirements.remove(req)
    commit()
    return redirect(url_for(".sprint", sid=sid))


def board_data(sprint: Sprint) -> dict:
    reqs = [r for r in sprint.requirements if not r.archived]
    columns = [
        {"status": status, "label": st.LABELS[status], "requirements": [r for r in reqs if r.status == status]}
        for status in (st.WAITING, st.FAILED, st.VERIFIED, st.NO_TESTS)
    ]
    return {"summary": sprint.summary, "columns": columns}


# --- execution (FR-18 .. FR-21, FR-24) ---------------------------------------------------------

@bp.get("/tests/<int:tid>/run")
def run_form(tid):
    test = get_or_404(TestCase, tid)
    sprints_ = [s for s in test.project.sprints if s.state != "closed"]
    return render_template("run_form.html", test=test, sprints=sprints_, project=test.project,
                           sprint_id=request.args.get("sprint", type=int))


@bp.post("/tests/<int:tid>/run")
def save_run(tid):
    test = get_or_404(TestCase, tid)
    sprint_id = request.form.get("sprint_id", type=int)
    if sprint_id is not None:
        sprint = db().get(Sprint, sprint_id)
        if sprint is None or sprint.project_id != test.project_id:
            abort(400, "Unknown sprint for this project.")
    # Read and check every step result first; only then create the run.
    results = []
    for step in test.steps:
        result = request.form.get(f"result_{step.id}", "")
        if not result:
            continue  # this step was not run
        if result not in STEP_RESULTS:
            abort(400, "A step result must be passed or failed.")
        results.append(StepResult(step=step, result=result, actual=text_field(f"actual_{step.id}"),
                                  evidence=text_field(f"evidence_{step.id}", max_len=1000)))
    run = TestRun(test_case=test, sprint_id=sprint_id, executed_by=text_field("executed_by", max_len=80),
                  note=text_field("note"), step_results=results)
    db().add(run)
    commit()
    return redirect(url_for(".run_detail", run_id=run.id))


@bp.get("/runs/<int:run_id>")
def run_detail(run_id):
    run = get_or_404(TestRun, run_id)
    return render_template("run.html", run=run, project=run.test_case.project)


# --- traceability ---------------------------------------------------------------------------

@bp.get("/projects/<int:pid>/traceability")
def traceability(pid):
    return render_template("traceability.html", project=get_or_404(Project, pid))


# --- JSON API ---------------------------------------------------------------------------------

def req_json(r: Requirement) -> dict:
    return {"id": r.id, "code": r.code, "title": r.title, "status": r.status, "priority": r.priority,
            "epic_id": r.epic_id, "archived": r.archived}


@bp.get("/api/projects/<int:pid>/status")
def api_project_status(pid):
    project = get_or_404(Project, pid)
    return {
        "id": project.id,
        "name": project.name,
        "epics": [{"id": e.id, "title": e.title, "priority": e.priority, "archived": e.archived}
                  for e in project.epics],
        "requirements": [req_json(r) for r in project.requirements],
        "sprints": [{"id": s.id, "name": s.name, "state": s.state, "summary": s.summary} for s in project.sprints],
    }


@bp.get("/api/tests/<int:tid>")
def api_test(tid):
    test = get_or_404(TestCase, tid)
    return {
        "id": test.id,
        "title": test.title,
        "status": test.status,
        "steps": [{"id": s.id, "position": s.position, "action": s.action, "expected": s.expected}
                  for s in test.steps],
        "requirements": [req_json(r) for r in test.requirements],
        "runs": [{"id": r.id, "status": r.status, "created_at": r.created_at.isoformat()} for r in test.runs],
    }


@bp.get("/api/sprints/<int:sid>/board")
def api_board(sid):
    sprint = get_or_404(Sprint, sid)
    data = board_data(sprint)
    return {
        "id": sprint.id,
        "name": sprint.name,
        "state": sprint.state,
        "summary": data["summary"],
        "columns": [{"status": c["status"], "requirements": [req_json(r) for r in c["requirements"]]}
                    for c in data["columns"]],
    }
