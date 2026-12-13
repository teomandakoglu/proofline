"""Login, sign-up, logout and project members (bonus: roles and permissions).

- Passwords are stored only as scrypt hashes (werkzeug). Nobody, not even the database, sees them.
- After 5 wrong passwords an account is locked for 5 minutes. The counter is in the database,
  not in memory, so it works with any number of app copies (the app stays stateless).
- Every page needs a login except /login, /register, /healthz, /readyz and static files.
  The JSON API answers 401 instead of redirecting.
"""
import re
from datetime import UTC, datetime, timedelta

from flask import Blueprint, abort, flash, g, redirect, render_template, request, session, url_for
from sqlalchemy import func, select
from werkzeug.security import check_password_hash, generate_password_hash

from tracker import db
from tracker.models import Membership, Project, User
from tracker.permissions import PM, ROLE_LABELS, ROLES, can

bp = Blueprint("auth", __name__)

PUBLIC_ENDPOINTS = {"auth.login", "auth.register", "static", "healthz", "readyz"}
USERNAME = re.compile(r"^[a-z0-9_.-]{3,40}$")
MIN_PASSWORD, MAX_PASSWORD = 10, 128
MAX_FAILED_LOGINS = 5
LOCK_TIME = timedelta(minutes=5)
# Checked when the user does not exist, so a wrong user name takes as long as a wrong password.
_DUMMY_HASH = generate_password_hash("not-a-real-password-just-for-timing")


def aware(moment: datetime | None) -> datetime | None:
    """SQLite drops the time zone; PostgreSQL keeps it. Treat stored times as UTC either way."""
    if moment is not None and moment.tzinfo is None:
        return moment.replace(tzinfo=UTC)
    return moment


# --- who is logged in, and may they do this? -------------------------------------------------

@bp.before_app_request
def load_user():
    uid = session.get("uid")
    g.user = db().get(User, uid) if uid else None
    if g.user is None and request.endpoint not in PUBLIC_ENDPOINTS:
        if request.path.startswith("/api/"):
            abort(401, "Log in first.")
        return redirect(url_for("auth.login", next=request.full_path if request.query_string else request.path))
    return None


def role_in(project: Project) -> str | None:
    return project.role_of(g.get("user"))


def guard(project: Project, action: str) -> str:
    """Stop with 403 unless the logged-in user's role in this project allows `action`."""
    role = role_in(project)
    if not can(role, action):
        if role is None:
            abort(403, "You are not a member of this project.")
        abort(403, f"A {ROLE_LABELS[role]} cannot do this.")
    return role


@bp.app_context_processor
def permission_helpers():
    def allowed(project, action) -> bool:
        return project is not None and can(role_in(project), action)

    return {"current_user": g.get("user"), "allowed": allowed, "role_in": role_in, "ROLE_LABELS": ROLE_LABELS}


# --- sign up, log in, log out ---------------------------------------------------------------------

def safe_next(target: str | None) -> str:
    """Only redirect to a path on this site (no //evil.example)."""
    if target and target.startswith("/") and not target.startswith("//") and "\\" not in target:
        return target
    return url_for("tracker.index")


def start_session(user: User) -> None:
    session.clear()  # new session id content after login: no session fixation
    session.permanent = True
    session["uid"] = user.id


@bp.route("/register", methods=["GET", "POST"])
def register():
    error = None
    if request.method == "POST":
        username = (request.form.get("username") or "").strip().lower()
        display_name = (request.form.get("display_name") or "").strip()[:80] or username
        password = request.form.get("password") or ""
        if not USERNAME.fullmatch(username):
            error = "User name: 3-40 characters, lower-case letters, digits, dot, dash or underscore."
        elif not MIN_PASSWORD <= len(password) <= MAX_PASSWORD:
            error = f"Password: at least {MIN_PASSWORD} characters."
        elif password != request.form.get("password2"):
            error = "The two passwords are not the same."
        elif db().scalar(select(func.count()).select_from(User).where(User.username == username)):
            error = "This user name is taken."
        if error is None:
            user = User(username=username, display_name=display_name, password_hash=generate_password_hash(password))
            db().add(user)
            db().commit()
            start_session(user)
            return redirect(url_for("tracker.index"))
    return render_template("register.html", error=error), (400 if error else 200)


@bp.route("/login", methods=["GET", "POST"])
def login():
    error = None
    if request.method == "POST":
        username = (request.form.get("username") or "").strip().lower()
        password = request.form.get("password") or ""
        user = db().scalar(select(User).where(User.username == username))
        now = datetime.now(UTC)
        if user is None:
            check_password_hash(_DUMMY_HASH, password)
            error = "Wrong user name or password."
        elif user.locked_until and aware(user.locked_until) > now:
            error = "Too many wrong passwords. Try again in a few minutes."
        elif not check_password_hash(user.password_hash, password):
            user.failed_logins += 1
            if user.failed_logins >= MAX_FAILED_LOGINS:
                user.failed_logins, user.locked_until = 0, now + LOCK_TIME
            db().commit()
            error = "Wrong user name or password."
        else:
            user.failed_logins, user.locked_until = 0, None
            db().commit()
            start_session(user)
            return redirect(safe_next(request.form.get("next")))
    return render_template("login.html", error=error, next=request.values.get("next", "")), (401 if error else 200)


@bp.post("/logout")
def logout():
    session.clear()
    return redirect(url_for("auth.login"))


# --- project members (PM only) ---------------------------------------------------------------------

def get_project(pid: int) -> Project:
    project = db().get(Project, pid)
    if project is None:
        abort(404)
    return project


def pm_count(project: Project) -> int:
    return sum(1 for m in project.members if m.role == PM)


@bp.get("/projects/<int:pid>/members")
def members(pid):
    project = get_project(pid)
    guard(project, "view")
    return render_template("members.html", project=project, roles=ROLES)


@bp.post("/projects/<int:pid>/members")
def add_member(pid):
    project = get_project(pid)
    guard(project, "project.members")
    username = (request.form.get("username") or "").strip().lower()
    role = request.form.get("role")
    if role not in ROLES:
        abort(400, "Choose a role.")
    user = db().scalar(select(User).where(User.username == username))
    if user is None:
        abort(400, "No user with this user name. They need to sign up first.")
    existing = next((m for m in project.members if m.user_id == user.id), None)
    if existing:
        abort(400, "Already a member. Change the role in the list instead.")
    project.members.append(Membership(user=user, role=role))
    db().commit()
    flash(f"{user.display_name} added as {ROLE_LABELS[role]}.")
    return redirect(url_for("auth.members", pid=pid))


@bp.post("/projects/<int:pid>/members/<int:uid>")
def change_member(pid, uid):
    project = get_project(pid)
    guard(project, "project.members")
    member = next((m for m in project.members if m.user_id == uid), None)
    if member is None:
        abort(404)
    new_role = request.form.get("role")  # empty = remove from the project
    if new_role and new_role not in ROLES:
        abort(400, "Choose a role.")
    if member.role == PM and new_role != PM and pm_count(project) == 1:
        abort(400, "A project needs at least one PM.")
    if new_role:
        member.role = new_role
    else:
        project.members.remove(member)
    db().commit()
    return redirect(url_for("auth.members", pid=pid))
