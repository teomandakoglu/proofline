# Product: Proofline

A tracker for requirements, sprints and tests, for a small team (PM, business analyst, QA analyst).

- Projects with epics (priority), functional requirements with acceptance criteria (codes FR-01, FR-02 … per project).
- Test cases linked to requirements, with ordered steps; each step can name the acceptance criteria it checks.
- Sprints (planned, active, closed) holding requirements.
- Test runs: a result per step (passed / failed / not run) with actual result, evidence note and evidence files.
- Derived status: run → test case → requirement → sprint, and per acceptance criterion; shown live on the sprint board.
- Release readiness: critical and high requirements that are not verified block the sprint; closing anyway needs a reason.
- Traceability table: epic → requirement → test case → steps → result.
- Login with one role per project (PM, analyst, QA), enforced on every page and API call.
- Optional AI (Claude): priority suggestion, test drafts from acceptance criteria, sprint summary; a person accepts each one.
