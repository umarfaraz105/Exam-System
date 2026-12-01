@echo off
echo ========================================
echo Starting Exam System - Complete Setup
echo ========================================
echo.

REM Start PostgreSQL Service
echo [1/4] Starting PostgreSQL...
net start postgresql-x64-19
if errorlevel 1 (
    echo WARNING: Could not start PostgreSQL - may need to run as Administrator
    echo.
    echo Right-click this file and select "Run as administrator"
    pause
    exit /b 1
)
echo PostgreSQL started successfully!
timeout /t 2 /nobreak >nul

REM Setup database if needed
echo.
echo [2/4] Setting up database...
cd backend
powershell -ExecutionPolicy Bypass -File setup-database.ps1
cd ..

REM Run migrations and seed
echo.
echo [3/4] Running migrations and seeding data...
cd backend
python -m alembic upgrade head
if errorlevel 1 (
    echo ERROR: Migrations failed
    pause
    exit /b 1
)
python -m app.seed.run
cd ..

REM Start both frontend and backend
echo.
echo [4/4] Starting servers...
echo.
echo Backend will start at: http://localhost:8000
echo Frontend is at: http://localhost:5173
echo.
echo Press Ctrl+C to stop servers
echo.

REM Start backend in this window
cd backend
python -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
