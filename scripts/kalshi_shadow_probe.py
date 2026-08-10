#!/usr/bin/env python3
"""Read-only Kalshi shadow collection audit.

This command never writes the PMN database or public output. It prints compact
provider, normalization, unit, lifecycle, and memory evidence for an operator.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

try:
    import resource
except ImportError:  # pragma: no cover - Windows operator compatibility
    resource = None

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from pmn.collectors.kalshi import collect_all  # noqa: E402
from pmn.normalizers.kalshi import normalize_kalshi_payload  # noqa: E402


def build_summary(*, include_series: bool = False) -> dict:
    payload = collect_all(include_series=include_series)
    records = normalize_kalshi_payload(payload)
    probability_count = sum(row.get("probability") is not None for row in records)
    max_rss_kib = (
        int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss) if resource is not None else None
    )
    return {
        "collection": payload["_meta"],
        "normalization": {
            "record_count": len(records),
            "probability_count": probability_count,
            "probability_coverage_pct": (
                round(100.0 * probability_count / len(records), 2) if records else 0.0
            ),
            "status_counts": dict(Counter(row.get("status") for row in records)),
            "category_counts": dict(Counter(row.get("category") for row in records)),
            "event_identity_count": sum(bool(row.get("event_id")) for row in records),
            "event_context_count": sum(bool(row.get("event_title")) for row in records),
            "series_identity_count": sum(bool(row.get("series_ticker")) for row in records),
            "normalizer_rejection_count": len(payload.get("markets", [])) - len(records),
            "generic_volume_nonzero": sum(float(row.get("volume_24h") or 0) > 0 for row in records),
            "contract_volume_nonzero": sum(
                float(row.get("volume_24h_contracts") or 0) > 0 for row in records
            ),
            "dollar_liquidity_nonzero": sum(
                float(row.get("liquidity_dollars") or 0) > 0 for row in records
            ),
            "all_shadow_only": all(row.get("shadow_only") is True for row in records),
            "any_public_eligible": any(row.get("public_eligible") is True for row in records),
        },
        "process": {"maximum_resident_set_kib": max_rss_kib},
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--include-series",
        action="store_true",
        help="Fetch bounded exact series details; disabled by default for VPS safety.",
    )
    args = parser.parse_args()
    print(json.dumps(build_summary(include_series=args.include_series), indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
