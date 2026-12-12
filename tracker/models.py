"""Database tables. All state lives in the database; the app process keeps none."""
from datetime import UTC, date, datetime

from sqlalchemy import Column, Date, DateTime, ForeignKey, String, Table, Text, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from tracker import status as st

PRIORITIES = ("critical", "high", "medium", "low")
SPRINT_STATES = ("planned", "active", "closed")
STEP_RESULTS = (st.PASSED, st.FAILED)


def utcnow() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    pass


requirement_tests = Table(
    "requirement_tests",
    Base.metadata,
    Column("requirement_id", ForeignKey("requirements.id", ondelete="CASCADE"), primary_key=True),
    Column("test_case_id", ForeignKey("test_cases.id", ondelete="CASCADE"), primary_key=True),
)

sprint_requirements = Table(
    "sprint_requirements",
    Base.metadata,
    Column("sprint_id", ForeignKey("sprints.id", ondelete="CASCADE"), primary_key=True),
    Column("requirement_id", ForeignKey("requirements.id", ondelete="CASCADE"), primary_key=True),
)


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text, default="")
    archived: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    epics: Mapped[list["Epic"]] = relationship(back_populates="project", order_by="Epic.id")
    test_cases: Mapped[list["TestCase"]] = relationship(back_populates="project", order_by="TestCase.id")
    sprints: Mapped[list["Sprint"]] = relationship(back_populates="project", order_by="Sprint.id")

    @property
    def requirements(self) -> list["Requirement"]:
        return [r for e in self.epics for r in e.requirements]


class Epic(Base):
    __tablename__ = "epics"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    priority: Mapped[str] = mapped_column(String(10), default="medium")
    archived: Mapped[bool] = mapped_column(default=False)

    project: Mapped[Project] = relationship(back_populates="epics")
    requirements: Mapped[list["Requirement"]] = relationship(back_populates="epic", order_by="Requirement.number")


class Requirement(Base):
    __tablename__ = "requirements"
    __table_args__ = (UniqueConstraint("project_id", "number"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    epic_id: Mapped[int] = mapped_column(ForeignKey("epics.id", ondelete="CASCADE"))
    number: Mapped[int]  # shown as FR-01, FR-02 ... per project
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    acceptance_criteria: Mapped[str] = mapped_column(Text, default="")  # one criterion per line
    priority: Mapped[str] = mapped_column(String(10), default="medium")
    archived: Mapped[bool] = mapped_column(default=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    epic: Mapped[Epic] = relationship(back_populates="requirements")
    test_cases: Mapped[list["TestCase"]] = relationship(
        secondary=requirement_tests, back_populates="requirements", order_by="TestCase.id"
    )
    sprints: Mapped[list["Sprint"]] = relationship(secondary=sprint_requirements, back_populates="requirements")

    @property
    def code(self) -> str:
        return f"FR-{self.number:02d}"

    @property
    def criteria(self) -> list[str]:
        return [line.strip() for line in self.acceptance_criteria.splitlines() if line.strip()]

    @property
    def active_tests(self) -> list["TestCase"]:
        return [t for t in self.test_cases if not t.archived]

    @property
    def status(self) -> str:
        return st.requirement_status(t.status for t in self.active_tests)


class TestCase(Base):
    __tablename__ = "test_cases"
    __test__ = False  # not a pytest test class

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    title: Mapped[str] = mapped_column(String(200))
    preconditions: Mapped[str] = mapped_column(Text, default="")
    archived: Mapped[bool] = mapped_column(default=False)

    project: Mapped[Project] = relationship(back_populates="test_cases")
    requirements: Mapped[list[Requirement]] = relationship(
        secondary=requirement_tests, back_populates="test_cases", order_by="Requirement.number"
    )
    steps: Mapped[list["TestStep"]] = relationship(
        back_populates="test_case", order_by="TestStep.position", cascade="all, delete-orphan"
    )
    runs: Mapped[list["TestRun"]] = relationship(
        back_populates="test_case", order_by="TestRun.id.desc()", cascade="all, delete-orphan"
    )

    @property
    def last_run(self) -> "TestRun | None":
        return self.runs[0] if self.runs else None

    @property
    def status(self) -> str:
        return self.last_run.status if self.last_run else st.NOT_RUN


class TestStep(Base):
    __tablename__ = "test_steps"
    __test__ = False

    id: Mapped[int] = mapped_column(primary_key=True)
    test_case_id: Mapped[int] = mapped_column(ForeignKey("test_cases.id", ondelete="CASCADE"))
    position: Mapped[int]
    action: Mapped[str] = mapped_column(Text)
    expected: Mapped[str] = mapped_column(Text, default="")

    test_case: Mapped[TestCase] = relationship(back_populates="steps")


class Sprint(Base):
    __tablename__ = "sprints"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(120))
    goal: Mapped[str] = mapped_column(Text, default="")
    start_date: Mapped[date | None] = mapped_column(Date)
    end_date: Mapped[date | None] = mapped_column(Date)
    state: Mapped[str] = mapped_column(String(10), default="planned")

    project: Mapped[Project] = relationship(back_populates="sprints")
    requirements: Mapped[list[Requirement]] = relationship(
        secondary=sprint_requirements, back_populates="sprints", order_by="Requirement.number"
    )

    @property
    def summary(self) -> dict:
        return st.sprint_summary(r.status for r in self.requirements if not r.archived)


class TestRun(Base):
    __tablename__ = "test_runs"
    __test__ = False

    id: Mapped[int] = mapped_column(primary_key=True)
    test_case_id: Mapped[int] = mapped_column(ForeignKey("test_cases.id", ondelete="CASCADE"))
    sprint_id: Mapped[int | None] = mapped_column(ForeignKey("sprints.id", ondelete="SET NULL"))
    executed_by: Mapped[str] = mapped_column(String(80), default="")
    note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    test_case: Mapped[TestCase] = relationship(back_populates="runs")
    sprint: Mapped[Sprint | None] = relationship()
    step_results: Mapped[list["StepResult"]] = relationship(back_populates="run", cascade="all, delete-orphan")

    def result_for(self, step: TestStep) -> "StepResult | None":
        return next((r for r in self.step_results if r.step_id == step.id), None)

    @property
    def status(self) -> str:
        # Judged against the steps the test has now: a step added later counts as not run.
        by_step = {r.step_id: r.result for r in self.step_results}
        return st.run_status(by_step.get(step.id) for step in self.test_case.steps)


class StepResult(Base):
    __tablename__ = "step_results"

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("test_runs.id", ondelete="CASCADE"))
    step_id: Mapped[int] = mapped_column(ForeignKey("test_steps.id", ondelete="CASCADE"))
    result: Mapped[str] = mapped_column(String(10))
    actual: Mapped[str] = mapped_column(Text, default="")
    evidence: Mapped[str] = mapped_column(Text, default="")  # link or short note

    run: Mapped[TestRun] = relationship(back_populates="step_results")
    step: Mapped[TestStep] = relationship()
