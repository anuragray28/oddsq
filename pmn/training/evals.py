"""Evaluation harness for curation, headlines, stories, and social posts.

Computes precision/recall, false-positive rates, and quality metrics.
"""

import re
from typing import Any

from ..reporter.validation import _CAVEAT_RE, _INSIDER_RE


def _safe_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.lower() in {"true", "yes", "1"}
    return bool(value)


def evaluate_publishable(predictions: list[dict[str, Any]], ground_truth: list[dict[str, Any]]) -> dict[str, float]:
    """Compute precision/recall for publishable signal detection."""
    assert len(predictions) == len(ground_truth)
    tp = fp = fn = tn = 0
    for pred, gt in zip(predictions, ground_truth):
        p = _safe_bool(pred.get("is_publishable"))
        g = _safe_bool(gt.get("is_publishable"))
        if p and g:
            tp += 1
        elif p and not g:
            fp += 1
        elif not p and g:
            fn += 1
        else:
            tn += 1

    precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    f1 = (2 * precision * recall) / (precision + recall) if (precision + recall) > 0 else 0.0
    return {
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4),
        "true_positives": tp,
        "false_positives": fp,
        "false_negatives": fn,
        "true_negatives": tn,
    }


def evaluate_weird_false_positive(predictions: list[dict[str, Any]], ground_truth: list[dict[str, Any]]) -> dict[str, float]:
    """Compute false-positive rate for weird markets reaching serious surfaces."""
    weird_marked_serious = 0
    total_weird = 0
    for pred, gt in zip(predictions, ground_truth):
        is_weird = gt.get("seriousness") in {"weird", "sports", "meme", "low_quality"}
        if is_weird:
            total_weird += 1
            if _safe_bool(pred.get("is_publishable")):
                weird_marked_serious += 1

    fpr = weird_marked_serious / total_weird if total_weird > 0 else 0.0
    return {
        "weird_false_positive_rate": round(fpr, 4),
        "weird_marked_serious": weird_marked_serious,
        "total_weird": total_weird,
    }


def evaluate_cluster_accuracy(predicted_keys: list[str], ground_truth_keys: list[str]) -> dict[str, float]:
    """Compute cluster key accuracy."""
    assert len(predicted_keys) == len(ground_truth_keys)
    correct = sum(1 for p, g in zip(predicted_keys, ground_truth_keys) if p == g)
    total = len(predicted_keys)
    return {
        "cluster_accuracy": round(correct / total, 4) if total > 0 else 0.0,
        "correct": correct,
        "total": total,
    }


def evaluate_headline_quality(headlines: list[str]) -> dict[str, Any]:
    """Evaluate headline validation pass rate."""
    passed = 0
    caveat_passed = 0
    insider_failures = 0
    for h in headlines:
        text = str(h or "")
        if _CAVEAT_RE.search(text):
            caveat_passed += 1
        if _INSIDER_RE.search(text):
            insider_failures += 1
        else:
            passed += 1

    total = len(headlines)
    return {
        "headline_pass_rate": round(passed / total, 4) if total > 0 else 0.0,
        "caveat_compliance_rate": round(caveat_passed / total, 4) if total > 0 else 0.0,
        "insider_language_rate": round(insider_failures / total, 4) if total > 0 else 0.0,
        "total": total,
    }


def evaluate_numeric_preservation(inputs: list[dict[str, Any]], outputs: list[dict[str, Any]]) -> dict[str, float]:
    """Check that numeric values are preserved between input and output."""
    preserved = 0
    total = 0
    for inp, out in zip(inputs, outputs):
        for key in ["probability", "delta_points", "volume_24h", "liquidity"]:
            iv = inp.get(key)
            ov = out.get(key)
            if iv is not None:
                total += 1
                try:
                    if float(iv) == float(ov):
                        preserved += 1
                except (TypeError, ValueError):
                    pass
    return {
        "numeric_preservation_rate": round(preserved / total, 4) if total > 0 else 0.0,
        "preserved": preserved,
        "total": total,
    }


def evaluate_caveat_compliance(texts: list[str]) -> dict[str, float]:
    """Check that texts include probability caveats."""
    passed = sum(1 for t in texts if _CAVEAT_RE.search(str(t or "")))
    total = len(texts)
    return {
        "caveat_compliance_rate": round(passed / total, 4) if total > 0 else 0.0,
        "passed": passed,
        "total": total,
    }


def evaluate_banned_language(texts: list[str]) -> dict[str, float]:
    """Check for insider/banned language."""
    failures = sum(1 for t in texts if _INSIDER_RE.search(str(t or "")))
    total = len(texts)
    return {
        "banned_language_rate": round(failures / total, 4) if total > 0 else 0.0,
        "failures": failures,
        "total": total,
    }
