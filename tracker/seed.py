"""Demo data for the presentation: `flask --app wsgi seed-demo`.

A concert hall's ticket sales app ("Encore"), tracked by a team of three:
  deniz  Manager / PM      elif  Business analyst      mert  QA analyst
They all log in with the password in DEMO_PASSWORD (set it in .env; it is never printed or stored
in the repo). The data shows every state the board can be in: verified, failed, waiting, no tests,
an uncovered acceptance criterion, a closed sprint and an active sprint that is not ready to release.
"""
import logging
import os
from datetime import UTC, date, datetime, timedelta

import click
from flask import current_app
from flask.cli import with_appcontext
from sqlalchemy import select, text
from sqlalchemy.orm import Session
from werkzeug.security import generate_password_hash

from tracker.models import (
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
    User,
)

log = logging.getLogger(__name__)

TEAM = [("deniz", "Deniz Kaya", "pm"), ("elif", "Elif Aydın", "analyst"), ("mert", "Mert Demir", "qa")]

# epic -> (priority, [(title, priority, description, [criteria])])
REQUIREMENTS = {
    ("Ticket sales", "critical"): [
        ("Fan buys a seat", "critical", "A fan picks a concert, then buys one of the free seats.",
         ["Only the free seats of the chosen concert are shown",
          "A sold seat disappears for every other fan",
          "The fan gets an e-ticket with concert, date and seat"]),
        ("Fan gets a refund up to 48 hours before the concert", "high", "Late refunds leave seats unsold.",
         ["The refund button is shown until 48 hours before the concert",
          "A refunded seat is for sale again",
          "Refunds later than 48 hours before are refused with the reason"]),
        ("Two fans cannot buy the same seat", "critical", "Sales stay correct when purchases arrive together.",
         ["When two purchases for one seat arrive together, only one succeeds",
          "The other fan sees that the seat was just sold and the nearest free seats"]),
    ],
    ("Notifications", "high"): [
        ("Reminder email the day before", "high", "Fewer empty seats.",
         ["The reminder is sent 24 hours before the concert",
          "Refunded tickets get no reminder"]),
        ("Fan can switch reminders off", "low", "",
         ["The setting is kept per fan"]),
    ],
    ("Hall management", "medium"): [
        ("Organiser closes a seat block", "medium", "For the camera crew or a stage change.",
         ["Seats in a closed block are not for sale",
          "Tickets already sold in a closed block are listed for moving"]),
    ],
}

# (title, requirement number, preconditions, [(action, expected, [criterion numbers])])
TESTS = [
    ("Buy a free seat", 1, "Two fan accounts; Friday's concert is on sale",
     [("Open Friday's concert", "Only free seats are shown on the hall plan", [1]),
      ("Buy seat B-14 and pay with a test card", "Purchase saved", []),
      ("Open Friday's concert with the second fan", "B-14 is shown as sold", [2]),
      ("Open the first fan's mailbox", "E-ticket shows Friday, 20:00, seat B-14", [3])]),
    ("Refund more than 48 hours ahead", 2, "A ticket for a concert in five days",
     [("Open the ticket", "Refund button is shown", [1]),
      ("Ask for the refund, then open the hall plan", "The seat is for sale again", [2])]),
    ("Refund less than 48 hours ahead is refused", 2, "A ticket for tomorrow's concert",
     [("Open the ticket", "No refund button; a note gives the reason", [1, 3]),
      ("Send the refund request directly", "Refused with 'less than 48 hours before the concert'", [3])]),
    ("Two purchases for one seat at once", 3, "Two browsers, both on seat C-07",
     [("Pay in both browsers at the same second", "Exactly one ticket is sold", [1]),
      ("Look at the second browser", "Message 'just sold' and the nearest free seats", [2])]),
    ("Reminder timing", 4, "A ticket for tomorrow 20:00 and a refunded ticket for the same concert",
     [("Wait for today 20:00", "Reminder email for the ticket arrives", [1]),
      ("Check the refunded fan's mailbox", "No reminder for the refunded ticket", [2])]),
    ("Closed block is not for sale", 6, "Block K has no tickets sold for Saturday",
     [("Close block K for Saturday", "Block K seats are shown as not for sale", [1])]),
]

SERVER_LOG = (
    "2026-12-09 14:02:11 POST /buy seat=C-07 fan=7  -> 201\n"
    "2026-12-09 14:02:11 POST /buy seat=C-07 fan=12 -> 500\n"
    "IntegrityError: duplicate key value violates unique constraint \"tickets_seat_id_key\"\n"
)


