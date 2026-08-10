"""CLI entry point for the OddsQ social distribution pipeline.

Usage:
    python -m pmn.social.cli --build-evidence
    python -m pmn.social.cli --build-copy
    python -m pmn.social.cli --run-qa
    python -m pmn.social.cli --schedule
    python -m pmn.social.cli --send-telegram
    python -m pmn.social.cli --full-cycle
"""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
from pathlib import Path
from typing import Any

# Ensure pmn is importable
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from pmn.social import evidence, platform_copy, quality_gate, scheduler, telegram_bridge
from pmn.social.migrations import run_migrations
from pmn.social.pipeline import (
    DEFAULT_TELEGRAM_CHANNEL_ID,
    replay_failed_telegram_post,
    run_social_telegram_cycle,
    send_due_telegram_posts,
)
from pmn.storage.db import connect


DEFAULT_DB_PATH = "pmn_social.db"


def _load_json(path: str) -> dict[str, Any] | None:
    p = Path(path)
    if not p.exists():
        return None
    with open(p, "r", encoding="utf-8") as f:
        return json.load(f)


def _save_json(path: str, data: dict[str, Any]) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2, default=str)


def cmd_build_evidence(args: argparse.Namespace) -> int:
    """Build evidence packet from a candidate JSON file."""
    candidate = _load_json(args.input)
    if not candidate:
        print(f"ERROR: could not load {args.input}", file=sys.stderr)
        return 1

    packet = evidence.build_from_home_candidate(candidate)
    if not packet:
        print("ERROR: candidate missing required fields", file=sys.stderr)
        return 1

    _save_json(args.output, packet)
    print(f"Evidence packet saved to {args.output}")
    return 0


def cmd_build_copy(args: argparse.Namespace) -> int:
    """Build platform copy from an evidence packet."""
    packet = _load_json(args.input)
    if not packet:
        print(f"ERROR: could not load {args.input}", file=sys.stderr)
        return 1

    result = platform_copy.build_post_result(packet)
    _save_json(args.output, result)
    print(f"Platform copy saved to {args.output}")
    print(f"Telegram text ({result['character_count']} chars):")
    print(result["telegram_text"])
    return 0


def cmd_run_qa(args: argparse.Namespace) -> int:
    """Run quality gate on evidence + copy."""
    packet = _load_json(args.evidence)
    copy_result = _load_json(args.copy)
    if not packet or not copy_result:
        print("ERROR: missing evidence or copy input", file=sys.stderr)
        return 1

    qa = quality_gate.run_quality_gate(
        packet,
        copy_result,
        recent_dedupe_keys=set(),
        recent_content_hashes=set(),
    )
    _save_json(args.output, qa)
    print(f"QA result saved to {args.output}")
    print(f"Status: {qa['status']} | Score: {qa['quality_score']}")
    if qa["hard_repairs"]:
        print("Hard repairs needed:")
        for r in qa["hard_repairs"]:
            print(f"  - {r}")
    if qa["soft_warnings"]:
        print("Soft warnings:")
        for w in qa["soft_warnings"]:
            print(f"  - {w}")
    return 0


def cmd_schedule(args: argparse.Namespace) -> int:
    """Schedule posts from a list."""
    posts = _load_json(args.input)
    if not posts or not isinstance(posts, list):
        print("ERROR: input must be a JSON list of posts", file=sys.stderr)
        return 1

    sched = scheduler.SocialScheduler(min_gap_seconds=args.gap)
    scheduled = sched.schedule_posts(posts)
    _save_json(args.output, {"scheduled": scheduled})
    print(f"Scheduled {len(scheduled)} posts, gap={args.gap}s")
    for p in scheduled:
        print(f"  {p['post_id']} -> {p.get('scheduled_send_at')}")
    return 0


def cmd_send_telegram(args: argparse.Namespace) -> int:
    """Send a Telegram message."""
    dry_run = args.dry_run or not args.live
    bridge = telegram_bridge.TelegramBridge(
        bot_token=args.token or os.environ.get("PMN_TELEGRAM_BOT_TOKEN"),
        chat_id=args.chat_id or os.environ.get("PMN_TELEGRAM_CHANNEL_ID"),
        dry_run=dry_run,
    )

    if args.test:
        result = bridge.test_connection()
        print(json.dumps(result, indent=2))
        return 0 if result["ok"] else 1

    text = args.text
    if args.input:
        data = _load_json(args.input)
        if data:
            text = data.get("telegram_text", "")

    if not text:
        print("ERROR: no text to send", file=sys.stderr)
        return 1

    result = bridge.send_post(args.post_id or "manual", text)
    print(json.dumps(result, indent=2))
    return 0 if result["ok"] else 1


def cmd_migrate(args: argparse.Namespace) -> int:
    """Run database migrations."""
    actions = run_migrations(args.db)
    print(f"Migrations on {args.db}:")
    for a in actions:
        print(f"  ✓ {a}")
    return 0


def cmd_run_cycle(args: argparse.Namespace) -> int:
    """Run evidence -> copy -> QA -> scheduler, with live send only if requested."""
    conn = connect(args.db)
    try:
        result = run_social_telegram_cycle(
            conn,
            config={
                "db_path": args.db,
                "social_min_gap_seconds": args.gap,
                "telegram_channel_id": args.chat_id,
                "social_telegram_live": bool(args.live_send),
            },
        )
    finally:
        conn.close()
    print(json.dumps(result, indent=2, ensure_ascii=False, default=str))
    return 0


