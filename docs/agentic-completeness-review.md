# Phase 3 completeness review

**Resolution:** All five findings below were subsequently fixed. The final verification passed with 67 backend tests, including PostgreSQL, concurrent requests and real SHAP, and 27 frontend tests. See `agentic-fixes-verification.md` for current results. The remainder of this document records the original review.

## Assessment

The core Phase 3 implementation exists and its normal regression tests pass. It is not fully complete against the supplied acceptance criteria. The earlier completion report missed the failure-path issues documented here.

This review inspected the current backend agents, execution framework, orchestration service, endpoints, schemas, frontend pages and tests. Three isolated diagnostic tests reproduced four defects. No application code or development-database records were changed during this review.

## Confirmed findings

| Priority | Finding | Evidence and required correction |
| --- | --- | --- |
| High | Prediction may run after the Model Evaluation Agent fails | `backend/app/services/agents.py`, around line 485, blocks missing evaluation records and `GATE_FAILED`, but does not require the evaluation execution to be `COMPLETED`. An injected evaluation timeout with an existing evaluation caused the prediction function to be called. Require a successful evaluation-agent execution before inference and retain partial results if that prerequisite fails. |
| Medium | An inactive specialist aborts the remaining orchestration | Individual execution raises 409 for an inactive definition before its normal failure persistence path. Orchestration catches this as a whole-run failure. A diagnostic with inactive Model Evaluation reproduced `FAILED`, and the remaining agents did not run. Record an explicit skipped/unavailable agent step and continue independent agents and review prioritisation. |
| Medium | Failed-run history displays incorrect step counts | The whole-run error handler replaces the summary with error information and omits persisted steps. Frontend history counts only `summary.steps`. The diagnostic confirmed persisted steps in details while history had an empty step summary. Derive counts from persisted steps or preserve step summaries in failure paths. |
| Medium | Single-observation Trend Shift output omits freshness | The insufficient-history branch returns before calculating age and freshness. A single observation from 2020 with a configured 30-day freshness rule had no freshness metadata. Calculate freshness independently of whether enough observations exist to calculate a trend. |
| Low | Orchestration history omits the requested visible Run ID | The table shows patient, time, status, counts and a details link, but no Run ID column. Add a readable run identifier to satisfy the requested history interface. |

The first four are reproduced defects. The Run ID omission was confirmed by inspecting the rendered table implementation.

## Working components

- Six deterministic specialist agents and persisted definitions.
- JWT, role restrictions and patient-assignment checks.
- Individual execution, saved outputs and evidence retrieval.
- Caller/patient/agent-scoped idempotency and changed-evidence replay rejection.
- Retryable failed executions, attempt numbers and replay protection for a retry.
- Ordered orchestration and partial handling of tested TrustGuard/feature-preparation failures.
- Explicit missing-model and unavailable-explanation outputs.
- Agent dashboard, execution form/detail, orchestration start/detail and history pages.
- Human-review flags and orchestration-to-review handoff.
- Existing Phase 1/2 regression coverage.

## Verification

Frontend verification passed with 26 tests, lint and a successful production build. The full backend regression suite passed with 52 tests, one optional PostgreSQL test skipped, and one AnyIO deprecation warning. These passing checks do not cover all failure cases, as the additional diagnostics demonstrated.

The isolated diagnostics in ignored `backend/tmp/audit_agent_gaps.py` confirmed the evaluation gate problem, inactive-agent/failure-history problems, and single-observation freshness omission. Their three passing diagnostic assertions mean the faults reproduced. They do not mean the faults are fixed.

## Remaining verification gaps

- The optional PostgreSQL test is not configured, and its current coverage is patient/laboratory persistence rather than the full agent workflow.
- Idempotency tests cover sequential replay. Concurrent duplicate requests and race behaviour have not been verified under load.
- The existing suite checks unavailable ML and individual model software paths. A full orchestration with a trained approved model and successfully available SHAP evidence is not covered end to end.
- Existing manual browser checks cover key workflows and roles, without exhaustive phone-width, keyboard and accessibility acceptance checks.

These are verification gaps, separate from the reproduced implementation defects.

## Operational limitation

Execution is synchronous, with no durable queue or recovery of RUNNING records after process termination. This is already documented and is an operational enhancement beyond the immediate defects above.

The next completion pass should fix the evaluation prerequisite first, then inactive-agent continuation, failed-history summaries, freshness output and the history identifier. Regression tests should assert the corrected behaviour rather than merely diagnose the present faults.
