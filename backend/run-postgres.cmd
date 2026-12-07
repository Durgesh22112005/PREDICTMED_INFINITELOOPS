@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo Virtual environment not found. Create it and install requirements first.
    exit /b 1
)

if not exist ".env" (
    echo .env not found. Copy .env.example to .env and configure DATABASE_URL first.
    exit /b 1
)

".venv\Scripts\python.exe" -c "from app.core.config import get_settings; url=get_settings().database_url or ''; assert url.startswith('postgresql'), 'DATABASE_URL in .env must use PostgreSQL'; print('Using PostgreSQL configured in .env')"
if errorlevel 1 (
    echo PostgreSQL configuration check failed. Review DATABASE_URL in .env.
    exit /b 1
)

".venv\Scripts\python.exe" -m alembic upgrade head
if errorlevel 1 (
    echo Database migration failed. See the Alembic error above.
    exit /b 1
)

".venv\Scripts\python.exe" -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
