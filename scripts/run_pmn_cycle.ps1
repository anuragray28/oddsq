$ErrorActionPreference = "Stop"

$RepoRoot = Split-Path -Parent $PSScriptRoot
$LogDir = Join-Path $RepoRoot "out\logs"
$LogPath = Join-Path $LogDir "pmn-cycle.log"

New-Item -ItemType Directory -Force -Path $LogDir | Out-Null

function Write-CycleLog {
    param([string]$Message)
    $stamp = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
    Add-Content -LiteralPath $LogPath -Value "[$stamp] $Message"
}

Write-CycleLog "=== PMN cycle start ==="

Push-Location $RepoRoot
try {
    @'
import json
from pmn.orchestrator.config import load_config
from pmn.orchestrator.locks import acquire_lock, release_lock
from pmn.orchestrator.runner import run_once
from pmn.orchestrator.state import save_cycle_result

cfg = load_config()
if not acquire_lock():
    print(json.dumps({"status": "skipped", "reason": "lock_busy"}, indent=2))
else:
    try:
        res = run_once(cfg)
        save_cycle_result(res)
        print(json.dumps(res, indent=2, default=str))
    finally:
        release_lock()
'@ | python - 2>&1 | Tee-Object -FilePath $LogPath -Append | Out-Null

    Write-CycleLog "=== PMN cycle completed ==="
}
catch {
    Write-CycleLog "=== PMN cycle failed: $($_.Exception.Message) ==="
    throw
}
finally {
    Pop-Location
}
