# PredictMed backend

## Clinical review and monitoring delivery

The completeness fixes and latest verification are recorded in [governance-fixes-verification.md](../docs/governance-fixes-verification.md): 87 backend and 40 frontend tests passed. The repeat manual browser check is complete; all four roles and the full review/follow-up workflow passed. See [the final UI verification report](../docs/governance-final-ui-verification.md). Care-gap source details are available through `GET /api/v1/care-gaps/{id}/evidence` with patient, gap and source-case access checks.

The integrated governance implementation and verification report is in [docs/governance-implementation-report.md](../docs/governance-implementation-report.md). The UI provides review/care-gap queues, evidence and history, plus `/monitoring/data`, `/monitoring/models` and Admin-only `/monitoring/audit`. Admin and Clinical Reviewer can record governance decisions, as confirmed for this implementation. Care Manager review access requires both active patient access and case creator/owner scope.

Migration `0012_review_coordination` adds explicit Care Manager case ownership without changing existing records. It is applied to the configured PostgreSQL database; existing row counts were preserved. Verification passed 71 backend tests (including five PostgreSQL checks), 35 frontend tests, lint and production build. See the report for manual UI checks and operational limitations.


## Agentic Intelligence implementation

The existing six deterministic specialist agents now have a React interface under **Agentic Intelligence**. The implementation audit is in `../docs/agentic-implementation-audit.md`, and the completion details are in `../docs/agentic-implementation-report.md`.

The six agents are Data Quality, Trend Shift, Feature Selection, Model Evaluation, Explanation and Review Prioritization. They reuse TrustGuard, source observations, feature version 1.1, the explicitly approved model, stored evaluations and SHAP availability checks. They do not call an LLM. Unresolved quarantine is excluded from trends and engineered features. Missing history, mixed units and configured freshness are reported without inventing clinical thresholds.

Users with ADMIN, CLINICAL_REVIEWER or CARE_MANAGER roles can access assigned patient workflows, with Admin retaining its existing global patient access. DATA_ANALYST cannot access agent patient workflows. Only CLINICAL_REVIEWER can request a new prediction, including during orchestration. Every agent result and orchestration response carries `human_review_required: true`; the existing review decision endpoints remain separate.

