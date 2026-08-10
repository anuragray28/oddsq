"""Variant generation, storage, and selection for PMN stories.

Produces multiple headline/subtitle/body variants, stores them in the
story_variants table, and selects the highest-quality variant that passes
the editorial quality gate.
"""

from __future__ import annotations

import json
import sqlite3
from typing import Any, Callable

from ..storage.db import make_id, utc_now
from .quality_gate import QualityGate
from .schema import Story


def _money(value: float | int | None) -> str:
    try:
        n = float(value or 0)
    except (TypeError, ValueError):
        return "n/a"
    if n >= 1_000_000_000:
        return f"${n / 1_000_000_000:.1f}B"
    if n >= 1_000_000:
        return f"${n / 1_000_000:.1f}M"
    if n >= 1_000:
        return f"${n / 1_000:.0f}K"
    return f"${n:.0f}"


def _prob_display(value: float | None) -> str:
    return f"{value:.0f}%" if value is not None else "N/A"


def _event_phrase(question: str | None) -> str:
    """Convert common question grammar into a readable event phrase."""
    import re
    text = re.sub(r"\s+", " ", str(question or "").strip())
    text = re.sub(r"\?+$", "", text).strip()
    lower = text.lower()
    if lower.startswith("will "):
        subject = text[5:].strip()
        subject = re.sub(r"\bwin\b", "winning", subject, count=1, flags=re.I)
        subject = re.sub(r"\bbe\b", "being", subject, count=1, flags=re.I)
        return subject
    return text


def _generate_headline_variant(packet: dict[str, Any], base_story: Story, idx: int) -> str:
    """Deterministic headline variant generation."""
    base = str(base_story.get("headline", ""))
    if not base:
        base = _event_phrase(packet.get("market", {}).get("question"))

    prob = packet.get("probability", {})
    attention = packet.get("attention", {})
    current_prob = prob.get("current")
    volume = attention.get("volume_24h")
    event = _event_phrase(packet.get("market", {}).get("question"))
    trigger = packet.get("signal", {}).get("trigger_type")
    raw_signal = packet.get("_raw_signal", {})
    delta = raw_signal.get("delta_points") or prob.get("delta_24h") or 0
    direction = "rises" if delta > 0 else "falls" if delta < 0 else "moves"

    if idx == 0:
        return base
    if trigger == "new_high_volume_market" and current_prob is not None:
        if idx == 1:
            return f"First read: {event} opens at {_prob_display(current_prob)}"
        if idx == 2 and volume:
            return f"First read: {event} opens on {_money(volume)} flow"
    if current_prob is not None and abs(float(delta or 0)) >= 0.05:
        if idx == 1:
            return f"{event} odds {direction} {abs(float(delta)):.0f} points to {_prob_display(current_prob)}"
        if idx == 2 and trigger == "threshold_crossing":
            return f"{event} crosses to {_prob_display(current_prob)} after a {abs(float(delta)):.0f}-point move"
    if idx == 1 and current_prob is not None:
        return f"At {_prob_display(current_prob)}, {event}"
    if idx == 2 and volume:
        return f"On {_money(volume)} flow, {event}"
    return base


def _generate_subtitle_variant(packet: dict[str, Any], base_story: Story, idx: int) -> str:
    """Deterministic subtitle variant generation."""
    base = str(base_story.get("subtitle", ""))
    if idx == 0:
        return base

    prob = packet.get("probability", {})
    attention = packet.get("attention", {})
    current_prob = prob.get("current")
    volume = attention.get("volume_24h")
    liquidity = attention.get("liquidity")
    stats: list[str] = []
    if current_prob is not None:
        stats.append(f"{current_prob:.0f}% implied odds")
    if volume:
        stats.append(f"{_money(volume)} 24h volume")
    if liquidity:
        stats.append(f"{_money(liquidity)} liquidity")
    if stats:
        return f"The price is a live read on crowd expectations. {'; '.join(stats)}."
    return base


def _generate_body_variant(packet: dict[str, Any], base_story: Story, idx: int) -> str:
    """Deterministic body variant generation."""
    base = str(base_story.get("body", ""))
    if idx == 0:
        return base

    prob = packet.get("probability", {})
    signal = packet.get("signal", {})
    current_prob = prob.get("current")
    trigger = signal.get("trigger_type", "")
    delta = prob.get("delta_24h") or 0
    direction = "risen" if delta > 0 else "fallen" if delta < 0 else "shifted"

    sentences: list[str] = ["The price is a live read on crowd expectations around a defined future event."]
    if trigger == "major_repricing" and abs(delta) >= 5:
        sentences.append(f"The board has {direction} {abs(delta):.0f} probability points over 24h, enough to change editorial priority.")
    elif trigger == "velocity_delta":
        sentences.append("The move happened quickly over the past hour.")
    elif trigger == "threshold_crossing":
        sentences.append("The market crossed a key probability threshold, a level PMN treats as a change in consensus.")
    if current_prob is not None:
        sentences.append(f"Current market-implied probability is {current_prob:.0f}%.")
    sentences.append("Market-implied probability is not certainty -- conditions can change quickly.")
    return " ".join(sentences)


