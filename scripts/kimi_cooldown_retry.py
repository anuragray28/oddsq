"""Wait 5 minutes, then retry a minimal Kimi readiness request."""
from pathlib import Path
import os
import subprocess
import sys
import time
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

def utc() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")

cooldown_seconds = 5 * 60
print(f"[{utc()}] Kimi quota reported. Sleeping {cooldown_seconds}s before retry...")
time.sleep(cooldown_seconds)

env = os.environ.copy()
env["PMN_HERMES_ENABLED"] = "1"
env["PMN_HERMES_PROVIDER"] = "kimi-coding"
env["PMN_HERMES_MODEL"] = "kimi-k2.7-code"
env["PMN_HERMES_MAX_TURNS"] = "1"
env["PMN_HERMES_TIMEOUT_SECONDS"] = "60"

hermes_bin = Path.home() / ".local" / "bin" / "hermes"

print(f"[{utc()}] Retrying minimal Kimi readiness request...")
proc = subprocess.run(
    [str(hermes_bin), "chat", "-Q", "--provider", "kimi-coding", "-m", "kimi-k2.7-code", "--max-turns", "1", "-q", "Reply exactly with the single word OK."],
    capture_output=True, text=True, env=env, timeout=90
)
print(f"[{utc()}] exit_code={proc.returncode}")
print(f"[{utc()}] stdout={proc.stdout.strip()[-200:]}")
print(f"[{utc()}] stderr={proc.stderr.strip()[-500:]}")
if proc.returncode == 0 and "OK" in proc.stdout:
    print(f"[{utc()}] KIMI_READY")
else:
    print(f"[{utc()}] KIMI_BLOCKED")