The existing routes are extended without duplication.

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/api/v1/agents` | Register/retrieve the six definitions |
| GET | `/api/v1/agents/{agent_code}` | Retrieve one definition |
| POST | `/api/v1/agents/{agent_code}/execute` | Persist an individual execution |
| GET | `/api/v1/agents/{agent_code}/history` | Retrieve patient-scoped history with `offset` and `limit` |
| GET | `/api/v1/agent-executions/{execution_id}` | Retrieve status, inputs, result, errors and attempt metadata |
| GET | `/api/v1/agent-executions/{execution_id}/evidence` | Retrieve supporting record references |
| POST | `/api/v1/agent-executions/{execution_id}/retry` | Retry a failed retryable execution once per caller and previous attempt |
| POST | `/api/v1/orchestrations` | Execute the ordered workflow |
| GET | `/api/v1/orchestrations` | Retrieve patient-scoped run history with `offset` and `limit` |
| GET | `/api/v1/orchestrations/{run_id}` | Retrieve ordered steps, status and review suggestion |
| GET | `/api/v1/orchestrations/{run_id}/evidence` | Retrieve evidence from the run's agents |

Execution requests accept `patient_id` and optional `idempotency_key`. Individual execution also accepts optional `validation_run_id` and `prediction_id`. Keys are scoped to caller, role, patient and operation. Reusing a key for the same request returns the saved record; changing explicit evidence references under that key returns 409. Use a fresh key to request a fresh analysis after source data changes. Requests without a key create a new run. Historical keys and records are retained.

Orchestration prepares TrustGuard and features, then executes the six specialists in order. A new prediction is attempted only for a Clinical Reviewer with the approved compatible model, usable features and an eligible stored evaluation. Missing ML prerequisites produce skipped/unavailable results while the workflow continues. Actual preparation or agent errors retain independent outputs and produce `PARTIAL`; unrecoverable orchestration errors produce `FAILED`. `COMPLETED` means the workflow finished, and individual steps can still be unavailable. Existing statuses such as `INSUFFICIENT_DATA`, `COMPLETED_WITH_LIMITATIONS` and `GATE_FAILED` remain explicit. Retryable failures use `FAILED` plus `retryable: true`.

The frontend provides an agent dashboard, patient/agent execution form, execution details, evidence and retry controls, orchestration start/detail views and paginated history. Execution links lead to their actual records. A run can be linked to a new human review case, without approving that case automatically.

Migration `0007_agentic_orchestration` already supplies the required persistence. These agent changes require no new migration and reuse existing JSON metadata and attempt fields. Existing migrations through `0011_validation_scope` still apply normally.

Execution is synchronous in the API process. The client retains its idempotency key when a request fails and polls a returned `RUNNING` record. There is no durable queue, automatic retry scheduling or recovery of runs abandoned by a killed process. Production workload isolation and worker recovery remain future operational work. SHAP and useful clinical predictions depend on actual model artifacts and suitable governed data. Synthetic software fixtures do not establish clinical validity.

Run the backend from this directory using the configured PostgreSQL environment.

```powershell
.\run-postgres.cmd
```

Run the frontend from `../frontend`.

```powershell
npm.cmd run dev -- --host 127.0.0.1 --port 5174
```

Isolated regression checks are `python -m pytest -q` in this directory, and `npm.cmd test`, `npm.cmd run lint` and `npm.cmd run build` in the frontend directory. The opt-in PostgreSQL test requires a dedicated `_test` database. Never point tests at the development database.

The latest agentic correction verification passed with 67 backend tests and no skips, 27 frontend tests, lint and the production build. It included an isolated PostgreSQL instance, concurrent duplicate requests and actual trained-model/SHAP orchestration. Manual UI checks used a separate synthetic database. The five findings from the completeness review are resolved; see `../docs/agentic-fixes-verification.md` for details.

FastAPI backend foundation for CKD deterioration intelligence. Phase 1 includes authentication and RBAC, patient records and history, laboratory observations, CSV ingestion with row-level results, database migrations, and audit events. Use synthetic patient data in development.

## Stack and prerequisites

- Python 3.11+
- FastAPI, SQLAlchemy 2.0, Alembic, Pydantic v2
- Argon2 password hashing, signed JWT access tokens
- Pandas CSV processing
- SQLite for the Docker-free local run; PostgreSQL with Psycopg 3 is supported

## Install and start locally

From `backend/` in PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Set `JWT_SECRET_KEY` in `.env` to a random secret of at least 32 characters. For example, generate one with:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Run the local launcher:

```powershell
.\run-local.cmd
```

It selects `predictmed.db` (SQLite), applies pending migrations, and starts Uvicorn at `http://127.0.0.1:8000`. Stop with Ctrl+C. Swagger is at `http://127.0.0.1:8000/docs`; ReDoc is at `/redoc`.

The launcher sets `DATABASE_URL` for its own process and does not overwrite `.env`. To bootstrap the first administrator in this SQLite database, use a second PowerShell window:

```powershell
$env:DATABASE_URL = "sqlite+pysqlite:///./predictmed.db"
.\.venv\Scripts\python.exe -m app.cli create-admin
```

Public registration creates a `CARE_MANAGER` account. Only an administrator can create users with privileged roles or change roles. The first administrator is created through the local CLI, not a public endpoint.

## PostgreSQL

For an installed PostgreSQL server, set `DATABASE_URL` in `.env` to the application database, for example `postgresql+psycopg://predictmed_dev:YOUR_PASSWORD@localhost:5432/predictmed_dev`. Keep the password in `.env`; do not commit that file. Docker is optional when PostgreSQL is already installed.

Start the PostgreSQL-backed API from PowerShell with:

```powershell
.\run-postgres.cmd
```

This checks that `.env` points to PostgreSQL, applies pending Alembic migrations, and starts Uvicorn at `http://127.0.0.1:8000`. Swagger is at `http://127.0.0.1:8000/docs`. `run-local.cmd` intentionally selects SQLite for a separate Docker-free demo database; use `run-postgres.cmd` for PostgreSQL.

To use the optional Docker Compose PostgreSQL service instead, start Docker Desktop, then run `docker compose up -d postgres` and configure `.env` with the matching database settings.

