@echo off
setlocal
cd /d "%~dp0"
set "DATABASE_URL=sqlite+pysqlite:///./predictmed.db"

if not exist ".venv\Scripts\python.exe" (
    echo Virtual environment not found. Create it and install requirements first.
    exit /b 1
)

".venv\Scripts\python.exe" -m alembic upgrade head
if errorlevel 1 (
    echo Database migration failed. See the Alembic error above.
    exit /b 1
)

".venv\Scripts\python.exe" -m uvicorn app.main:app --reload
