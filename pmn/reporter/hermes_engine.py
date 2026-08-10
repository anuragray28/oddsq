"""LLM writer interface with deterministic fallback.

HermesWriter can run in three modes:

1. Deterministic fallback only.
2. A directly injected LLM callable.
3. A Hermes CLI-backed client that uses the logged-in Codex/Hermes runtime
   already present on the VPS.

The orchestrator should decide which mode to use; this module keeps the
invocation small and predictable so Hermes can own copy generation without
owning arbitrary code execution inside the publish loop.
"""

from __future__ import annotations

import json
import math
import os
import re
import shlex
import subprocess
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable


def _surface_preserves_question_context(label: str, packet: dict[str, Any]) -> bool:
    """Compatibility guard: a public label must retain the primary subject.

    The first substantive token in the market question is normally the named
    actor, country, company, or asset. Generic outcome words alone are not
    sufficient public context.
    """
    question = str((packet.get("market") or {}).get("question") or "").strip()
    if not question:
        question = str(((packet.get("_raw_signal") or {}).get("question") or "")).strip()
    tokens = re.findall(r"[A-Za-z0-9]+", question.lower())
    ignored = {"will", "the", "a", "an", "by", "before", "after", "in", "on", "of", "to", "for"}
    subject = next((token for token in tokens if token not in ignored and len(token) >= 3), "")
    return bool(subject and subject in str(label or "").lower())

from ..publish.market_filters import is_public_current_market
from .editorial_cache import (
    evidence_fingerprint,
    load_editorial_cache,
    mark_cache_validated,
    store_editorial_cache,
)
from .editorial_judge import (
    Judgment,
    attach_judgment,
    build_editorial_judge_prompt,
    evaluate_judgment,
    parse_judgments,
)
from .prompt_registry import (
    PromptRegistryError,
    contract_for_packet,
    group_packets_by_contract,
)
from .schema import Story


_DEFAULT_HERMES_COMMAND = "~/.local/bin/hermes"
_DEFAULT_HERMES_PROVIDER = "kimi-coding"
_DEFAULT_HERMES_MODEL = "kimi-k2.7-code"
_DEFAULT_FALLBACK_PROVIDER = "openai-codex"
_DEFAULT_FALLBACK_MODEL = "gpt-5.6-luna"
_DEFAULT_HERMES_TIMEOUT = 300
_DEFAULT_HERMES_MAX_TURNS = 1
_DEFAULT_HERMES_TOOLSETS = "__oddsq_no_tools__"
_DEFAULT_BATCH_MAX_PROMPT_BYTES = 64 * 1024
_DEFAULT_BATCH_MAX_CANDIDATES = 8
_DEFAULT_EDITORIAL_CACHE_MAX_AGE_HOURS = 24


@dataclass(frozen=True)
class EditorialProvider:
    provider: str
    model: str
    tier: str
    client: Callable[[str], str]


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _provider_failure_kind(exc: Exception) -> tuple[str, bool]:
    text = str(exc or "").lower()
    if isinstance(exc, subprocess.TimeoutExpired) or "timed out" in text or "timeout" in text:
        return "bounded_timeout", True
    if any(marker in text for marker in ("http 403", "usage limit", "quota", "billing cycle")):
        return "quota_exhausted", True
    if any(marker in text for marker in ("http 401", "authentication", "token_revoked", "token_invalidated")):
        return "authentication_failed", True
    if "http 429" in text or "rate limit" in text:
        return "rate_limited", True
    if any(marker in text for marker in (
        "unknown provider", "provider unavailable", "not configured",
        "no codex credentials", "missing authentication", "model not found",
        "invalid model", "hermes cli call failed",
    )):
        return "provider_unavailable", True
    if any(marker in text for marker in (
        "did not contain a complete json value",
        "batch response does not contain stories list",
        "returned empty output",
    )):
        return "invalid_provider_response", True
    # Any provider exception is unsafe to retry across the remaining chunks in
    # the same cycle. Known failures retain their more specific reason above;
    # unknown CLI/provider failures still open the circuit so one opaque error
    # cannot consume every batch before the next fallback tier is attempted.
    return "provider_error", True


def _enabled(value: Any) -> bool:
    return str(value or "").strip().lower() in {"1", "true", "yes", "on"}


_ERROR_DETAIL_MAX = 400


def _redact_error_detail(exc: Exception) -> str:
    """Return a short, credential-safe description of a provider failure.

    The decision log historically stored only the classification string, so a
    hung or errored batch was undiagnosable without manual reproduction. Keep
    the raw exception text but strip anything that looks like a secret and cap
    the length so a verbose traceback cannot bloat the log.
    """
    text = str(exc or "").strip()
    if not text:
        return ""
    # Redact common credential shapes before persisting.
    text = re.sub(r"(?i)(api[_-]?key|token|secret|authorization|bearer)(\s*[:=]\s*)(\S+)", r"\1\2<redacted>", text)
    text = re.sub(r"(?i)(sk|pk|key)-[A-Za-z0-9]{8,}", r"\1-<redacted>", text)
    text = re.sub(r"[A-Za-z0-9]{32,}", "<redacted>", text)
    text = " ".join(text.split())
    return text[:_ERROR_DETAIL_MAX]


def _provider_identity(provider: str, model: str) -> tuple[str, str]:
    """Return a normalized identity used to suppress duplicate provider calls."""
    return (str(provider or "").strip().lower(), str(model or "").strip().lower())


def _extract_json_value(raw: str) -> Any:
    """Extract the first complete JSON value from Hermes CLI output.

    Quiet Hermes sessions can append a session identifier after the model's
    response. Parsing the entire stdout string therefore rejects otherwise
    valid JSON. A raw decoder keeps the model output while safely ignoring the
    CLI trailer.
    """
    text = str(raw or "").strip()
    if text.startswith("```json"):
        text = text[7:]
    elif text.startswith("```"):
        text = text[3:]
    if text.endswith("```"):
        text = text[:-3]
    text = text.strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        decoder = json.JSONDecoder()
        for index, char in enumerate(text):
            if char not in "[{":
                continue
            try:
                value, _ = decoder.raw_decode(text[index:])
                return value
            except json.JSONDecodeError:
                continue
    raise ValueError("Hermes output did not contain a complete JSON value")


def _strip_hermes_cli_noise(raw: str, toolsets: str) -> str:
    """Remove the expected banner used to request an empty tool registry."""
    marker = f"Warning: Unknown toolsets: {toolsets}"
    lines = [line for line in str(raw or "").splitlines() if line.strip() != marker]
    return "\n".join(lines).strip()


