<div align="center">

# PredictMed — CKD Deterioration Intelligence

**Governed clinical decision-support platform combining data quality validation, longitudinal feature engineering, explainable ML, deterministic specialist agents, and human-in-the-loop care coordination.**

Built by **Team INFINITELOOPS**

![Python](https://img.shields.io/badge/Python-3.11-3776AB?style=for-the-badge&logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.168-009688?style=for-the-badge&logo=fastapi&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16%2B-336791?style=for-the-badge&logo=postgresql&logoColor=white)
![React](https://img.shields.io/badge/React-18-61DAFB?style=for-the-badge&logo=react&logoColor=black)
![Vite](https://img.shields.io/badge/Vite-6-646CFF?style=for-the-badge&logo=vite&logoColor=white)
![scikit-learn](https://img.shields.io/badge/scikit--learn-ML%20%2B%20SHAP-F7931E?style=for-the-badge&logo=scikitlearn&logoColor=white)

[Architecture](#-system-architecture) •
[Capabilities](#-platform-phases--capabilities) •
[RBAC & Workflow](#-role-based-access-control-rbac) •
[Quick Start](#-quick-start-local-development) •
[Testing](#-verification--testing) •
[Docs](#-documentation-index)

</div>

---

> [!IMPORTANT]
> **Clinical & Governance Notice:** PredictMed is a **human-in-the-loop clinical decision-support software system**, not an autonomous diagnostic or prescribing engine.
> - **Explicit model gate:** Trained ML models remain inactive until a `CLINICAL_REVIEWER` reviews evaluation evidence and explicitly activates a single deployment slot.
> - **No fabricated outputs:** When no approved model, verified dataset, or explanation artifact exists, endpoints explicitly return status states (such as `MODEL_NOT_TRAINED` or `EXPLANATION_UNAVAILABLE`).
> - **Synthetic QA fixtures:** All CSV files under [`demo-data/`](demo-data/) are synthetic software-test datasets and do not establish clinical model validity.

---

## Overview

Chronic Kidney Disease (CKD) monitoring requires tracking noisy longitudinal lab records, catching data-entry errors before modeling, enforcing strict role boundaries across clinical and data teams, and keeping every automated insight auditable by a clinician.

**PredictMed** solves this across four integrated layers:

1. **Traceable Ingestion & Patient History** — Capture demographics, sourced diagnoses, and single or bulk CSV laboratory observations while preserving row-level provenance and validation errors.
2. **TrustGuard Quality Gate & Governed ML** — Quarantine suspect observations without deleting source records, derive versioned longitudinal features (`v1.1` excludes unresolved quarantine), train leakage-checked Logistic Regression / Random Forest models, and generate SHAP explanations.
3. **Six Deterministic Local Agents** — Run transparent, reproducible Python specialist agents (no external LLM dependency) with persisted step traces, idempotency keys, retries, and evidence links.
4. **Human Review, Care Gaps & Drift Monitoring** — Route predictions and quality alerts into clinical review queues, reviewer-approved follow-up interventions, correlation-tracked audit logs (`X-Correlation-ID`), and Kolmogorov–Smirnov feature drift checks.

---

## System Architecture

```mermaid
flowchart LR
    UI["React 18 + Vite UI<br/>(Role-Gated Workspaces)"] -->|JWT + X-Correlation-ID| API["FastAPI /api/v1<br/>(RBAC + Patient Assignment Checks)"]

    subgraph Core["Backend Services & Governance Pipeline"]
        direction TB
        P1["1. Ingestion & Records<br/>Patients, Diagnoses, Lab CSV"]
        P2["2. TrustGuard & Features<br/>Non-Destructive Quarantine + v1.1 Features"]
        P3["3. Governed ML & SHAP<br/>Dataset QA -> Train -> Reviewer Activation"]
        P4["4. 6 Deterministic Agents<br/>Ordered Orchestration + Evidence Graph"]
        P5["5. Human Review & Care Gaps<br/>Reviewer Decisions + Follow-Up Approvals"]
        P1 --> P2 --> P3 --> P4 --> P5
    end

    API --> Core
    Core --> DB[("PostgreSQL 16+ / SQLite QA<br/>Alembic Migrations 0001–0012")]
    Core --> ART["Local Artifact Store<br/>(Datasets + Joblib Models + Audit Logs)"]
```

---

## Platform Phases & Capabilities

### Phase 1 — Core Foundation, RBAC & Laboratory Ingestion
- **Authentication & Sessions:** Argon2 password hashing (`pwdlib[argon2]`), signed JWT access tokens (`PyJWT`), session tracking, and token revocation on logout or account deactivation.
- **Patient & Clinical Records:** Paginated search, patient demographics, sourced CKD diagnoses, and chronological lab histories scoped by role and per-patient assignments.
- **CSV Ingestion Engine:** Validates headers, analyte units (no silent unit conversion), and row limits (`MAX_CSV_UPLOAD_BYTES`, default 5 MiB), retaining row-level error reports per ingestion batch.

### Phase 2 — TrustGuard, Feature Store & Governed ML
- **TrustGuard Validation:** Flags missingness, unit mismatches, duplicates, stale records (`DATA_FRESHNESS_DAYS`), and statistical warnings. Computes documented data-quality scores (`100 × (1 − unique rows with data-entry errors / rows checked)`) and quarantines erroneous rows rather than deleting them.
- **Correction & Revalidation:** Analysts/reviewers correct quarantined records with full provenance and re-run validation to release eligible observations back into feature generation.
- **Leakage-Aware ML Pipeline:** Dataset imports enforce explicit feature mapping, target label definition, prediction horizon, and group/time split columns. Supports Logistic Regression and Random Forest training with held-out metrics, calibration summaries, and SHAP explanations.
- **Reviewer-Gated Deployment:** A single active `model_deployments` slot controls prediction availability; newly trained models never overwrite the active clinical model automatically.

### Phase 3 — Six Deterministic Specialist Agents
All agents run locally in deterministic Python (`backend/app/services/agents.py`) and reuse persisted Phase 2 services, writing immutable `agent_executions`, `agent_steps`, and `agent_evidence` records:

| Code | Specialist Agent | Core Responsibility |
| --- | --- | --- |
| `data_quality` | **Data Quality Agent** | Summarizes TrustGuard validation scores, missingness, issues, and quarantine actions |
| `trend_shift` | **Trend Shift Agent** | Analyzes longitudinal lab changes, patient baselines, and observation gaps |
| `feature_selection` | **Feature Selection Agent** | Evaluates available derived features, reliability, and metadata-based leakage risks |
| `model_evaluation` | **Model Evaluation Agent** | Reports persisted held-out metrics, calibration evidence, and configured deployment gates |
| `explanation` | **Explanation Agent** | Summarizes persisted predictions and actual SHAP feature attributions when available |
| `review_prioritization` | **Review Prioritization Agent** | Computes transparent review priority suggestions while retaining `human_review_required: true` |

### Phase 4 — Clinical Review, Care Coordination & Monitoring
- **Human Review Queue:** Supports `PENDING` → `IN_REVIEW` → `APPROVED` / `REJECTED` / `ESCALATED` transitions with mandatory reviewer assignment, notes, and linked evidence snapshots.
- **Care Gaps & Follow-Up Interventions:** Evidence-linked care-gap suggestions (`OPEN`, `ASSIGNED`, `IN_PROGRESS`, `COMPLETED`, `CLOSED`) whose follow-up actions require explicit `CLINICAL_REVIEWER` or `ADMIN` approval before a Care Manager can mark completion.
- **Audit & Drift Monitoring:** Admin audit logs (`X-Correlation-ID` on every response), data-quality trends, model evaluation tracking, and two-sample Kolmogorov–Smirnov (`scipy`) drift checks between imported reference columns and persisted patient features.

---

## Role-Based Access Control (RBAC)

Access is enforced on **both backend API endpoints and frontend routes** (see [`docs/role-workflow-guide.md`](docs/role-workflow-guide.md)):

| Role | Primary Responsibilities | Key Restrictions |
| --- | --- | --- |
| **Admin** | Manage user accounts, assign patients/reviewers/care managers, inspect audit logs, import labs, train/inspect ML records, record governance approvals, revoke model activation | Cannot record diagnoses/CKD stage, request new patient predictions, or activate models |
| **Clinical Reviewer** | Record diagnoses & labs for assigned patients, correct quarantine, **approve & activate ML models**, request predictions, run agents/orchestrations, decide review & follow-up approvals | Cannot manage user accounts or grant patient access; cannot decide another reviewer's assigned case |
| **Care Manager** | Register/maintain basic patient demographics, view assigned patients & saved predictions, open review requests, schedule & complete **approved** follow-up care-gap actions | Cannot record diagnoses/labs, import lab CSVs, request predictions, approve models, or make clinical decisions |
| **Data Analyst** | Correct/revalidate **reference-only** TrustGuard quarantine scopes, import ML datasets, train models, inspect evaluations & data/model monitoring | Cannot open patient clinical pages, view patient identities, request predictions, or activate models |

---

## Tech Stack

| Component | Stack & Key Libraries |
| --- | --- |
| **API Server** | Python 3.11 · FastAPI · Starlette · Uvicorn · Pydantic v2 · pydantic-settings |
| **Database & Migrations** | PostgreSQL 16+ (`psycopg[binary]` 3) · SQLAlchemy 2.0 · Alembic (`0001`–`0012`) · SQLite (local/test isolation) |
| **Data Science & ML** | Pandas · NumPy · SciPy · scikit-learn · joblib · SHAP |
| **Frontend SPA** | React 18 · Vite 6 · React Router 7 · Axios · Recharts · Lucide React |
| **QA & Tooling** | `pytest` · `httpx` · `vitest` · `@testing-library/react` · `jsdom` · `eslint` · Docker Compose |

---

## Repository Structure

```text
PredictMed(InfiniteLoops)/
├── backend/
│   ├── alembic/versions/          # 12 additive schema & backfill migrations (0001–0012)
│   ├── app/
│   │   ├── api/v1/endpoints/      # health, auth, users, patients, lab_results, intelligence, agents, review, monitoring
│   │   ├── core/                  # Settings, DB engine, logging, correlation IDs, Argon2/JWT security
│   │   ├── models/                # SQLAlchemy ORM models (Phase 1–4 + agent orchestration)
│   │   ├── schemas/               # Pydantic v2 request/response contracts
│   │   ├── services/              # TrustGuard, ingestion, intelligence, ML training, deployment, SHAP, agents, audit
│   │   ├── cli.py                 # Admin bootstrap CLI (`create-admin`)
│   │   └── main.py                # FastAPI entrypoint & CORS/correlation middleware
│   ├── scripts/build_submission.py# Reproducible source-archive packager with SHA-256 manifest
│   ├── tests/                     # Backend unit, migration, API, permission & PostgreSQL integration suites
│   ├── docker-compose.yml         # Optional PostgreSQL 16 Alpine service
│   ├── requirements-lock.txt      # Pinned dependency lockfile
│   ├── run-postgres.cmd           # Windows launcher (PostgreSQL + Alembic + Uvicorn)
│   └── run-local.cmd              # Windows launcher (Docker-free SQLite demo mode)
├── frontend/
│   ├── src/
│   │   ├── app/                   # Router & role-protected workspace shell (`App.jsx`)
│   │   ├── components/            # Layout sidebar/topbar, forms, loading/error states, route guards
│   │   ├── pages/                 # Dashboard, Patients, Lab/CSV, TrustGuard, ML, Agents, Care Workflow, Monitoring, Users
│   │   ├── services/              # Axios API client & domain service modules
│   │   └── *.test.jsx             # Vitest component & permission suites
│   └── package.json
├── demo-data/
│   ├── laboratory-ingestion/      # Valid & intentionally erroneous synthetic lab CSVs + patient inputs
│   └── ml-software-qa/            # Deterministic synthetic ML QA cohorts (40-row smoke & 1000-row sample)
├── docs/                          # Role workflow guide, phase implementation reports & readiness audits
└── README.md
```

<details>
<summary><strong>Explore Backend API Domains & Frontend Workspaces</strong></summary>

### Backend API Prefixes (`/api/v1`)
- `health` — Service & database connectivity probes (`/health`, `/health/db`)
- `auth` & `users` — Registration, login, session logout, profile updates, Admin account & role management
- `patients` — Patient CRUD, search, history, sourced diagnoses, and assignment management
- `lab_results` — Single lab entry, patient lab timeline, CSV batch ingestion & row-error inspection
- `intelligence` — TrustGuard runs/issues/quarantine/corrections, patient timelines/features, ML datasets, training, evaluations, model approval/activation, predictions & SHAP explanations
- `agents` — Specialist agent catalog, single execution, execution history/evidence, retries & ordered orchestrations
- `review` — Review case queue, assignments, status decisions, notes, evidence, care gaps & follow-up interventions
- `monitoring` — Data quality summaries, model monitoring, KS drift checks/events & Admin audit logs

### Frontend Routes (`frontend/src/app/App.jsx`)
- `/login`, `/register`, `/dashboard`, `/profile`
- `/patients`, `/patients/new`, `/patients/:id`
- `/laboratory`, `/laboratory/upload`, `/laboratory/batches`, `/laboratory/batches/:id`
- `/trustguard`, `/trustguard/runs`, `/trustguard/issues`, `/trustguard/quarantine`, `/trustguard/reports`
- `/ml/datasets`, `/ml/training`, `/ml/models`, `/ml/evaluations`, `/ml/approval`
- `/agents`, `/agents/run`, `/agent-executions/:id`, `/orchestrations`, `/orchestrations/history`, `/orchestrations/:id`
- `/care-workflow`
- `/monitoring/data`, `/monitoring/models`, `/monitoring/audit`
- `/users`

</details>

---

## Quick Start (Local Development)

### Prerequisites
- **Python 3.11**
- **Node.js** matching [`frontend/package.json`](frontend/package.json) (`^22.22.2 || ^24.15.0 || >=26`, tested on Node 24.16)
- **PostgreSQL 16+** (local service or Docker Desktop via `docker compose up -d postgres` in `backend/`)

### 1. Start the Backend (`backend/`)
1. Create `backend/.env` from [`backend/.env.example`](backend/.env.example):
   - Set `DATABASE_URL` to your PostgreSQL instance.
   - Set `JWT_SECRET_KEY` to a random secret of **at least 32 characters** (example placeholders are rejected).
   - Never commit `.env`.
2. Install dependencies, apply migrations, and launch Uvicorn (Windows PowerShell):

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
- **Interactive Docs:** `http://127.0.0.1:8000/docs` (Swagger) · `http://127.0.0.1:8000/redoc` (ReDoc)
- **Docker-free SQLite mode:** Run `.\run-local.cmd` in `backend/` to use a local `predictmed.db` SQLite file instead of PostgreSQL.

### 2. Start the Frontend (`frontend/`)
1. Copy [`frontend/.env.example`](frontend/.env.example) to `frontend/.env` (`VITE_API_BASE_URL=http://127.0.0.1:8000/api/v1`).
2. Install packages and start Vite:

```powershell
cd frontend
npm ci
npm run dev -- --host 127.0.0.1 --port 5174 --strictPort
```

Open **`http://127.0.0.1:5174`**. The default `CORS_ORIGINS` in [`backend/.env.example`](backend/.env.example) allows both `localhost` and `127.0.0.1` on ports `5173` and `5174`.

---

## Verification & Testing

### Backend Test Suite
Runs against isolated in-memory or temporary SQLite databases (never point test commands at your development database):

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -q
```

To also execute PostgreSQL integration tests, set `PREDICTMED_PG_TEST_URL` to a dedicated database whose name ends in `_test` (isolated via temporary schema):

```powershell
$env:PREDICTMED_PG_TEST_URL = "postgresql+psycopg://test_user:replace_me@localhost:5432/predictmed_test"
.\.venv\Scripts\python.exe -m pytest -q
```

### Frontend Tests, Lint & Production Build
```powershell
cd frontend
npm test
npm run lint
npm run build
```

---

## Synthetic Demo Data & Packaging

- **Lab Ingestion Fixtures:** [`demo-data/laboratory-ingestion/README.md`](demo-data/laboratory-ingestion/README.md) — includes valid observations, intentionally invalid rows for TrustGuard quarantine testing, and patient registration inputs.
- **ML Software QA Fixtures:** [`demo-data/ml-software-qa/README.md`](demo-data/ml-software-qa/README.md) — includes 40-row (`software-only-ml-smoke.csv`) and 1,000-row (`software-only-ml-1000.csv`) deterministic synthetic cohorts with exact import field instructions.
- **Source Package Builder:** Run from the repository root to produce a clean ZIP archive (excluding `.env`, databases, trained models, temporary QA artifacts, and `.venv`/`node_modules`) with a SHA-256 manifest:

```powershell
backend\.venv\Scripts\python.exe backend\scripts\build_submission.py
```

---

## Documentation Index

| Document | Purpose |
| --- | --- |
| [`backend/README.md`](backend/README.md) | Backend configuration, API route tables, CSV format, and migration notes |
| [`docs/role-workflow-guide.md`](docs/role-workflow-guide.md) | End-to-end 4-role workflow, model compatibility (`v1.1`), and access boundaries |
| [`docs/complete-project-readiness-audit.md`](docs/complete-project-readiness-audit.md) | Full 4-phase project audit, test/build results, and known limitations |
| [`docs/governance-implementation-report.md`](docs/governance-implementation-report.md) | Phase 4 human review, care-gap coordination, audit, and monitoring report |
| [`docs/agentic-implementation-report.md`](docs/agentic-implementation-report.md) | Phase 3 deterministic specialist agents and orchestration architecture |
| [`demo-data/laboratory-ingestion/README.md`](demo-data/laboratory-ingestion/README.md) | Synthetic laboratory CSV ingestion test guide |
| [`demo-data/ml-software-qa/README.md`](demo-data/ml-software-qa/README.md) | Synthetic ML dataset import & model QA guide |