## Configuration

Settings are read from environment variables or `.env`: `DATABASE_URL`, `JWT_SECRET_KEY`, `JWT_ACCESS_TOKEN_MINUTES`, `MAX_CSV_UPLOAD_BYTES`, `APP_NAME`, `API_VERSION`, `ENVIRONMENT`, `LOG_LEVEL`, and comma-separated `CORS_ORIGINS`. JWT secrets shorter than 32 characters and example placeholders are rejected for authentication. Do not commit `.env` or real patient data.

## API routes

All routes are under `/api/v1`. Protected routes require `Authorization: Bearer <access_token>`.

| Method | Path | Access | Purpose |
| --- | --- | --- | --- |
| GET | `/health` | Public | Application status and version |
| GET | `/health/db` | Public | `SELECT 1` connectivity check |
| POST | `/auth/register` | Public | Register a `CARE_MANAGER` |
| POST | `/auth/login` | Public | Issue a JWT access token |
| GET | `/auth/me`, `/users/me` | Authenticated | Read current profile |
| PATCH | `/users/me` | Authenticated | Update own name or email |
| POST | `/auth/logout` | Authenticated | Revoke current token session |
| GET | `/users`, `/users/{id}` | ADMIN | List and retrieve accounts |
| POST | `/users` | ADMIN | Create account with selected role |
| PATCH | `/users/{id}/role` | ADMIN | Change role |
| PATCH | `/users/{id}/status` | ADMIN | Activate/deactivate; deactivation revokes sessions |
| POST | `/patients` | ADMIN, CLINICAL_REVIEWER, CARE_MANAGER | Create patient |
| GET | `/patients` | ADMIN, CLINICAL_REVIEWER, CARE_MANAGER | Search, filter, sort, paginate |
| GET | `/patients/search` | ADMIN, CLINICAL_REVIEWER, CARE_MANAGER | Exact patient-reference search |
| GET/PATCH | `/patients/{id}` | ADMIN, CLINICAL_REVIEWER, CARE_MANAGER | Retrieve/update patient |
| GET | `/patients/{id}/history` | ADMIN, CLINICAL_REVIEWER, CARE_MANAGER | Diagnoses and chronological labs |
| GET/POST/DELETE | `/patients/{id}/assignments[/{user_id}]` | ADMIN | Manage who can access a patient |
| POST | `/patients/{id}/diagnoses` | ADMIN, CLINICAL_REVIEWER | Add a sourced diagnosis |
| POST | `/lab-results` | ADMIN, CLINICAL_REVIEWER | Add one observation |
| GET | `/lab-results/{id}` | ADMIN, CLINICAL_REVIEWER, CARE_MANAGER | Retrieve one observation |
| GET | `/lab-results/patient/{id}` | ADMIN, CLINICAL_REVIEWER, CARE_MANAGER | Paginated patient lab history |
| POST | `/lab-results/ingest/csv` | ADMIN, CLINICAL_REVIEWER | Ingest CSV and retain row errors |
| GET | `/lab-results/ingestion-batches` | ADMIN, CLINICAL_REVIEWER | Paginated ingestion history |
| GET | `/lab-results/ingestion-batches/{id}` | ADMIN, CLINICAL_REVIEWER | Batch counts and validation errors |

`DATA_ANALYST` cannot use patient or laboratory CRUD routes. Registration ignores caller-supplied roles. No endpoint can grant administrator status; use the CLI to bootstrap the first administrator.

Patient-level access is also limited by explicit assignments. Administrators can list, create, and revoke assignments at `/api/v1/patients/{id}/assignments`; assignments can target clinical reviewers, care managers, and data analysts. Non-admin patient/lab access, TrustGuard, review, care-gap, agent, and orchestration requests are limited to assigned patients. A non-admin who creates a patient is assigned to it automatically. Analysts can run TrustGuard for assigned patients and read reports they created, but cannot use patient or lab CRUD routes.

## CSV format

Upload UTF-8 CSV with these required header names (case-insensitive):

```csv
patient_reference,test_name,test_value,unit,observed_at,source
SYN-001,eGFR,42.10,mL/min/1.73m2,2025-01-20T10:15:00Z,synthetic-source
```

