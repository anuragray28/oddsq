#!/usr/bin/env python3
"""Read-only live audit for bounded Polymarket/Kalshi mapping retrieval."""

from __future__ import annotations

import argparse
import gc
import hashlib
import json
import os
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any

try:
    import resource
except ImportError:  # pragma: no cover - Windows operator compatibility
    resource = None

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from pmn.collectors.kalshi import collect_all as collect_kalshi
from pmn.collectors.polymarket import collect_all as collect_polymarket
from pmn.cross_venue.candidates import hydrate_exact_provider_details, select_mapping_candidates
from pmn.cross_venue.relationships import build_proposition_evidence, validate_relationship
from pmn.normalizers.kalshi import normalize_kalshi_payload


def _poly_minimal(row: dict[str, Any]) -> dict[str, Any] | None:
    identity = str(row.get("id") or "").strip()
    question = str(row.get("question") or row.get("title") or "").strip()
    if not identity or not question:
        return None
    events = row.get("events") if isinstance(row.get("events"), list) else []
    event = next((item for item in events if isinstance(item, dict)), {})
    return {
        "source": "Polymarket",
        "source_market_id": identity,
        "source_event_id": str(event.get("id") or "").strip() or None,
        "market_id": f"polymarket:{identity}",
        "question": question,
        "category": row.get("category") or event.get("category") or "WORLD",
        "market_end_date": row.get("endDate") or event.get("endDate"),
        "active": row.get("active", True),
        "closed": row.get("closed", False),
        "archived": row.get("archived", False),
        "volume_24h": row.get("volume24hr") or row.get("volume24h") or 0,
        "liquidity": row.get("liquidityNum") or row.get("liquidity") or 0,
    }


def _fingerprinted_detail(detail: dict[str, Any]) -> dict[str, Any]:
    evidence = build_proposition_evidence(detail)
    rules = "\n".join(
        str(detail.get(key) or "") for key in ("rules_primary", "rules_secondary")
    ).strip()
    resolution = detail.get("resolution_source")
    return {
        "source": detail.get("source"),
        "source_market_id": detail.get("source_market_id"),
        "title": detail.get("question") or detail.get("title"),
        "close_time": detail.get("close_time"),
        "outcomes": detail.get("outcomes"),
        "resolution_source": resolution,
        "rules_complete": evidence.get("rules_complete"),
        "rules_length": len(rules),
        "raw_rules_sha256": hashlib.sha256(rules.encode("utf-8")).hexdigest() if rules else None,
        "identity": detail.get("raw_identity"),
    }


