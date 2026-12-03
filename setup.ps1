$ErrorActionPreference = "Stop"

if (-not (Test-Path ".venv\Scripts\python.exe")) {
    Write-Host "Creating Python virtual environment (.venv)..."
    python -m venv .venv
}

Write-Host "Installing Python dependencies..."
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

Write-Host "Running Alembic migrations and interactive demo setup..."
.\.venv\Scripts\python.exe -m scripts.setup

Write-Host "Running ML evaluation..."
.\.venv\Scripts\python.exe -m app.ml.training

Write-Host "Setup complete. Launch Spark Watch with .\run.ps1"
