<div align="center">

# 🩺 PredictMed — CKD Deterioration Intelligence

### *Human-in-the-Loop Clinical Decision-Support, TrustGuard Data Governance & Deterministic Agentic Orchestration*

**Built by Team INFINITELOOPS**

[![Python 3.11](https://img.shields.io/badge/Python-3.11-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.168-009688?style=for-the-badge&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![SQLAlchemy 2.0](https://img.shields.io/badge/SQLAlchemy-2.0-D71F00?style=for-the-badge&logo=sqlalchemy&logoColor=white)](https://www.sqlalchemy.org/)
[![PostgreSQL 16+](https://img.shields.io/badge/PostgreSQL-16%2B-336791?style=for-the-badge&logo=postgresql&logoColor=white)](https://www.postgresql.org/)
[![React 18](https://img.shields.io/badge/React-18-61DAFB?style=for-the-badge&logo=react&logoColor=black)](https://react.dev/)
[![Vite 6](https://img.shields.io/badge/Vite-6-646CFF?style=for-the-badge&logo=vite&logoColor=white)](https://vite.dev/)
[![scikit-learn + SHAP](https://img.shields.io/badge/ML-scikit--learn%20%2B%20SHAP-F7931E?style=for-the-badge&logo=scikitlearn&logoColor=white)](https://scikit-learn.org/)

[Why PredictMed](#-why-predictmed) •
[Architecture](#%EF%B8%8F-system-architecture) •
[4-Phase Capabilities](#-platform-phases--deep-dive) •
[RBAC & Clinical Workflow](#-role-based-access-control--workflow) •
[Quick Start](#-quick-start-local-development) •
[Testing](#-verification--test-suites) •
[Reference](#-technical-reference)

</div>

---

> [!IMPORTANT]
> **Clinical Safety & Governance First**
> - **Decision support, never autonomous care:** Every automated workflow, priority score, and follow-up suggestion retains `human_review_required: true` and requires an explicit decision from an authorized human reviewer.
> - **Explicit model activation gate:** Training an ML model never activates it for patient predictions. A `CLINICAL_REVIEWER` must inspect held-out metrics, feature version compatibility (`v1.1`), and dataset provenance before activating the single `model_deployments` slot.
> - **Zero silent fabrication:** When an approved model, verified dataset, or explanation artifact is missing, the API explicitly returns `MODEL_NOT_TRAINED`, `DATASET_NOT_CONFIGURED`, or `EXPLANATION_UNAVAILABLE` instead of synthetic fallback scores.
> - **Synthetic QA data only:** All files in [`demo-data/`](demo-data/) are deterministic software-QA fixtures and must never be treated as clinical cohort evidence.

---

## 💡 Why PredictMed?

In Chronic Kidney Disease (CKD) care, deterioration signals are often buried inside messy, multi-source laboratory feeds—mixed units, duplicate entries, missing analytes, and irregular sampling intervals. Standard ML prototypes skip provenance, silently coerce units, auto-deploy unverified models, and expose raw predictions without clinical governance.

**PredictMed** is engineered from the ground up around **clinical data trustworthiness, strict role boundaries, and end-to-end auditability**:

| Engineering Pillar | How PredictMed Enforces It |
| :--- | :--- |
| **Non-Destructive Quality Gate** | **TrustGuard** never deletes suspicious rows; it quarantines data-entry errors, preserves raw source strings, scores batch quality, and requires provenance-logged corrections before releasing records. |
| **Unit-Safe Feature Store** | Feature engineering (`v1.1`, **44 longitudinal descriptors**) refuses to compute slopes across mixed units (`MIXED_UNITS`) or sparse histories (`INSUFFICIENT_HISTORY`) and excludes unresolved quarantined labs. |
| **Leakage-Aware, Gated ML** | Dataset imports enforce patient-group/time split columns and documented target definitions; model activation requires explicit `CLINICAL_REVIEWER` sign-off in `model_deployments`. |
| **Zero-LLM Deterministic Agents** | Six local Python specialist agents execute reproducibly against persisted database records with idempotency keys, retry handling, step traces, and linked evidence IDs. |
| **Full Governance Loop** | Predictions flow into assignable human review cases, reviewer-approved care-gap follow-up interventions, correlation-tagged audit trails (`X-Correlation-ID`), and Kolmogorov–Smirnov drift monitoring. |

---

## 🏗️ System Architecture

```mermaid
flowchart TB
    subgraph Client["🖥️ Frontend SPA — React 18 · Vite 6 · React Router 7 · Recharts"]
        UI_AUTH["Auth & Role-Gated Shell"]
        UI_CLIN["Patient Timelines · Lab CSV · Care & Review Workflow"]
        UI_QA["TrustGuard Quarantine · ML Workspace · Model Approval"]
        UI_OPS["6-Agent Console · Orchestrations · Audit & Drift Monitoring"]
    end

    UI_AUTH & UI_CLIN & UI_QA & UI_OPS -->|"Axios + Bearer JWT + X-Correlation-ID"| GW

    subgraph API["⚡ FastAPI Backend — /api/v1"]
        GW["RBAC + Per-Patient Assignment Guard + Correlation Middleware"]
        subgraph Services["Core Domain Engines"]
            S1["Phase 1: Ingestion & Provenance<br/>12 CKD Analytes · Unit Checks · Batch Errors"]
            S2["Phase 2: TrustGuard & Feature Store<br/>Quality Score · Quarantine · v1.1 44 Features"]
            S3["Phase 2: Governed ML & SHAP<br/>LogReg / RandomForest · Single Active Slot"]
            S4["Phase 3: 6 Deterministic Agents<br/>Idempotent Steps · Evidence Graph"]
            S5["Phase 4: Review, Care Gaps & Drift<br/>Human Approvals · KS Drift · Audit Trail"]
            S1 --> S2 --> S3 --> S4 --> S5
        end
        GW --> Services
    end

    Services --> DB[("🗄️ PostgreSQL 16+ / SQLite QA<br/>SQLAlchemy 2.0 · Alembic 0001–0012")]
    Services --> STORE["📦 Local Artifact Storage<br/>DATA_DIRECTORY/datasets & models"]
```

---

## 🚀 Platform Phases & Deep Dive

### 1️⃣ Phase 1 — Core Foundation, RBAC & Laboratory Ingestion
- **Hardened Authentication:** Argon2 password hashing (`pwdlib[argon2]`), 12+ character admin password policy, signed JWTs (`PyJWT`), session persistence (`user_sessions`), and instant token revocation on logout or account deactivation.
- **Scoped Patient Records:** Demographics, sourced CKD diagnoses, and chronological observations gated by both **user role** and **explicit per-patient assignments** (`0009_patient_assignments`).
- **12-Analyte CSV Ingestion:** Validates UTF-8 CSV headers (`patient_reference`, `test_name`, `test_value`, `unit`, `observed_at`, `source`), enforces finite positive `Decimal` precision and strict per-analyte unit rules (no silent conversion), and persists row-level error reports per ingestion batch.

### 2️⃣ Phase 2 — TrustGuard, Longitudinal Features & Governed ML
- **TrustGuard Quality Engine:** Evaluates completeness, unit integrity, duplicates, configurable freshness (`DATA_FRESHNESS_DAYS`), and required analytes (`TRUSTGUARD_REQUIRED_LAB_TESTS`), computing:
  $$\text{Data Quality Score} = 100 \times \left(1 - \frac{\text{unique rows with data-entry errors}}{\text{rows checked}}\right)$$
- **Quarantine & Correction Provenance:** Erroneous rows are quarantined (`QuarantinedRecord`) rather than discarded. Corrected values retain edit provenance and re-enter feature calculation only after passing revalidation (`released_after_revalidation`).
- **44 Versioned Longitudinal Features (`v1.1`):** Across `eGFR`, `serum_creatinine`, `BUN`, and `UACR`, derives 11 transparent metrics per analyte (latest, previous, recent change, baseline deviation, least-squares annual slope, population std dev, intervals, gaps, observation frequency, and days since latest).
- **Governed ML & SHAP:** Supports Logistic Regression and Random Forest training on verified datasets with patient-group/time split checks, held-out evaluations, calibration reporting, SHAP feature attributions, and single-slot reviewer activation.

### 3️⃣ Phase 3 — Six Deterministic Specialist Agents & Orchestration
No external LLM calls or stochastic prompts—every specialist agent runs deterministic Python logic (`backend/app/services/agents.py`) and writes immutable trace records (`agent_definitions`, `agent_executions`, `agent_steps`, `agent_evidence`, `orchestration_runs`):

| Order / Code | Agent Name | Input & Evidence Scope | Output & Safeguard |
| :--- | :--- | :--- | :--- |
| `data_quality` | **Data Quality Agent** | TrustGuard runs, reports, issues, quarantine state | Quality summary & remediation recommendations (`validation_run:*` refs) |
| `trend_shift` | **Trend Shift Agent** | Longitudinal lab timelines & baselines | Shift & observation-gap findings without diagnostic claims |
| `feature_selection` | **Feature Selection Agent** | Versioned `v1.1` features & dataset metadata | Feature availability, `MIXED_UNITS` / leakage metadata flags |
| `model_evaluation` | **Model Evaluation Agent** | `ModelVersion`, `ModelEvaluation`, deployment gate | Held-out metrics, calibration evidence & activation readiness |
| `explanation` | **Explanation Agent** | Persisted `Prediction` & SHAP `Explanation` | Grounded feature attributions or explicit `EXPLANATION_UNAVAILABLE` |
| `review_prioritization` | **Review Prioritization Agent** | Combined data, model & explanation statuses | Transparent workflow priority (`human_review_required: true` always enforced) |

> **Graceful Degradation:** When no model is deployed, ordered orchestrations still execute upstream data and trend agents, record the prediction step as skipped, and surface the case for human review.

### 4️⃣ Phase 4 — Human Review, Care Coordination & Drift Monitoring
- **Human Review Queue (`review_cases`):** Full lifecycle (`PENDING` → `IN_REVIEW` → `APPROVED` / `REJECTED` / `ESCALATED`) with mandatory reviewer assignment, note-backed transitions, and an aggregated `/evidence` endpoint combining timeline, TrustGuard, features, prediction/SHAP, and orchestration traces.
- **Care Gaps & Follow-Up Interventions (`care_gaps`, `interventions`):** Evidence-linked care gaps (`OPEN` → `ASSIGNED` → `IN_PROGRESS` → `COMPLETED` / `CLOSED`) and `FOLLOW_UP` tasks. Each proposed intervention requires explicit `CLINICAL_REVIEWER` or `ADMIN` approval before a `CARE_MANAGER` can record completion.
- **Audit & Drift Monitoring:** Every request/response carries `X-Correlation-ID` into structured `audit_logs` (Admin-only view). Monitoring endpoints surface persisted data-quality trends, model evaluation/prediction counts, and two-sample Kolmogorov–Smirnov (`scipy`) drift comparisons (`drift_events`, minimum 5 samples per side).

---

## 🔐 Role-Based Access Control & Workflow

```mermaid
sequenceDiagram
    autonumber
    actor Admin as 🛡️ Admin
    actor Analyst as 📊 Data Analyst
    actor Reviewer as 🩺 Clinical Reviewer
    actor Manager as 🤝 Care Manager

    Admin->>Admin: Create team accounts & assign patient access
    Admin->>Reviewer: Import source labs CSV -> TrustGuard flags errors
    Analyst->>Analyst: Correct & revalidate scoped quarantine (ref-only)
    Analyst->>Analyst: Import QA/verified dataset & train ML model
    Reviewer->>Reviewer: Inspect evaluation & activate model_deployments slot
    Reviewer->>Reviewer: Request prediction + run 6-agent orchestration
    Reviewer->>Manager: Approve review case & approve care-gap follow-up
    Manager->>Manager: Schedule & complete approved follow-up actions
```

### Permission Matrix

| Capability | Admin | Clinical Reviewer | Care Manager | Data Analyst |
| :--- | :---: | :---: | :---: | :---: |
| Manage users, roles & patient assignments | ✅ | ❌ | ❌ | ❌ |
| View & edit assigned patient demographics | ✅ | ✅ | ✅ *(age/sex)* | ❌ *(ref-only)* |
| Record diagnoses & CKD stage | ❌ | ✅ | ❌ | ❌ |
| Upload lab CSVs & add lab observations | ✅ | ✅ | ❌ | ❌ |
| Correct/revalidate TrustGuard quarantine | ✅ | ✅ | ❌ | ✅ *(scoped)* |
| Import ML datasets & train models | ✅ | ❌ | ❌ | ✅ |
| **Approve & activate ML model deployment** | ❌ *(can revoke)* | ✅ | ❌ | ❌ |
| Request new patient predictions | ❌ | ✅ | ❌ *(read saved)* | ❌ |
| Run agents & orchestrations | ✅ | ✅ | ✅ | ❌ |
| Approve review cases & follow-up actions | ✅ | ✅ | ❌ | ❌ |
| Schedule & complete approved care-gap tasks | ✅ | ✅ | ✅ *(assigned)* | ❌ |
| View Admin audit logs (`/monitoring/audit`) | ✅ | ❌ | ❌ | ❌ |

---

## 🛠️ Tech Stack

| Layer | Technologies |
| :--- | :--- |
| **Backend API** | Python `3.11` · FastAPI `0.168.4` · Starlette `1.11.2` · Uvicorn · Pydantic `v2` · `pydantic-settings` |
| **Persistence** | PostgreSQL `16+` (`psycopg[binary] 3`) · SQLAlchemy `2.0` · Alembic (`0001`–`0012`) · SQLite (local/test isolation) |
| **ML & Analytics** | `pandas` · `numpy` · `scipy` · `scikit-learn` · `joblib` · `shap` |
| **Security** | `pwdlib[argon2]` · `PyJWT` · `email-validator` · Per-patient assignment & role guards |
| **Frontend SPA** | React `18.3` · Vite `6.0` · React Router `7.18` · Axios `1.7` · Recharts `3.11` · Lucide React |
| **Quality & CI** | `pytest 9.2` · `httpx` · `vitest 5.1` · `@testing-library/react` · `jsdom` · `eslint 9` · Docker Compose |

---

## 📁 Repository Structure

```text
PredictMed(InfiniteLoops)/
├── backend/
│   ├── alembic/versions/              # 12 additive migrations (0001 initial -> 0012 coordination)
│   ├── app/
│   │   ├── api/v1/endpoints/          # health, auth, users, patients, lab_results, intelligence, agents, review, monitoring
│   │   ├── core/                      # config, database, logging, correlation IDs, Argon2/JWT security
│   │   ├── models/                    # SQLAlchemy ORM models (Phase 1–4 + agent_orchestration)
│   │   ├── schemas/                   # Pydantic v2 contracts & shared pagination/status schemas
│   │   ├── services/                  # ingestion, lab_validation, trustguard, intelligence, ml_training, model_deployment, explainability, agents, audit
│   │   ├── cli.py                     # `predictmed create-admin` bootstrap CLI
│   │   └── main.py                    # FastAPI app, CORS & correlation middleware
│   ├── scripts/build_submission.py    # Clean source ZIP builder with SHA-256 manifest
│   ├── tests/                         # 16 pytest suites (unit, migrations, RBAC, governance, PG integration)
│   ├── docker-compose.yml             # Optional PostgreSQL 16 Alpine container
│   ├── requirements-lock.txt          # Fully pinned Python dependencies
│   ├── run-postgres.cmd               # Windows launcher (PostgreSQL check + Alembic + Uvicorn)
│   └── run-local.cmd                  # Windows launcher (SQLite local demo mode)
├── frontend/
│   ├── src/
│   │   ├── app/App.jsx                # Role-protected router & lazy-loaded intelligence/agent workspaces
│   │   ├── components/                # Layout shell (Sidebar, Topbar), forms, Route guards, States
│   │   ├── pages/                     # Dashboard, Patients, Lab/CSV, TrustGuard, ML, Agents, Care Workflow, Monitoring, Users
│   │   ├── services/                  # Axios client & modular API services
│   │   └── *.test.jsx                 # 4 Vitest suites (agents, governance, intelligence, permissions)
│   └── package.json
├── demo-data/
│   ├── laboratory-ingestion/          # Valid & intentionally faulty lab CSVs + patient registration inputs
│   └── ml-software-qa/                # Deterministic synthetic ML cohorts (40-row smoke & 1,000-row QA)
├── docs/                              # 14 architecture, role-workflow, audit & verification reports
└── README.md
```

---

## ⚡ Quick Start (Local Development)

### Prerequisites
- **Python 3.11**
- **Node.js** matching [`frontend/package.json`](frontend/package.json) (`^22.22.2 || ^24.15.0 || >=26`, tested with Node `24.16`)
- **PostgreSQL 16+** (installed locally or started via `docker compose up -d postgres` inside `backend/`)

### 1️⃣ Configure & Launch Backend (`backend/`)

1. Copy [`backend/.env.example`](backend/.env.example) to `backend/.env` and update:
   - `DATABASE_URL` (e.g. `postgresql+psycopg://predictmed_dev:YOUR_PASSWORD@localhost:5432/predictmed_dev`)
   - `JWT_SECRET_KEY` (generate a 32+ char secret with `python -c "import secrets; print(secrets.token_urlsafe(48))"`)
2. Create the virtual environment, install pinned packages, run migrations, and launch the API (Windows PowerShell):

```powershell
cd backend
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-lock.txt
.\.venv\Scripts\python.exe -m alembic upgrade head
.\run-postgres.cmd
```

3. Bootstrap the first administrator account (in a second PowerShell terminal from `backend/`):

```powershell
.\.venv\Scripts\python.exe -m app.cli create-admin
```

- **Backend API:** `http://127.0.0.1:8000/api/v1`
- **Swagger / ReDoc:** `http://127.0.0.1:8000/docs` · `http://127.0.0.1:8000/redoc`
- **Docker-Free SQLite Mode:** Run `.\run-local.cmd` in `backend/` to spin up against a local `predictmed.db` SQLite database instead of PostgreSQL.

### 2️⃣ Configure & Launch Frontend (`frontend/`)

1. Copy [`frontend/.env.example`](frontend/.env.example) to `frontend/.env` (`VITE_API_BASE_URL=http://127.0.0.1:8000/api/v1`).
2. Install dependencies and start Vite:

```powershell
cd frontend
npm ci
npm run dev -- --host 127.0.0.1 --port 5174 --strictPort
```

Open **`http://127.0.0.1:5174`**. The default `CORS_ORIGINS` in [`backend/.env.example`](backend/.env.example) permits both `localhost` and `127.0.0.1` on ports `5173` and `5174`.

---

## 🧪 Verification & Test Suites

### Backend Tests (`pytest`)
Run against isolated in-memory/temporary SQLite databases (never point test runs at your development database):

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -q
```

To also run PostgreSQL integration tests (`test_postgres_integration.py`), set `PREDICTMED_PG_TEST_URL` to a dedicated database whose name ends in `_test` (isolated via temporary schema):

```powershell
$env:PREDICTMED_PG_TEST_URL = "postgresql+psycopg://test_user:replace_me@localhost:5432/predictmed_test"
.\.venv\Scripts\python.exe -m pytest -q
```

### Frontend Tests, Lint & Build
```powershell
cd frontend
npm test
npm run lint
npm run build
```

### Reproducible Source Package
Generate a clean source archive with a SHA-256 manifest from the project root (automatically excludes `.env`, `.venv/`, `node_modules/`, databases, trained models, and temporary QA folders):

```powershell
backend\.venv\Scripts\python.exe backend\scripts\build_submission.py
```

---

## 📚 Technical Reference

<details>
<summary><strong>1. Environment Variables (Backend & Frontend)</strong></summary>

| Variable | Location | Purpose / Default |
| :--- | :--- | :--- |
| `DATABASE_URL` | `backend/.env` | PostgreSQL (`postgresql+psycopg://...`) or SQLite URL |
| `JWT_SECRET_KEY` | `backend/.env` | Signing secret (>= 32 chars; example placeholders rejected) |
| `JWT_ACCESS_TOKEN_MINUTES` | `backend/.env` | Token TTL (`30`, bounds `5–1440`) |
| `CORS_ORIGINS` | `backend/.env` | Comma-separated origins (includes `5173` & `5174` on `localhost`/`127.0.0.1`) |
| `MAX_CSV_UPLOAD_BYTES` | `backend/.env` | Lab CSV upload size cap (`5242880` = 5 MiB) |
| `DATA_DIRECTORY` | `backend/.env` | Local storage root for datasets & joblib models (`./data`) |
| `DATA_FRESHNESS_DAYS` | `backend/.env` | Optional integer age threshold for TrustGuard staleness checks |
| `TRUSTGUARD_REQUIRED_LAB_TESTS` | `backend/.env` | Optional comma-separated required analyte names |
| `PREDICTMED_PG_TEST_URL` | Shell env | Optional dedicated `*_test` PostgreSQL URL for `pytest` integration tests |
| `VITE_API_BASE_URL` | `frontend/.env` | Backend API base URL (`http://127.0.0.1:8000/api/v1`) |

</details>

<details>
<summary><strong>2. Supported CKD Analytes, Allowed Units & 44 Derived Features (v1.1)</strong></summary>

**12 Validated Laboratory Analytes** (`backend/app/services/lab_validation.py`):
`eGFR` (`ml/min/1.73m2`), `serum_creatinine` (`mg/dl`, `umol/l`), `BUN` (`mg/dl`, `mmol/l`), `UACR` (`mg/g`, `mg/mmol`), `potassium` (`mmol/l`, `meq/l`), `sodium` (`mmol/l`, `meq/l`), `bicarbonate` (`mmol/l`, `meq/l`), `serum_albumin` (`g/dl`, `g/l`), `hemoglobin` (`g/dl`, `g/l`), `phosphorus` (`mg/dl`, `mmol/l`), `calcium` (`mg/dl`, `mmol/l`), `cystatin_c` (`mg/l`).

**44 Longitudinal Features (`FEATURE_VERSION = "1.1"`)** (`backend/app/services/intelligence.py`):
Generated for **`eGFR`**, **`serum_creatinine`**, **`BUN`**, and **`UACR`** (11 metrics each, excluding unresolved quarantined rows):
`measurement_count` · `latest` · `previous` · `recent_change` · `baseline_deviation` · `slope_per_year` · `variability` · `mean_interval_days` · `max_gap_days` · `observation_frequency_per_year` · `days_since_latest`.

</details>

<details>
<summary><strong>3. Database Migrations (0001–0012), API Modules & Frontend Routes</strong></summary>

- **Alembic Migrations:** `0001_initial_schema` · `0002_auth_and_patient_foundation` · `0003_backfill_lab_provenance` · `0004_trustguard_intelligence_ml` · `0005_quarantine_correction_provenance` · `0006_unique_dataset_versions` · `0007_agentic_orchestration` · `0008_governance_and_care_coordination` · `0009_patient_assignments` · `0010_approved_model_deployment` · `0011_validation_scope_capacity` · `0012_review_coordination_assignment`
- **Backend `/api/v1` Routers:** `health` · `auth` · `users` · `patients` · `lab_results` · `intelligence` · `agents` · `review` · `monitoring`
- **Frontend Routes:** `/login`, `/register`, `/dashboard`, `/patients`, `/patients/new`, `/patients/:id`, `/laboratory`, `/laboratory/upload`, `/laboratory/batches`, `/laboratory/batches/:id`, `/trustguard/*`, `/ml/*` (`datasets`, `training`, `models`, `evaluations`, `approval`), `/agents`, `/agents/run`, `/agent-executions/:id`, `/orchestrations/*`, `/care-workflow`, `/monitoring/*` (`data`, `models`, `audit`), `/users`, `/profile`

</details>

<details>
<summary><strong>4. Test Suite Inventory (16 Backend + 4 Frontend Suites)</strong></summary>

- **Backend (`backend/tests/`):** `test_health.py` · `test_config.py` · `test_models.py` · `test_migrations.py` · `test_auth.py` · `test_patients_api.py` · `test_labs_api.py` · `test_intelligence_workflows.py` · `test_agents_api.py` · `test_agent_acceptance.py` · `test_governance_api.py` · `test_governance_completion.py` · `test_governance_regressions.py` · `test_workflow_permissions.py` · `test_postgres_integration.py` · `test_submission_readiness.py`
- **Frontend (`frontend/src/`):** `intelligence.test.jsx` · `agents.test.jsx` · `governance.test.jsx` · `workflow-permissions.test.jsx`

</details>

---

## 📖 Documentation Index

| Document | Description |
| :--- | :--- |
| [`backend/README.md`](backend/README.md) | Full backend API route tables, CSV format specs, and migration details |
| [`docs/role-workflow-guide.md`](docs/role-workflow-guide.md) | Revised 4-role operational workflow, `v1.1` feature compatibility & restrictions |
| [`docs/complete-project-readiness-audit.md`](docs/complete-project-readiness-audit.md) | Comprehensive 4-phase readiness audit, test/build verification & known limitations |
| [`docs/governance-implementation-report.md`](docs/governance-implementation-report.md) | Phase 4 human review, care coordination, audit & monitoring report |
| [`docs/agentic-implementation-report.md`](docs/agentic-implementation-report.md) | Phase 3 deterministic specialist agents & orchestration report |
| [`demo-data/laboratory-ingestion/README.md`](demo-data/laboratory-ingestion/README.md) | Synthetic lab ingestion & TrustGuard quarantine test CSV guide |
| [`demo-data/ml-software-qa/README.md`](demo-data/ml-software-qa/README.md) | Synthetic ML cohort import & QA verification guide (`40` & `1,000` row samples) |
