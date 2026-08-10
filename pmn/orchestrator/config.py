"""Load PMN config from pmn.local.json + env vars.

Env vars always override file values.
"""

import json
import os
from pathlib import Path
from typing import Any


def _env_bool(name: str) -> bool | None:
    raw = os.environ.get(name)
    if raw is None or raw == "":
        return None
    return str(raw).strip().lower() in {"1", "true", "yes", "on", "y"}


def _env_int(name: str) -> int | None:
    raw = os.environ.get(name)
    if raw is None or raw == "":
        return None
    try:
        return int(raw)
    except ValueError:
        return None


def _apply_env_overrides(config: dict[str, Any]) -> dict[str, Any]:
    """Apply production env overrides promised by the module contract.

    OWNER_CORE makes social/token switches operationally important: environment
    flags must be able to force production-safe behavior even if an older local
    JSON file drifts. Generated-image cycle support has been removed from PMN.
    """
    env_sources = os.environ.get("PMN_SOURCES", "").strip()
    if env_sources:
        config["sources"] = [x.strip() for x in env_sources.split(",") if x.strip()]
    bool_overrides = {
        "PMN_HERMES_ENABLED": "hermes_enabled",
        "PMN_EDITORIAL_JUDGE_ENABLED": "editorial_judge_enabled",
        "PMN_PUBLISH_SOCIAL": "publish_social",
        "PMN_PUBLIC_QA_ENABLED": "public_qa_enabled",
        "PMN_RESEARCH_FETCH_ENABLED": "research_fetch_enabled",
        "PMN_MARKET_INTEL_LIFECYCLE_ENABLED": "market_intel_lifecycle_enabled",
        "PMN_KALSHI_SHADOW_ENABLED": "kalshi_shadow_enabled",
        "PMN_KALSHI_PUBLIC_ENABLED": "kalshi_public_enabled",
        "PMN_KALSHI_CONSOLIDATED_CANDLES_ENABLED": "kalshi_consolidated_candles_enabled",
        "PMN_REQUIRE_ALL_CONFIGURED_SOURCES": "require_all_configured_sources",
        "PMN_LEGACY_SIGNAL_PIPELINE_ENABLED": "legacy_signal_pipeline_enabled",
    }
    for env_name, key in bool_overrides.items():
        value = _env_bool(env_name)
        if value is not None:
            config[key] = value
    int_overrides = {
        "PMN_CYCLE_INTERVAL_SECONDS": "cycle_interval_seconds",
        "PMN_FINAL_PUBLIC_GATE_REQUIRED_SCORE": "final_public_gate_required_score",
        "PMN_RESEARCH_MAX_FETCHES_PER_CYCLE": "research_max_fetches_per_cycle",
        "PMN_SOCIAL_MIN_GAP_SECONDS": "social_min_gap_seconds",
        "PMN_LIFECYCLE_LOW_MONEY_SCAN_STATE_WRITE_BUDGET": "lifecycle_low_money_scan_state_write_budget",
        "PMN_LIFECYCLE_RUNTIME_BUDGET_SECONDS": "lifecycle_runtime_budget_seconds",
        "PMN_LIFECYCLE_COMMIT_INTERVAL_MARKETS": "lifecycle_commit_interval_markets",
    }
    for env_name, key in int_overrides.items():
        value = _env_int(env_name)
        if value is not None:
            config[key] = value
    if os.environ.get("PMN_TELEGRAM_CHANNEL_ID"):
        config["telegram_channel_id"] = os.environ["PMN_TELEGRAM_CHANNEL_ID"].strip()
    env_required_sources = os.environ.get("PMN_REQUIRED_SOURCES", "").strip()
    if env_required_sources:
        config["required_sources"] = [
            source.strip() for source in env_required_sources.split(",") if source.strip()
        ]
    if os.environ.get("PMN_SOCIAL_TELEGRAM_LIVE"):
        config["social_telegram_live"] = _env_bool("PMN_SOCIAL_TELEGRAM_LIVE")
    return config


