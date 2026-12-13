"""Unit tests for the pure rules: permissions, acceptance-criterion status and release readiness."""
import pytest

from tracker.permissions import ACTIONS, ANALYST, PM, QA, can
from tracker.status import FAILED, NO_TESTS, NOT_RUN, PASSED, VERIFIED, WAITING, criterion_status, readiness

# --- permissions ---------------------------------------------------------------------------------

def test_qa_cannot_delete_or_change_requirements():
    assert not can(QA, "requirement.delete")
    assert not can(QA, "requirement.write")


def test_qa_writes_and_runs_tests():
    assert can(QA, "test.write") and can(QA, "test.run")


def test_analyst_writes_requirements_but_does_not_run_tests():
    assert can(ANALYST, "requirement.write")
    assert not can(ANALYST, "test.run")


def test_pm_may_do_everything():
    assert all(can(PM, action) for action in ACTIONS)


def test_strangers_may_do_nothing():
    assert not any(can(None, action) for action in ACTIONS)


def test_unknown_action_is_a_bug():
    with pytest.raises(ValueError):
        can(PM, "requirement.destroy")


# --- acceptance criteria -------------------------------------------------------------------------

def test_criterion_no_step_checks_it_is_a_gap():
    assert criterion_status([]) == NO_TESTS


def test_criterion_any_failed_step_fails_it():
    assert criterion_status([PASSED, FAILED]) == FAILED


def test_criterion_all_steps_passed_verifies_it():
    assert criterion_status([PASSED, PASSED]) == VERIFIED


def test_criterion_step_not_run_waits():
    assert criterion_status([PASSED, NOT_RUN]) == WAITING


# --- release readiness ---------------------------------------------------------------------------

def test_ready_when_everything_is_verified_and_covered():
    assert readiness([("FR-01", "critical", VERIFIED, 0)]) == {"ready": True, "blockers": [], "warnings": []}


def test_critical_or_high_not_verified_blocks_release():
    r = readiness([("FR-01", "critical", FAILED, 0), ("FR-02", "high", WAITING, 0)])
    assert not r["ready"]
    assert r["blockers"] == ["FR-01 (critical): failed", "FR-02 (high): waiting for tests"]


def test_medium_or_low_not_verified_only_warns():
    r = readiness([("FR-03", "low", NO_TESTS, 0)])
    assert r["ready"] and r["warnings"] == ["FR-03 (low): no tests"]


def test_uncovered_criteria_warn():
    r = readiness([("FR-01", "high", VERIFIED, 2)])
    assert r["ready"] and r["warnings"] == ["FR-01: 2 acceptance criteria not covered"]


def test_empty_sprint_is_ready():
    assert readiness([])["ready"]


def test_uncovered_criteria_are_not_repeated_when_there_are_no_tests():
    assert readiness([("FR-05", "low", NO_TESTS, 1)])["warnings"] == ["FR-05 (low): no tests"]
