# PredictMed

Clinical decision-support software for Chronic Kidney Disease (CKD) deterioration intelligence (**Team INFINITELOOPS**), covering patient records, laboratory ingestion, TrustGuard data validation, longitudinal feature engineering, governed ML training, six deterministic specialist agents, human clinical review, care coordination, and audit/drift monitoring.

> **Important:** PredictMed is a human-in-the-loop decision-support application. Bundled synthetic datasets are for software QA and demonstration only; clinical predictions require independently validated data, explicit reviewer model activation, and human clinical review.

---

## Key Capabilities

- **Phase 1 — Core Platform & Ingestion:** JWT authentication, Argon2 password hashing, role-based & patient-assignment access control (`ADMIN`, `CLINICAL_REVIEWER`, `CARE_MANAGER`, `DATA_ANALYST`), patient profiles, diagnoses, and single/CSV laboratory ingestion with row-level provenance.
- **Phase 2 — TrustGuard, Features & Governed ML:** Non-destructive lab validation and quarantine correction/revalidation, longitudinal patient timelines, versioned descriptive feature generation, leakage-aware dataset imports, Logistic Regression / Random Forest training, reviewer-gated model deployment, and SHAP explainability.
- **Phase 3 — Deterministic Agentic Orchestration:** Six local Python specialist agents (data quality, trend shift, feature selection, model evaluation, explanation, and review prioritization) with ordered workflow execution, idempotency, retry support, and linked evidence traces.
- **Phase 4 — Governance, Care Coordination & Monitoring:** Human review cases and decision histories, evidence-backed care gaps, reviewer-approved follow-up interventions, correlation-tracked audit logs (`X-Correlation-ID`), and data/model Kolmogorov–Smirnov drift monitoring.

---

## Tech Stack

| Layer | Technologies |
| --- | --- |
| **Backend** | Python 3.11, FastAPI, SQLAlchemy 2.0, Alembic, Pydantic v2, PostgreSQL (`psycopg` 3) / SQLite (local dev & tests) |
| **ML & Data** | Pandas, NumPy, SciPy, scikit-learn, joblib, SHAP |
| **Security** | PyJWT, Argon2 (`pwdlib[argon2]`), RBAC & per-patient assignment checks |
| **Frontend** | Node.js (`22.22+` / `24.15+` / `26+`), React 18, Vite 6, React Router 7, Recharts, Axios, Lucide React |
| **Testing & Lint** | `pytest`, `httpx`, `vitest`, `@testing-library/react`, `eslint` |

---

## Repository Structure

```text
PredictMed(InfiniteLoops)/
├── backend/       # FastAPI service, Alembic migrations, deterministic agents, ML services, pytest suite
├── frontend/      # React + Vite web application, Vitest suites, ESLint config
├── demo-data/     # Synthetic CSV fixtures for lab ingestion and ML software QA
├── docs/          # Role workflow guide, phase implementation reports, and readiness audits
└── README.md
```

---

## Local Setup

### Prerequisites
- **Python 3.11**
- **Node.js** matching [frontend/package.json](frontend/package.json) (`^22.22.2 || ^24.15.0 || >=26`, tested with Node 24.16)
- **PostgreSQL 16+** (local installation or via `docker compose up -d postgres` in `backend/`)

### 1. Backend (`backend/`)
1. Copy [backend/.env.example](backend/.env.example) to `backend/.env` and configure `DATABASE_URL` plus a randomly generated `JWT_SECRET_KEY` (at least 32 characters; never commit `.env`).
2. Start PostgreSQL, install dependencies, apply migrations, and start the API:

```powershell
cd backend
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-lock.txt
.\.venv\Scripts\python.exe -m alembic upgrade head
.\run-postgres.cmd
```

3. Bootstrap the first administrator account (in a second terminal from `backend/`):

```powershell
.\.venv\Scripts\python.exe -m app.cli create-admin
```

- **API base URL:** `http://127.0.0.1:8000/api/v1`
- **Swagger / ReDoc:** `http://127.0.0.1:8000/docs` and `/redoc`
- **Optional SQLite local launcher:** `.\run-local.cmd` inside `backend/` runs against a local `predictmed.db` without PostgreSQL.

See [backend/README.md](backend/README.md) for full backend configuration, API route tables, and CSV schema details.

### 2. Frontend (`frontend/`)
1. Copy [frontend/.env.example](frontend/.env.example) to `frontend/.env` (`VITE_API_BASE_URL=http://127.0.0.1:8000/api/v1`).
2. Install dependencies and start the Vite dev server:

```powershell
cd frontend
npm ci
npm run dev -- --host 127.0.0.1 --port 5174 --strictPort
```

Open `http://127.0.0.1:5174`. The default `CORS_ORIGINS` in [backend/.env.example](backend/.env.example) permits both `localhost` and `127.0.0.1` on ports `5173` and `5174`.

---

## Verification & Tests

### Backend Tests
Run from `backend/` (uses isolated in-memory/temporary SQLite databases):

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

To also run PostgreSQL integration tests, set `PREDICTMED_PG_TEST_URL` to a dedicated database whose name ends in `_test` (never point tests at your development/application database).

### Frontend Tests, Lint & Build
Run from `frontend/`:

```powershell
npm test
npm run lint
npm run build
```

---

## Packaging a Source Archive

Build a clean source ZIP from the project root:

```powershell
backend\.venv\Scripts\python.exe backend\scripts\build_submission.py
```

The archive packages source files, migrations, tests, documentation, synthetic CSV fixtures, and dependency locks while excluding `.env`, databases, trained artifacts, temporary QA outputs, and installed dependencies, along with a SHA-256 manifest.

---

## Documentation & Demo Data

- **Roles & End-to-End Workflow:** [docs/role-workflow-guide.md](docs/role-workflow-guide.md)
- **Backend Reference:** [backend/README.md](backend/README.md)
- **Readiness & Verification Audits:** [docs/complete-project-readiness-audit.md](docs/complete-project-readiness-audit.md), [docs/governance-implementation-report.md](docs/governance-implementation-report.md), [docs/agentic-implementation-report.md](docs/agentic-implementation-report.md)
- **Synthetic Demo Fixtures:** [demo-data/laboratory-ingestion/README.md](demo-data/laboratory-ingestion/README.md) and [demo-data/ml-software-qa/README.md](demo-data/ml-software-qa/README.md)
