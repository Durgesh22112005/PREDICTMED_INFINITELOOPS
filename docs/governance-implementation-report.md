# Clinical review, care coordination, audit and monitoring delivery

## 1. Audit findings

The [preimplementation audit](governance-implementation-audit.md) identified substantial existing backend workflows, a basic combined care page, and missing monitoring dashboards. The original governance migration already existed and was reused. No duplicate governance tables or alternative application were created.

## 2. Existing features verified

Review creation, evidence links, reviewer assignment, supported status transitions, notes and history; evidence-backed care-gap suggestions and deduplication; ownership, approval, scheduling and intervention completion; persisted audit records; data/model summaries and KS comparisons; orchestration-to-review integration. Regression tests also cover authentication, patient access, ingestion, TrustGuard, features, training, SHAP and agents.

## 3. Missing functionality implemented

- Review notes GET with bounded pagination.
- Explicit Care Manager review assignment, assignment removal, and creator/assignee access checks across details, queues, notes, evidence and history. Active patient access remains required.
- Accessible review/care-gap counts, overdue count, recent decisions, status filters and paginated queues. Patient-specific queues are also paginated; the patient selector loads successive patient pages.
- Readable laboratory, TrustGuard, feature, prediction availability and orchestration evidence, with full source JSON available on demand.
- Evidence-linked manual care-gap proposals and recorded-evidence suggestions, history display, owner/date visibility, completion notes and closure/reopening controls.
- Confirmation prompts for review decisions, care-gap/intervention decisions and completion/closure. Loading, empty, error and saved-change feedback.
- Dedicated data, model and audit monitoring screens using the existing API. Audit filters include action, entity, actor, correlation ID and date range, with pagination.
- Manual mapped-feature comparison form and persisted comparison history. Nonfinite values are excluded; changed reference contents or current values produce a new comparison identity. Reference column, file digest, sample sizes, time and limitations are recorded.
- Admin and Clinical Reviewer governance decisions, as explicitly confirmed by the user. Existing diagnosis, prediction and model-activation permissions remain separate workflows.
- Row locks serialize governance mutations on PostgreSQL. Pending actions prevent closing or completing a care gap; completed/closed gaps cannot accept further intervention decisions or completion.
- Consistent UTC serialization for governance evidence and monitoring, non-identifiable validation scopes in aggregate monitoring, meaningful-text validation, and unique accessible form field IDs with native required validation.

## 4. Backend files

Modified `app/api/v1/endpoints/review.py`, `monitoring.py`, `app/models/governance.py`, `app/schemas/governance.py`, `tests/test_governance_api.py`, `test_workflow_permissions.py`, `test_migrations.py`, and `test_postgres_integration.py`. Added `tests/test_governance_completion.py` and migration `alembic/versions/0012_review_coordination_assignment.py`. Paths are relative to `backend/`. Earlier uncommitted work was preserved.

## 5. Frontend files

Added `src/pages/MonitoringPage.jsx`, `WorkflowOverview.jsx`, `ReviewEvidence.jsx`, and `src/governance.test.jsx`. Extended `CareWorkflowPage.jsx`, `workflow.css`, `services/monitoringService.js`, `services/apiClient.js`, `app/App.jsx`, `components/common/Field.jsx`, and layout `Sidebar.jsx` / `Topbar.jsx`.

Routes: `/care-workflow`, `/monitoring/data`, `/monitoring/models`, `/monitoring/audit`.

## 6. Migration and preservation

Revision `0012_review_coordination` follows `0011_validation_scope` and adds nullable `review_cases.assigned_care_manager_id`, its user foreign key and index. Existing cases retain their creator and reviewer. Because older migrations create tables from current metadata, the new migration checks whether the column already exists on fresh installations.

Verified both fresh SQLite migration history with legacy data and the existing-schema migration branch on isolated PostgreSQL. Applied to the configured development PostgreSQL database. Before/after counts were identical: 4 users, 5 patients, 41 observations, 131 audit rows, 6 reviews, 9 review actions, 1 orchestration, 6 agent executions; care gaps, gap actions, interventions and drift events remained zero. Synthetic UI records were stored only in a separate QA database.

## 7. API endpoints

| Method | Path under `/api/v1` | Purpose |
| --- | --- | --- |
| POST / GET | `/review-cases` | Create / filter and paginate queue |
| GET | `/review-cases/{id}` | Case details |
| POST | `/review-cases/{id}/assign` | Reviewer and/or Care Manager ownership; explicit null removes ownership |
| PATCH | `/review-cases/{id}/status` | Recorded human status decision |
| POST / GET | `/review-cases/{id}/notes` | Add / retrieve notes |
| GET | `/review-cases/{id}/history`, `/evidence` | Trace history / source evidence |
| GET | `/care-workflow/summary` | Scoped counts, overdue work, recent decisions |
| POST / GET | `/care-gaps` | Create / filter and paginate gaps |
| POST | `/care-gaps/suggest` | Evidence-linked suggestions |
| GET / PATCH | `/care-gaps/{id}` | Details / ownership, scheduling and status |
| POST | `/care-gaps/{id}/approval` | Human approval or rejection |
| GET | `/care-gaps/{id}/history` | Gap and intervention action history |
| POST / GET | `/care-gaps/{id}/interventions` | Propose / list actions |
| POST | `/care-gaps/{id}/interventions/{intervention_id}/decision` | Human decision |
| POST | `/care-gaps/{id}/interventions/{intervention_id}/complete` | Approved-action completion |
| GET | `/monitoring/audit-logs` | Filtered, paginated administrative audit |
| GET | `/monitoring/data`, `/monitoring/models` | Persisted data / model summaries |
| POST | `/monitoring/drift-check` | Manual single-feature comparison |
| GET | `/monitoring/drift-events` | Paginated comparison history |