def build(session, password: str) -> Project:
    now = datetime.now(UTC)
    users = {name: User(username=name, display_name=display, password_hash=generate_password_hash(password))
             for name, display, _role in TEAM}
    project = Project(name="Encore", description="Ticket sales for a 2,000-seat concert hall. Fans buy seats, "
                      "get refunds and reminders; the organiser runs the hall plan.")
    project.members = [Membership(user=users[name], role=role) for name, _display, role in TEAM]
    session.add(project)
    session.flush()  # gives the project its id

    reqs, number = {}, 0
    for (epic_title, epic_priority), items in REQUIREMENTS.items():
        epic = Epic(project=project, title=epic_title, priority=epic_priority)
        for title, priority, description, criteria in items:
            number += 1
            req = Requirement(project_id=project.id, epic=epic, number=number, title=title,
                              description=description, priority=priority)
            req.set_criteria("\n".join(criteria))
            reqs[number] = req
            session.add(req)

    tests = []
    for title, req_number, preconditions, steps in TESTS:
        req = reqs[req_number]
        test = TestCase(project=project, title=title, preconditions=preconditions, requirements=[req])
        for position, (action, expected, crits) in enumerate(steps, start=1):
            test.steps.append(TestStep(position=position, action=action, expected=expected,
                                       criteria=[req.criteria[n - 1] for n in crits]))
        session.add(test)
        tests.append(test)

    today = date.today()
    sprint1 = Sprint(project=project, name="Sprint 1 · ticket sales core", goal="Fans can buy a seat.",
                     start_date=today - timedelta(days=28), end_date=today - timedelta(days=15), state="closed",
                     requirements=[reqs[1]])
    sprint2 = Sprint(project=project, name="Sprint 2 · refunds and reminders", goal="Fewer empty seats: "
                     "refunds and reminders.", start_date=today - timedelta(days=14),
                     end_date=today + timedelta(days=0), state="active",
                     requirements=[reqs[2], reqs[3], reqs[4], reqs[5], reqs[6]])
    session.add_all([sprint1, sprint2])

    def run(test, sprint, days_ago, results, note=""):
        """results: one (result, actual) per step, in step order."""
        step_results = [StepResult(step=step, result=r, actual=actual)
                        for step, (r, actual) in zip(test.steps, results, strict=True)]
        session.add(TestRun(test_case=test, sprint=sprint, executed_by="Mert Demir", note=note,
                            created_at=now - timedelta(days=days_ago), step_results=step_results))
        return step_results

    ok = ("passed", "as expected")
    buy, refund_early, refund_late, double, _reminder, closed_block = tests
    run(buy, sprint1, 16, [ok, ok, ok, ok])
    run(refund_early, sprint2, 3, [ok, ok])
    run(refund_late, sprint2, 3, [("failed", "Refund button is still shown the day before"), ok],
        note="The page check is missing; the server check works.")
    failed = run(double, sprint2, 2, [ok, ("failed", "Second browser shows a server error page")])
    failed[1].attachments.append(Attachment(filename="server-log.txt", content_type="text/plain",
                                            size=len(SERVER_LOG.encode()), data=SERVER_LOG.encode(),
                                            uploaded_by="Mert Demir"))
    run(closed_block, sprint2, 1, [ok])
    # the reminder test has not run yet: it waits for the email test account
    return project


def seed_on_start(engine) -> bool:
    """On a platform without a shell (VibeHub), SEED_DEMO=1 builds the demo once at start-up.
    Workers start together, so one takes a lock; the others then see the demo users and skip."""
    if os.environ.get("SEED_DEMO") != "1":
        return False
    password = os.environ.get("DEMO_PASSWORD", "")
    if len(password) < 10:
        log.warning("SEED_DEMO=1 but DEMO_PASSWORD is shorter than 10 characters: demo not created")
        return False
    with engine.begin() as conn:
        if conn.dialect.name == "postgresql":
            conn.execute(text("SELECT pg_advisory_xact_lock(413414)"))
        session = Session(bind=conn)
        if session.scalar(select(User).where(User.username.in_([u for u, _d, _r in TEAM]))):
            session.close()
            return False
        build(session, password)
        session.flush()
        session.close()
    log.info("Demo project Encore created (SEED_DEMO=1)")
    return True


@click.command("seed-demo")
@with_appcontext
def seed_demo():
    """Create the Encore demo project and its three users (password from DEMO_PASSWORD)."""
    password = os.environ.get("DEMO_PASSWORD", "")
    if len(password) < 10:
        raise click.UsageError("Set DEMO_PASSWORD (at least 10 characters) in .env first.")
    session = current_app.extensions["db_sessionmaker"]()
    try:
        if session.scalar(select(User).where(User.username.in_([u for u, _d, _r in TEAM]))):
            raise click.UsageError("The demo users already exist. Start from an empty database to seed again.")
        build(session, password)
        session.commit()
    finally:
        session.close()
    click.echo("Demo project Encore created. Log in as deniz (PM), elif (analyst) or mert (QA).")