def _finite_number(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _window_delta(row: dict[str, Any], window: str) -> float | None:
    direct = _finite_number(row.get("delta_points", row.get("deltaPoints")))
    if direct is not None and str(row.get("window") or "").lower() == window:
        return direct
    native = row.get("native_changes") or row.get("nativeChanges") or {}
    native_delta = _finite_number(native.get(window)) if isinstance(native, dict) else None
    if native_delta is not None and abs(native_delta) <= 1:
        native_delta *= 100
    return native_delta


def _compact_event_branch(row: dict[str, Any], window: str) -> dict[str, Any]:
    evidence = next(
        (
            item for item in (row.get("movement_evidence") or [])
            if isinstance(item, dict) and str(item.get("window") or "").lower() == window
        ),
        {},
    )
    current = _finite_number(
        evidence.get("current_probability", row.get("current_probability", row.get("probability")))
    )
    previous = _finite_number(
        evidence.get(
            "previous_probability",
            row.get("previous_probability", row.get("previousProbability")),
        )
    )
    delta = _finite_number(evidence.get("delta_points"))
    if delta is None:
        delta = _window_delta(row, window)
    if previous is None and current is not None and delta is not None:
        previous = current - delta
    return {
        "market_id": row.get("market_id") or row.get("marketId"),
        "source": row.get("source"),
        "question": row.get("question"),
        "event_id": row.get("event_id") or row.get("eventId"),
        "event_slug": row.get("event_slug") or row.get("eventSlug"),
        "window": window,
        "current_probability": current,
        "previous_probability": previous,
        "delta_points": delta,
        "volume_window": evidence.get(
            "volume_window",
            row.get("volume_window", row.get("volumeWindow")),
        ),
        "volume_24h": row.get("volume_24h"),
        "liquidity": row.get("liquidity"),
        "status": row.get("status"),
        "market_end_date": row.get("market_end_date") or row.get("marketEndDate"),
        "active": row.get("active"),
        "closed": row.get("closed"),
        "archived": row.get("archived"),
        "accepting_orders": row.get("accepting_orders") if row.get("accepting_orders") is not None else row.get("acceptingOrders"),
        "observed_at": evidence.get("observed_at") or row.get("observed_at") or row.get("evidence_observed_at"),
    }


def _same_exact_event(row: dict[str, Any], event: dict[str, Any]) -> bool:
    event_id = str(event.get("id") or "").strip()
    row_event_id = str(row.get("event_id") or row.get("eventId") or "").strip()
    if event_id and row_event_id:
        return event_id == row_event_id
    event_slug = str(event.get("slug") or "").strip().lower()
    row_event_slug = str(row.get("event_slug") or row.get("eventSlug") or "").strip().lower()
    return bool(event_slug and row_event_slug and event_slug == row_event_slug)


def _has_current_sibling_evidence(row: dict[str, Any], *, now: datetime | None = None) -> bool:
    value = row.get("observed_at") or row.get("evidence_observed_at")
    if not value:
        return False
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return False
    checked_at = now or datetime.now(timezone.utc)
    return 0 <= (checked_at - parsed.astimezone(timezone.utc)).total_seconds() <= 2 * 3600


def _headline_context(
    packet: dict[str, Any],
    related: list[dict[str, Any]],
    qualified: list[dict[str, Any]],
) -> dict[str, Any]:
    """Build a compact, deterministic event frame for editorial phrasing."""
    signal = packet.get("_raw_signal") or {}
    event = packet.get("event") or {}
    thinking = event.get("thinking") if isinstance(event.get("thinking"), dict) else {}
    window = str(signal.get("window") or signal.get("dominant_window") or "").lower()
    primary_market_id = str(signal.get("market_id") or packet.get("market", {}).get("id") or "")
    siblings: list[dict[str, Any]] = []
    for row in [*qualified, *related]:
        if not isinstance(row, dict):
            continue
        if not _same_exact_event(row, event):
            continue
        branch = _compact_event_branch(row, window)
        market_id = str(branch.get("market_id") or "")
        if market_id and market_id == primary_market_id:
            continue
        if branch.get("delta_points") is None:
            continue
        if not is_public_current_market(branch, allow_near_settled=False):
            continue
        if not _has_current_sibling_evidence(branch):
            continue
        siblings.append(branch)
    strongest_sibling = max(
        siblings,
        key=lambda row: (
            abs(float(row.get("delta_points") or 0.0)),
            float(row.get("liquidity") or 0.0),
        ),
        default=None,
    )
    return {
        "event_label": thinking.get("event_label") or event.get("title"),
        "short_label": thinking.get("short_label"),
        "branch_label": thinking.get("branch_label"),
        "headline_suggestion": thinking.get("headline_suggestion"),
        "summary_suggestion": thinking.get("summary_suggestion"),
        "primary_branch": {
            "market_id": primary_market_id,
            "question": signal.get("question") or packet.get("market", {}).get("question"),
            "window": window,
            "current_probability": _finite_number(signal.get("current_probability")),
            "previous_probability": _finite_number(signal.get("previous_probability")),
            "delta_points": _finite_number(signal.get("delta_points")),
        },
        "strongest_verified_sibling": strongest_sibling,
    }


def _compact_packet_for_ai(packet: dict[str, Any]) -> dict[str, Any]:
    """Return one non-duplicated, exact-evidence editorial packet."""
    signal = packet.get("_raw_signal") or {}
    event = packet.get("event") or {}
    cluster = packet.get("cluster") or {}
    related = event.get("related_branches") or cluster.get("related_markets") or []
    qualified = event.get("qualified_moved_branches") or []
    compact_related = []
    for row in related[:8]:
        if not isinstance(row, dict):
            continue
        compact_related.append({
            "market_id": row.get("market_id"),
            "question": row.get("question"),
            "probability": row.get("probability"),
            "volume_24h": row.get("volume_24h"),
            "native_changes": row.get("native_changes") or {},
        })
    compact_qualified = [
        _compact_event_branch(row, str(signal.get("window") or signal.get("dominant_window") or "").lower())
        for row in qualified[:5]
        if isinstance(row, dict)
    ]
    thinking = event.get("thinking") if isinstance(event.get("thinking"), dict) else {}
    return {
        "market": packet.get("market") or {},
        "event": {
            "id": event.get("id"),
            "slug": event.get("slug"),
            "title": event.get("title"),
            "branch_market_id": event.get("branch_market_id"),
            "branch_question": event.get("branch_question"),
            "related_branch_count": event.get("related_branch_count") or cluster.get("related_market_count"),
            "related_branches": compact_related,
            "qualified_moved_branches": compact_qualified,
            "thinking": {
                key: thinking.get(key)
                for key in (
                    "event_label", "short_label", "branch_label",
                    "headline_suggestion", "summary_suggestion", "thinking_confidence",
                )
                if thinking.get(key) not in (None, "")
            },
        },
        "movement": {
            "window": signal.get("window") or signal.get("dominant_window"),
            "current_probability": signal.get("current_probability"),
            "previous_probability": signal.get("previous_probability"),
            "delta_points": signal.get("delta_points"),
            "provider": signal.get("history_provider") or signal.get("provider"),
            "volume_window": signal.get("volume_window"),
            "volume_24h": signal.get("volume_24h"),
            "liquidity": signal.get("liquidity"),
            "evidence_observed_at": signal.get("evidence_observed_at"),
        },
        "signal": packet.get("signal") or {},
        "headline_context": _headline_context(packet, related, qualified),
        "writing_constraints": packet.get("writing_constraints") or {},
    }


def _hermes_story_prompt(packet: dict[str, Any]) -> str:
    """Build a bounded PMN story-writing prompt for Hermes.

    The prompt is intentionally strict. Hermes should improve editorial copy,
    not invent unsupported facts or drift away from the source contract.
    """
    contract = contract_for_packet(packet)
    headline_limit = contract.data["headline_word_limit"]
    compact = {
        "task": f"Write one OddsQ {contract.section} item in JSON only.",
        "prompt_contract": contract.for_prompt(),
        "instructions": [
            *contract.data["instructions"],
            "You are the OddsQ editorial writer.",
            "Write like a clean financial newsroom, not a dashboard and not a hype account.",
            "Read the full event and its related branches before writing, but report the exact moved branch.",
            "Use headline_context.event_label, branch_label, and summary_suggestion to make the main headline explain the real event rather than mechanically restating the market question.",
            "The primary branch remains the headline's factual subject. A verified sibling may add concise competitive or opposing context, but never replace the primary move.",
            "Only strongest_verified_sibling may support a sibling movement claim. Keep its exact numbers for the Top Story subtitle; if useful in the main headline, describe only the supported direction or competitive shift without adding another numeric clause.",
            "Treat same-event branches as one editorial story. When the packet supports it, name the event leader and one meaningful runner-up, but never say a sibling moved unless its own native change proves it.",
            "The movement object is the source of truth for window, prior probability, current probability, delta, volume, and liquidity.",
            "Make the subject and outcome explicit. Do not write vague lines like 'odds jump' without saying whose odds and for what.",
            "CRITICAL: Provide complete, self-contained context from A to Z so the story is never vague, incomplete, or half-informative. Include specific location names (e.g. 'Litani River'), target dates (e.g. 'July 31'), or key entities whenever essential to make the headline and story fully clear. Do not force dates or locations mechanically if not needed for clarity, but never omit crucial context that leaves the reader guessing.",
            "Use only the numbers present in the packet.",
            "Do not invent causality, exclusive reporting, insider knowledge, or certainty.",
            "Do not use generic phrases like 'draws fresh prediction-market interest' or 'shifts on prediction-market repricing'.",
            "Return valid JSON only with keys: headline, cardHeadline, tickerLabel, subtitle, caveat.",
            f"headline must be {headline_limit['minimum']} to {headline_limit['maximum']} words and at most 115 characters.",
            "Write the headline as a declarative newsroom statement; never begin it with 'Will' and never end it with a question mark.",
            "Use a grammatically complete finite verb. Do not copy bare market-answer wording: write 'Hamas agrees to disarm' rather than 'Hamas agree to disarm'.",
            "Do not begin a headline with the generic words 'Market' or 'Markets'; lead with the actual subject, event, traders, or specific expectation.",
            "cardHeadline must be 7 to 17 words and at most 110 characters; omit the primary probability because the card renders it separately.",
            "tickerLabel must be 5 to 6 words and at most 48 characters: exact subject plus outcome context.",
            "Do not repeat bare templates such as 'odds surge' or 'odds collapse'. Vary accurate verbs: gains ground, loses ground, strengthens, weakens, climbs, slips, reprices higher, or reprices lower.",
            "Use surge or collapse only for an exceptional move and never repeatedly across the batch.",
            "Subtitle should explain the move in one sentence.",
            "Subtitle must state the exact move from previous_probability% to current_probability%, name the supplied window in a complete phrase, and include delta_points as percentage points.",
            "Never end headline, cardHeadline, tickerLabel, or subtitle with a connective or preposition such as over, in, by, from, to, amid, or during.",
            "The page already labels the movement window; never append a terminal phrase such as over 1h, over 6h, or over 24h.",
            "Use movement.volume_window as the volume fact and label it for movement.window; do not substitute movement.volume_24h.",
            "Include movement.liquidity when present. Money may use K/M/B abbreviations but must remain within 1% of the supplied value.",
            "Mention market-implied probability as a signal, not proof.",
        ],
        "packet": _compact_packet_for_ai(packet),
        "output_schema": {
            "headline": f"string, {headline_limit['minimum']}-{headline_limit['maximum']} words, <= 115 characters",
            "cardHeadline": "string, 7-17 words, <= 110 characters",
            "tickerLabel": "string, 5-6 words, <= 48 characters",
            "subtitle": "string",
            "caveat": "string",
        },
    }
    return json.dumps(compact, ensure_ascii=False, indent=2, default=str)


def _hermes_batch_story_prompt(
    packets: list[dict[str, Any]],
    repair_feedback: dict[str, list[str]] | None = None,
    existing_drafts: dict[str, dict[str, Any]] | None = None,
) -> str:
    """Build one bounded request for independently selected story packets."""
    if not packets:
        raise ValueError("story prompt requires at least one packet")
    contract = contract_for_packet(packets[0])
    headline_limit = contract.data["headline_word_limit"]
    if any(contract_for_packet(packet).version != contract.version for packet in packets):
        raise PromptRegistryError("one batch cannot mix section prompt contracts")
    feedback = repair_feedback or {}
    drafts = existing_drafts or {}
    candidates = []
    for packet in packets:
        signal = packet.get("_raw_signal", {})
        signal_id = str(signal.get("signal_id") or "")
        candidates.append({
            "signal_id": signal.get("signal_id"),
            "market_id": signal.get("market_id"),
            "event_id": signal.get("event_id") or packet.get("event", {}).get("id"),
            "event_slug": signal.get("event_slug") or packet.get("event", {}).get("slug"),
            "repair_feedback": feedback.get(signal_id, []),
            "existing_draft": drafts.get(signal_id),
            "packet": _compact_packet_for_ai(packet),
        })
    repair_instruction = (
        "This is a repair pass. Correct every candidate's repair_feedback issue; "
        "return a complete replacement row for every signal_id."
        if feedback else
        "This is the primary writing pass."
    )
    return json.dumps({
        "task": f"Curate independently selected OddsQ {contract.section} packets in one JSON response.",
        "prompt_contract": contract.for_prompt(),
        "instructions": [
            repair_instruction,
            *contract.data["instructions"],
            "Return one result for every input signal_id.",
            "Keep every candidate independent. Never combine, compare, or infer a shared narrative across different event_id/event_slug values.",
            "Use an event only as context for its exact branch market.",
            "CRITICAL: Provide complete, self-contained context from A to Z so the story is never vague, incomplete, or half-informative. Include specific location names (e.g. 'Litani River'), target dates (e.g. 'July 31'), or key entities whenever essential to make the headline and story fully clear. Do not force dates or locations mechanically if not needed for clarity, but never omit crucial context that leaves the reader guessing.",
            "Read each candidate's event and related branches before choosing its headline.",
            "Use headline_context event labels and summaries to phrase the real event, while keeping primary_branch as the headline's factual subject.",
            "A strongest_verified_sibling may add concise competitive or opposing context, but it must never replace the selected primary branch or create an unsupported cause.",
            "Reserve the sibling's exact probabilities and point change for Top Story subtitle context; normal card headlines may mention only its supported direction when that genuinely clarifies the event.",
            "When same-event branch context makes the result clearer, name the leading alternative or competitive position. Never claim a sibling moved unless that sibling has its own change evidence.",
            "For each candidate, treat its movement object as the exact source of truth; never substitute another window or branch.",
            "Use only evidence present in that candidate packet.",
            "Do not invent causes, reporting, or certainty.",
            "Return JSON only: {stories:[{signal_id, headline, cardHeadline, tickerLabel, subtitle, caveat}]}",
            "Do not generate a separate body field: the public card uses subtitle as its concise body-equivalent.",
            f"Each headline is {headline_limit['minimum']}-{headline_limit['maximum']} words and at most 115 characters. Each cardHeadline is 7-17 words and at most 110 characters.",
            "Every headline is a declarative newsroom statement: never begin with 'Will' and never end with a question mark.",
            "Use a grammatically complete finite verb. Do not copy bare market-answer wording: write 'Hamas agrees to disarm' rather than 'Hamas agree to disarm'.",
            "Do not begin a headline with the generic words 'Market' or 'Markets'; lead with the actual subject, event, traders, or specific expectation.",
            "Each tickerLabel is exactly 5-6 words and at most 48 characters, naming the exact subject and outcome context.",
            "Do not repeat bare surge/collapse templates across candidates. Use accurate varied movement language and reserve surge/collapse for exceptional moves.",
            "Do not repeat probability numbers that render beside the copy.",
            "For every result, subtitle must state the exact move from previous_probability% to current_probability%, name the supplied window in a complete phrase, and include delta_points as percentage points.",
            "Never end headline, cardHeadline, tickerLabel, or subtitle with a connective or preposition such as over, in, by, from, to, amid, or during.",
            "The page already labels the movement window; never append a terminal phrase such as over 1h, over 6h, or over 24h.",
            "Use movement.volume_window as the volume fact and label it for movement.window; do not substitute movement.volume_24h.",
            "Include movement.liquidity when present. Money may use K/M/B abbreviations but must remain within 1% of the supplied value.",
        ],
        "candidates": candidates,
    }, ensure_ascii=False, separators=(",", ":"), default=str)


def _bounded_batch_chunks(
    packets: list[dict[str, Any]],
    max_prompt_bytes: int,
    max_candidates: int = _DEFAULT_BATCH_MAX_CANDIDATES,
) -> list[list[dict[str, Any]]]:
    """Split packets by prompt bytes and response-safe candidate count."""
    if not packets:
        return []

    limit = max(16 * 1024, int(max_prompt_bytes))
    candidate_limit = max(1, int(max_candidates))
    chunks: list[list[dict[str, Any]]] = []
    current: list[dict[str, Any]] = []
    for packet in packets:
        candidate = [*current, packet]
        prompt_size = len(_hermes_batch_story_prompt(candidate).encode("utf-8"))
        if current and (prompt_size > limit or len(candidate) > candidate_limit):
            chunks.append(current)
            current = [packet]
        else:
            current = candidate
    if current:
        chunks.append(current)
    return chunks


def _run_hermes_subprocess(command: list[str], prompt: str, timeout_seconds: int):
    """Run the Hermes CLI, allocating a pty when one is available.

    Root cause of the production editorial outages: under the stripped systemd
    environment (no controlling terminal), the Hermes CLI with a large `-q`
    argument hangs with zero output until the cycle timeout opens the circuit
    and the whole edition is rejected. Giving the child a pseudo-terminal makes
    the exact same `-q` invocation complete reliably (verified: 58s, clean JSON,
    rc=0 under `env -i`). Stdin is not a substitute — piping the prompt without
    `-q` drops the CLI into interactive mode and returns UI chrome, not JSON.

    Falls back to a plain subprocess if a pty cannot be allocated, so behavior
    on hosts without pty support is unchanged. Set PMN_HERMES_PTY=0 to disable.
    """
    if not _enabled(os.environ.get("PMN_HERMES_PTY", "1")):
        return subprocess.run(
            command, capture_output=True, text=True,
            timeout=timeout_seconds, check=False,
        )
    try:
        import pty as _pty
        import select
        import signal

        # pty.spawn copies every child byte to the parent stdout. In systemd
        # that leaked full prompts and model responses into journald. Own both
        # ends of the pty instead: Hermes still receives a controlling terminal
        # but only the caller retains its output.
        master_fd, slave_fd = _pty.openpty()
        process: subprocess.Popen[bytes] | None = None
        captured: list[bytes] = []
        try:
            process = subprocess.Popen(
                command,
                stdin=slave_fd,
                stdout=slave_fd,
                stderr=slave_fd,
                close_fds=True,
                start_new_session=True,
            )
        finally:
            os.close(slave_fd)

        try:
            deadline = time.monotonic() + timeout_seconds
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    try:
                        os.killpg(process.pid, signal.SIGTERM)
                        process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        os.killpg(process.pid, signal.SIGKILL)
                        process.wait()
                    except ProcessLookupError:
                        pass
                    raise subprocess.TimeoutExpired(command, timeout_seconds)

                readable, _, _ = select.select([master_fd], [], [], min(0.25, remaining))
                if readable:
                    try:
                        data = os.read(master_fd, 4096)
                    except OSError:
                        data = b""
                    if data:
                        captured.append(data)

                if process.poll() is not None:
                    # Drain the pty after child exit so the JSON tail is not
                    # truncated when the writer closes immediately after output.
                    while True:
                        readable, _, _ = select.select([master_fd], [], [], 0)
                        if not readable:
                            break
                        try:
                            data = os.read(master_fd, 4096)
                        except OSError:
                            break
                        if not data:
                            break
                        captured.append(data)
                    break

            stdout = b"".join(captured).decode("utf-8", errors="replace")
            return subprocess.CompletedProcess(command, process.returncode or 0, stdout=stdout, stderr="")
        finally:
            os.close(master_fd)
    except subprocess.TimeoutExpired:
        raise
    except Exception:
        # Any pty failure must not break editorial: retry as a plain subprocess.
        return subprocess.run(
            command, capture_output=True, text=True,
            timeout=timeout_seconds, check=False,
        )


def build_hermes_cli_client(
    config: dict[str, Any] | None = None,
    *,
    provider_override: str | None = None,
    model_override: str | None = None,
    timeout_override: int | None = None,
) -> Callable[[str], str] | None:
    """Return an llm_client callable backed by Hermes CLI when enabled."""
    cfg = config or {}
    enabled = os.environ.get("PMN_HERMES_ENABLED")
    if enabled in (None, ""):
        enabled = cfg.get("hermes_enabled")
    if not _enabled(enabled):
        return None

    raw_command = str(
        os.environ.get("PMN_HERMES_COMMAND")
        or cfg.get("hermes_command")
        or _DEFAULT_HERMES_COMMAND
    ).strip()
    provider = str(provider_override or os.environ.get("PMN_HERMES_PROVIDER") or cfg.get("hermes_provider") or _DEFAULT_HERMES_PROVIDER).strip()
    model = str(model_override or os.environ.get("PMN_HERMES_MODEL") or cfg.get("hermes_model") or _DEFAULT_HERMES_MODEL).strip()
    try:
        timeout_seconds = int(
            timeout_override
            if timeout_override is not None
            else (
                os.environ.get("PMN_HERMES_TIMEOUT_SECONDS")
                or cfg.get("hermes_timeout_seconds")
                or _DEFAULT_HERMES_TIMEOUT
            )
        )
    except (TypeError, ValueError):
        timeout_seconds = _DEFAULT_HERMES_TIMEOUT
    try:
        max_turns = int(
            os.environ.get("PMN_HERMES_MAX_TURNS")
            or cfg.get("hermes_max_turns")
            or _DEFAULT_HERMES_MAX_TURNS
        )
    except (TypeError, ValueError):
        max_turns = _DEFAULT_HERMES_MAX_TURNS
    toolsets = str(
        os.environ.get("PMN_HERMES_TOOLSETS")
        or cfg.get("hermes_toolsets")
        or _DEFAULT_HERMES_TOOLSETS
    ).strip()
    ignore_rules_value = os.environ.get("PMN_HERMES_IGNORE_RULES")
    if ignore_rules_value in (None, ""):
        ignore_rules_value = cfg.get("hermes_ignore_rules", True)
    ignore_rules = _enabled(ignore_rules_value)

    command_parts = shlex.split(os.path.expanduser(raw_command))
    if not command_parts:
        return None

    def _call(prompt: str) -> str:
        command = [
            *command_parts,
            "chat",
            "-Q",
            "--provider",
            provider,
            "-m",
            model,
        ]
        if toolsets:
            # Hermes treats an explicit unknown toolset as an empty registry.
            # This keeps deterministic editorial calls from invoking browser,
            # terminal, memory, or other agent tools while retaining OAuth.
            command.extend(["-t", toolsets])
        if ignore_rules:
            # Every fact and instruction needed for this call is already in
            # the versioned packet. Project memories inflate context and can
            # conflict with the active prompt contract.
            command.append("--ignore-rules")
        command.extend([
            "--max-turns",
            str(max_turns),
            "-q",
            prompt,
        ])
        proc = _run_hermes_subprocess(command, prompt, timeout_seconds)
        raw = _strip_hermes_cli_noise(proc.stdout or "", toolsets)
        if proc.returncode != 0:
            err = (proc.stderr or raw or "Hermes CLI call failed").strip()
            raise RuntimeError(err)
        if not raw:
            raise RuntimeError("Hermes CLI returned empty output")
        return raw

    return _call


def build_writer(config: dict[str, Any] | None = None) -> "HermesWriter":
    """Create the verified Kimi -> Luna -> deterministic editorial cascade."""
    cfg = config or {}
    providers: list[EditorialProvider] = []
    primary_provider = str(os.environ.get("PMN_HERMES_PROVIDER") or cfg.get("hermes_provider") or _DEFAULT_HERMES_PROVIDER).strip()
    primary_model = str(os.environ.get("PMN_HERMES_MODEL") or cfg.get("hermes_model") or _DEFAULT_HERMES_MODEL).strip()
    primary_client = build_hermes_cli_client(
        cfg,
        provider_override=primary_provider,
        model_override=primary_model,
    )
    if primary_client is not None:
        providers.append(EditorialProvider(primary_provider, primary_model, "kimi_primary", primary_client))

    fallback_enabled = os.environ.get("PMN_HERMES_FALLBACK_ENABLED")
    if fallback_enabled in (None, ""):
        fallback_enabled = cfg.get("hermes_fallback_enabled", True)
    if primary_client is not None and _enabled(fallback_enabled):
        fallback_provider = str(
            os.environ.get("PMN_HERMES_FALLBACK_PROVIDER")
            or cfg.get("hermes_fallback_provider")
            or _DEFAULT_FALLBACK_PROVIDER
        ).strip()
        fallback_model = str(
            os.environ.get("PMN_HERMES_FALLBACK_MODEL")
            or cfg.get("hermes_fallback_model")
            or _DEFAULT_FALLBACK_MODEL
        ).strip()
        if _provider_identity(fallback_provider, fallback_model) != _provider_identity(primary_provider, primary_model):
            fallback_client = build_hermes_cli_client(
                cfg,
                provider_override=fallback_provider,
                model_override=fallback_model,
            )
            if fallback_client is not None:
                providers.append(EditorialProvider(fallback_provider, fallback_model, "luna_fallback", fallback_client))

    judge_enabled = os.environ.get("PMN_EDITORIAL_JUDGE_ENABLED")
    if judge_enabled in (None, ""):
        judge_enabled = cfg.get("editorial_judge_enabled", False)
    judge_spec: EditorialProvider | None = None
    if primary_client is not None and _enabled(judge_enabled):
        judge_provider = str(
            os.environ.get("PMN_EDITORIAL_JUDGE_PROVIDER")
            or cfg.get("editorial_judge_provider")
            or primary_provider
        ).strip()
        judge_model = str(
            os.environ.get("PMN_EDITORIAL_JUDGE_MODEL")
            or cfg.get("editorial_judge_model")
            or primary_model
        ).strip()
        try:
            judge_timeout = int(
                os.environ.get("PMN_EDITORIAL_JUDGE_TIMEOUT_SECONDS")
                or cfg.get("editorial_judge_timeout_seconds")
                or cfg.get("hermes_timeout_seconds")
                or _DEFAULT_HERMES_TIMEOUT
            )
        except (TypeError, ValueError):
            judge_timeout = int(cfg.get("hermes_timeout_seconds") or _DEFAULT_HERMES_TIMEOUT)
        judge_client = build_hermes_cli_client(
            cfg,
            provider_override=judge_provider,
            model_override=judge_model,
            timeout_override=judge_timeout,
        )
        if judge_client is not None:
            judge_spec = EditorialProvider(judge_provider, judge_model, "editorial_judge", judge_client)

    return HermesWriter(
        providers=providers,
        judge_provider=judge_spec,
        editorial_judge_enabled=_enabled(judge_enabled),
        ai_log_conn=cfg.get("_ai_log_conn"),
        cycle_id=cfg.get("cycle_id") or cfg.get("_cycle_id"),
        batch_max_prompt_bytes=int(
            os.environ.get("PMN_HERMES_BATCH_MAX_PROMPT_BYTES")
            or cfg.get("hermes_batch_max_prompt_bytes")
            or _DEFAULT_BATCH_MAX_PROMPT_BYTES
        ),
        batch_max_candidates=int(
            os.environ.get("PMN_HERMES_BATCH_MAX_CANDIDATES")
            or cfg.get("hermes_batch_max_candidates")
            or _DEFAULT_BATCH_MAX_CANDIDATES
        ),
        editorial_cache_max_age_hours=float(
            os.environ.get("PMN_EDITORIAL_CACHE_MAX_AGE_HOURS")
            or cfg.get("editorial_cache_max_age_hours")
            or _DEFAULT_EDITORIAL_CACHE_MAX_AGE_HOURS
        ),
    )


class HermesWriter:
    """Pluggable LLM writer with rule-based fallback."""

    def __init__(
        self,
        llm_client: Callable[[str], str] | None = None,
        fallback_client: Callable[[str], str] | None = None,
        judge_client: Callable[[str], str] | None = None,
        providers: list[EditorialProvider] | None = None,
        judge_provider: EditorialProvider | None = None,
        editorial_judge_enabled: bool = False,
        ai_log_conn: Any | None = None,
        cycle_id: str | None = None,
        batch_max_prompt_bytes: int = _DEFAULT_BATCH_MAX_PROMPT_BYTES,
        batch_max_candidates: int = _DEFAULT_BATCH_MAX_CANDIDATES,
        editorial_cache_max_age_hours: float = _DEFAULT_EDITORIAL_CACHE_MAX_AGE_HOURS,
    ):
        """Initialize with an optional LLM client callable.

        The callable should accept a prompt string and return a raw response
        string. The response will be parsed as JSON if possible. When
        ``ai_log_conn`` is provided, every LLM attempt is logged for token ROI.
        """
        if providers is None:
            providers = []
            if llm_client is not None:
                providers.append(EditorialProvider("injected", "injected", "kimi_primary", llm_client))
            if fallback_client is not None:
                providers.append(EditorialProvider("injected-fallback", "injected-fallback", "luna_fallback", fallback_client))
        self.providers = list(providers)
        if judge_provider is None and judge_client is not None:
            judge_provider = EditorialProvider("injected-judge", "injected-judge", "editorial_judge", judge_client)
        self.judge_provider = judge_provider
        self.editorial_judge_enabled = bool(editorial_judge_enabled or judge_provider is not None or judge_client is not None)
        self.llm_client = self.providers[0].client if self.providers else None
        self.has_ai_providers = bool(self.providers)
        self.ai_log_conn = ai_log_conn
        self.cycle_id = cycle_id
        self.batch_max_prompt_bytes = max(16 * 1024, int(batch_max_prompt_bytes))
        self.batch_max_candidates = max(1, int(batch_max_candidates))
        self.editorial_cache_max_age_hours = max(0.0, float(editorial_cache_max_age_hours))
        self._batch_prepared = False
        self._batch_stories: dict[str, Story] = {}
        self._batch_report: dict[str, Any] = {}
        self._request_latencies: dict[str, list[float]] = {}

    def _call_provider(self, provider: EditorialProvider, prompt: str, *, stage: str) -> str:
        started = time.monotonic()
        try:
            return provider.client(prompt)
        finally:
            key = f"{stage}:{provider.tier}"
            self._request_latencies.setdefault(key, []).append(time.monotonic() - started)

    def _request_latency_report(self) -> dict[str, dict[str, Any]]:
        report: dict[str, dict[str, Any]] = {}
        for key, values in sorted(self._request_latencies.items()):
            ordered = sorted(values)
            percentile = lambda fraction: ordered[min(len(ordered) - 1, int((len(ordered) - 1) * fraction))]
            report[key] = {
                "count": len(ordered),
                "total_seconds": round(sum(ordered), 3),
                "p50_seconds": round(percentile(0.50), 3),
                "p95_seconds": round(percentile(0.95), 3),
                "max_seconds": round(ordered[-1], 3),
            }
        return report

    def _packet_to_prompt(self, packet: dict[str, Any]) -> str:
        """Convert a reporter packet into a clean, structured prompt."""
        market = packet.get("market", {})
        event = packet.get("event", {})
        prob = packet.get("probability", {})
        attention = packet.get("attention", {})
        signal = packet.get("signal", {})
        cluster = packet.get("cluster", {})
        constraints = packet.get("writing_constraints", {})

        prompt_data = {
            "task": "Write a PMN (Prediction Market News) story",
            "market": {
                "id": market.get("id"),
                "question": market.get("question"),
                "source": market.get("source"),
                "category": market.get("category"),
                "topic_key": market.get("topic_key"),
                "url": market.get("url"),
                "slug": market.get("slug"),
                "condition_id": market.get("condition_id"),
            },
            "event": {
                "id": event.get("id"),
                "slug": event.get("slug"),
                "title": event.get("title"),
                "url": event.get("url"),
                "branch_market_id": event.get("branch_market_id") or market.get("id"),
                "branch_question": event.get("branch_question") or market.get("question"),
            },
            "probability": {
                "current": prob.get("current"),
                "previous_24h": prob.get("previous_24h"),
                "previous_7d": prob.get("previous_7d"),
                "delta_24h": prob.get("delta_24h"),
                "confidence_band": prob.get("confidence_band"),
            },
            "attention": {
                "volume_24h": attention.get("volume_24h"),
                "liquidity": attention.get("liquidity"),
                "volume_zscore_7d": attention.get("volume_zscore_7d"),
            },
            "signal": {
                "trigger_type": signal.get("trigger_type"),
                "severity": signal.get("severity"),
                "reason_codes": signal.get("reason_codes"),
            },
            "cluster": {
                "cluster_key": cluster.get("cluster_key"),
                "cluster_total_volume_24h": cluster.get("cluster_total_volume_24h"),
                "related_market_count": cluster.get("related_market_count", len(cluster.get("related_markets", []))),
                "related_markets": cluster.get("related_markets", []),
            },
            "constraints": {
                "tone": constraints.get("tone"),
                "must_include": constraints.get("must_include"),
                "must_not_claim": constraints.get("must_not_claim"),
                "avoid_phrases": constraints.get("avoid_phrases"),
                "branch_context_rule": "Use the event for context, but write about the exact branch_question/branch_market_id. Never say the strongest branch moved if a different branch moved.",
            },
            "output_format": {
                "headline": "8-17 words and <=115 characters; subject, event context, meaningful move",
                "cardHeadline": "7-17 words and <=110 characters; no duplicate primary probability",
                "tickerLabel": "5-6 words and <=48 characters; exact subject plus outcome context",
                "subtitle": "One sentence of context, include probability and volume",
                "caveat": "One short sentence stating that market pricing is not certainty",
            },
        }

        return json.dumps(prompt_data, indent=2, ensure_ascii=False, default=str)

    def _passes_editorial_gate(self, story: Story, packet: dict[str, Any]) -> tuple[bool, str]:
        """Reject syntactically valid but editorially unusable model output."""
        from .quality_gate import QualityGate

        result = QualityGate().evaluate(story, packet=packet, recent_headlines=[])
        failures = [str(item) for item in result.get("failures") or []]
        if self.editorial_judge_enabled:
            contract = contract_for_packet(packet)
            headline = str(story.get("headline") or "").strip()
            words = headline.rstrip("?.").split()
            limit = contract.data["headline_word_limit"]
            if not int(limit["minimum"]) <= len(words) <= int(limit["maximum"]):
                failures.append(
                    f"Headline violates {contract.section} {limit['minimum']}-{limit['maximum']} word contract"
                )
            card = str(story.get("cardHeadline") or story.get("card_headline") or "").strip()
            if not card:
                failures.append("Missing cardHeadline")
            elif len(card) > 110 or not 3 <= len(card.rstrip("?.").split()) <= 17:
                failures.append("cardHeadline violates 3-17 word / 110 character contract")
            ticker = str(story.get("tickerLabel") or story.get("ticker_label") or "").strip()
            if not ticker:
                failures.append("Missing tickerLabel")
            elif len(ticker) > 48 or not 3 <= len(ticker.rstrip("?.").split()) <= 6:
                failures.append("tickerLabel violates 3-6 word / 48 character contract")
        if not failures:
            return True, ""
        return False, "; ".join(failures)[:320]

    def _parse_llm_response(self, raw: str, packet: dict[str, Any]) -> Story | None:
        """Attempt to parse an LLM response into a Story object."""
        try:
            data = _extract_json_value(raw)
        except (TypeError, ValueError, json.JSONDecodeError):
            return None

        if not isinstance(data, dict):
            return None

        headline = str(data.get("headline") or data.get("title") or "").strip()
        subtitle = str(data.get("subtitle") or data.get("deck") or "").strip()
        legacy_body = str(data.get("body") or data.get("content") or "").strip()

        if not headline or not subtitle:
            return None

        sig = packet.get("_raw_signal", {})
        contract = contract_for_packet(packet)
        from ..storage.db import make_id, utc_now

        slug = sig.get("slug") or sig.get("market_id", "market").replace(":", "-")
        story_id = make_id(
            "story", utc_now()[:10], sig.get("market_id", "unk").replace(":", "-"), sig.get("signal_id", "unk")[-8:]
        )
        prob = sig.get("current_probability")
        delta = sig.get("delta_points") or 0

        story_data = {
            "story_id": story_id,
            "signal_id": sig.get("signal_id"),
            "market_id": sig.get("market_id"),
            "slug": slug,
            "headline": headline,
            "cardHeadline": data.get("cardHeadline") or data.get("card_headline"),
            "tickerLabel": data.get("tickerLabel") or data.get("ticker_label"),
            "subtitle": subtitle,
            # Intelligence Memo pages are retired. Retain a factual database
            # compatibility value without asking the model for article prose.
            "body": legacy_body or subtitle,
            "probability": prob,
            "previous_probability": sig.get("previous_probability"),
            "delta_points": delta,
            "caveat": data.get("caveat", "Market-implied probability is not certainty."),
            "question": sig.get("question"),
            "source_url": sig.get("url") or sig.get("source_url"),
            "trigger_type": sig.get("trigger_type"),
            "window": sig.get("window"),
            "volume_24h": sig.get("volume_24h"),
            "volume_window": sig.get("volume_window") or sig.get("volumeWindow"),
            "relevant_volume": sig.get("relevant_volume") or sig.get("relevantVolume"),
            "liquidity": sig.get("liquidity"),
            "editorial_score": sig.get("editorial_score"),
            "source": sig.get("source"),
            "category": sig.get("category"),
            "cluster_key": sig.get("cluster_key"),
            "condition_id": sig.get("condition_id") or packet.get("market", {}).get("condition_id"),
            "yes_token_id": sig.get("yes_token_id") or packet.get("market", {}).get("yes_token_id"),
            "event_id": sig.get("event_id") or packet.get("event", {}).get("id"),
            "event_slug": sig.get("event_slug") or packet.get("event", {}).get("slug"),
            "market_end_date": sig.get("market_end_date") or packet.get("market", {}).get("market_end_date"),
            "story_url": None,
            "created_at": utc_now(),
            "status": "draft",
            "editorial_section": contract.section,
            "editorial_prompt_version": contract.version,
            "editorial_quality_threshold": contract.quality_threshold,
        }
        return Story(story_data)

    @staticmethod
    def _packet_key(packet: dict[str, Any]) -> str:
        signal = packet.get("_raw_signal", packet)
        return str(signal.get("signal_id") or signal.get("market_id") or "")

    def _with_provenance(
        self,
        story: Story,
        packet: dict[str, Any],
        *,
        provider: EditorialProvider | None,
        fingerprint: str,
        reused: bool,
        fallback_reason: str | None = None,
        generated_at: str | None = None,
        original_signal_id: str | None = None,
    ) -> Story:
        data = story.to_dict()
        signal = packet.get("_raw_signal", packet)
        data.update({
            "writer_provider": provider.provider if provider else "deterministic",
            "writer_model": provider.model if provider else "rule_based_v2",
            "writer_tier": provider.tier if provider else "deterministic_raw",
            "writer_generated_at": generated_at or _utc_now(),
            "writer_reused": bool(reused),
            "source_signal_id": signal.get("signal_id"),
            "writer_original_source_signal_id": original_signal_id,
            "evidence_fingerprint": fingerprint,
            "fallback_reason": fallback_reason,
        })
        if not data.get("editorial_prompt_version"):
            contract = contract_for_packet(packet)
            data["editorial_section"] = contract.section
            data["editorial_prompt_version"] = contract.version
            data["editorial_quality_threshold"] = contract.quality_threshold
        return Story(data)

    def _cache_lookup(self, packet: dict[str, Any]) -> tuple[Story | None, str, int, str, dict[str, Any]]:
        fingerprint, evidence = evidence_fingerprint(packet)
        if self.ai_log_conn is None:
            return None, "cache_unavailable", 0, fingerprint, evidence
        signal = packet.get("_raw_signal", packet)
        if not is_public_current_market(dict(signal), allow_near_settled=True):
            return None, "market_not_current", 0, fingerprint, evidence
        cached, reason, stale = load_editorial_cache(
            self.ai_log_conn,
            fingerprint=fingerprint,
            market_id=str(evidence.get("market_id") or ""),
            movement_window=str(evidence.get("movement_window") or ""),
            max_age_hours=self.editorial_cache_max_age_hours,
            current_evidence=evidence,
        )
        if cached is None:
            return None, reason, stale, fingerprint, evidence

        cache_status = str(cached.get("_cache_source_status") or "")
        cache_match_kind = str(cached.get("_cache_match_kind") or "exact")
        matched_fingerprint = str(cached.get("_cache_matched_fingerprint") or fingerprint)
        if cache_status not in {"approved_edition", "rejected_cycle_recovery_candidate"}:
            return None, f"cache_not_approved:{cache_status or 'unknown'}", stale, fingerprint, evidence
        if cache_status == "rejected_cycle_recovery_candidate":
            observed_text = str(
                signal.get("evidence_observed_at")
                or signal.get("observed_at")
                or signal.get("checked_at")
                or ""
            )
            generated_text = str(cached.get("writer_generated_at") or "")
            try:
                observed = datetime.fromisoformat(observed_text.replace("Z", "+00:00")).astimezone(timezone.utc)
                generated = datetime.fromisoformat(generated_text.replace("Z", "+00:00")).astimezone(timezone.utc)
            except Exception:
                return None, "rejected_cycle_requires_fresh_observation", stale, fingerprint, evidence
            if observed <= generated:
                return None, "rejected_cycle_requires_fresh_observation", stale, fingerprint, evidence

        # Rebind editorial copy to the fresh signal. Material cache matches keep
        # the accepted editorial angle but regenerate factual prose so changed
        # probabilities, volume, and liquidity never leak from the prior cycle.
        cached_payload = dict(cached)
        expected_prompt_version = contract_for_packet(packet).version
        expected_judge_version = contract_for_packet({"editorial_section": "editorial_judge"}).version
        prompt_is_stale = cached_payload.get("editorial_prompt_version") != expected_prompt_version
        judge_is_stale = self.editorial_judge_enabled and (
            cached_payload.get("editorial_judge_status") != "accepted"
            or cached_payload.get("editorial_judge_prompt_version") != expected_judge_version
        )
        if prompt_is_stale or judge_is_stale:
            return None, "cache_stale_editorial_contract", stale, fingerprint, evidence
        if cache_match_kind == "material":
            from .rule_based import build_raw_story

            factual = build_raw_story(packet.get("_raw_signal", packet))
            for field in ("subtitle", "body", "caveat"):
                cached_payload[field] = factual.get(field)
        rebound = self._parse_llm_response(json.dumps(cached_payload), packet)
        passed, gate_reason = self._passes_editorial_gate(rebound, packet) if rebound is not None else (False, "parse_failed")
        if rebound is None or not passed:
            return None, f"cache_quality_rejected:{gate_reason}", stale, fingerprint, evidence
        tier = str(cached.get("writer_tier") or "")
        provider = EditorialProvider(
            str(cached.get("writer_provider") or "unknown"),
            str(cached.get("writer_model") or "unknown"),
            tier or "luna_fallback",
            lambda _: "",
        )
        rebound = self._with_provenance(
            rebound,
            packet,
            provider=provider,
            fingerprint=fingerprint,
            reused=True,
            fallback_reason=cached.get("fallback_reason"),
            generated_at=cached.get("writer_generated_at"),
            original_signal_id=cached.get("_cache_source_signal_id") or cached.get("source_signal_id"),
        )
        rebound_data = rebound.to_dict()
        rebound_data["writer_recovery_source_status"] = cache_status
        rebound_data["writer_cache_match"] = cache_match_kind
        rebound = Story(rebound_data)
        if matched_fingerprint == fingerprint:
            mark_cache_validated(self.ai_log_conn, fingerprint)
        else:
            self._cache_store(
                rebound,
                packet,
                fingerprint=fingerprint,
                evidence=evidence,
                source_status="cycle_candidate",
            )
        return rebound, "hit", stale, fingerprint, evidence

    def _cache_store(
        self,
        story: Story,
        packet: dict[str, Any],
        *,
        fingerprint: str,
        evidence: dict[str, Any],
        source_status: str = "cycle_candidate",
    ) -> None:
        if self.ai_log_conn is None or story.get("writer_tier") == "deterministic_raw":
            return
        store_editorial_cache(
            self.ai_log_conn,
            fingerprint=fingerprint,
            evidence=evidence,
            story=story.to_dict(),
            source_cycle_id=self.cycle_id,
            source_status=source_status,
        )

    def import_recovered_output(
        self,
        packet: dict[str, Any],
        output: dict[str, Any],
        *,
        provider: str,
        model: str,
        generated_at: str,
        source_cycle_id: str,
    ) -> tuple[bool, str]:
        """Stage one accepted rejected-cycle output for fresh fingerprint validation."""
        story = self._parse_llm_response(json.dumps(output), packet)
        passed, reason = self._passes_editorial_gate(story, packet) if story is not None else (False, "parse_failed")
        if story is None or not passed:
            return False, reason
        fingerprint, evidence = evidence_fingerprint(packet)
        spec = EditorialProvider(provider, model, "kimi_primary", lambda _: "")
        story = self._with_provenance(
            story,
            packet,
            provider=spec,
            fingerprint=fingerprint,
            reused=False,
            generated_at=generated_at,
        )
        self._cache_store(
            story,
            packet,
            fingerprint=fingerprint,
            evidence=evidence,
            source_status="rejected_cycle_recovery_candidate",
        )
        return True, fingerprint

    def _raw_story(self, packet: dict[str, Any], fingerprint: str, reason: str | None) -> Story:
        from .rule_based import build_raw_story

        story = build_raw_story(packet.get("_raw_signal", packet))
        contract = contract_for_packet(packet)
        data = story.to_dict()
        data.update({
            "editorial_section": contract.section,
            "editorial_prompt_version": contract.version,
            "editorial_quality_threshold": contract.quality_threshold,
            "editorial_judge_status": "not_applicable_deterministic_raw",
        })
        story = Story(data)
        return self._with_provenance(
            story,
            packet,
            provider=None,
            fingerprint=fingerprint,
            reused=False,
            fallback_reason=reason,
        )

    def _log_ai_decision(
        self,
        packet: dict[str, Any],
        *,
        stage: str = "story_write",
        action: str,
        accepted: bool,
        prompt: str = "",
        raw: str = "",
        before_score: float | None = None,
        after_score: float | None = None,
        reason: str | None = None,
        tokens_estimated: int | None = None,
        error_detail: str | None = None,
    ) -> None:
        if self.ai_log_conn is None:
            return
        try:
            from ..learning.token_roi import record_ai_decision

            sig = packet.get("_raw_signal", packet)
            packet_id = str(sig.get("signal_id") or sig.get("market_id") or sig.get("slug") or "story")
            tokens = max(1, int(tokens_estimated if tokens_estimated is not None else (len(prompt) + len(raw)) / 4))
            record_ai_decision(
                self.ai_log_conn,
                stage=stage,
                packet_id=packet_id,
                action=action,
                before_score=before_score,
                after_score=after_score,
                tokens_estimated=tokens,
                accepted=accepted,
                reason=reason,
                cycle_id=self.cycle_id,
                decision={
                    "market_id": sig.get("market_id"),
                    "signal_id": sig.get("signal_id"),
                    "prompt_chars": len(prompt),
                    "response_chars": len(raw),
                    **({"error_detail": error_detail} if error_detail else {}),
                },
            )
        except Exception:
            pass

    def _recent_headlines(self) -> list[str]:
        if self.ai_log_conn is None:
            return []
        try:
            rows = self.ai_log_conn.execute(
                "SELECT headline FROM stories WHERE headline IS NOT NULL AND headline != '' "
                "ORDER BY COALESCE(last_refreshed_at, published_at, created_at) DESC LIMIT 50"
            ).fetchall()
        except Exception:
            return []
        return [str(row[0]) for row in rows if row and str(row[0] or "").strip()]

    @staticmethod
    def _judge_candidate(packet: dict[str, Any], story: Story) -> dict[str, Any]:
        signal = packet.get("_raw_signal", packet)
        contract = contract_for_packet(packet)
        return {
            "signal_id": str(signal.get("signal_id") or signal.get("market_id") or ""),
            "market_id": signal.get("market_id"),
            "section_contract": contract.for_prompt(),
            "evidence": _compact_packet_for_ai(packet),
            "draft": {
                "headline": story.get("headline"),
                "cardHeadline": story.get("cardHeadline") or story.get("card_headline"),
                "tickerLabel": story.get("tickerLabel") or story.get("ticker_label"),
                "subtitle": story.get("subtitle"),
                "caveat": story.get("caveat"),
            },
            "deterministic_validation": "passed",
        }

    def _judge_round(
        self,
        keys: list[str],
        packets_by_key: dict[str, dict[str, Any]],
        *,
        final_adjudication: bool,
    ) -> tuple[dict[str, Judgment], int, int, dict[str, int]]:
        """Run one bounded, independent judge round over provider drafts."""
        judgments: dict[str, Judgment] = {}
        isolated_failures = {
            "failed_chunks": 0,
            "failed_candidates": 0,
            "timeout_chunks": 0,
            "timeout_candidates": 0,
        }
        if not keys:
            return judgments, 0, 0, isolated_failures
        if self.judge_provider is None:
            for key in keys:
                contract = contract_for_packet(packets_by_key[key])
                base = evaluate_judgment(None, contract)
                judgments[key] = Judgment(
                    key, "reject", False, "editorial_judge_provider_unavailable",
                    [], base.scores, 0.0, base.prompt_version,
                )
            isolated_failures["failed_chunks"] = 1
            isolated_failures["failed_candidates"] = len(keys)
            return judgments, 0, 1, isolated_failures

        recent_headlines = self._recent_headlines()
        candidate_rows = [
            self._judge_candidate(packets_by_key[key], self._batch_stories[key])
            for key in keys
            if key in self._batch_stories
        ]
        chunks: list[list[dict[str, Any]]] = []
        current: list[dict[str, Any]] = []
        for candidate in candidate_rows:
            proposed = [*current, candidate]
            prompt_size = len(build_editorial_judge_prompt(
                proposed,
                final_adjudication=final_adjudication,
                recent_headlines=recent_headlines,
            ).encode("utf-8"))
            if current and (
                len(proposed) > self.batch_max_candidates
                or prompt_size > self.batch_max_prompt_bytes
            ):
                chunks.append(current)
                current = [candidate]
            else:
                current = proposed
        if current:
            chunks.append(current)

        requests = 0
        errors = 0
        for chunk in chunks:
            prompt = build_editorial_judge_prompt(
                chunk,
                final_adjudication=final_adjudication,
                recent_headlines=recent_headlines,
            )
            requests += 1
            raw = ""
            try:
                raw = self._call_provider(
                    self.judge_provider,
                    prompt,
                    stage="editorial_final_judge" if final_adjudication else "editorial_judge",
                )
                rows = parse_judgments(raw)
                for candidate in chunk:
                    key = str(candidate.get("signal_id") or "")
                    contract = contract_for_packet(packets_by_key[key])
                    judgment = evaluate_judgment(rows.get(key), contract)
                    judgments[key] = judgment
                    self._log_ai_decision(
                        packets_by_key[key],
                        stage="editorial_final_judge" if final_adjudication else "editorial_judge",
                        action="accepted" if judgment.accepted else judgment.decision,
                        accepted=judgment.accepted,
                        prompt=prompt,
                        raw=raw,
                        after_score=judgment.overall_score,
                        reason=judgment.reason,
                    )
            except Exception as exc:
                errors += 1
                kind, _ = _provider_failure_kind(exc)
                isolated_failures["failed_chunks"] += 1
                isolated_failures["failed_candidates"] += len(chunk)
                if kind == "bounded_timeout":
                    isolated_failures["timeout_chunks"] += 1
                    isolated_failures["timeout_candidates"] += len(chunk)
                for candidate in chunk:
                    key = str(candidate.get("signal_id") or "")
                    contract = contract_for_packet(packets_by_key[key])
                    base = evaluate_judgment(None, contract)
                    judgments[key] = Judgment(
                        key, "reject", False, f"editorial_judge_{kind}",
                        [], base.scores, 0.0, base.prompt_version,
                    )
                    self._log_ai_decision(
                        packets_by_key[key],
                        stage="editorial_final_judge" if final_adjudication else "editorial_judge",
                        action="error",
                        accepted=False,
                        prompt=prompt,
                        raw=raw,
                        reason=kind,
                    )
        return judgments, requests, errors, isolated_failures

    def _apply_editorial_adjudication(
        self,
        packets_by_key: dict[str, dict[str, Any]],
        unresolved: dict[str, dict[str, Any]],
        fallback_reasons: dict[str, list[str]],
        provider_stats: dict[str, dict[str, Any]],
    ) -> tuple[dict[str, Any], int]:
        """Adjudicate, rewrite once when useful, then reject unresolved copy."""
        stats: dict[str, Any] = {
            "required": self.editorial_judge_enabled,
            "provider": self.judge_provider.provider if self.judge_provider else None,
            "model": self.judge_provider.model if self.judge_provider else None,
            "prompt_version": contract_for_packet({"editorial_section": "editorial_judge"}).version,
            "drafts": 0,
            "requests": 0,
            "errors": 0,
            "accepted": 0,
            "carried_accepted": 0,
            "rewrite_requested": 0,
            "rewrite_promoted_from_reject": 0,
            "rewrite_requests": 0,
            "rewritten": 0,
            "final_requests": 0,
            "final_accepted": 0,
            "rejected": 0,
            "rejection_reasons": {},
            "rejection_details": [],
            "isolated_failed_chunks": 0,
            "isolated_failed_candidates": 0,
            "timeout_chunks": 0,
            "timeout_candidates": 0,
        }
        if not self.editorial_judge_enabled:
            return stats, 0

        already_accepted = [
            key for key, story in self._batch_stories.items()
            if story.get("writer_tier") != "deterministic_raw"
            and story.get("editorial_judge_status") == "accepted"
        ]
        stats["accepted"] = len(already_accepted)
        stats["carried_accepted"] = len(already_accepted)
        pending = [
            key for key, story in self._batch_stories.items()
            if story.get("writer_tier") != "deterministic_raw"
            and story.get("editorial_judge_status") != "accepted"
        ]
        stats["drafts"] = len(pending)
        judgments, requests, errors, isolated_failures = self._judge_round(
            pending,
            packets_by_key,
            final_adjudication=False,
        )
        stats["requests"] += requests
        stats["errors"] += errors
        stats["isolated_failed_chunks"] += isolated_failures["failed_chunks"]
        stats["isolated_failed_candidates"] += isolated_failures["failed_candidates"]
        stats["timeout_chunks"] += isolated_failures["timeout_chunks"]
        stats["timeout_candidates"] += isolated_failures["timeout_candidates"]
        extra_requests = requests
        rewrite_keys: list[str] = []
        rejection_reasons: dict[str, str] = {}
        for key in pending:
            judgment = judgments.get(key)
            if judgment and judgment.accepted:
                accepted_story = attach_judgment(
                    self._batch_stories[key], judgment, final_adjudication=False
                )
                data = accepted_story.to_dict()
                data["editorial_rewrite_count"] = 0
                self._batch_stories[key] = Story(data)
                stats["accepted"] += 1
            elif judgment and (
                judgment.decision == "rewrite"
                or judgment.reason in {
                    "unsupported_claim",
                    "factual_accuracy_below_10",
                    "numerical_accuracy_below_10",
                    "overall_score_below_threshold",
                }
            ):
                rewrite_keys.append(key)
                stats["rewrite_requested"] += 1
                if judgment.decision != "rewrite":
                    stats["rewrite_promoted_from_reject"] += 1
            else:
                rejection_reasons[key] = judgment.reason if judgment else "missing_judgment"

        rewrite_groups: dict[tuple[str, str, str], list[str]] = {}
        for key in rewrite_keys:
            story = self._batch_stories[key]
            group_key = (
                str(story.get("writer_provider") or ""),
                str(story.get("writer_model") or ""),
                contract_for_packet(packets_by_key[key]).version,
            )
            rewrite_groups.setdefault(group_key, []).append(key)

        rewritten_keys: list[str] = []
        for (provider_name, model_name, _), group_keys in rewrite_groups.items():
            provider = next(
                (
                    item for item in self.providers
                    if _provider_identity(item.provider, item.model)
                    == _provider_identity(provider_name, model_name)
                ),
                None,
            )
            if provider is None:
                for key in group_keys:
                    rejection_reasons[key] = "rewrite_provider_unavailable"
                continue
            packets = [packets_by_key[key] for key in group_keys]
            for contract_group in group_packets_by_contract(packets):
                for chunk in _bounded_batch_chunks(
                    contract_group,
                    self.batch_max_prompt_bytes,
                    self.batch_max_candidates,
                ):
                    feedback: dict[str, list[str]] = {}
                    drafts: dict[str, dict[str, Any]] = {}
                    for packet in chunk:
                        key = self._packet_key(packet)
                        judgment = judgments[key]
                        feedback[key] = list(judgment.critique) or [judgment.reason]
                        story = self._batch_stories[key]
                        drafts[key] = {
                            "headline": story.get("headline"),
                            "cardHeadline": story.get("cardHeadline"),
                            "tickerLabel": story.get("tickerLabel"),
                            "subtitle": story.get("subtitle"),
                            "caveat": story.get("caveat"),
                        }
                    prompt = _hermes_batch_story_prompt(
                        chunk,
                        repair_feedback=feedback,
                        existing_drafts=drafts,
                    )
                    raw = ""
                    stats["rewrite_requests"] += 1
                    extra_requests += 1
                    provider_stats.get(provider.tier, {}).update({
                        "rewrite_requests": int(provider_stats.get(provider.tier, {}).get("rewrite_requests") or 0) + 1
                    })
                    try:
                        raw = self._call_provider(provider, prompt, stage="editorial_rewrite")
                        payload = _extract_json_value(raw)
                        rows = payload.get("stories") if isinstance(payload, dict) else payload
                        if not isinstance(rows, list):
                            raise ValueError("rewrite response does not contain stories list")
                        by_signal = {
                            str(row.get("signal_id") or ""): row
                            for row in rows if isinstance(row, dict)
                        }
                        for packet in chunk:
                            key = self._packet_key(packet)
                            row = by_signal.get(key)
                            rewritten = self._parse_llm_response(json.dumps(row), packet) if row else None
                            passed, reason = (
                                self._passes_editorial_gate(rewritten, packet)
                                if rewritten is not None else (False, "rewrite_parse_failed")
                            )
                            if rewritten is None or not passed:
                                rejection_reasons[key] = reason
                                continue
                            rewritten = self._with_provenance(
                                rewritten,
                                packet,
                                provider=provider,
                                fingerprint=str(self._batch_stories[key].get("evidence_fingerprint") or ""),
                                reused=False,
                                fallback_reason=self._batch_stories[key].get("fallback_reason"),
                            )
                            rewritten_data = rewritten.to_dict()
                            rewritten_data["editorial_rewrite_count"] = 1
                            self._batch_stories[key] = Story(rewritten_data)
                            rewritten_keys.append(key)
                            stats["rewritten"] += 1
                            self._log_ai_decision(
                                packet,
                                stage="story_rewrite",
                                action="rewritten",
                                accepted=True,
                                prompt=prompt,
                                raw=raw,
                                reason="bounded_editorial_rewrite",
                            )
                    except Exception as exc:
                        kind, _ = _provider_failure_kind(exc)
                        for packet in chunk:
                            key = self._packet_key(packet)
                            rejection_reasons[key] = f"rewrite_{kind}"
                            self._log_ai_decision(
                                packet,
                                stage="story_rewrite",
                                action="error",
                                accepted=False,
                                prompt=prompt,
                                raw=raw,
                                reason=kind,
                            )

        final_judgments, final_requests, final_errors, final_isolated_failures = self._judge_round(
            rewritten_keys,
            packets_by_key,
            final_adjudication=True,
        )
        stats["requests"] += final_requests
        stats["final_requests"] = final_requests
        stats["errors"] += final_errors
        stats["isolated_failed_chunks"] += final_isolated_failures["failed_chunks"]
        stats["isolated_failed_candidates"] += final_isolated_failures["failed_candidates"]
        stats["timeout_chunks"] += final_isolated_failures["timeout_chunks"]
        stats["timeout_candidates"] += final_isolated_failures["timeout_candidates"]
        extra_requests += final_requests
        stats["requests"] += stats["rewrite_requests"]
        for key in rewritten_keys:
            judgment = final_judgments.get(key)
            if judgment is not None:
                judgments[key] = judgment
            if judgment and judgment.accepted:
                self._batch_stories[key] = attach_judgment(
                    self._batch_stories[key], judgment, final_adjudication=True
                )
                stats["accepted"] += 1
                stats["final_accepted"] += 1
                rejection_reasons.pop(key, None)
            else:
                rejection_reasons[key] = judgment.reason if judgment else "missing_final_judgment"

        rejection_reason_counts: dict[str, int] = {}
        for reason in rejection_reasons.values():
            normalized_reason = str(reason or "unspecified_rejection")
            rejection_reason_counts[normalized_reason] = (
                rejection_reason_counts.get(normalized_reason, 0) + 1
            )
        stats["rejection_reasons"] = dict(sorted(rejection_reason_counts.items()))
        stats["rejection_details"] = [
            {
                "signal_id": key,
                "reason": reason,
                "overall_score": (
                    judgments.get(key).overall_score
                    if judgments.get(key) is not None else None
                ),
                "scores": (
                    dict(judgments.get(key).scores)
                    if judgments.get(key) is not None else {}
                ),
                "critique": (
                    list(judgments.get(key).critique)
                    if judgments.get(key) is not None else []
                ),
            }
            for key, reason in list(rejection_reasons.items())[:20]
        ]
        for key, reason in rejection_reasons.items():
            self._batch_stories.pop(key, None)
            unresolved[key] = packets_by_key[key]
            fallback_reasons.setdefault(key, []).append(f"editorial_judge:{reason}")
            stats["rejected"] += 1
        return stats, extra_requests

    def write(self, packet: dict[str, Any]) -> Story:
        """Return the prepared cascade result without hidden paid retries."""
        packet_key = self._packet_key(packet)
        if not self._batch_prepared:
            self.prepare_batch([packet])
        cached = self._batch_stories.get(packet_key)
        if cached is not None:
            return cached
        fingerprint, _ = evidence_fingerprint(packet)
        return self._raw_story(packet, fingerprint, "missing_prepared_result")

    def prepared_public_story(self, packet: dict[str, Any]) -> Story | None:
        """Return only copy that is eligible to enter a public edition."""
        if not self._batch_prepared:
            self.prepare_batch([packet])
        story = self._batch_stories.get(self._packet_key(packet))
        if story is None or story.get("writer_tier") == "deterministic_raw":
            return None
        if self.editorial_judge_enabled and story.get("editorial_judge_status") != "accepted":
            return None
        return story

    def prepare_batch(self, packets: list[dict[str, Any]]) -> dict[str, Any]:
        """Resolve packets through cache, Kimi, Luna, then factual raw copy."""
        self._batch_prepared = True
        self._batch_stories = {}
        self._batch_report = {}
        if not packets:
            self._batch_report = {
                "requested": 0, "accepted": 0, "covered": 0, "requests": 0,
                "failed_chunks": 0, "deterministic_raw": 0, "mode": "deterministic",
                "cache": {"hits": 0, "misses": 0, "stale_candidates": 0, "ai_calls_avoided": 0},
                "providers": {},
                "editorial_judge": {
                    "required": self.editorial_judge_enabled,
                    "accepted": 0,
                    "rejected": 0,
                    "requests": 0,
                },
            }
            return dict(self._batch_report)

        packets_by_key = {self._packet_key(packet): packet for packet in packets}
        unresolved: dict[str, dict[str, Any]] = {}
        fingerprint_by_key: dict[str, str] = {}
        evidence_by_key: dict[str, dict[str, Any]] = {}
        fallback_reasons: dict[str, list[str]] = {}
        cache_hits = 0
        material_cache_hits = 0
        cache_misses = 0
        stale_candidates = 0
        recovered_kimi = 0
        budget_forced_raw = 0

        for packet in packets:
            key = self._packet_key(packet)
            cached, cache_reason, stale, fingerprint, evidence = self._cache_lookup(packet)
            fingerprint_by_key[key] = fingerprint
            evidence_by_key[key] = evidence
            stale_candidates += stale
            if cached is not None:
                self._batch_stories[key] = cached
                cache_hits += 1
                if cached.get("writer_cache_match") == "material":
                    material_cache_hits += 1
                if cached.get("writer_recovery_source_status") == "rejected_cycle_recovery_candidate":
                    recovered_kimi += 1
                self._log_ai_decision(packet, action="cache_reuse", accepted=True, reason="evidence_fingerprint_match", tokens_estimated=0)
            else:
                unresolved[key] = packet
                cache_misses += 1
                fallback_reasons.setdefault(key, []).append(cache_reason)
                if packet.get("_force_deterministic_raw"):
                    fallback_reasons[key].append("cycle_ai_budget_exhausted")
                    budget_forced_raw += 1

        provider_stats: dict[str, dict[str, Any]] = {}
        failed_chunks = 0
        total_requests = 0

        for provider_index, provider in enumerate(self.providers):
            stats = {
                "provider": provider.provider,
                "model": provider.model,
                "tier": provider.tier,
                "readiness": "not_needed" if not unresolved else "first_request_pending",
                "candidates": len(unresolved),
                "requests": 0,
                "accepted": 0,
                "rejected": 0,
                "errors": 0,
                "circuit_open": False,
                "circuit_reason": None,
            }
            provider_stats[provider.tier] = stats
            if not unresolved:
                continue

            provider_packets = [
                packet for packet in unresolved.values()
                if not packet.get("_force_deterministic_raw")
            ]
            stats["candidates"] = len(provider_packets)
            if not provider_packets:
                stats["readiness"] = "not_needed"
                continue
            chunks: list[list[dict[str, Any]]] = []
            for contract_group in group_packets_by_contract(provider_packets):
                chunks.extend(_bounded_batch_chunks(
                    contract_group,
                    self.batch_max_prompt_bytes,
                    self.batch_max_candidates,
                ))
            for chunk_index, chunk in enumerate(chunks):
                repair_feedback = None
                if provider_index:
                    repair_feedback = {
                        self._packet_key(packet): list(fallback_reasons.get(self._packet_key(packet), []))
                        for packet in chunk
                    }
                prompt = _hermes_batch_story_prompt(chunk, repair_feedback=repair_feedback)
                raw = ""
                # A single slow/hung batch must not sacrifice the remaining
                # chunks in this tier. Retry the failed chunk a bounded number
                # of times; the outer except only fires after retries exhaust.
                chunk_attempts = max(
                    1,
                    int(os.environ.get("PMN_HERMES_BATCH_ATTEMPTS") or 2),
                )
                try:
                    for attempt in range(1, chunk_attempts + 1):
                        stats["requests"] += 1
                        total_requests += 1
                        try:
                            raw = self._call_provider(provider, prompt, stage="editorial_writer")
                            stats["readiness"] = "passed"
                            break
                        except Exception as attempt_exc:
                            attempt_kind, _ = _provider_failure_kind(attempt_exc)
                            stats["errors"] += 1
                            for attempt_packet in chunk:
                                attempt_key = self._packet_key(attempt_packet)
                                if attempt_key not in unresolved:
                                    continue
                                self._log_ai_decision(
                                    attempt_packet,
                                    action=f"{provider.tier}_error",
                                    accepted=False,
                                    prompt=prompt,
                                    reason=f"{attempt_kind}:attempt_{attempt}",
                                    error_detail=_redact_error_detail(attempt_exc),
                                )
                            if attempt >= chunk_attempts:
                                raise
                    payload = _extract_json_value(raw)
                    if isinstance(payload, dict) and payload.get("error"):
                        # Hermes may exit successfully while returning a
                        # provider error envelope. Surface its non-sensitive
                        # classification text so the cycle circuit opens.
                        raise RuntimeError(
                            "provider_error_response:"
                            + json.dumps(payload.get("error"), ensure_ascii=False, default=str)
                        )
                    rows = payload.get("stories") if isinstance(payload, dict) else payload
                    if isinstance(payload, dict) and rows is None and len(chunk) == 1:
                        # Preserve the established one-story client contract
                        # while production uses compact multi-story batches.
                        row = dict(payload)
                        signal = chunk[0].get("_raw_signal", chunk[0])
                        row.setdefault("signal_id", self._packet_key(chunk[0]))
                        row.setdefault("market_id", signal.get("market_id"))
                        rows = [row]
                    if not isinstance(rows, list):
                        raise ValueError("batch response does not contain stories list")
                    by_signal = {str(row.get("signal_id") or ""): row for row in rows if isinstance(row, dict)}
                    by_market = {str(row.get("market_id") or ""): row for row in rows if isinstance(row, dict)}
                    total_estimated = max(1, int((len(prompt) + len(raw)) / 4))
                    per_packet_estimated = max(1, int(total_estimated / max(len(chunk), 1)))
                    for packet in chunk:
                        key = self._packet_key(packet)
                        if key not in unresolved:
                            continue
                        signal = packet.get("_raw_signal", packet)
                        row = by_signal.get(key) or by_market.get(str(signal.get("market_id") or ""))
                        if not row:
                            reason = "missing_batch_row"
                            stats["rejected"] += 1
                            fallback_reasons[key].append(f"{provider.tier}:{reason}")
                            self._log_ai_decision(packet, action=f"{provider.tier}_rejected", accepted=False, prompt=prompt, raw=raw, reason=reason, tokens_estimated=per_packet_estimated)
                            continue
                        story = self._parse_llm_response(json.dumps(row), packet)
                        passed, reason = self._passes_editorial_gate(story, packet) if story is not None else (False, "parse_failed")
                        if story is None or not passed:
                            stats["rejected"] += 1
                            fallback_reasons[key].append(f"{provider.tier}:{reason}")
                            self._log_ai_decision(packet, action=f"{provider.tier}_rejected", accepted=False, prompt=prompt, raw=raw, reason=reason, tokens_estimated=per_packet_estimated)
                            continue
                        story = self._with_provenance(
                            story,
                            packet,
                            provider=provider,
                            fingerprint=fingerprint_by_key[key],
                            reused=False,
                            fallback_reason=";".join(fallback_reasons[key]) if provider.tier != "kimi_primary" else None,
                        )
                        self._batch_stories[key] = story
                        unresolved.pop(key, None)
                        stats["accepted"] += 1
                        action = "accepted" if provider.provider == "injected" else f"{provider.tier}_accepted"
                        self._log_ai_decision(packet, action=action, accepted=True, prompt=prompt, raw=raw, after_score=1.0, tokens_estimated=per_packet_estimated)
                except Exception as exc:
                    failed_chunks += 1
                    kind, opens_circuit = _provider_failure_kind(exc)
                    detail = _redact_error_detail(exc)
                    stats["readiness"] = "failed" if stats["requests"] == 1 else stats["readiness"]
                    total_estimated = max(1, int((len(prompt) + len(raw)) / 4))
                    per_packet_estimated = max(1, int(total_estimated / max(len(chunk), 1)))
                    for packet in chunk:
                        key = self._packet_key(packet)
                        if key not in unresolved:
                            continue
                        fallback_reasons[key].append(f"{provider.tier}:{kind}")
                        self._log_ai_decision(packet, action=f"{provider.tier}_error", accepted=False, prompt=prompt, reason=kind, tokens_estimated=per_packet_estimated, error_detail=detail)
                    if opens_circuit:
                        stats["circuit_open"] = True
                        stats["circuit_reason"] = kind
                        for remaining_chunk in chunks[chunk_index + 1:]:
                            for packet in remaining_chunk:
                                key = self._packet_key(packet)
                                if key in unresolved:
                                    fallback_reasons[key].append(f"{provider.tier}:circuit_open:{kind}")
                        break

        # Batch models can occasionally omit one otherwise valid row. Retry
        # only unresolved packets individually through the final configured
        # provider, preserving the same evidence and quality gate. This is a
        # bounded completeness repair, not permission to publish raw copy.
        rescue_attempts = max(
            0,
            int(os.environ.get("PMN_HERMES_SINGLE_RESCUE_ATTEMPTS") or 2),
        )
        rescue_provider = self.providers[-1] if self.providers else None
        rescue_unavailable = False
        if rescue_provider is not None:
            rescue_stats = provider_stats[rescue_provider.tier]
            for attempt in range(1, rescue_attempts + 1):
                if not unresolved or rescue_unavailable:
                    break
                for key, packet in list(unresolved.items()):
                    if packet.get("_force_deterministic_raw"):
                        continue
                    feedback = list(fallback_reasons.get(key, []))
                    feedback.append(f"single_story_rescue_attempt_{attempt}")
                    prompt = _hermes_batch_story_prompt(
                        [packet],
                        repair_feedback={key: feedback},
                    )
                    raw = ""
                    rescue_stats["requests"] += 1
                    total_requests += 1
                    try:
                        raw = self._call_provider(rescue_provider, prompt, stage="editorial_rescue")
                        payload = _extract_json_value(raw)
                        rows = payload.get("stories") if isinstance(payload, dict) else payload
                        if isinstance(payload, dict) and rows is None:
                            row = dict(payload)
                            signal = packet.get("_raw_signal", packet)
                            row.setdefault("signal_id", key)
                            row.setdefault("market_id", signal.get("market_id"))
                            rows = [row]
                        if not isinstance(rows, list):
                            raise ValueError("rescue response does not contain stories list")
                        signal = packet.get("_raw_signal", packet)
                        row = next(
                            (
                                item for item in rows
                                if isinstance(item, dict)
                                and (
                                    str(item.get("signal_id") or "") == key
                                    or str(item.get("market_id") or "") == str(signal.get("market_id") or "")
                                )
                            ),
                            None,
                        )
                        if row is None:
                            fallback_reasons[key].append(
                                f"{rescue_provider.tier}:rescue_missing_row_{attempt}"
                            )
                            self._log_ai_decision(
                                packet,
                                action=f"{rescue_provider.tier}_rescue_rejected",
                                accepted=False,
                                prompt=prompt,
                                raw=raw,
                                reason="missing_batch_row",
                            )
                            continue
                        story = self._parse_llm_response(json.dumps(row), packet)
                        passed, reason = (
                            self._passes_editorial_gate(story, packet)
                            if story is not None else (False, "parse_failed")
                        )
                        if story is None or not passed:
                            fallback_reasons[key].append(
                                f"{rescue_provider.tier}:rescue_{attempt}:{reason}"
                            )
                            self._log_ai_decision(
                                packet,
                                action=f"{rescue_provider.tier}_rescue_rejected",
                                accepted=False,
                                prompt=prompt,
                                raw=raw,
                                reason=reason,
                            )
                            continue
                        story = self._with_provenance(
                            story,
                            packet,
                            provider=rescue_provider,
                            fingerprint=fingerprint_by_key[key],
                            reused=False,
                            fallback_reason=";".join(fallback_reasons[key]),
                        )
                        self._batch_stories[key] = story
                        unresolved.pop(key, None)
                        rescue_stats["accepted"] += 1
                        self._log_ai_decision(
                            packet,
                            action=f"{rescue_provider.tier}_rescue_accepted",
                            accepted=True,
                            prompt=prompt,
                            raw=raw,
                            after_score=1.0,
                        )
                    except Exception as exc:
                        failed_chunks += 1
                        rescue_stats["errors"] += 1
                        kind, opens_circuit = _provider_failure_kind(exc)
                        fallback_reasons[key].append(
                            f"{rescue_provider.tier}:rescue_{attempt}:{kind}"
                        )
                        self._log_ai_decision(
                            packet,
                            action=f"{rescue_provider.tier}_rescue_error",
                            accepted=False,
                            prompt=prompt,
                            raw=raw,
                            reason=kind,
                        )
                        if opens_circuit:
                            rescue_stats["circuit_open"] = True
                            rescue_stats["circuit_reason"] = kind
                            rescue_unavailable = True
                            break

        judge_stats, judge_requests = self._apply_editorial_adjudication(
            packets_by_key,
            unresolved,
            fallback_reasons,
            provider_stats,
        )
        total_requests += judge_requests

        # Cache only copy that survived every required editorial stage. Drafts
        # rejected by the independent judge must never become reusable memory.
        for key, story in list(self._batch_stories.items()):
            if story.get("writer_tier") == "deterministic_raw" or story.get("writer_reused"):
                continue
            self._cache_store(
                story,
                packets_by_key[key],
                fingerprint=fingerprint_by_key[key],
                evidence=evidence_by_key[key],
            )

        deterministic_count = 0
        for key, packet in list(unresolved.items()):
            reason = ";".join(fallback_reasons.get(key) or ["all_editorial_providers_unavailable"])
            story = self._raw_story(packet, fingerprint_by_key[key], reason)
            passed, gate_reason = self._passes_editorial_gate(story, packet)
            if not passed:
                # Preserve the factual item for downstream validation; the
                # public QA remains the final publication gate.
                data = story.to_dict()
                data["deterministic_quality_warning"] = gate_reason
                story = Story(data)
            self._batch_stories[key] = story
            deterministic_count += 1
            self._log_ai_decision(packet, action="deterministic_raw", accepted=True, reason=reason, tokens_estimated=0)

        provider_backed_count = sum(
            1 for story in self._batch_stories.values()
            if story.get("writer_tier") != "deterministic_raw"
        )
        ai_accepted = max(0, provider_backed_count - cache_hits)
        covered = len(self._batch_stories)
        if cache_hits == len(packets):
            mode = "cache_reuse"
        elif deterministic_count and not ai_accepted and cache_hits == 0:
            mode = "batch_fallback" if failed_chunks else "batch_rejected" if self.providers else "deterministic"
        elif deterministic_count or len([s for s in provider_stats.values() if s["accepted"]]) > 1 or cache_hits:
            mode = "mixed"
        else:
            mode = "batch" if failed_chunks == 0 else "batch_partial"

        self._batch_report = {
            "requested": len(packets),
            "accepted": provider_backed_count,
            "covered": covered,
            "requests": total_requests,
            "failed_chunks": failed_chunks,
            "deterministic_raw": deterministic_count,
            "budget_forced_raw": budget_forced_raw,
            "recovered_kimi": recovered_kimi,
            "mode": mode,
            "cache": {
                "hits": cache_hits,
                "material_hits": material_cache_hits,
                "misses": cache_misses,
                "stale_candidates": stale_candidates,
                "ai_calls_avoided": cache_hits,
            },
            "providers": provider_stats,
            "request_latency_seconds": self._request_latency_report(),
            "editorial_judge": judge_stats,
            "prompt_versions": {
                contract_for_packet(packet).section: contract_for_packet(packet).version
                for packet in packets
            },
            "provenance_counts": {
                "kimi_primary": sum(1 for story in self._batch_stories.values() if story.get("writer_tier") == "kimi_primary"),
                "luna_fallback": sum(1 for story in self._batch_stories.values() if story.get("writer_tier") == "luna_fallback"),
                "deterministic_raw": deterministic_count,
            },
            "batching": {
                "max_prompt_bytes": self.batch_max_prompt_bytes,
                "max_candidates": self.batch_max_candidates,
            },
        }
        return dict(self._batch_report)

    def write_headline(self, packet: dict[str, Any]) -> str:
        """Generate only the headline."""
        story = self.write(packet)
        return str(story.get("headline", ""))

    def write_body(self, packet: dict[str, Any]) -> str:
        """Detail-page body generation was retired from OddsQ."""
        return ""
