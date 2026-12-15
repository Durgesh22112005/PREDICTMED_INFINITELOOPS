# PredictMed Foundation Implementation Report

## Repository inspection

Before implementation, the repository contained `backend/` with the FastAPI application, SQLAlchemy models, Alembic migrations, and tests. No frontend directory or `package.json` existed. The root also contained `output/` and `tmp/` artifacts. The working tree already had uncommitted backend edits, including migration `0009_patient_assignments.py`, assignment model/service changes, and tests. Those pre-existing files were left untouched.

### Backend contracts confirmed

The API is mounted under `/api/v1`. Login accepts `{ "email", "password" }` and responds with `{ "access_token", "token_type", "expires_in", "user" }`. Public registration accepts `{ "full_name", "email", "password" }`, ignores public role assignment, and always creates `CARE_MANAGER`. Authenticated identity is returned from `/auth/me` or `/users/me`; `/auth/logout` revokes the bearer session and responds with 204. Access tokens expire according to backend configuration (30 minutes by default); no refresh-token route exists.

Patient creation uses `patient_reference`, `age`, `sex`, and optional `ckd_stage`. Patient listing returns `{ items, total, page, page_size, pages }` and accepts `search`, `ckd_stage`, `sort_by`, and `sort_order`. History returns `{ patient, diagnoses, lab_results }`. Diagnosis creation accepts `code`, `description`, optional `diagnosed_at`, and optional `source`.

Lab creation accepts `patient_id`, `test_name`, `test_value`, `unit`, `observed_at`, and `source`. Patient lab history returns the same paged envelope as patient listing. CSV upload is multipart field `file`, with required columns `patient_reference,test_name,test_value,unit,observed_at,source`; batch responses contain accepted/failed counts and `error_report` row entries. Backend maximum size defaults to 5 MiB.

### Backend role and assignment rules

- `ADMIN`: account administration, all patient records, laboratory CRUD/CSV, diagnoses, and administrator audit log access.
- `CLINICAL_REVIEWER`: assigned patients, patient write/history, diagnoses, laboratory read/write, CSV ingestion, and own batch history.
- `CARE_MANAGER`: assigned patients and patient write/history, laboratory read-only, no diagnoses or CSV ingestion.
- `DATA_ANALYST`: no patient or laboratory CRUD routes in Phase 1.

Non-admin patients, labs, and CSV rows are additionally scoped by active patient assignments. Admin is the only role with user-management permissions. Public registration cannot create elevated roles. CORS is read from `CORS_ORIGINS`; the checked-in example allows `http://localhost:5173`.

## Frontend architecture

The new Vite project is `frontend/`. It separates routes, authentication and toast contexts, shared layout and common components, page screens, API services, formatting helpers, and global/page/layout styles. Axios reads `VITE_API_BASE_URL`; the default is `http://127.0.0.1:8000/api/v1`. Vite serves on `localhost:5173`, matching the backend example CORS origin.

The access token is held in `sessionStorage` and only attached through the centralized Axios request interceptor. This matches the backend's JSON bearer-token contract while limiting persistence to the browser tab session. A 401 clears local session state and sends the user to sign in; logout calls the backend revoke endpoint before clearing local state. No refresh flow is assumed.

## Implemented screens and workflows

- Login, registration (CARE_MANAGER only), logout, profile retrieval/update, and session-expiry handling.
- Protected routes, role-aware navigation, and an access-denied page.
- Role-specific dashboard: API-derived authorized patient total, admin audit events, and available ingestion activity. DATA_ANALYST dashboard avoids patient endpoints and identifiable data.
- Patient search/list pagination, supported sorting/stage filtering, registration, patient details, history, clinician/admin diagnosis entry, laboratory observation history pagination, and role-permitted lab entry.
- ADMIN patient assignment management to grant/revoke existing patient access for active clinical reviewers, care managers, and data analysts.
- Patient-specific laboratory record lookup.
- CSV upload with `.csv` and 5 MiB client checks, upload progress, backend batch outcome and row-level error values, batch history, and batch details.
- ADMIN user list, account creation, role changes, and account activation controls through actual admin APIs.
- Responsive sidebar, tables, forms, loading/error/empty states, and toast notifications.

### Role-based first-use flow

After sign-in, each role now lands on a dashboard with actions that lead into its Phase 1 workflow. ADMIN gets team-account creation, patient registration, CSV ingestion, assignment control from patient records, real patient/account previews, and audit events. CLINICAL_REVIEWER gets the assigned patient list, diagnosis/lab entry, CSV upload, and recent batch outcomes. CARE_MANAGER gets assigned patient access, patient registration, and read-only lab history; an empty assignment view explains how access is granted. DATA_ANALYST sees its role/access state and the Phase 1 limitation, without any patient endpoint requests. Recent patients, account rows, and batch outcomes are API-backed, and the dashboard does not invent clinical metrics.

