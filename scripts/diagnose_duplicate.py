"""Capture the pre-QA public payload and run QA to identify duplicates."""
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

os.environ.setdefault("PMN_HERMES_ENABLED", "1")
os.environ.setdefault("PMN_HERMES_PROVIDER", "kimi-coding")
os.environ.setdefault("PMN_HERMES_MODEL", "kimi-k2.7-code")
os.environ.setdefault("PMN_HERMES_MAX_TURNS", "1")
os.environ.setdefault("PMN_HERMES_TIMEOUT_SECONDS", "300")
os.environ.setdefault("PMN_PUBLISH_SOCIAL", "0")
os.environ.setdefault("PMN_SOCIAL_TELEGRAM_LIVE", "0")

from pmn.publish.frontend import publish_frontend_v2 as _orig
from pmn.orchestrator.runner import run_once
from pmn.operator.public_qa import evaluate_home_payload
import pmn.orchestrator.jobs_gen2 as jg

CAPTURE_PATH = ROOT / "out" / "diagnostic_home.json"

def patched_publish_frontend_v2(*args, **kwargs):
    kwargs.setdefault("enforce_qa", False)
    path = _orig(*args, **kwargs)
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    CAPTURE_PATH.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
    qa = evaluate_home_payload(payload)
    print("QA STATUS:", qa.get("status"), "safe_to_publish:", qa.get("safe_to_publish"))
    print("QA RISKS:", qa.get("risks"))
    print("QA WARNINGS:", qa.get("warnings"))
    if "Duplicate public surface items detected" in " ".join(qa.get("risks", [])):
        from pmn.operator.public_qa import _surface_items, _item_key
        seen = {}
        for surface, item in _surface_items(payload):
            key = _item_key(item)
            if key and key in seen and surface in {"breaking", "trending"}:
                print("DUPLICATE:")
                print("  first:", seen[key])
                print("  second:", (surface, item.get("slug"), item.get("marketId"), item.get("signalId"), item.get("surfaceDedupeKey"), item.get("headline")))
            seen[key] = (surface, item.get("slug"), item.get("marketId"), item.get("signalId"), item.get("surfaceDedupeKey"), item.get("headline"))
    return path

jg.publish_frontend_v2 = patched_publish_frontend_v2

results = run_once()
print("Cycle complete. Total seconds:", results.get("_timing", {}).get("total_seconds"))
print("Captured payload:", CAPTURE_PATH)
qa = results.get("public_qa", {})
print("Final QA:", qa.get("status"), qa.get("safe_to_publish"))
