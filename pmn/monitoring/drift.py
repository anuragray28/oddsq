"""PMN drift detection.

Detects when source APIs, volume distributions, topic mixes, or engagement
patterns shift unexpectedly.
"""

from __future__ import annotations

import json
import math
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any


@dataclass
class DriftReport:
    generated_at: str
    alerts: list[dict[str, Any]]
    summary: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            "generated_at": self.generated_at,
            "alerts": self.alerts,
            "summary": self.summary,
        }


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _parse_dt(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc)
    s = str(value).strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:
        return None


def _zscore(current: float, mean: float, std: float) -> float:
    if std == 0:
        return 0.0
    return (current - mean) / std


def check_source_api_drift(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Detect if source APIs have changed response patterns."""
    alerts = []
    since = (_now() - timedelta(hours=24)).isoformat().replace("+00:00", "Z")

    for source in ("polymarket", "kalshi", "galaxy"):
        row = conn.execute(
            "SELECT COUNT(*) as cnt FROM source_health WHERE source = ? AND last_success_at >= ?",
            (source, since),
        ).fetchone()
        if row and row["cnt"] == 0:
            alerts.append({
                "type": "source_api_drift",
                "severity": "high",
                "source": source,
                "message": f"No successful fetches for {source} in last 24h",
            })

    return alerts


def check_volume_distribution_drift(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Detect if volume distribution has shifted."""
    alerts = []
    now = _now()
    recent_since = (now - timedelta(hours=24)).isoformat().replace("+00:00", "Z")
    baseline_since = (now - timedelta(days=7)).isoformat().replace("+00:00", "Z")

    recent = conn.execute(
        "SELECT volume_24h FROM market_snapshots WHERE observed_at >= ? AND volume_24h IS NOT NULL",
        (recent_since,),
    ).fetchall()
    baseline = conn.execute(
        "SELECT volume_24h FROM market_snapshots WHERE observed_at >= ? AND observed_at < ? AND volume_24h IS NOT NULL",
        (baseline_since, recent_since),
    ).fetchall()

    recent_vols = [float(r["volume_24h"]) for r in recent if r["volume_24h"] is not None]
    base_vols = [float(b["volume_24h"]) for b in baseline if b["volume_24h"] is not None]

    if len(recent_vols) < 10 or len(base_vols) < 30:
        return alerts

    recent_mean = sum(recent_vols) / len(recent_vols)
    base_mean = sum(base_vols) / len(base_vols)
    base_std = math.sqrt(sum((x - base_mean) ** 2 for x in base_vols) / len(base_vols))

    z = _zscore(recent_mean, base_mean, base_std)
    if abs(z) > 2.5:
        alerts.append({
            "type": "volume_distribution_drift",
            "severity": "medium" if abs(z) < 4 else "high",
            "message": f"24h mean volume shifted by {z:.2f} sigma vs 7-day baseline",
            "recent_mean": round(recent_mean, 2),
            "baseline_mean": round(base_mean, 2),
        })

    return alerts


def check_topic_mix_drift(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Detect if topic mix has shifted unusually."""
    alerts = []
    now = _now()
    recent_since = (now - timedelta(hours=24)).isoformat().replace("+00:00", "Z")

    rows = conn.execute(
        "SELECT category, COUNT(*) as cnt FROM markets m "
        "JOIN market_snapshots s ON m.market_id = s.market_id "
        "WHERE s.observed_at >= ? GROUP BY category",
        (recent_since,),
    ).fetchall()

    total = sum(r["cnt"] for r in rows)
    if total < 10:
        return alerts

    for r in rows:
        frac = r["cnt"] / total
        if r["category"] and frac > 0.6:
            alerts.append({
                "type": "topic_mix_drift",
                "severity": "low",
                "category": r["category"],
                "message": f"{r['category']} represents {frac:.0%} of active markets",
            })

    return alerts


def check_engagement_collapse(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Detect if engagement has collapsed."""
    alerts = []
    since = (_now() - timedelta(hours=72)).isoformat().replace("+00:00", "Z")

    row = conn.execute(
        "SELECT COUNT(*) as cnt FROM story_events WHERE ts >= ?",
        (since,),
    ).fetchone()

    if row and row["cnt"] is not None and row["cnt"] < 10:
        alerts.append({
            "type": "engagement_collapse",
            "severity": "medium",
            "message": f"Only {row['cnt']} events in last 72h — possible tracking issue or low traffic",
        })

    return alerts


def check_reporter_phrase_repetition(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Detect if reporter is repeating phrases too much."""
    alerts = []
    since = (_now() - timedelta(hours=24)).isoformat().replace("+00:00", "Z")

    rows = conn.execute(
        "SELECT headline FROM stories WHERE published_at >= ? AND status = 'published'",
        (since,),
    ).fetchall()

    headlines = [r["headline"] or "" for r in rows]
    if len(headlines) < 5:
        return alerts

    from collections import Counter
    # Check for repeated starting phrases
    starts = Counter()
    for h in headlines:
        words = h.split()[:3]
        if words:
            starts[" ".join(words).lower()] += 1

    for phrase, count in starts.most_common(3):
        if count >= 3 and len(headlines) >= 5:
            alerts.append({
                "type": "reporter_phrase_repetition",
                "severity": "low",
                "phrase": phrase,
                "message": f"'{phrase}' starts {count} of {len(headlines)} recent headlines",
            })

    return alerts


def detect_drift(conn: sqlite3.Connection) -> DriftReport:
    """Run all drift detectors and produce a report."""
    alerts = []
    alerts.extend(check_source_api_drift(conn))
    alerts.extend(check_volume_distribution_drift(conn))
    alerts.extend(check_topic_mix_drift(conn))
    alerts.extend(check_engagement_collapse(conn))
    alerts.extend(check_reporter_phrase_repetition(conn))

    severity_counts = {"high": 0, "medium": 0, "low": 0}
    for a in alerts:
        severity_counts[a.get("severity", "low")] = severity_counts.get(a.get("severity", "low"), 0) + 1

    summary = {
        "total_alerts": len(alerts),
        "high_severity": severity_counts["high"],
        "medium_severity": severity_counts["medium"],
        "low_severity": severity_counts["low"],
        "healthy": len(alerts) == 0,
    }

    return DriftReport(
        generated_at=_now().isoformat().replace("+00:00", "Z"),
        alerts=alerts,
        summary=summary,
    )


def write_drift_report(report: DriftReport, out_dir: str | Path = "out/evals") -> Path:
    """Write drift report to disk."""
    dest = Path(out_dir)
    dest.mkdir(parents=True, exist_ok=True)
    path = dest / "drift_report.json"
    path.write_text(json.dumps(report.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
    return path
