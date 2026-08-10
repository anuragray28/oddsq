"""Bounded Polymarket CLOB history client for the public six-hour window.

Gamma supplies current truth and native 1h/24h/7d/30d deltas.  Gamma does not
expose an exact six-hour baseline, so this module reads the official CLOB
price-history endpoint for a *bounded, already money-qualified* shortlist.
"""

from __future__ import annotations

import json
import random
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlencode
from urllib.request import Request, urlopen


CLOB_HISTORY_URL = "https://clob.polymarket.com/prices-history"
CLOB_BATCH_HISTORY_URL = "https://clob.polymarket.com/batch-prices-history"
_CLOB_BATCH_MAX_MARKETS = 20
_MAX_CONCURRENCY = 4
_DEFAULT_REQUEST_TIMEOUT_SECONDS = 12
_DEFAULT_RETRIES = 1
_DEFAULT_FAILURE_CIRCUIT_THRESHOLD = 8


class PolymarketHistoryError(RuntimeError):
    pass


def _as_probability(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if 0 <= number <= 1:
        number *= 100
    return number if 0 <= number <= 100 else None


def _timestamp(value: Any) -> datetime | None:
    try:
        return datetime.fromtimestamp(float(value), tz=timezone.utc)
    except (TypeError, ValueError, OSError):
        return None


def fetch_history(
    token_id: str,
    start: datetime,
    end: datetime,
    *,
    fidelity: int = 60,
    retries: int = 3,
    timeout_seconds: int = 20,
) -> list[dict[str, Any]]:
    """Fetch one outcome token's official CLOB history with bounded retry."""
    params = urlencode({
        "market": token_id,
        "startTs": int(start.timestamp()),
        "endTs": int(end.timestamp()),
        "fidelity": fidelity,
    })
    url = f"{CLOB_HISTORY_URL}?{params}"
    retry_count = max(0, min(int(retries), 3))
    request_timeout = max(5, min(int(timeout_seconds), 30))
    last_error: Exception | None = None
    for attempt in range(retry_count + 1):
        try:
            request = Request(url, headers={"Accept": "application/json", "User-Agent": "OddsQ/1.0"})
            with urlopen(request, timeout=request_timeout) as response:
                payload = json.loads(response.read().decode("utf-8"))
            rows = payload.get("history") if isinstance(payload, dict) else payload
            if not isinstance(rows, list):
                raise PolymarketHistoryError("CLOB history response omitted history rows")
            return [row for row in rows if isinstance(row, dict)]
        except Exception as exc:  # Network/API failure is observable by caller.
            last_error = exc
            if attempt < retry_count:
                time.sleep(min(8.0, 0.75 * (2 ** attempt)) + random.uniform(0, 0.25))
    raise PolymarketHistoryError(str(last_error))


def fetch_history_batch(
    token_ids: list[str],
    start: datetime,
    end: datetime,
    *,
    fidelity: int = 60,
    retries: int = _DEFAULT_RETRIES,
    timeout_seconds: int = _DEFAULT_REQUEST_TIMEOUT_SECONDS,
) -> dict[str, list[dict[str, Any]]]:
    """Fetch up to 20 official CLOB token histories in one request.

    Polymarket documents ``/batch-prices-history`` specifically for this use
    case. A batch is not a best-effort shortcut: every requested token is
    checked in the response and any omitted token remains explicit unavailable
    evidence for the lifecycle ledger.
    """
    markets = list(dict.fromkeys(str(token_id).strip() for token_id in token_ids if str(token_id).strip()))
    if not markets:
        return {}
    if len(markets) > _CLOB_BATCH_MAX_MARKETS:
        raise ValueError(f"CLOB batch exceeds {_CLOB_BATCH_MAX_MARKETS} market limit")
    payload = json.dumps({
        "markets": markets,
        "start_ts": int(start.timestamp()),
        "end_ts": int(end.timestamp()),
        "interval": "6h",
        "fidelity": fidelity,
    }).encode("utf-8")
    retry_count = max(0, min(int(retries), 3))
    request_timeout = max(5, min(int(timeout_seconds), 30))
    last_error: Exception | None = None
    for attempt in range(retry_count + 1):
        try:
            request = Request(
                CLOB_BATCH_HISTORY_URL,
                data=payload,
                headers={
                    "Accept": "application/json",
                    "Content-Type": "application/json",
                    "User-Agent": "OddsQ/1.0",
                },
                method="POST",
            )
            with urlopen(request, timeout=request_timeout) as response:
                response_payload = json.loads(response.read().decode("utf-8"))
            history = response_payload.get("history") if isinstance(response_payload, dict) else None
            if not isinstance(history, dict):
                raise PolymarketHistoryError("CLOB batch history response omitted token history map")
            return {
                token_id: [point for point in history.get(token_id, []) if isinstance(point, dict)]
                for token_id in markets
                if isinstance(history.get(token_id), list)
            }
        except Exception as exc:  # Network/API failure is observable by caller.
            last_error = exc
            if attempt < retry_count:
                time.sleep(min(8.0, 0.75 * (2 ** attempt)) + random.uniform(0, 0.25))
    raise PolymarketHistoryError(str(last_error))


def _six_hour_move_from_history(
    row: dict[str, Any],
    history: list[dict[str, Any]],
    *,
    observed_at: datetime,
    tolerance: timedelta,
) -> dict[str, Any]:
    """Build one movement result from already-fetched history rows."""
    token_id = str(row.get("yes_token_id") or "").strip()
    current = _as_probability(row.get("probability"))
    if not token_id:
        return {"unavailable": True, "reason": "missing_yes_token"}
    if current is None:
        return {"unavailable": True, "reason": "missing_current_probability"}
    target = observed_at - timedelta(hours=6)
    choices: list[tuple[float, datetime, float]] = []
    for point in history:
        point_at = _timestamp(point.get("t") if "t" in point else point.get("timestamp"))
        price = _as_probability(point.get("p") if "p" in point else point.get("price"))
        if point_at is None or price is None:
            continue
        error = abs((point_at - target).total_seconds())
        if error <= tolerance.total_seconds():
            choices.append((error, point_at, price))
    if not choices:
        return {"unavailable": True, "reason": "no_acceptable_six_hour_baseline", "token_id": token_id}
    _, baseline_at, baseline = min(choices, key=lambda item: item[0])
    return {
        "provider": "polymarket_clob_history",
        "token_id": token_id,
        "current_probability": round(current, 4),
        "previous_probability": round(baseline, 4),
        "delta_points": round(current - baseline, 4),
        "evidence_observed_at": observed_at.isoformat().replace("+00:00", "Z"),
        "baseline_target_at": target.isoformat().replace("+00:00", "Z"),
        "baseline_observed_at": baseline_at.isoformat().replace("+00:00", "Z"),
        "baseline_error_seconds": round(abs((baseline_at - target).total_seconds()), 3),
    }


def six_hour_move(
    row: dict[str, Any],
    *,
    observed_at: datetime,
    tolerance: timedelta = timedelta(minutes=45),
) -> dict[str, Any]:
    """Return evidence for one YES token, or an explicit unavailable reason."""
    token_id = str(row.get("yes_token_id") or "").strip()
    if not token_id:
        return {"unavailable": True, "reason": "missing_yes_token"}
    target = observed_at - timedelta(hours=6)
    try:
        history = fetch_history(token_id, target - tolerance, observed_at)
    except PolymarketHistoryError as exc:
        return {"unavailable": True, "reason": "clob_request_failed", "error": str(exc), "token_id": token_id}
    return _six_hour_move_from_history(row, history, observed_at=observed_at, tolerance=tolerance)


def _unavailable(token_id: str, reason: str, *, error: str | None = None) -> dict[str, Any]:
    result: dict[str, Any] = {"unavailable": True, "reason": reason, "token_id": token_id}
    if error:
        result["error"] = error
    return result


def six_hour_moves(
    rows: list[dict[str, Any]],
    *,
    observed_at: datetime,
    concurrency: int = 4,
    request_timeout_seconds: int = _DEFAULT_REQUEST_TIMEOUT_SECONDS,
    retries: int = _DEFAULT_RETRIES,
    failure_circuit_threshold: int = _DEFAULT_FAILURE_CIRCUIT_THRESHOLD,
) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    """Fetch complete, deduplicated CLOB history without outage-driven hangs.

    Healthy cycles still evaluate every eligible token. During an upstream CLOB
    outage, a small failure circuit stops unbounded retries, marks the remaining
    evidence explicitly unavailable, and lets the next hourly cycle recover.
    That is safer than either inventing a six-hour baseline or holding the whole
    publication path open for hours.
    """
    started = time.perf_counter()
    results: dict[str, dict[str, Any]] = {}
    grouped: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        token_id = str(row.get("yes_token_id") or "").strip()
        market_id = str(row.get("market_id") or "")
        if not token_id:
            if market_id:
                results[market_id] = _unavailable("", "missing_yes_token")
            continue
        grouped.setdefault(token_id, []).append(row)

    target = observed_at - timedelta(hours=6)
    start = target - timedelta(minutes=45)
    max_workers = max(1, min(int(concurrency), _MAX_CONCURRENCY))
    retry_count = max(0, min(int(retries), 3))
    timeout_seconds = max(5, min(int(request_timeout_seconds), 30))
    circuit_threshold = max(1, int(failure_circuit_threshold))
    batches = [
        list(grouped.items())[index:index + _CLOB_BATCH_MAX_MARKETS]
        for index in range(0, len(grouped), _CLOB_BATCH_MAX_MARKETS)
    ]
    batch_queue = iter(batches)
    pending: dict[Any, list[tuple[str, list[dict[str, Any]]]]] = {}
    requests = 0
    requested_tokens = 0
    errors = 0
    consecutive_request_failures = 0
    circuit_open = False
    circuit_reason: str | None = None
    batch_error_counts: dict[str, int] = {}
    split_recovery_batches = 0
    split_recovery_requests = 0
    split_recovery_tokens_recovered = 0
    split_recovery_error_counts: dict[str, int] = {}

    def submit_next(pool: ThreadPoolExecutor) -> bool:
        nonlocal requests, requested_tokens
        try:
            batch = next(batch_queue)
        except StopIteration:
            return False
        token_ids = [token_id for token_id, _ in batch]
        future = pool.submit(
            fetch_history_batch,
            token_ids,
            start,
            observed_at,
            retries=retry_count,
            timeout_seconds=timeout_seconds,
        )
        pending[future] = batch
        requests += 1
        requested_tokens += len(token_ids)
        return True

    def recover_failed_batch(
        batch: list[tuple[str, list[dict[str, Any]]]],
    ) -> tuple[dict[str, list[dict[str, Any]]], dict[str, str]]:
        """Retry only a failed batch as two smaller serial requests.

        A single overloaded 20-token upstream request should not discard every
        otherwise usable market. Recovery is deliberately narrow: it runs only
        after the normal bounded attempt has failed, halves that one batch, adds
        no concurrency, and never fabricates a baseline for a token that still
        cannot be read.
        """
        nonlocal requests, split_recovery_batches, split_recovery_requests
        nonlocal split_recovery_tokens_recovered
        token_ids = [token_id for token_id, _ in batch]
        if len(token_ids) < 2:
            return {}, {}
        split_recovery_batches += 1
        midpoint = (len(token_ids) + 1) // 2
        recovered: dict[str, list[dict[str, Any]]] = {}
        failures: dict[str, str] = {}
        for token_group in (token_ids[:midpoint], token_ids[midpoint:]):
            if not token_group:
                continue
            requests += 1
            split_recovery_requests += 1
            try:
                partial = fetch_history_batch(
                    token_group,
                    start,
                    observed_at,
                    retries=0,
                    timeout_seconds=min(timeout_seconds, 8),
                )
            except Exception as exc:
                error_kind = f"{type(exc).__name__}: {str(exc)[:160]}"
                split_recovery_error_counts[error_kind] = split_recovery_error_counts.get(error_kind, 0) + 1
                for token_id in token_group:
                    failures[token_id] = str(exc)
                continue
            for token_id in token_group:
                history = partial.get(token_id)
                if history is None:
                    failures[token_id] = "CLOB split recovery response omitted token"
                    continue
                recovered[token_id] = history
        split_recovery_tokens_recovered += len(recovered)
        return recovered, failures

    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        while len(pending) < max_workers and submit_next(pool):
            pass
        while pending:
            future = next(as_completed(pending))
            batch = pending.pop(future)
            try:
                history_by_token = future.result()
            except Exception as exc:
                error_kind = f"{type(exc).__name__}: {str(exc)[:160]}"
                batch_error_counts[error_kind] = batch_error_counts.get(error_kind, 0) + 1
                history_by_token, recovery_failures = recover_failed_batch(batch)
                if history_by_token:
                    consecutive_request_failures = 0
                else:
                    consecutive_request_failures += 1
                for token_id, token_rows in batch:
                    history = history_by_token.get(token_id)
                    if history is not None:
                        for row in token_rows:
                            result = _six_hour_move_from_history(
                                row,
                                history,
                                observed_at=observed_at,
                                tolerance=timedelta(minutes=45),
                            )
                            if result.get("unavailable"):
                                errors += 1
                            results[str(row["market_id"])] = result
                        continue
                    errors += len(token_rows)
                    reason = "clob_batch_split_recovery_failed" if recovery_failures else "clob_batch_request_failed"
                    result = _unavailable(token_id, reason, error=recovery_failures.get(token_id, str(exc)))
                    for row in token_rows:
                        results[str(row["market_id"])] = dict(result)
                if consecutive_request_failures >= circuit_threshold:
                    circuit_open = True
                    circuit_reason = "consecutive_clob_batch_request_failures"
            else:
                consecutive_request_failures = 0
                for token_id, token_rows in batch:
                    history = history_by_token.get(token_id)
                    if history is None:
                        errors += len(token_rows)
                        result = _unavailable(token_id, "clob_batch_response_missing_token")
                        for row in token_rows:
                            results[str(row["market_id"])] = dict(result)
                        continue
                    for row in token_rows:
                        result = _six_hour_move_from_history(
                            row,
                            history,
                            observed_at=observed_at,
                            tolerance=timedelta(minutes=45),
                        )
                        if result.get("unavailable"):
                            errors += 1
                        results[str(row["market_id"])] = result
            if not circuit_open:
                submit_next(pool)

    if circuit_open:
        for batch in batch_queue:
            for token_id, token_rows in batch:
                for row in token_rows:
                    results[str(row["market_id"])] = _unavailable(token_id, "clob_circuit_open")
                    errors += 1

    return results, {
        "requests": requests,
        "eligible_rows": len(rows),
        "unique_tokens": len(grouped),
        "deduplicated_rows": max(0, len(rows) - len(grouped)),
        "batch_max_markets": _CLOB_BATCH_MAX_MARKETS,
        "batches": len(batches),
        "failed_or_missing": errors,
        "concurrency": max_workers,
        "request_timeout_seconds": timeout_seconds,
        "retries": retry_count,
        "failure_circuit_threshold": circuit_threshold,
        "circuit_open": circuit_open,
        "circuit_reason": circuit_reason,
        "not_attempted": max(0, len(grouped) - requested_tokens),
        "batch_error_counts": batch_error_counts,
        "split_recovery_batches": split_recovery_batches,
        "split_recovery_requests": split_recovery_requests,
        "split_recovery_tokens_recovered": split_recovery_tokens_recovered,
        "split_recovery_error_counts": split_recovery_error_counts,
        "elapsed_seconds": round(time.perf_counter() - started, 3),
    }