These extend the existing endpoints. There is no collection-wide PATCH `/care-gaps`; updates use the existing record-specific route.

## 8. Governance permission matrix

| Capability | Admin | Clinical Reviewer | Care Manager | Data Analyst |
| --- | --- | --- | --- | --- |
| Patient review/gap access | Global | Active patient assignment | Active patient assignment plus creator or case/gap owner | Denied |
| Create review / note | Yes | Assigned patients | Accessible cases / assigned patients | Denied |
| Assign review/gap owners | Yes | Assigned patients | Denied | Denied |
| Clinical review decision | Yes | Assigned patient; own or unassigned review | Denied | Denied |
| Gap/action approval or rejection | Yes | Assigned patients | Denied | Denied |
| Approved coordination / completion | Yes | Assigned patients | Accessible gaps | Denied |
| Aggregate data monitoring | Yes | Yes | Denied | Yes |
| Model monitoring / manual drift | Yes | Denied | Denied | Yes |
| Audit history | Yes | Denied | Denied | Denied |

Agents never approve or reject reviews. Human review remains required. Access checks are enforced by the API, including direct requests that bypass navigation.

## 9. Test results

- Complete backend regression: **71 passed**, including five dedicated PostgreSQL checks; no skipped tests with `PREDICTMED_PG_TEST_URL` configured.
- Frontend: **35 passed** across four suites. ESLint and production Vite build passed.
- Final governance-only recheck after the timestamp serialization change: **9 passed**.
- One existing Starlette/AnyIO deprecation warning remains.

Backend tests use isolated SQLite fixtures or a generated schema in the dedicated PostgreSQL database ending in `_test`. Migration tests preserve seeded legacy records. No test cleanup targets development data.

## 10. Start commands

From the repository root, in separate PowerShell terminals:

```powershell
Set-Location 'D:\PredictMed(InfiniteLoops)\backend'
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

```powershell
Set-Location 'D:\PredictMed(InfiniteLoops)\frontend'
npm run dev -- --host 127.0.0.1 --port 5174 --strictPort
```

The backend uses the existing `.env` PostgreSQL configuration. Frontend: `http://127.0.0.1:5174`; health: `http://127.0.0.1:8000/api/v1/health`.

## 11. Manual UI verification

Used isolated synthetic accounts and records, with QA API on 8013 and frontend on 5178. Verified Admin sign-in, case creation, confirmation dialog, review start and approval, approved-review care-gap proposal, gap approval, ownership assignment and action approval. As Care Manager, verified assigned queues, absence of clinical approval controls, scheduling, coordination start, proposal, approved-action completion and coordination completion. Expanded history showed creator, approving Admin, completing Care Manager, notes and timestamps. As Clinical Reviewer, opened evidence and persisted a note. As Analyst, verified monitoring navigation, aggregate data and direct patient-workflow denial.

Data monitoring displayed actual stored observation/feature counts and unconfigured required-analyte state. Model monitoring displayed no-model and unavailable-calibration states. A real QA KS comparison used 6 reference and 5 current values, returned statistic `0.3333333333333333`, p-value `0.8181818181818182`, and persisted `NO_DISTRIBUTION_SHIFT_DETECTED`. Audit action filtering displayed the recorded Admin decision and correlation ID. At 390×844, the page did not overflow horizontally; the wide comparison table scrolled within its container. The temporary viewport was reset.

The manual form-label failure was fixed and retested through successful action proposal and completion. Readable evidence and saved completion notes were rechecked after presentation changes. QA accounts were disabled, sessions revoked and isolated services stopped after verification. The dedicated PostgreSQL test instance was stopped. The normal API health returned `ok` and the normal frontend returned HTTP 200 after restart.

## 12. Remaining limitations

- This implements software workflows; synthetic tests do not establish clinical effectiveness, model validity or real-world outcomes.
- Monitoring reads persisted records. Missing outcome/calibration/subgroup data stays unavailable. Required-analyte and freshness rules depend on configured settings.
- Drift is a manual single-feature KS comparison with at least five finite observations per group. Small samples limit power; repeated comparisons are not multiplicity-adjusted. Distribution shift does not establish model degradation. Continuous production monitoring is not implemented or claimed.
- Audit logs are conventional database records, not a tamper-proof ledger.
- Orchestration remains synchronous, without durable queue/process-crash recovery. This existing operational limitation is unchanged.
- Overview aggregation and the full patient selector are intended for the current project scale; large deployments should add database aggregation and searchable patient selection.
- Intervention owner and due date follow the linked care gap. There is no independent per-intervention assignment/calendar or automatic outreach.
- Reviewer/actor IDs remain available as stable history identifiers; staff qualifications are managed outside the application.