Uploads are limited by `MAX_CSV_UPLOAD_BYTES` (5 MiB by default). Supported labs include eGFR, serum creatinine, BUN, UACR, potassium, sodium, bicarbonate, albumin, hemoglobin, phosphorus, calcium, and cystatin C. Units are checked per test; no unit conversion is performed. Original test name, value, unit, timestamp string, source, and batch/source references are retained. Invalid rows remain in the batch error report; they are not silently discarded.

## Database and migrations

Migration `0001_initial_schema` creates the original Week 1 tables. `0002_phase1_core` is additive and retains their rows while adding the `DATA_ANALYST` role check, auth version, user sessions, diagnoses, data sources, ingestion batches, and nullable lab provenance columns. `0003_backfill_lab_provenance` fills those provenance fields for old observations from their already-stored values.

```powershell
.\.venv\Scripts\python.exe -m alembic current
.\.venv\Scripts\python.exe -m alembic upgrade head
```

The Phase 1 tables are `users`, `user_sessions`, `patients`, `diagnoses`, `lab_results`, `data_sources`, `ingestion_batches`, and `audit_logs`.

## Phase 2: TrustGuard and intelligence

Phase 2 adds migration `0004_phase2` for TrustGuard, feature, dataset, model, and prediction history, and `0005_quarantine_correction` for correction provenance. Both are additive and retain stored observations.

All new routes are under `/api/v1` and require authentication:

| Method | Path | Purpose |
| --- | --- | --- |
| POST | `/trustguard/validate` | Run validation for all or one patient |
| GET | `/trustguard/runs`, `/trustguard/reports`, `/trustguard/issues`, `/trustguard/quarantine` | Validation history and quality reports |
| POST | `/trustguard/quarantine/{id}/correct`, `/revalidate` | Correct with provenance or re-check a quarantined observation |
| GET | `/intelligence/patients/{id}/timeline` | Chronological sourced laboratory timeline |
| POST | `/intelligence/patients/{id}/features` | Versioned descriptive feature generation |
| POST/GET | `/ml/datasets`, `/ml/datasets/import` | Dataset metadata, CSV mapping and import quality report |
| POST | `/ml/train` | Train Logistic Regression or Random Forest only from verified labels |
| GET | `/ml/models`, `/ml/evaluations` | Model and evaluation history |
| POST/GET | `/ml/predictions`, `/ml/predictions/{id}`, `/ml/predictions/{id}/explanation` | Prediction status, evidence, and explanation availability |

TrustGuard never deletes observations. Data-entry errors and possible duplicates are quarantined for review; statistical outlier flags are clinical-review warnings, not clinical abnormality thresholds. The documented data-quality score is `100 × (1 − unique rows with data-entry errors / rows checked)`; warnings do not lower it. Freshness age and required analytes are configurable with `DATA_FRESHNESS_DAYS` and `TRUSTGUARD_REQUIRED_LAB_TESTS`; when unset, those checks report `NOT_CONFIGURED`.

The `tests/fixtures/synthetic_demo_labs.csv` fixture contains 5 explicitly synthetic patient references, dated observations, and 2 intentionally invalid rows for isolated demonstration and tests. It is never seeded into the development database.

### Reproducible synthetic demonstration dataset

Run `python scripts/generate_synthetic_ckd_demo.py` from `backend/` to create a deterministic, explicitly synthetic demonstration pack under `data/synthetic_demo/`: 1,000 patients, 20,000 laboratory observations, and 1,000 ML rows. `patients.csv` and `lab_observations.csv` exercise patient creation and CSV ingestion; `ml_training.csv` exercises data loading and training plumbing only. Its outcome is simulator-generated, not a clinical label, and the pack cannot establish clinical model validity. The pack README documents the generator seed and file schemas.

Dataset imports require an explicit feature-to-column mapping, target-label column, documented label meaning and prediction horizon. Use a patient-group or time column to prevent leakage. Uploaded files are stored in `DATA_DIRECTORY/datasets` (default `backend/data/datasets`); model artifacts are stored under `DATA_DIRECTORY/models`. Keep real uploads pseudonymized and protect this directory like the database. Training and evaluation require verified labels; metrics are generated from the held-out test partition. Training results alone do not establish clinical validity.

