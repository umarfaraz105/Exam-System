# PostgreSQL Setup Script for Exam System
$ErrorActionPreference = "Continue"
$PGPASSWORD = "YOUR_POSTGRES_SUPERUSER_PASSWORD"   # replace with your postgres password
$PSQL = "C:\Program Files\PostgreSQL\19\bin\psql.exe"

Write-Host "=== Starting PostgreSQL Setup ===" -ForegroundColor Cyan

# Step 1: Start PostgreSQL
Write-Host "`n[1/5] Starting PostgreSQL service..."
Start-Service postgresql-x64-19 -ErrorAction SilentlyContinue
Start-Sleep -Seconds 2

# Step 2: Create user
Write-Host "`n[2/5] Creating user 'exam'..."
$env:PGPASSWORD = $PGPASSWORD
& $PSQL -U postgres -c "DROP USER IF EXISTS exam;" 2>&1 | Out-Null
& $PSQL -U postgres -c "CREATE USER exam WITH PASSWORD 'exam';"

# Step 3: Create database
Write-Host "`n[3/5] Creating database 'exam'..."
& $PSQL -U postgres -c "DROP DATABASE IF EXISTS exam;" 2>&1 | Out-Null
& $PSQL -U postgres -c "CREATE DATABASE exam OWNER exam;"

# Step 4: Test connection
Write-Host "`n[4/5] Testing connection..."
$env:PGPASSWORD = "exam"
& $PSQL -U exam -d exam -c "SELECT current_database();"

Write-Host "`n[5/5] Database setup complete!" -ForegroundColor Green
Write-Host "`nNext: Run migrations and seed data" -ForegroundColor Cyan
