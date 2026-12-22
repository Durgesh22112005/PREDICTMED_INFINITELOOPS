# Phase 3 fixes and verification

All five findings in `agentic-completeness-review.md` have been addressed and tested. This report supersedes that review's outstanding-finding status.

## Corrections

| Finding | Implemented behaviour | Verification |
| --- | --- | --- |
| Prediction attempted after evaluation failure | Inference requires a `COMPLETED` Model Evaluation Agent, a stored evaluation, successful quality/feature preparation and successful feature selection. Failed, skipped, unavailable or gate-failed prerequisites block inference. | A fault-injection test with a stored model/evaluation confirms the prediction function is never called after an evaluation timeout. |
| Inactive specialist aborts orchestration | An inactive specialist produces a persisted `SKIPPED` execution with a human-review flag and explanation. Other specialists continue; the run is `PARTIAL`. Direct individual execution of an inactive specialist still returns 409. | Parameterised tests disable each of the six specialists separately and confirm nine ordered steps and six persisted executions. Browser testing confirms continuation with inactive Model Evaluation. |
| Failed history loses step counts | Failure summaries preserve saved steps. History and detail responses derive step summaries from persisted rows, including legacy failed runs with no summary steps. Limited completions and gate failures are included in the appropriate displayed counts. | Backend tests inject an outer failure and verify a legacy empty summary. Frontend and browser checks verify completed/skipped/failed counts. |
| Freshness omitted for a single observation | Observation age and configured freshness are calculated before history/unit sufficiency checks. An observation can be `STALE` while the trend remains `INSUFFICIENT_HISTORY`. | Fresh/stale single-observation tests pass, and browser execution details display the stale metadata. |
| Run ID absent from history | History displays each persisted Run ID alongside the patient and outcome. Tables scroll within their panel on narrow screens, and status labels stay readable. | Frontend tests verify the identifier and counts. Browser checks verify desktop and 390-pixel layouts without horizontal page overflow. |

No database migration was required. Existing records and tables remain in use.

## Final automated results

- **67 backend tests passed, with no skipped tests.**
- **27 frontend tests passed.**
- Frontend lint passed.
- Frontend production build passed.
- `git diff --check` reported no whitespace errors.
- One backend AnyIO deprecation warning remains. It did not fail the checks.

The backend run included SQLite-isolated regression tests and four PostgreSQL integration tests. All data was synthetic.

## Verification gaps closed

### Actual PostgreSQL workflow

The development application's PostgreSQL role cannot create databases. A separate test PostgreSQL 19 instance was therefore started using the already installed binaries, its own ignored temporary data directory, localhost port 55432 and a dedicated `predictmed_phase3_test` database. The development PostgreSQL database was not used for tests or altered by test setup.

PostgreSQL checks exercised authenticated agent execution, evidence, history, orchestration, step persistence and idempotent replay. The fixture created a unique temporary schema for each test session and removed that schema afterward.

### Concurrent duplicate requests

Four independent database sessions submitted the same orchestration key simultaneously. All returned the same run ID. Exactly one orchestration and six specialist executions were persisted. Four simultaneous individual-agent requests also returned one execution ID and persisted one individual execution. These checks used real PostgreSQL uniqueness and transactions.

This covers duplicate-request concurrency in the execution services. It is not a throughput or production load benchmark.

### Trained model and real SHAP

Tests trained an actual Logistic Regression model from the documented synthetic software CSV, approved it through the clinical-review API in the isolated database, executed the full orchestration, and asserted successful prediction and `AVAILABLE` SHAP contributions with source observation references. This passed on both SQLite and PostgreSQL.

The test does not mock SHAP, fabricate contributions or establish clinical model validity.

## Browser checks

A separate synthetic UI database and API/frontend on ports 8012/5177 were used. Checks covered failed-run history with saved legacy steps, visible identifiers, inactive-agent continuation, freshness in single-observation results and the current agent dashboard. At width 390, the history table scrolls inside its card without horizontal overflow of the page. The temporary viewport was reset.

Browser fixtures intentionally included a labelled synthetic legacy failed run. No such fixture was written into the shared development database.

## Files changed in this correction pass

- `backend/app/services/agents.py`
- `backend/app/api/v1/endpoints/agents.py`
- `backend/tests/test_agent_acceptance.py` — new failure-path and actual ML/SHAP acceptance coverage
- `backend/tests/test_postgres_integration.py` — PostgreSQL workflow, concurrency and actual ML/SHAP coverage
- `frontend/src/pages/agents/AgentWorkspaces.jsx`
- `frontend/src/pages/agents/agents.css`
- `frontend/src/agents.test.jsx`
- Documentation updated to reflect resolution and current verification.

Existing uncommitted work from earlier tasks was preserved.

## Remaining operational limits

Execution remains synchronous. Durable background jobs, automatic recovery after process termination and large-scale load benchmarking remain future operational work. These are separate from the five corrected Phase 3 findings. Synthetic software validation does not establish clinical validity, and this pass is not an exhaustive accessibility or cross-browser audit.

The isolated test cluster and UI services are stopped after verification. Repeating PostgreSQL tests requires starting a dedicated test instance and setting `PREDICTMED_PG_TEST_URL` to its `_test` database before running `python -m pytest -q`. Test database configuration is not written into the application's development `.env`.