Without a verified labeled deterioration dataset, training returns `DATASET_NOT_CONFIGURED`. Prediction records return `MODEL_NOT_TRAINED` with no probability or risk category, and explanations return `EXPLANATION_UNAVAILABLE`.

## Phase 3: Deterministic agents

Migration `0007_agentic_orchestration` adds agent definitions, individual execution records, ordered workflow steps, evidence links, orchestration runs, and human-review decisions. Six Python agents run locally without an LLM API: data quality, trend shift, feature selection, model evaluation, explanation, and review prioritization. They reuse Phase 2 TrustGuard, feature, model, prediction, and SHAP services.

The authenticated routes are:

- `GET /api/v1/agents` and `GET /api/v1/agents/{agent_code}` for agent definitions.
- `POST /api/v1/agents/{agent_code}/execute` for individual execution; optional idempotency keys prevent duplicate runs.
- `GET /api/v1/agents/{agent_code}/history`, `GET /api/v1/agent-executions/{id}`, and `/evidence` for trace history.
- `POST /api/v1/agent-executions/{id}/retry` for executions marked retryable.
- `POST /api/v1/orchestrations` to start the ordered workflow; `GET /api/v1/orchestrations`, `/{id}`, and `/{id}/evidence` retrieve its history and trace.

Orchestration continues through data and trend agents when no model exists, records the prediction step as skipped, and still requires human review. Priorities are workflow review suggestions, not diagnoses or treatment decisions.

## Phase 4: review, care coordination, audit, and monitoring

Migration `0008_phase4_governance` adds review cases and traceable action-history rows, evidence-backed care gaps, follow-up intervention records, drift comparison records, and correlation metadata on audit events. Migration `0009_patient_assignments` adds the patient-to-user grant table used by access checks. Both migrations are additive; they do not reset existing tables or delete existing rows.

### Human review

| Method | Path | Access | Purpose |
| --- | --- | --- | --- |
| POST/GET | `/api/v1/review-cases` | ADMIN, CLINICAL_REVIEWER, CARE_MANAGER | Create a human review case and browse the authorized queue |
| GET | `/api/v1/review-cases/{id}` | Authorized case participants | Retrieve a case |
| POST | `/api/v1/review-cases/{id}/assign` | ADMIN, CLINICAL_REVIEWER | Assign an active reviewer and/or Care Manager; explicit null removes assignment |
| PATCH | `/api/v1/review-cases/{id}/status` | Assigned reviewer or ADMIN | Record a note-backed status decision |
| POST/GET | `/api/v1/review-cases/{id}/notes` | Authorized case participants | Add reviewer notes and read trace history |
| GET | `/api/v1/review-cases/{id}/evidence` | Authorized case participants | Retrieve the patient timeline, TrustGuard results, features, linked prediction/explanation, and orchestration steps/executions |

Valid review statuses are `PENDING`, `IN_REVIEW`, `APPROVED`, `REJECTED`, and `ESCALATED`. Clinical reviewers or administrators make status decisions, and every decision records the actor and timestamp. An `APPROVED` case is a human review decision; it does not represent an autonomous diagnosis. Agent and orchestration outputs always retain `human_review_required: true` and cannot update review status themselves. Care managers can read cases they created or were assigned, while clinical reviewers and administrators can work the full queue.

### Care gaps and follow-up interventions

| Method | Path | Access | Purpose |
| --- | --- | --- | --- |
| POST | `/api/v1/care-gaps` | ADMIN, CLINICAL_REVIEWER, CARE_MANAGER | Create a suggestion with an evidence type and a patient-owned record reference |
| POST | `/api/v1/care-gaps/suggest` | Same | Create reviewable suggestions for missing laboratory data and open review workflows |
| GET | `/api/v1/care-gaps`; GET/PATCH `/api/v1/care-gaps/{id}` | Authorized care-gap participants | Browse, assign, schedule, and update status |
| POST | `/api/v1/care-gaps/{id}/approval` | ADMIN, CLINICAL_REVIEWER | Approve or reject a care-gap suggestion |
| GET | `/api/v1/care-gaps/{id}/history` | Authorized care-gap participants | Retrieve care-gap history |
| POST/GET | `/api/v1/care-gaps/{id}/interventions` | Authorized care-gap participants | Propose and retrieve follow-up actions |
| POST | `/api/v1/care-gaps/{id}/interventions/{intervention_id}/decision` | ADMIN, CLINICAL_REVIEWER | Human-approve or reject a follow-up |
| POST | `/api/v1/care-gaps/{id}/interventions/{intervention_id}/complete` | Authorized care-gap participants | Record completion after human approval |