def generate_variants(
    packet: dict[str, Any],
    writer_fn: Callable[[dict[str, Any]], Story],
) -> dict[str, Any]:
    """Generate multiple headline, subtitle, and body variants.

    Returns a dict with keys:
        - headlines: list of 3 headline strings
        - subtitles: list of 2 subtitle strings
        - bodies: list of 2 body strings
        - base_story: the base Story object from writer_fn
    """
    base_story = writer_fn(packet)

    headlines = []
    subtitles = []
    bodies = []

    for i in range(3):
        h = _generate_headline_variant(packet, base_story, i)
        if h and h not in headlines:
            headlines.append(h)
    while len(headlines) < 3:
        headlines.append(headlines[-1] if headlines else "")

    for i in range(2):
        s = _generate_subtitle_variant(packet, base_story, i)
        if s and s not in subtitles:
            subtitles.append(s)
    while len(subtitles) < 2:
        subtitles.append(subtitles[-1] if subtitles else "")

    for i in range(2):
        b = _generate_body_variant(packet, base_story, i)
        if b and b not in bodies:
            bodies.append(b)
    while len(bodies) < 2:
        bodies.append(bodies[-1] if bodies else "")

    return {
        "headlines": headlines,
        "subtitles": subtitles,
        "bodies": bodies,
        "base_story": base_story,
    }


def store_variants(
    conn: sqlite3.Connection,
    story_id: str,
    variants: dict[str, Any],
    writer_version: str,
) -> list[str]:
    """Store all variant combinations into the story_variants table.

    Creates 3x2x2 = 12 rows (or fewer if components are missing).
    Returns the list of inserted variant IDs.
    """
    headlines = variants.get("headlines", [])
    subtitles = variants.get("subtitles", [])
    bodies = variants.get("bodies", [])
    base = variants.get("base_story", Story({}))

    signal_id = base.get("signal_id")
    market_id = base.get("market_id")
    inserted_ids: list[str] = []
    stamp = utc_now().replace("-", "").replace(":", "").replace(".", "")

    for hi, headline in enumerate(headlines):
        for si, subtitle in enumerate(subtitles):
            for bi, body in enumerate(bodies):
                variant_id = make_id(
                    "var", stamp, story_id[-12:], f"h{hi}s{si}b{bi}"
                )
                conn.execute(
                    """
                    INSERT INTO story_variants (
                        id, story_id, signal_id, market_id,
                        variant_type, headline, subtitle, body,
                        writer_version, quality_score, selected, created_at, metadata_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        variant_id,
                        story_id,
                        signal_id,
                        market_id,
                        f"h{hi}_s{si}_b{bi}",
                        headline,
                        subtitle,
                        body,
                        writer_version,
                        None,
                        0,
                        utc_now(),
                        json.dumps({"source": "variants.generate"}, ensure_ascii=False),
                    ),
                )
                inserted_ids.append(variant_id)

    conn.commit()
    return inserted_ids


def select_best_variant(
    conn: sqlite3.Connection,
    story_id: str,
    quality_gate: QualityGate,
) -> dict[str, Any] | None:
    """Select the highest-scoring variant that passes the quality gate.

    Evaluates all stored variants for the story and returns the best one
    as a dict, or None if none pass.
    """
    rows = conn.execute(
        """
        SELECT * FROM story_variants
        WHERE story_id = ?
        ORDER BY created_at DESC
        """,
        (story_id,),
    ).fetchall()

    if not rows:
        return None

    market_id = rows[0]["market_id"]
    recent_headlines = get_recent_headlines(conn, n=50, exclude_market_id=market_id)
    best: dict[str, Any] | None = None
    best_score = -1.0

    for row in rows:
        story = Story({
            "story_id": story_id,
            "signal_id": row["signal_id"],
            "market_id": row["market_id"],
            "headline": row["headline"],
            "subtitle": row["subtitle"],
            "body": row["body"],
            "probability": None,
            "delta_points": 0,
            "caveat": "",
            "source_url": "",
        })
        result = quality_gate.evaluate(story, packet=None, recent_headlines=recent_headlines)

        # Update stored quality score for traceability
        conn.execute(
            "UPDATE story_variants SET quality_score = ? WHERE id = ?",
            (result["score"], row["id"]),
        )

        if result["passed"] and result["score"] > best_score:
            best_score = result["score"]
            best = dict(row)
            best["_quality"] = result

    conn.commit()
    return best


def get_recent_headlines(
    conn: sqlite3.Connection,
    n: int = 50,
    exclude_market_id: str | None = None,
) -> list[str]:
    """Fetch recent story headlines to avoid repetition.

    When a market gets follow-up coverage, we only compare against other markets.
    That keeps the anti-repetition guard focused on newsroom churn instead of
    legitimate updates on the same board.
    """
    if exclude_market_id:
        rows = conn.execute(
            """
            SELECT headline FROM stories
            WHERE headline IS NOT NULL AND headline != ''
              AND COALESCE(market_id, '') != ?
            ORDER BY published_at DESC, story_id DESC
            LIMIT ?
            """,
            (exclude_market_id, n),
        ).fetchall()
    else:
        rows = conn.execute(
            """
            SELECT headline FROM stories
            WHERE headline IS NOT NULL AND headline != ''
            ORDER BY published_at DESC, story_id DESC
            LIMIT ?
            """,
            (n,),
        ).fetchall()
    return [r["headline"] for r in rows]
