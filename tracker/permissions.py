"""Who may do what in a project. One role per person per project (bonus: roles and permissions).

  pm        Manager / PM: the project, epics, sprints, members - and everything else
  analyst   Business analyst: requirements and their acceptance criteria
  qa        QA analyst: test cases, steps and test runs. Cannot delete or change requirements.

Every route asks `can(role, action)`; a member without the right gets 403, in the API too.
"""
PM, ANALYST, QA = "pm", "analyst", "qa"
ROLES = (PM, ANALYST, QA)
ROLE_LABELS = {PM: "Manager / PM", ANALYST: "Business analyst", QA: "QA analyst"}

_RULES = {
    "view": {PM, ANALYST, QA},
    "project.edit": {PM},
    "project.members": {PM},
    "epic.write": {PM},
    "sprint.write": {PM},
    "requirement.write": {PM, ANALYST},
    "requirement.delete": {PM, ANALYST},
    "test.write": {PM, QA},
    "test.run": {PM, QA},
    "ai.use": {PM, ANALYST, QA},
}
ACTIONS = tuple(_RULES)


def can(role: str | None, action: str) -> bool:
    if action not in _RULES:
        raise ValueError(f"unknown action: {action}")
    return role in _RULES[action]
