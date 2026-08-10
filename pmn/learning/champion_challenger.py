"""Safe champion / challenger promotion gate."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ..storage.db import connect
from .model_registry import promote_to_champion


def _load_metrics(model_id: str, conn) -> dict[str, Any]:
    """Load evaluation metrics from the eval report file or metadata JSON fallback."""
    row = conn.execute(
        "SELECT eval_report_path, metadata_json FROM model_versions WHERE id = ?",
        (model_id,),
    ).fetchone()
    if not row:
        return {}
    report_path = row["eval_report_path"]
    if report_path and Path(report_path).exists():
        try:
            return json.loads(Path(report_path).read_text(encoding="utf-8"))
        except Exception:
            pass
    meta = row["metadata_json"]
    if meta:
        try:
            return json.loads(meta)
        except Exception:
            pass
    return {}


def evaluate_challenger(
    challenger_id: str,
    champion_id: str,
    conn,
) -> dict[str, Any]:
    """Compare challenger to champion and decide whether to promote.

    Promotion rules:
        - Challenger precision must be *strictly greater* than champion precision.
        - Challenger weird_fpr must *not increase* (<= champion weird_fpr).
    """
    champ_metrics = _load_metrics(champion_id, conn) or {}
    chall_metrics = _load_metrics(challenger_id, conn) or {}

    champ_precision = float(champ_metrics.get("precision", 0.0))
    chall_precision = float(chall_metrics.get("precision", 0.0))
    champ_weird_fpr = float(champ_metrics.get("weird_fpr", 1.0))
    chall_weird_fpr = float(chall_metrics.get("weird_fpr", 1.0))

    reasons: list[str] = []
    promote = False

    if chall_precision > champ_precision:
        reasons.append(f"precision improved ({chall_precision:.4f} > {champ_precision:.4f})")
    else:
        reasons.append(f"precision not improved ({chall_precision:.4f} <= {champ_precision:.4f})")

    if chall_weird_fpr <= champ_weird_fpr:
        reasons.append(f"weird_fpr acceptable ({chall_weird_fpr:.4f} <= {champ_weird_fpr:.4f})")
    else:
        reasons.append(f"weird_fpr increased ({chall_weird_fpr:.4f} > {champ_weird_fpr:.4f})")

    promote = chall_precision > champ_precision and chall_weird_fpr <= champ_weird_fpr

    result: dict[str, Any] = {
        "promote": promote,
        "champion_id": champion_id,
        "challenger_id": challenger_id,
        "reasons": reasons,
    }

    if promote:
        ok = promote_to_champion(challenger_id)
        result["promotion_status"] = "promoted" if ok else "failed"
    else:
        result["promotion_status"] = "blocked"

    return result