Care-gap statuses are `OPEN`, `ASSIGNED`, `IN_PROGRESS`, `COMPLETED`, and `CLOSED`. Suggestions are linked to an existing TrustGuard run, observation, feature, review case, prediction, agent execution, or orchestration run that belongs to the patient. Follow-up interventions are stored as `FOLLOW_UP`; this workflow does not create prescriptions or initiate clinical treatment. A follow-up cannot be marked approved or completed until a clinical reviewer or administrator records the human decision.

### Audit and monitoring

Every request receives an `X-Correlation-ID` response header; callers may supply a bounded `X-Correlation-ID` value. Audit events store actor, action, entity, timestamp, correlation ID, and limited structured metadata. They cover authentication, patient updates, lab ingestion, TrustGuard, feature generation, dataset/model operations, predictions, agents, orchestration, review, care gaps, interventions, and documented distribution comparisons. Passwords, JWTs, and unnecessary patient details are not written to audit metadata. Audit rows are conventional application logs and are not tamper-proof. `GET /api/v1/monitoring/audit-logs` is administrator-only.

`GET /api/v1/monitoring/data` reports persisted missing-data counts, configured unit/freshness checks, validation trends, and current feature summaries. `GET /api/v1/monitoring/models` reports persisted model versions, evaluations, prediction counts, calibration metrics when stored, and drift comparisons. `POST /api/v1/monitoring/drift-check` compares a mapped numeric column from an imported dataset with the latest persisted patient-feature distribution using a two-sample Kolmogorov–Smirnov test; at least five observations are required on each side. `GET /api/v1/monitoring/drift-events` retrieves recorded comparisons. A detected distribution shift is not a claim of model degradation or clinical impact. The API reports monitoring as unavailable or not configured when there is no supporting reference data.

### Database tables added in Phase 4

`review_cases`, `review_actions`, `care_gaps`, `care_gap_actions`, `interventions`, `drift_events`, and `patient_assignments`. The existing `audit_logs` table receives nullable correlation IDs and structured metadata with legacy rows preserved. Phase 4 reuses the Phase 1–3 patient, lab, TrustGuard, feature, prediction, and agent tables.

### Known limits

- The included dataset fixture is synthetic software-test data. It is not a clinical CKD cohort and cannot establish useful clinical model performance.
- Real-data training, SHAP output, prediction distribution, calibration, and drift comparison require appropriately governed source data and a stored dataset reference. Missing artifacts and unavailable values are returned as unavailable rather than fabricated.
- Drift checks currently compare one numeric feature at a time with a two-sample KS test. They do not monitor production outcomes, establish causality, or declare model degradation.
- Administrators must explicitly assign existing patients to each user who needs access. The migration does not grant all existing patients to all users.
- The current local backend uses the PostgreSQL connection in `.env`. SQLite is used for isolated tests and disposable UI QA. PostgreSQL integration tests require a separate database ending in `_test`; no test cleanup targets the development database.

## Tests

Most tests use isolated in-memory or temporary SQLite databases. The migration test seeds legacy records and verifies they survive all migrations. The optional PostgreSQL integration test creates a unique temporary schema inside a dedicated database ending in `_test`, then drops only that schema.

```powershell
.\.venv\Scripts\python.exe -m pytest
```

To enable the PostgreSQL persistence test, set `PREDICTMED_PG_TEST_URL` to a dedicated test database, for example `postgresql+psycopg://test_user:YOUR_PASSWORD@localhost:5432/predictmed_test`, and run `python -m pytest tests/test_postgres_integration.py -q`. The test verifies PostgreSQL persistence for users, patients, assignments, and laboratory observations.