def _repo_root() -> Path:
    return Path(__file__).resolve().parent.parent.parent


def _config_path() -> Path:
    env = os.environ.get("PMN_CONFIG_PATH", "")
    if env:
        return Path(env)
    return _repo_root() / "pmn.local.json"


def load_config() -> dict[str, Any]:
    """Load config from pmn.local.json, falling back to defaults."""
    defaults = {
        "db_path": None,
        "out_dir": None,
        "stories_dir": None,
        "api_out_dir": None,
        "social_queue": None,
        "archive_dir": None,
        "cycle_interval_seconds": 14400,
        "fetch_timeout": 30,
        "fetch_retries": 2,
        "store_raw_json": False,
        # Every market receives current state. Only meaningful markets need a
        # full SQLite history row; native fields and CLOB provide the windows.
        "snapshot_history_min_volume_24h": 10_000,
        "archive_raw": False,
        "retention_days_raw": 7,
        "retention_days_jobs": 30,
        "retention_days_snapshots": 1,
        "source_stale_grace_hours": 24,
        "retention_days_hourly": 45,
        "retention_days_daily": 400,
        # Verification successes are reproducible from current data. Keep a
        # short operational window and retain failures longer for diagnosis.
        "retention_days_scan_ledger": 4,
        # Some long-window checks are deliberately scheduled up to 72 hours
        # ahead. Keep successful evidence for 96 hours and independently
        # protect every future next_check_at row in the cleanup predicate.
        "retention_ledger_success_hours": 96,
        "retention_ledger_failure_days": 7,
        "retention_days_scan_queue": 3,
        "retention_days_movement_evidence": 7,
        "retention_movement_raw_json_hours": 24,
        "retention_days_market_tombstones": 30,
        # Public, social, feedback, and training references are protected by
        # retention itself. Unreferenced candidate diagnostics are short lived.
        "retention_days_signals": 7,
        "retention_signal_decision_compact_hours": 24,
        "retention_days_event_thinking": 14,
        "retention_days_prediction_logs": 14,
        "retention_days_feature_store": 14,
        "retention_days_ai_decisions": 14,
        "retention_days_rejected_editorial_cache": 7,
        "retention_raw_max_bytes": 250 * 1024 * 1024,
        # Retention runs outside publishing by default. It remains bounded so
        # an idle maintenance pass cannot pressure the 2 GB VPS.
        "retention_max_rows_per_table": 10_000,
        "retention_batch_rows": 1_000,
        "retention_max_seconds_per_table": 12.0,
        "retention_max_seconds_total": 45.0,
        "retention_sql_progress_ops": 2_000,
        "retention_archive_max_batches": 1,
        "retention_require_mysql_archive": True,
        "retention_min_cycle_headroom_seconds": 90,
        "retention_backlog_retry_seconds": 120,
        # Schema migrations belong to deployment, never to the recurring
        # two-minute idle maintenance timer.
        "retention_apply_schema": False,
        "retention_enabled": True,
        "retention_interval_hours": 1,
        "retention_run_in_cycle": False,
        "retention_cold_market_prune_enabled": True,
        # A stale flag is written only after a complete venue traversal. Two
        # days therefore covers a missed pull while preventing dead identities
        # and their recalculable children from dominating the hot database.
        "retention_cold_market_grace_days": 2,
        "retention_cold_market_batch_rows": 10_000,
        "retention_state_path": None,
        "storage_watch_hours": 72,
        "storage_db_budget_bytes": 6 * 1024 * 1024 * 1024,
        # Finite runaway guard. The Gamma API is capped at 100 rows/page;
        # 750 pages cannot cover the known 136k+ active-market universe.
        "max_pages_per_source": 2000,
        # Gamma market rows already contain their parent event. Avoid fetching
        # a duplicate nested event tree on the small production VPS.
        "polymarket_fetch_events": False,
        "required_sources": None,
        # A combined-source release is atomic. If one configured venue fails
        # normalization, retain the last complete edition instead of silently
        # publishing a page with that venue removed.
        "require_all_configured_sources": True,
        "signal_windows": ["1h", "6h", "24h", "7d", "30d"],
        "publish_frontend": True,
        "publish_api": True,
        "publish_social": False,
        "social_min_gap_seconds": 300,
        "telegram_channel_id": "-1004374024587",
        "social_telegram_live": False,
        # Runtime PMN_SOURCES can enable Kalshi. Its shadow/public gates remain
        # explicit and are independently overridable from systemd.
        "sources": ["polymarket"],
        "kalshi_shadow_enabled": False,
        "kalshi_public_enabled": False,
        "kalshi_consolidated_candles_enabled": False,
        "kalshi_legacy_history_concurrency": 3,
        # The canonical public path reads market_window_scan_ledger directly.
        # Keep the historical 14-window signals pipeline available only as an
        # explicit rollback path; running both duplicates millions of lookups.
        "legacy_signal_pipeline_enabled": False,
        "event_thinking_enabled": True,
        "event_thinking_min_activity": 10_000,
        # Deterministic event grouping is uncapped. Paid verification/writing
        # budgets remain independently bounded.
        "event_thinking_limit": 0,
        "event_thinking_cache_ttl_hours": 12,
        # Candidate ranking computes bounded features on demand. Materializing
        # historical features for every one of ~77k markets is redundant.
        "extract_features": False,
        # The old Heisenberg integration remains installed only for rollback.
        # It is never in the active production dependency graph.
        "heisenberg_enabled": False,
        "heisenberg_long_history_enabled": False,
        "heisenberg_event_budget": 0,
        "heisenberg_sync_fallback_enabled": False,
        "polymarket_clob_history_enabled": True,
        # 0 means all lifecycle- and money-eligible six-hour markets. Keep
        # throughput bounded with concurrency/rate control, not silent data loss.
        "polymarket_clob_history_max_candidates": 0,
        "polymarket_clob_history_concurrency": 4,
        # Production lifecycle bounds leave room for normalization and atomic
        # publication inside the hourly schedule. A rare overrun reuses only a
        # recent, previously complete ledger rather than reaching the watchdog.
        "lifecycle_low_money_scan_state_write_budget": 10_000,
        "lifecycle_runtime_budget_seconds": 24 * 60,
        "lifecycle_six_hour_runtime_budget_seconds": 8 * 60,
        "lifecycle_commit_interval_markets": 5_000,
        "curation_lookback_hours": 2,
        "hermes_enabled": False,
        "hermes_command": "~/.local/bin/hermes",
        "hermes_provider": "openai-codex",
        "hermes_model": "gpt-5.5",
        "hermes_timeout_seconds": 120,
        "hermes_max_turns": 2,
        "editorial_judge_enabled": False,
        "editorial_judge_provider": None,
        "editorial_judge_model": None,
        "editorial_judge_timeout_seconds": 120,
        "research_fetch_enabled": True,
        "research_max_fetches_per_cycle": 24,
        "story_review_interval_hours": 1,
        "public_qa_enabled": True,
        "component_health_report_enabled": True,
        "token_roi_report_enabled": True,
        "daily_operator_report_enabled": True,
        "final_public_gate_required_score": 9.0,
    }
    path = _config_path()
    if path.exists():
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
            merged = dict(defaults)
            merged.update(loaded)
            return _apply_env_overrides(merged)
        except Exception:
            pass
    return _apply_env_overrides(defaults)


def get_db_path(config: dict[str, Any] | None = None) -> str:
    env = os.environ.get("PMN_DB_PATH", "")
    if env:
        return env
    cfg = config or load_config()
    return cfg.get("db_path") or str(_repo_root() / "pmn.db")


def get_out_dir(config: dict[str, Any] | None = None) -> Path:
    env = os.environ.get("PMN_OUT_DIR", "")
    if env:
        return Path(env)
    cfg = config or load_config()
    p = cfg.get("out_dir")
    return Path(p) if p else _repo_root() / "out"