def main(*, check_only: bool = False) -> int:
    if check_only:
        print(json.dumps({"imports": "ok", "mode": "shadow-read-only"}, sort_keys=True))
        return 0
    started = time.monotonic()
    poly_started = time.monotonic()
    poly_payload = collect_polymarket(include_events=False)
    if poly_payload.get("_meta", {}).get("complete") is not True:
        raise RuntimeError("Polymarket traversal was incomplete")
    poly_records = [
        projected
        for row in poly_payload.get("markets", [])
        if isinstance(row, dict)
        if (projected := _poly_minimal(row)) is not None
    ]
    poly_meta = dict(poly_payload.get("_meta") or {})
    poly_duration = time.monotonic() - poly_started
    del poly_payload
    gc.collect()

    kalshi_started = time.monotonic()
    kalshi_payload = collect_kalshi(include_events=True, include_series=False)
    if kalshi_payload.get("_meta", {}).get("complete") is not True:
        raise RuntimeError("Kalshi traversal was incomplete")
    kalshi_records = normalize_kalshi_payload(kalshi_payload)
    kalshi_meta = dict(kalshi_payload.get("_meta") or {})
    kalshi_duration = time.monotonic() - kalshi_started

    mapping_started = time.monotonic()
    max_candidates = int(os.environ.get("PMN_CROSS_VENUE_MAX_SHADOW_CANDIDATES", "200"))
    candidates = select_mapping_candidates(
        poly_records,
        kalshi_records,
        max_candidates_total=max_candidates,
        max_records_per_source=int(os.environ.get("PMN_CROSS_VENUE_MAX_RECORDS_PER_SOURCE", "8000")),
    )
    mapping_duration = time.monotonic() - mapping_started
    del kalshi_payload
    gc.collect()

    detail_limit = max(0, min(int(os.environ.get("PMN_CROSS_VENUE_DETAIL_SAMPLE", "5")), 10))
    detail_results: list[dict[str, Any]] = []
    detail_failures: list[dict[str, str]] = []
    for candidate in candidates[:detail_limit]:
        try:
            hydrated = hydrate_exact_provider_details(candidate)
            left = hydrated["details"]["left"]
            right = hydrated["details"]["right"]
            # Live pairs have not been canonically reviewed. Exact equivalence
            # must therefore fail even when their titles look identical.
            decision = validate_relationship(
                build_proposition_evidence(left),
                build_proposition_evidence(right),
                "exact_equivalent",
            )
            detail_results.append({
                "pair_key": candidate["pair_key"],
                "title_similarity": candidate["title_similarity"],
                "left": _fingerprinted_detail(left),
                "right": _fingerprinted_detail(right),
                "exact_equivalence_accepted": decision["accepted"],
                "exact_rejection_reasons": decision["rejection_reasons"],
            })
        except Exception as exc:
            detail_failures.append({
                "pair_key": " | ".join(candidate.get("pair_key") or []),
                "error": f"{type(exc).__name__}: {exc}",
            })

    result = {
        "mode": "shadow-read-only",
        "public_eligible": False,
        "database_writes": 0,
        "publication_writes": 0,
        "telegram_writes": 0,
        "duration_seconds": round(time.monotonic() - started, 3),
        "polymarket": {
            "duration_seconds": round(poly_duration, 3),
            "raw_market_count": poly_meta.get("market_count"),
            "minimal_record_count": len(poly_records),
            "market_pages": poly_meta.get("market_pages"),
            "complete": poly_meta.get("complete"),
        },
        "kalshi": {
            "duration_seconds": round(kalshi_duration, 3),
            "raw_market_count": kalshi_meta.get("market_count"),
            "normalized_record_count": len(kalshi_records),
            "market_pages": kalshi_meta.get("market_pages"),
            "event_pages": kalshi_meta.get("event_pages"),
            "complete": kalshi_meta.get("complete"),
            "request_telemetry": kalshi_meta.get("request_telemetry"),
        },
        "retrieval": {
            "duration_seconds": round(mapping_duration, 3),
            "candidate_count": len(candidates),
            "candidate_cap": max_candidates,
            "maximum_records_per_source": int(
                os.environ.get("PMN_CROSS_VENUE_MAX_RECORDS_PER_SOURCE", "8000")
            ),
            "category_pairs": dict(Counter(
                f"{row['left'].get('category')}|{row['right'].get('category')}" for row in candidates
            )),
            "sample": candidates[:10],
        },
        "exact_detail_audit": {
            "requested": min(detail_limit, len(candidates)),
            "succeeded": len(detail_results),
            "failed": len(detail_failures),
            "results": detail_results,
            "failures": detail_failures,
            "any_exact_equivalence_accepted": any(
                item["exact_equivalence_accepted"] for item in detail_results
            ),
        },
        "process": {
            "maximum_resident_set_kib": (
                resource.getrusage(resource.RUSAGE_SELF).ru_maxrss if resource is not None else None
            ),
        },
    }
    print(json.dumps(result, indent=2, sort_keys=True, default=str))
    if result["exact_detail_audit"]["any_exact_equivalence_accepted"]:
        raise RuntimeError("unreviewed live pair passed exact-equivalence gate")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="validate imports without network access")
    args = parser.parse_args()
    raise SystemExit(main(check_only=args.check))
