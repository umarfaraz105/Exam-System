# Start PostgreSQL and Backend
# Run this as Administrator

Write-Host "=== Starting Exam System Servers ===" -ForegroundColor Cyan
Write-Host ""

# Start PostgreSQL
Write-Host "[1/3] Starting PostgreSQL service..." -ForegroundColor Yellow
try {
    Start-Service postgresql-x64-19
    Write-Host "SUCCESS: PostgreSQL started" -ForegroundColor Green
    Start-Sleep -Seconds 3
} catch {
    Write-Host "ERROR: Could not start PostgreSQL" -ForegroundColor Red
    Write-Host "Make sure you run this script as Administrator (Right-click > Run as Administrator)" -ForegroundColor Yellow
    pause
    exit 1
}

# Check PostgreSQL is running
$pgStatus = Get-Service postgresql-x64-19
if ($pgStatus.Status -ne "Running") {
    Write-Host "ERROR: PostgreSQL failed to start" -ForegroundColor Red
    pause
    exit 1
}

Write-Host ""
Write-Host "[2/3] Running database setup..." -ForegroundColor Yellow
cd backend
$env:PGPASSWORD = "YOUR_POSTGRES_SUPERUSER_PASSWORD"   # replace with your postgres password
$PSQL = "C:\Program Files\PostgreSQL\19\bin\psql.exe"

# Create user and database if they don't exist
& $PSQL -U postgres -c "CREATE USER exam WITH PASSWORD 'exam';" 2>$null
& $PSQL -U postgres -c "CREATE DATABASE exam OWNER exam;" 2>$null

# Run migrations
Write-Host "Running migrations..." -ForegroundColor Cyan
python -m alembic upgrade head

# Seed data
Write-Host "Seeding demo data..." -ForegroundColor Cyan
python -m app.seed.run

Write-Host "SUCCESS: Database ready" -ForegroundColor Green
Write-Host ""

# Start backend
Write-Host "[3/3] Starting backend server..." -ForegroundColor Yellow
Write-Host ""
Write-Host "Backend API: http://localhost:8000" -ForegroundColor Green
Write-Host "API Docs: http://localhost:8000/docs" -ForegroundColor Green
Write-Host "Frontend: http://localhost:5173" -ForegroundColor Green
Write-Host ""
Write-Host "Press Ctrl+C to stop the server" -ForegroundColor Yellow
Write-Host ""

python -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
