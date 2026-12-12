"""The core rules from the briefing: how step results become test, requirement and sprint status."""
from tracker.status import (
    FAILED,
    NO_TESTS,
    NOT_RUN,
    PASSED,
    VERIFIED,
    WAITING,
    requirement_status,
    run_status,
    sprint_summary,
)

# --- a test run: step results -> test result ---------------------------------

def test_any_failed_step_fails_the_test():
    assert run_status(["passed", "failed", "passed"]) == FAILED


def test_all_steps_passed_passes_the_test():
    assert run_status(["passed", "passed"]) == PASSED


def test_a_failed_step_wins_over_steps_that_did_not_run():
    assert run_status(["failed", None]) == FAILED


def test_steps_that_did_not_run_leave_the_test_not_run():
    assert run_status(["passed", None]) == NOT_RUN


def test_a_test_without_steps_has_not_run():
    assert run_status([]) == NOT_RUN


# --- a requirement: test results -> requirement status ------------------------

def test_all_tests_passed_verifies_the_requirement():
    assert requirement_status([PASSED, PASSED]) == VERIFIED


def test_any_failed_test_fails_the_requirement():
    assert requirement_status([PASSED, FAILED]) == FAILED


def test_failed_wins_over_tests_that_have_not_run():
    assert requirement_status([FAILED, NOT_RUN]) == FAILED


def test_tests_that_have_not_run_leave_the_requirement_waiting():
    assert requirement_status([PASSED, NOT_RUN]) == WAITING


def test_a_requirement_without_tests_says_so():
    assert requirement_status([]) == NO_TESTS


# --- a sprint: requirement statuses -> counts and progress --------------------

def test_sprint_summary_counts_each_status_and_progress():
    summary = sprint_summary([VERIFIED, VERIFIED, FAILED, WAITING])
    assert summary["total"] == 4
    assert summary["counts"][VERIFIED] == 2
    assert summary["counts"][FAILED] == 1
    assert summary["counts"][WAITING] == 1
    assert summary["counts"][NO_TESTS] == 0
    assert summary["progress"] == 50


def test_empty_sprint_has_zero_progress():
    assert sprint_summary([])["progress"] == 0
