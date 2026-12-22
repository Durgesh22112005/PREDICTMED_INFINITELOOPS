# Phase 4 completeness review

Update: the findings below are historical and have code fixes with regression coverage. See [fix verification](governance-fixes-verification.md) for 87 backend / 40 frontend test results and the pending repeated manual browser check.

**Verdict: the main workflows exist, but Phase 4 should not yet be called fully complete.** This deeper audit supersedes the earlier completion assessment. No application code or development records were changed during this review.

## Confirmed backend defects

### 1. Review-dependent coordination can lose its review dependency — high priority

`backend/app/api/v1/endpoints/review.py:400` validates an evidence reference and checks approval only when the separately supplied `review_case_id` is present. A caller can submit `evidence_type=review_case` and the case's ID as `evidence_ref`, while omitting `review_case_id`. This saves a gap with no linked review dependency.

An isolated API probe reproduced: review remains PENDING → gap created with review evidence and null `review_case_id` → Admin approves the gap → Care Manager starts coordination successfully. The gap approval still occurs; the separate linked-review approval safeguard is bypassed. The manual evidence form can submit this shape.

Required correction: resolve review dependencies from evidence, validate consistency when both identifiers are supplied, and enforce approval/current review status through one canonical relationship. Preserve the intended ability to suggest pending-review work without treating that suggestion as permission to perform dependent follow-up.

### 2. A nullable update can persist an invalid care gap — high priority

`backend/app/schemas/governance.py:107` permits `recommended_actions: null`. The update handler accepts this value and commits it. The read schema requires a list.

An isolated probe reproduced a response-validation exception after PATCH and another on the subsequent GET. The invalid JSON null is therefore persisted, and reading the record fails. This needs request validation before commit and regression coverage for explicitly null values versus omitted fields.

### 3. Review evidence references do not enforce case ownership — medium priority

`_evidence_belongs_to_patient` verifies patient ownership, but does not enforce the review case's Care Manager creator/assignee scope. An isolated probe confirmed that a Care Manager denied GET access to another Care Manager's case can still create their own care gap referencing that case, provided both have patient access and the ID is supplied.

This does not demonstrate disclosure of the case's notes or evidence. It demonstrates inconsistent authorization between reading a case and using it as workflow evidence. Apply a consistent case-access policy to submitted evidence and explicit review links.

## Frontend completion gaps found in source review

### 4. Previous records/evidence can remain visible after selection changes

`frontend/src/pages/CareWorkflowPage.jsx:108` retains old cases/gaps until a replacement request succeeds. Changing patients clears selected evidence but not the old lists. Selecting another case does not immediately clear the old evidence/history. Failed or overlapping requests can leave stale records under a new selection. Add selection-scoped request cancellation/identity checks, clear stale content before loading, and prevent decisions until the matching evidence has loaded.

This finding is based on state/update-path inspection; a fresh delayed-response browser reproduction was not performed in this audit.

### 5. Care-gap queue navigation drops the target record ID

`frontend/src/pages/WorkflowOverview.jsx:29` passes the care gap's patient ID but an empty case ID to `onOpen`. The parent resets gap pagination to page one. Selecting an older gap from the global queue therefore does not reliably reveal the chosen gap if it lies beyond the patient's first 20 gaps. Carry a distinct gap selection and retrieve/focus that record.

### 6. The required care-gap evidence viewer is incomplete

Care-gap cards display evidence type and UUID at `frontend/src/pages/CareWorkflowPage.jsx:244`, but do not open the referenced observation, validation run, prediction or orchestration. The review evidence viewer exists separately. Add an authorized source-details action for a selected care gap rather than requiring users to copy identifiers and find records elsewhere.

Additional smaller UI omissions: the case header lacks a visible stable case reference; the reviewer assignment selector cannot clear an assignment despite API support; the backend permits Admin reviewer assignment while the care-team selector only returns Care Manager/Clinical Reviewer accounts. These are smaller than the workflow and validation defects above.

## Verification and coverage

- Existing frontend suite: **35 passed**; ESLint and production build passed again.
- Three disposable isolated backend probes reproduced findings 1–3. Their passing result means the suspected defects were reproduced, not that the behavior is correct.
- Complete backend regression: **71 passed**, including the dedicated PostgreSQL checks, with no skipped tests. One existing Starlette/AnyIO deprecation warning remains. The separate PostgreSQL test instance was stopped after verification.
- Existing governance tests cover the main successful workflow and several permission/approval failures. They do not currently exercise the confirmed malformed-link/null-update cases. Explicit review/gap/intervention rejection branches also lack direct governance tests, and the existing concurrent PostgreSQL test covers agent execution rather than simultaneous governance decisions or drift submissions.
- Previous manual UI verification is documented in the implementation report. This audit reviewed UI source and reran automated UI tests; it did not repeat every earlier manual role session.

## Implemented areas and intentional limitations

Review queues, notes/history, human decisions, care-gap suggestions/ownership/scheduling, intervention approvals/completion, Admin audit filtering, data/model dashboards and manual drift comparison are implemented. Authentication and route/role boundaries have regression coverage. PostgreSQL migration preservation is covered.

Manual single-feature drift monitoring, missing clinical outcome/calibration data, conventional audit logs and synchronous orchestration are disclosed limitations. Continuous production monitoring, independent intervention calendars and automated outreach are not new Phase 4 requirements and should not be presented as missing mandatory features.

Resolve the high-priority backend defects and the required UI gaps, add negative-path tests, then repeat the affected workflow and role checks before claiming full completion.