## API endpoints integrated

`POST /auth/login`, `POST /auth/register`, `GET /auth/me`, `POST /auth/logout`, `PATCH /users/me`; administrator `GET/POST /users`, `PATCH /users/{id}/role`, `PATCH /users/{id}/status`; patient `GET /patients`, `GET /patients/search`, `POST /patients`, `GET /patients/{id}/history`, `PATCH /patients/{id}`, `POST /patients/{id}/diagnoses`, administrator `GET/POST /patients/{id}/assignments` and `DELETE /patients/{id}/assignments/{user_id}`; lab `GET /lab-results/patient/{id}`, `GET /lab-results/{id}`, `POST /lab-results`, `POST /lab-results/ingest/csv`, `GET /lab-results/ingestion-batches`, `GET /lab-results/ingestion-batches/{id}`; admin `GET /monitoring/audit-logs`.

## Files

New files are contained in `frontend/` plus this report. The new frontend package declares React, React DOM, React Router, Axios, Lucide React, Vite, and the React Vite plugin. No backend file, migration, environment file, or Git configuration was modified by this implementation.

## Verification and limitations

- Frontend dependencies installed from `frontend/package-lock.json` (94 packages; npm cache directed to the project drive because C: had no free space).
- `npm run build` passes on Vite 6.4.6; production output is generated under ignored `frontend/dist/`.
- `pytest --collect-only -q` passes and collects 39 backend tests.
- Final backend test run: `38 passed, 1 skipped` in 39.10 seconds. The skipped test is the optional PostgreSQL integration test because `PREDICTMED_PG_TEST_URL` was not set; pytest fixtures remained isolated from the development database.
- `npm run build` passes after the role-flow dashboard changes.
- The running API health endpoint responded successfully. The first ADMIN account was created using the backend CLI after confirming no administrator existed; login, user-management access, audit access, and logout were verified against the configured database.
- A synthetic QA input pack is prepared under `demo-data/laboratory-ingestion/` but has not yet been imported into the application.
- An additional isolated end-to-end API run passed **52 checks** against a disposable SQLite database: admin account creation and access, five patient registrations and assignment scoping, reviewer/care-manager/analyst permissions, valid CSV (20 accepted/0 failed), invalid CSV (1 accepted/3 failed with row errors), invalid login, logout/session revocation, and CORS preflight for the test UI. The test database and temporary API/frontend servers were removed afterward; the development PostgreSQL data was not used for these checks.
- The temporary frontend `/login` route and JavaScript entry returned HTTP 200, and the temporary API health endpoint returned `ok`. No frontend test runner exists, so the build checks bundling but not React interaction. The Windows computer-use runtime failed twice during initialization (`failed to write kernel assets: OS error 3`), so browser sign-in and clicking each role workspace remain unverified. The disposable test servers and database were stopped and removed.

The ordinary backend tests provision isolated in-memory SQLite databases as configured in `backend/tests/conftest.py`; the attempted pytest commands were not pointed at the development database.

Known backend limits remain: patient history is returned as one unpaged response; there is no refresh token; there is no global lab list; user listing is capped at 100 per API request; and batch visibility for non-admin writers is limited to their own batches. The frontend honors those constraints. The environment's C: drive ran out of space during the initial npm download; switching npm cache to the D: project drive allowed dependency installation and the build to finish.

## Start commands

Backend, from `backend/` in PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
# Configure JWT_SECRET_KEY to a non-placeholder secret of at least 32 characters.
.\run-local.cmd
```

Frontend, from `frontend/`:

```powershell
npm install
Copy-Item .env.example .env
npm run dev
```

Set `VITE_API_BASE_URL` to the backend API root if it differs from `http://127.0.0.1:8000/api/v1`. Ensure backend `CORS_ORIGINS` includes the frontend origin (`http://localhost:5173`). Bootstrap an initial administrator with the backend's `app.cli create-admin` command.

## Manual role checks

Sign in once with each role and check the visible navigation and route guards. ADMIN should see users, all patients, lab entry/CSV, ingestion batches, and recent audit events. CLINICAL_REVIEWER should see assigned patients, patient registration/diagnoses, lab entry, CSV, and only their own ingestion batches. CARE_MANAGER should see assigned patients, patient registration and lab history, with no diagnosis/lab-write/CSV actions. DATA_ANALYST should see profile and a non-identifiable dashboard; direct patient and laboratory URLs should reach Access Restricted and no patient/lab request should be made. For each permitted flow, verify backend authorization using an assigned and unassigned record; frontend visibility alone is not the security boundary.
