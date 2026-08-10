$ErrorActionPreference = "Stop"
if (!(Test-Path "config.json")) {
  Write-Host "config.json missing. Run: copy config.example.json config.json ; notepad config.json"
  exit 1
}
.\.venv\Scripts\python.exe .\pmn_local_chatgpt_worker.py --config .\config.json
