# Complete Backend Setup Script
Write-Host "=== Exam System Backend Setup ===" -ForegroundColor Cyan

$backendDir = "C:\Users\umarf\OneDrive\Desktop\test site\exam-system-merged\exam-system\backend"
cd $backendDir

Write-Host "`n[1/3] Running database migrations..." -ForegroundColor Yellow
python -m alembic upgrade head

Write-Host "`n[2/3] Seeding demo data..." -ForegroundColor Yellow
python -m app.seed.run

Write-Host "`n[3/3] Starting backend server..." -ForegroundColor Yellow
Write-Host "Backend will start at http://localhost:8000" -ForegroundColor Green
Write-Host "API docs at http://localhost:8000/docs" -ForegroundColor Green
Write-Host "`nPress Ctrl+C to stop the server`n" -ForegroundColor Yellow
python -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
