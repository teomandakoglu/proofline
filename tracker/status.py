"""Derived status: how step results become test, requirement and sprint status.

Nothing here is stored. Every status is computed from the step results when it is read,
so a result set by QA shows on the requirement and the sprint right away.

  test run      any step failed -> failed; all steps passed -> passed; otherwise not run
  requirement   any test failed -> failed; all tests passed -> verified;
                some tests not run -> waiting for tests; no tests at all -> no tests
"""
from collections.abc import Iterable

PASSED = "passed"
FAILED = "failed"
NOT_RUN = "not_run"

VERIFIED = "verified"
WAITING = "waiting"
NO_TESTS = "no_tests"

REQUIREMENT_STATUSES = (VERIFIED, FAILED, WAITING, NO_TESTS)

LABELS = {
    PASSED: "Passed",
    FAILED: "Failed",
    NOT_RUN: "Not run",
    VERIFIED: "Verified",
    WAITING: "Waiting for tests",
    NO_TESTS: "No tests",
}


def run_status(step_results: Iterable[str | None]) -> str:
    """Result of one test run. A step that was not run is None."""
    results = list(step_results)
    if FAILED in results:
        return FAILED
    if results and all(r == PASSED for r in results):
        return PASSED
    return NOT_RUN


def requirement_status(test_results: Iterable[str]) -> str:
    """Status of a requirement from the latest result of each linked test."""
    results = list(test_results)
    if not results:
        return NO_TESTS
    if FAILED in results:
        return FAILED
    if all(r == PASSED for r in results):
        return VERIFIED
    return WAITING


def sprint_summary(requirement_statuses: Iterable[str]) -> dict:
    statuses = list(requirement_statuses)
    counts = {status: statuses.count(status) for status in REQUIREMENT_STATUSES}
    total = len(statuses)
    progress = round(100 * counts[VERIFIED] / total) if total else 0
    return {"total": total, "counts": counts, "progress": progress}


# --- acceptance criteria ---------------------------------------------------------------------

def criterion_status(step_results: Iterable[str]) -> str:
    """Status of one acceptance criterion from the latest result of every step that checks it.

    Same rule as a requirement, one level deeper: no step checks it -> no tests (a coverage gap);
    any failed -> failed; all passed -> verified; otherwise waiting.
    """
    return requirement_status(step_results)


# --- release readiness -----------------------------------------------------------------------

BLOCKING_PRIORITIES = ("critical", "high")


def readiness(requirements: Iterable[tuple[str, str, str, int]]) -> dict:
    """Can a sprint be released? One tuple per requirement: (code, priority, status, uncovered criteria).

    blockers: a critical or high requirement that is not verified.
    warnings: a medium or low requirement that is not verified, or any criterion no step checks
              (not repeated for a requirement that has no tests at all: that is already said).
    """
    blockers, warnings = [], []
    for code, priority, status, uncovered in requirements:
        if status != VERIFIED:
            text = f"{code} ({priority}): {LABELS[status].lower()}"
            (blockers if priority in BLOCKING_PRIORITIES else warnings).append(text)
        if uncovered and status != NO_TESTS:
            warnings.append(f"{code}: {uncovered} acceptance criteri{'on' if uncovered == 1 else 'a'} not covered")
    return {"ready": not blockers, "blockers": blockers, "warnings": warnings}
