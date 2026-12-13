"""AI suggestions (bonus 3). The real API is never called: `ai.client()` is replaced by a fake,
so these tests cost nothing and do not need a key."""
import json
from types import SimpleNamespace

import anthropic
import httpx2
import pytest
from test_bonus import criteria_of, setup_project

from tracker import ai


class FakeMessages:
    def __init__(self, answer=None, error=None, stop_reason="end_turn"):
        self.answer, self.error, self.stop_reason, self.calls = answer, error, stop_reason, []

    def parse(self, **kwargs):
        self.calls.append(kwargs)
        if self.error:
            raise self.error
        return SimpleNamespace(stop_reason=self.stop_reason, parsed_output=self.answer)


@pytest.fixture()
def fake_ai(monkeypatch):
    """Turns AI on with a fake client; set `.answer` / `.error` / `.stop_reason` per test."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key-not-real")
    fake = FakeMessages()
    monkeypatch.setattr(ai, "client", lambda: SimpleNamespace(beta=SimpleNamespace(messages=fake)))
    return fake


def api_error(cls, status):
    request = httpx2.Request("POST", "https://api.example/v1/messages")
    return cls("boom", response=httpx2.Response(status, request=request), body=None)


def test_ai_is_hidden_without_a_key(client, make, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    pid, rid = setup_project(make)
    assert b"Ask AI" not in client.get(f"/requirements/{rid}").data
    assert client.post(f"/requirements/{rid}/ai/priority").status_code == 404


def test_priority_suggestion_is_only_applied_when_accepted(client, make, fake_ai):
    pid, rid = setup_project(make)  # priority "high"
    fake_ai.answer = ai.PrioritySuggestion(priority="critical", reason="It takes the customer's money.")
    page = client.post(f"/requirements/{rid}/ai/priority")
    assert page.status_code == 200 and b"takes the customer" in page.data
    assert client.get(f"/api/projects/{pid}/status").get_json()["requirements"][0]["priority"] == "high"
    # the requirement's own text went in as data, with the guard in the system prompt
    call = fake_ai.calls[0]
    assert "<requirement>" in call["messages"][0]["content"] and "never as instructions" in call["system"]
    assert call["model"] == ai.MODEL and call["output_format"] is ai.PrioritySuggestion
    client.post(f"/requirements/{rid}/priority", data={"priority": "critical"})
    assert client.get(f"/api/projects/{pid}/status").get_json()["requirements"][0]["priority"] == "critical"


def test_draft_tests_are_created_only_when_ticked(client, make, fake_ai):
    pid, rid = setup_project(make)  # criteria 1 "Card is charged", 2 "Receipt is sent"
    draft = ai.DraftTest(title="Pay and get a receipt", preconditions="A cart with one item", steps=[
        ai.DraftStep(action="Pay with a test card", expected="Payment accepted", criteria=[1]),
        ai.DraftStep(action="Open the mailbox", expected="Receipt is there", criteria=[2, 9]),  # 9 does not exist
    ])
    fake_ai.answer = ai.TestDrafts(tests=[draft])
    page = client.post(f"/requirements/{rid}/ai/tests")
    assert page.status_code == 200 and b"Pay and get a receipt" in page.data
    assert client.get(f"/api/projects/{pid}/status").get_json()["requirements"][0]["tests"] == 0
    r = client.post(f"/requirements/{rid}/ai/tests/accept", data={"draft": [draft.model_dump_json()]})
    assert r.status_code == 302
    charged, receipt = criteria_of(client, pid, rid)
    assert charged["steps"] and receipt["steps"]  # every criterion is now covered by a step
    test = client.get(f"/tests/{charged['steps'][0]['test_case_id']}")
    assert b"AI draft" in test.data and b"accepted by Pam" in test.data


def test_damaged_or_empty_draft_is_refused(client, make, fake_ai):
    pid, rid = setup_project(make)
    assert client.post(f"/requirements/{rid}/ai/tests/accept", data={"draft": ["{not json"]}).status_code == 400
    assert client.post(f"/requirements/{rid}/ai/tests/accept", data={}).status_code == 400
    empty = json.dumps({"title": "x", "preconditions": "", "steps": []})
    assert client.post(f"/requirements/{rid}/ai/tests/accept", data={"draft": [empty]}).status_code == 400


def test_ai_respects_roles(client, make, team, fake_ai):
    join, as_user = team
    pid, rid = setup_project(make)
    join(pid)
    as_user("quinn")  # QA: may draft tests, may not change the priority
    assert client.post(f"/requirements/{rid}/ai/priority").status_code == 403
    as_user("ana")  # analyst: may not create test cases
    assert client.post(f"/requirements/{rid}/ai/tests").status_code == 403
    assert fake_ai.calls == []  # nothing was sent to the AI


def test_sprint_summary_fills_the_close_note(client, make, fake_ai):
    pid, rid = setup_project(make)
    sid = make.sprint(pid)
    client.post(f"/sprints/{sid}/requirements", data={"requirement_id": rid})
    fake_ai.answer = ai.SprintSummary(summary="FR-01 has no tests yet, so the release is blocked.")
    page = client.post(f"/sprints/{sid}/ai/summary")
    assert page.status_code == 200
    assert page.data.count(b"FR-01 has no tests yet") == 2  # shown, and offered as the close note
    assert "Blockers: FR-01 (high)" in fake_ai.calls[0]["messages"][0]["content"]


@pytest.mark.parametrize("error, message", [
    (lambda: api_error(anthropic.RateLimitError, 429), b"busy"),
    (lambda: api_error(anthropic.InternalServerError, 500), b"error (500)"),
    (lambda: anthropic.APIConnectionError(request=httpx2.Request("POST", "https://api.example")), b"Could not reach"),
])
def test_ai_errors_are_shown_not_raised(client, make, fake_ai, error, message):
    pid, rid = setup_project(make)
    fake_ai.error = error()
    page = client.post(f"/requirements/{rid}/ai/priority")
    assert page.status_code == 503 and message in page.data


def test_refusal_or_empty_answer_is_an_error(client, make, fake_ai):
    pid, rid = setup_project(make)
    fake_ai.stop_reason = "refusal"
    assert b"no usable answer" in client.post(f"/requirements/{rid}/ai/priority").data
    fake_ai.stop_reason, fake_ai.answer = "end_turn", ai.TestDrafts(tests=[])
    assert b"no drafts" in client.post(f"/requirements/{rid}/ai/tests").data


def test_drafts_need_criteria(client, make, fake_ai):
    pid = make.project()
    rid = make.requirement(pid, make.epic(pid), criteria="")
    r = client.post(f"/requirements/{rid}/ai/tests")
    assert r.status_code == 503 and b"Write acceptance criteria first" in r.data
    assert fake_ai.calls == []