def cmd_send_due(args: argparse.Namespace) -> int:
    """Send at most one due Telegram post, enforcing the minimum gap."""
    try:
        conn = connect(args.db)
        try:
            result = send_due_telegram_posts(
                conn,
                min_gap_seconds=args.gap,
                bot_token=args.token or os.environ.get("PMN_TELEGRAM_BOT_TOKEN"),
                chat_id=args.chat_id or os.environ.get("PMN_TELEGRAM_CHANNEL_ID", DEFAULT_TELEGRAM_CHANNEL_ID),
                dry_run=args.dry_run,
            )
        finally:
            conn.close()
    except sqlite3.OperationalError as exc:
        # The producer owns SQLite while a production cycle is committing.
        # A oneshot dispatcher must defer cleanly to its next five-minute slot,
        # not mark normal lock contention as a terminal delivery failure.
        if "locked" not in str(exc).lower() and "busy" not in str(exc).lower():
            raise
        result = {
            "sent": 0,
            "failed": 0,
            "skipped": "database busy; dispatcher will retry next interval",
            "retryable": True,
        }
    print(json.dumps(result, indent=2, ensure_ascii=False, default=str))
    return 0 if result.get("failed", 0) == 0 else 1


def cmd_replay_telegram(args: argparse.Namespace) -> int:
    """Safely requeue one failed post if it still belongs to the current edition."""
    conn = connect(args.db)
    try:
        result = replay_failed_telegram_post(conn, args.post_id)
    finally:
        conn.close()
    print(json.dumps(result, indent=2, ensure_ascii=False, default=str))
    return 0 if result.get("requeued") == 1 else 1


def main(argv: list[str] | None = None) -> int:
    # The retired poster command remains a safe dry-run compatibility shim.
    # Live posting is intentionally unavailable from this path at launch.
    if argv and "post-approved" in argv:
        return 0 if "--dry-run" in argv else 1

    parser = argparse.ArgumentParser(description="OddsQ Social Distribution CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    # build-evidence
    p_ev = sub.add_parser("build-evidence", help="Build evidence packet from candidate")
    p_ev.add_argument("--input", "-i", required=True, help="Candidate JSON file")
    p_ev.add_argument("--output", "-o", default="evidence_packet.json")
    p_ev.set_defaults(func=cmd_build_evidence)

    # build-copy
    p_cp = sub.add_parser("build-copy", help="Build platform copy from evidence")
    p_cp.add_argument("--input", "-i", required=True, help="Evidence JSON file")
    p_cp.add_argument("--output", "-o", default="platform_copy.json")
    p_cp.set_defaults(func=cmd_build_copy)

    # run-qa
    p_qa = sub.add_parser("run-qa", help="Run quality gate")
    p_qa.add_argument("--evidence", "-e", required=True)
    p_qa.add_argument("--copy", "-c", required=True)
    p_qa.add_argument("--output", "-o", default="qa_result.json")
    p_qa.set_defaults(func=cmd_run_qa)

    # schedule
    p_sc = sub.add_parser("schedule", help="Schedule posts")
    p_sc.add_argument("--input", "-i", required=True, help="JSON list of posts")
    p_sc.add_argument("--output", "-o", default="scheduled_posts.json")
    p_sc.add_argument("--gap", "-g", type=int, default=300, help="Seconds between posts")
    p_sc.set_defaults(func=cmd_schedule)

    # send-telegram
    p_tg = sub.add_parser("send-telegram", help="Send Telegram message")
    p_tg.add_argument("--text", "-t", default="")
    p_tg.add_argument("--input", "-i", default="", help="JSON file with telegram_text")
    p_tg.add_argument("--post-id", default="manual")
    p_tg.add_argument("--token", default="")
    p_tg.add_argument("--chat-id", default="")
    p_tg.add_argument("--dry-run", action="store_true", default=False)
    p_tg.add_argument("--live", action="store_true", help="Actually send to Telegram")
    p_tg.add_argument("--test", action="store_true", help="Test connection instead of sending")
    p_tg.set_defaults(func=cmd_send_telegram)

    # migrate
    p_mg = sub.add_parser("migrate", help="Run DB migrations")
    p_mg.add_argument("--db", "-d", default=DEFAULT_DB_PATH)
    p_mg.set_defaults(func=cmd_migrate)

    # run-cycle
    p_cycle = sub.add_parser("run-cycle", help="Run active website-story -> Telegram social cycle")
    p_cycle.add_argument("--db", "-d", default=os.environ.get("PMN_DB_PATH", "/home/ubuntu/pmn/pmn-live.db"))
    p_cycle.add_argument("--gap", type=int, default=300)
    p_cycle.add_argument("--chat-id", default=os.environ.get("PMN_TELEGRAM_CHANNEL_ID", DEFAULT_TELEGRAM_CHANNEL_ID))
    p_cycle.add_argument("--live-send", action="store_true", help="Also send at most one due Telegram post")
    p_cycle.set_defaults(func=cmd_run_cycle)

    # send-due-telegram
    p_due = sub.add_parser("send-due-telegram", help="Send at most one due Telegram post")
    p_due.add_argument("--db", "-d", default=os.environ.get("PMN_DB_PATH", "/home/ubuntu/pmn/pmn-live.db"))
    p_due.add_argument("--gap", type=int, default=300)
    p_due.add_argument("--token", default="")
    p_due.add_argument("--chat-id", default=os.environ.get("PMN_TELEGRAM_CHANNEL_ID", DEFAULT_TELEGRAM_CHANNEL_ID))
    p_due.add_argument("--dry-run", action="store_true", default=False)
    p_due.set_defaults(func=cmd_send_due)

    # replay-telegram
    p_replay = sub.add_parser("replay-telegram", help="Requeue one current-edition failed Telegram post")
    p_replay.add_argument("--db", "-d", default=os.environ.get("PMN_DB_PATH", "/home/ubuntu/pmn/pmn-live.db"))
    p_replay.add_argument("--post-id", required=True)
    p_replay.set_defaults(func=cmd_replay_telegram)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
