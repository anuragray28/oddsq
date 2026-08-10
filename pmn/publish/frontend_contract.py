"""Deterministic frontend/static-site contract guardrails.

This module is intentionally boring: it checks that the generated PMN data
artifacts, static shell, and API files still agree after frontend/layout changes.
It does not score editorial quality; public_qa.py owns that. The goal here is to
catch broken plumbing before the static website silently serves a pretty but dead
UI.
"""

from __future__ import annotations

import json
import re
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

from ..orchestrator.config import get_out_dir

OFFICIAL_WINDOWS = ("1h", "6h", "24h", "7d", "30d")
REQUIRED_HOME_KEYS = (
    "version",
    "generatedAt",
    "lead",
    "breaking",
    "trending",
    "assetPredictions",
    "windowSections",
    "signals",
)
CRITICAL_DOM_IDS = (
    "leadStory",
    "tickerTrack",
    "certainList",
    "assetList",
    "marketWindows",
)
OPTIONAL_DOM_IDS = (
    "marketSearch",
    "searchResults",
)
API_FILE_CONTRACTS = {
    "api/v1/live-moves.json": "liveMoves",
    "api/v1/signals.json": "signals",
    "api/v1/intel-feed.json": "signals",
}


class _HTMLContractParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.ids: set[str] = set()
        self.scripts: list[str] = []
        self.stylesheets: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {k.lower(): v for k, v in attrs}
        element_id = values.get("id")
        if element_id:
            self.ids.add(element_id)
        if tag.lower() == "script" and values.get("src"):
            self.scripts.append(str(values["src"]))
        if tag.lower() == "link" and str(values.get("rel") or "").lower() == "stylesheet" and values.get("href"):
            self.stylesheets.append(str(values["href"]))


def _repo_root_for_out_dir(base: Path) -> Path:
    # Candidate editions live under out/candidates/<cycle>. Walk upward to the
    # immutable application shell instead of treating the candidate directory
    # as though it should contain index.html and assets/app.js.
    for candidate in (base, *base.parents):
        if (candidate / "index.html").is_file() and (candidate / "assets" / "app.js").is_file():
            return candidate
    return base.parent if base.name == "out" else base


def _strip_query(path: str) -> str:
    return path.split("?", 1)[0].strip()


def _is_external(path: str) -> bool:
    return bool(re.match(r"^(https?:)?//|data:", path, flags=re.I))


def _valid_source_url(value: Any, source_key: Any = None) -> bool:
    """Accept only official URLs for the card's declared market source.

    Source cards predate explicit ``sourceKey`` metadata, so an absent key may
    use either supported venue. Once a key is present, the URL must match that
    venue: a Kalshi card cannot silently point to Polymarket (or vice versa).
    """
    raw = str(value or "").strip()
    key = str(source_key or "").strip().lower()
    polymarket = bool(re.match(
        r"^https://(?:www\.)?polymarket\.com/(?:event|market)/[^\s]+",
        raw,
        flags=re.I,
    ))
    kalshi = bool(re.match(
        r"^https://(?:www\.)?kalshi\.com/markets/[^\s]+",
        raw,
        flags=re.I,
    ))
    if key == "polymarket":
        return polymarket
    if key == "kalshi":
        return kalshi
    return polymarket or kalshi


def _load_json(path: Path, risks: list[str]) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        risks.append(f"Invalid JSON artifact: {path} :: {exc}")
        return None


