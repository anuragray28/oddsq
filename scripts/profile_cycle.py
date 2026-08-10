import json
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from pmn.orchestrator.config import load_config, get_db_path
from pmn.storage.db import connect
from pmn.orchestrator.jobs import (
    job_detect_signals,
    job_fetch_sources,
    job_health_snapshot,
    job_normalize_and_store,
)
from pmn.orchestrator.jobs_gen2 import (
    job_apply_event_thinking_decisions,
    job_curate_signals_gen2,
    job_detect_heisenberg_long_window_signals,
    job_engine_pipeline_gen2,
    job_event_thinking_layer,
    job_publish_frontend_gen2,
)


LOG_PATH = REPO_ROOT / "out" / "logs" / "cycle-profile.log"


def log(message: str) -> None:
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    with LOG_PATH.open("a", encoding="utf-8") as fh:
        fh.write(message + "\n")


def main() -> None:
    cfg = load_config()
    conn = connect(get_db_path(cfg))
    steps = [
        ("fetch", lambda: job_fetch_sources(cfg)),
        ("normalize", lambda: job_normalize_and_store(cfg, conn)),
        ("event_thinking", lambda: job_event_thinking_layer(cfg, conn)),
        ("detect", lambda: job_detect_signals(cfg, conn)),
        ("detect_heisenberg_long", lambda: job_detect_heisenberg_long_window_signals(cfg, conn)),
        ("event_thinking_apply", lambda: job_apply_event_thinking_decisions(cfg, conn)),
        ("curate", lambda: job_curate_signals_gen2(cfg, conn)),
        ("engine", lambda: job_engine_pipeline_gen2(cfg, conn)),
        ("publish_frontend", lambda: job_publish_frontend_gen2(cfg, conn)),
        ("health", lambda: job_health_snapshot(cfg)),
    ]
    log("=== profile start ===")
    try:
        for name, fn in steps:
            start = time.time()
            log(f"START {name}")
            result = fn()
            elapsed = round(time.time() - start, 2)
            preview = json.dumps(result, ensure_ascii=False, default=str)[:1000]
            log(f"END {name} {elapsed}s {preview}")
        conn.commit()
    except Exception as exc:
        log(f"FAIL {type(exc).__name__}: {exc}")
        raise
    finally:
        conn.close()
        log("=== profile end ===")


if __name__ == "__main__":
    main()
