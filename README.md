# PredictMed

Clinical decision-support software with patient records, laboratory ingestion, TrustGuard validation, longitudinal features, governed ML training, six deterministic specialist agents, human review, care coordination and audit monitoring.

Use Python 3.11 and a supported Node version matching `frontend/package.json` (tested with Node 24.16). PostgreSQL is the normal application database. SQLite fixtures are isolated software tests.

## Local setup

Configure `backend/.env` from `backend/.env.example`, set the PostgreSQL connection and a randomly generated JWT secret. Never submit the real `.env`. Start PostgreSQL before running migrations. After migration, create a local administrator from `backend` with `.venv\Scripts\python.exe -m app.cli create-admin` and follow its prompts.

```powershell
cd backend
py -3.11 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements-lock.txt
.venv\Scripts\python.exe -m alembic upgrade head
.\run-postgres.cmd
```

In a second terminal, configure `frontend/.env` from `.env.example`, then run:

```powershell
cd frontend
npm ci
npm run dev -- --host 127.0.0.1 --port 5174 --strictPort
```

Open http://127.0.0.1:5174. The example CORS configuration permits both local hostnames on ports 5173 and 5174.

## Verification and submission

See [the submission verification report](docs/submission-readiness-verification.md) for current results and remaining clinical/operational limitations. Older phase audit documents describe their verification dates.

Run backend tests from `backend` with `.venv\Scripts\python.exe -m pytest -q`. To include PostgreSQL integration tests, set `PREDICTMED_PG_TEST_URL` to a dedicated database whose name ends in `_test`. Those tests use an isolated temporary schema. Do not point tests at the application database. Run `npm test`, `npm run lint` and `npm run build` from `frontend`.

Build the source package from the project root:

```powershell
backend\.venv\Scripts\python.exe backend\scripts\build_submission.py
```

The ZIP includes new and modified source files from the working tree, migrations, tests, documentation, synthetic CSV fixtures and dependency locks. It excludes credentials, databases, trained artifacts, temporary QA data and installed dependencies. A SHA-256 manifest records its exact source contents. Build it again after changing source files. Clinical predictions require independently validated data, evaluation policy and explicit reviewer approval; the bundled synthetic data demonstrates software behavior only.
