"""Tracker: requirements, sprints and tests in one place (CENG413 term project)."""
import logging
import os
import secrets
from datetime import timedelta

from flask import Flask, abort, g, render_template, request, session
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool
from werkzeug.exceptions import HTTPException

from tracker import ai
from tracker import status as st
from tracker.models import Base

log = logging.getLogger(__name__)


def database_url() -> str:
    url = os.environ.get("DATABASE_URL", "").strip()
    if not url:
        log.warning("DATABASE_URL is not set: using a local SQLite file (development only)")
        return "sqlite:///tracker-dev.db"
    # Platforms often hand out postgres:// or postgresql:// URLs; SQLAlchemy needs the driver name.
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


def make_engine(url: str):
    if url == "sqlite://":  # in-memory database for tests: one shared connection
        return create_engine(url, connect_args={"check_same_thread": False}, poolclass=StaticPool)
    return create_engine(url, pool_pre_ping=True)


def create_tables(engine) -> None:
    """Create missing tables. Several gunicorn workers start at once on an empty database, so on
    PostgreSQL one worker takes a lock and creates them while the others wait, then find them."""
    with engine.begin() as conn:
        if conn.dialect.name == "postgresql":
            conn.execute(text("SELECT pg_advisory_xact_lock(413413)"))
        Base.metadata.create_all(conn)


def create_app(config: dict | None = None) -> Flask:
    app = Flask(__name__)
    secret = os.environ.get("SECRET_KEY")
    if not secret:
        log.warning("SECRET_KEY is not set: using a random key (sessions reset on restart)")
        secret = secrets.token_hex(32)
    config = config or {}
    app.config.update(
        SECRET_KEY=secret,
        DATABASE_URL=config.get("DATABASE_URL") or database_url(),
        CSRF_ENABLED=True,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        # Behind HTTPS (VibeHub) set COOKIE_SECURE=1 so the login cookie is never sent over plain HTTP.
        SESSION_COOKIE_SECURE=os.environ.get("COOKIE_SECURE", "0") == "1",
        PERMANENT_SESSION_LIFETIME=timedelta(hours=8),
        MAX_CONTENT_LENGTH=8 * 1024 * 1024,  # a run with a few evidence files; each file max 2 MB
    )
    app.config.update(config)

    engine = make_engine(app.config["DATABASE_URL"])
    create_tables(engine)
    from tracker.seed import seed_on_start

    seed_on_start(engine)
    app.extensions["db_sessionmaker"] = sessionmaker(engine, expire_on_commit=False)
    app.extensions["db_engine"] = engine

    @app.teardown_appcontext
    def close_db(_exc):
        session_ = g.pop("db", None)
        if session_ is not None:
            session_.close()

    @app.before_request
    def check_csrf():
        if not app.config["CSRF_ENABLED"] or request.method in ("GET", "HEAD", "OPTIONS"):
            return
        token = request.form.get("csrf_token") or request.headers.get("X-CSRF-Token")
        if not token or not secrets.compare_digest(token, session.get("csrf_token", "")):
            abort(400, "Missing or wrong form token. Reload the page and try again.")

    @app.context_processor
    def template_helpers():
        def csrf_token() -> str:
            if "csrf_token" not in session:
                session["csrf_token"] = secrets.token_urlsafe(32)
            return session["csrf_token"]

        return {"csrf_token": csrf_token, "label": lambda s: st.LABELS.get(s, s), "ai_enabled": ai.enabled()}

    @app.errorhandler(HTTPException)
    def http_error(err):
        """JSON for the API, a short page for people. Never a stack trace."""
        message = err.description if err.code != 404 else "Not found."
        if request.path.startswith("/api/"):
            return {"error": message, "status": err.code}, err.code
        return render_template("error.html", code=err.code, name=err.name, message=message), err.code

    @app.after_request
    def security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        response.headers.setdefault(
            "Content-Security-Policy", "default-src 'self'; img-src 'self' data:; frame-ancestors 'none'"
        )
        # The hosting proxy (Cloudflare) injects an analytics script into HTML, which the CSP
        # above then blocks, leaving an error in every visitor's console. no-transform asks
        # proxies to pass responses through unchanged.
        cache_control = response.headers.get("Cache-Control")
        if not cache_control:
            response.headers["Cache-Control"] = "no-transform"
        elif "no-transform" not in cache_control:
            response.headers["Cache-Control"] = f"{cache_control}, no-transform"
        return response

    # Health endpoints first: they need no form token, no login, no database (liveness).
    @app.get("/healthz")
    def healthz():
        return {"status": "ok"}

    @app.get("/readyz")
    def readyz():
        try:
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
        except Exception:
            log.exception("database not reachable")
            return {"status": "not ready", "error": "database unavailable"}, 503
        return {"status": "ready"}

    from tracker import auth, files, seed, views

    app.cli.add_command(seed.seed_demo)

    app.register_blueprint(auth.bp)
    app.register_blueprint(views.bp)
    app.register_blueprint(files.bp)
    return app


def db() -> Session:
    from flask import current_app

    if "db" not in g:
        g.db = current_app.extensions["db_sessionmaker"]()
    return g.db
