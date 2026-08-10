$ErrorActionPreference = "Stop"
Write-Host "[PMN] Creating Python virtual environment..."
python -m venv .venv
Write-Host "[PMN] Installing dependencies..."
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Write-Host "[PMN] Installing Playwright Chromium..."
.\.venv\Scripts\python.exe -m playwright install chromium
Write-Host "[PMN] Setup complete. Copy config.example.json to config.json and edit it."