def _surface_items(payload: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    items: list[tuple[str, dict[str, Any]]] = []
    if isinstance(payload.get("lead"), dict):
        items.append(("lead", payload["lead"]))
    for key in ("breaking", "trending", "assetPredictions", "certainNews", "newMarkets", "signals"):
        rows = payload.get(key) or []
        if isinstance(rows, list):
            items.extend((key, row) for row in rows if isinstance(row, dict))
    windows = payload.get("windowSections") or {}
    if isinstance(windows, dict):
        for window, rows in windows.items():
            if isinstance(rows, list):
                items.extend((f"windowSections.{window}", row) for row in rows if isinstance(row, dict))
    return items


def validate_home_payload_contract(payload: dict[str, Any]) -> dict[str, Any]:
    """Validate the frontend v2 JSON shape consumed by assets/app.js."""
    risks: list[str] = []
    warnings: list[str] = []

    for key in REQUIRED_HOME_KEYS:
        if key not in payload:
            risks.append(f"home.json missing required frontend key: {key}")

    if payload.get("version") != 2:
        risks.append("home.json must use frontend contract version=2")

    lead = payload.get("lead")
    if not isinstance(lead, dict):
        warnings.append("home.json has no fresh editorial lead; the homepage should render its intentional short-window empty state")
    else:
        for key in ("headline", "sourceUrl", "marketId", "probability", "deltaPoints", "window"):
            if lead.get(key) in (None, ""):
                risks.append(f"lead missing frontend field required by renderers: {key}")
        if lead.get("sourceUrl") and not _valid_source_url(lead.get("sourceUrl"), lead.get("sourceKey")):
            risks.append("lead sourceUrl is not a valid official market URL for its source")
        if str(lead.get("window") or "").lower() not in {"1h", "6h", "24h"}:
            risks.append("lead must come from the 1h, 6h, or 24h window")

    for key in ("breaking", "trending", "assetPredictions", "certainNews", "newMarkets", "signals"):
        if key in payload and not isinstance(payload.get(key), list):
            risks.append(f"home.json {key} must be a list")

    sections = payload.get("windowSections")
    if not isinstance(sections, dict):
        risks.append("home.json windowSections must be an object keyed by official windows")
    else:
        missing = [window for window in OFFICIAL_WINDOWS if window not in sections]
        if missing:
            risks.append(f"home.json windowSections missing official windows: {', '.join(missing)}")
        extra = [window for window in sections if window not in OFFICIAL_WINDOWS]
        if extra:
            risks.append(f"home.json windowSections contains non-owner windows: {', '.join(extra)}")
        for window, rows in sections.items():
            if not isinstance(rows, list):
                risks.append(f"home.json windowSections.{window} must be a list")

    missing_source = 0
    item_count = 0
    for surface, item in _surface_items(payload):
        item_count += 1
        if not item.get("headline") and not item.get("question"):
            risks.append(f"{surface} item missing headline/question")
        if surface != "assetPredictions" and item.get("marketId") in (None, ""):
            risks.append(f"{surface} item missing marketId")
        source_url = item.get("sourceUrl") or item.get("url")
        if source_url and not _valid_source_url(source_url, item.get("sourceKey")):
            missing_source += 1
        elif surface in {"lead", "breaking", "trending", "assetPredictions", "certainNews", "newMarkets", "signals"} and not source_url:
            missing_source += 1
    if missing_source:
        risks.append(f"Frontend contract found public items with missing/invalid sourceUrl: {missing_source}")
    certain = payload.get("certainNews") or []
    recent = payload.get("newMarkets") or []
    if isinstance(certain, list) and len(certain) > 3:
        risks.append("certainNews exceeds its three-item homepage cap")
    if isinstance(recent, list) and len(recent) > 3:
        risks.append("newMarkets exceeds its three-item homepage cap")
    if item_count == 0:
        warnings.append("home.json has no public surface items; static shell may render empty state")

    return {"risks": risks, "warnings": warnings, "items_checked": item_count}


def validate_api_artifacts(base: Path, *, strict: bool = False) -> dict[str, Any]:
    risks: list[str] = []
    warnings: list[str] = []
    checked: dict[str, int] = {}
    for rel, root_key in API_FILE_CONTRACTS.items():
        path = base / rel
        if not path.exists():
            if strict:
                risks.append(f"Missing API artifact required by frontend/API contract: {rel}")
            continue
        payload = _load_json(path, risks)
        if not isinstance(payload, dict):
            continue
        rows = payload.get(root_key)
        if not isinstance(rows, list):
            risks.append(f"{rel} must contain list key `{root_key}`")
            continue
        checked[rel] = len(rows)
    return {"risks": risks, "warnings": warnings, "api_rows": checked}


def validate_static_shell(repo_root: Path) -> dict[str, Any]:
    risks: list[str] = []
    warnings: list[str] = []
    index = repo_root / "index.html"
    if not index.exists():
        warnings.append(f"Static shell not found, skipped DOM mount checks: {index}")
        return {"risks": risks, "warnings": warnings, "dom_ids": []}

    parser = _HTMLContractParser()
    try:
        parser.feed(index.read_text(encoding="utf-8", errors="ignore"))
    except Exception as exc:
        risks.append(f"Could not parse static shell index.html: {exc}")
        return {"risks": risks, "warnings": warnings, "dom_ids": []}

    for element_id in CRITICAL_DOM_IDS:
        if element_id not in parser.ids:
            risks.append(f"index.html missing critical PMN app mount id: #{element_id}")
    for element_id in OPTIONAL_DOM_IDS:
        if element_id not in parser.ids:
            warnings.append(f"index.html missing optional PMN app control id: #{element_id}")

    app_js_seen = False
    for src in parser.scripts:
        clean = _strip_query(src)
        if clean.endswith("assets/app.js"):
            app_js_seen = True
        if _is_external(clean):
            continue
        if not (repo_root / clean.lstrip("/")).exists():
            risks.append(f"index.html references missing script asset: {src}")
    if not app_js_seen:
        risks.append("index.html does not load assets/app.js; PMN frontend data flow will not hydrate")

    for href in parser.stylesheets:
        clean = _strip_query(href)
        if _is_external(clean):
            continue
        if not (repo_root / clean.lstrip("/")).exists():
            risks.append(f"index.html references missing stylesheet asset: {href}")

    app_js = repo_root / "assets" / "app.js"
    if app_js.exists():
        text = app_js.read_text(encoding="utf-8", errors="ignore")
        if "out/current/frontend/v2/home.json" not in text:
            risks.append("assets/app.js no longer fetches the atomic current edition")
        if "data.json" not in text:
            warnings.append("assets/app.js no longer has data.json fallback")
        for window in OFFICIAL_WINDOWS:
            if window not in text:
                risks.append(f"assets/app.js missing official window label: {window}")
    else:
        risks.append("Missing frontend runtime asset: assets/app.js")

    return {"risks": risks, "warnings": warnings, "dom_ids": sorted(parser.ids)}


def validate_frontend_contract(
    out_dir: str | Path | None = None,
    repo_root: str | Path | None = None,
) -> dict[str, Any]:
    """Run all static frontend contract checks and return a compact report."""
    base = Path(out_dir) if out_dir is not None else get_out_dir()
    repo = Path(repo_root) if repo_root is not None else _repo_root_for_out_dir(base)
    risks: list[str] = []
    warnings: list[str] = []
    detail: dict[str, Any] = {}

    home_path = base / "frontend" / "v2" / "home.json"
    home_payload: dict[str, Any] = {}
    if not home_path.exists():
        risks.append(f"Missing frontend v2 payload: {home_path}")
    else:
        loaded = _load_json(home_path, risks)
        if isinstance(loaded, dict):
            home_payload = loaded
            if base.name == "out" or loaded.get("version") == 2:
                home_report = validate_home_payload_contract(home_payload)
                risks.extend(home_report["risks"])
                warnings.extend(home_report["warnings"])
                detail["home_items_checked"] = home_report["items_checked"]
            else:
                detail["home_items_checked"] = len(_surface_items(home_payload))
        else:
            risks.append("frontend/v2/home.json must decode to a JSON object")

    api_report = validate_api_artifacts(base, strict=base.name == "out")
    risks.extend(api_report["risks"])
    warnings.extend(api_report["warnings"])
    detail["api_rows"] = api_report["api_rows"]

    static_report = validate_static_shell(repo)
    risks.extend(static_report["risks"])
    warnings.extend(static_report["warnings"])
    detail["static_dom_ids_checked"] = len(static_report.get("dom_ids") or [])

    return {
        "status": "pass" if not risks else "fail",
        "safe_for_frontend_change": not risks,
        "risks": risks,
        "warnings": warnings,
        **detail,
    }
