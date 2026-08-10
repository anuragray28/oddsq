"""Deterministic HTML/SVG card renderer for social posts.

PNG rendering is optional (requires PIL/cairosvg).
HTML/SVG output is always available.
"""

import os
from pathlib import Path
from typing import Any

from ..publish.atomic import write_atomic


def _cards_dir() -> Path:
    env = os.environ.get("PMN_CARDS_DIR", "")
    if env:
        return Path(env)
    return Path(__file__).resolve().parent.parent.parent / "out" / "social" / "cards"


_CARD_HTML_TEMPLATE = """<!DOCTYPE html>
<html>
<head>
<meta charset="UTF-8">
<style>
body {{ margin: 0; background: #0a0a0a; font-family: 'SF Mono', Monaco, 'Courier New', monospace; }}
.card {{
  width: 1200px; height: 675px;
  background: #0a0a0a;
  color: #e0e0e0;
  padding: 48px 64px;
  box-sizing: border-box;
  display: flex; flex-direction: column; justify-content: space-between;
  border: 2px solid #333;
}}
.brand {{ font-size: 14px; color: #888; text-transform: uppercase; letter-spacing: 2px; }}
.headline {{ font-size: 52px; font-weight: 700; line-height: 1.15; margin: 24px 0; color: #fff; }}
.meta {{ font-size: 22px; color: #aaa; }}
.prob {{ font-size: 64px; font-weight: 700; color: {prob_color}; }}
.delta {{ font-size: 28px; color: {delta_color}; }}
.footer {{ font-size: 14px; color: #666; border-top: 1px solid #333; padding-top: 16px; }}
</style>
</head>
<body>
<div class="card">
  <div>
    <div class="brand">PMN Signal</div>
    <div class="headline">{headline}</div>
    <div class="meta">{question}</div>
  </div>
  <div>
    <div class="prob">{probability_display}</div>
    <div class="delta">{delta_display}</div>
  </div>
  <div class="footer">{caveat} | PMN</div>
</div>
</body>
</html>
"""


def render_card_html(spec: dict[str, Any]) -> str:
    """Render a visual spec into an HTML card string."""
    headline = spec.get("headline", "PMN Signal")
    question = spec.get("subject", "")
    chart = spec.get("chart", {})
    prob = chart.get("current_probability")
    delta = chart.get("delta_points") or 0

    prob_display = f"{prob:.0f}%" if prob is not None else "N/A"
    delta_display = f"+{delta:.0f}pts" if delta > 0 else f"{delta:.0f}pts" if delta < 0 else ""

    prob_color = "#4ade80" if (delta > 0) else "#f87171" if (delta < 0) else "#e0e0e0"
    delta_color = prob_color

    caveat = "Market-implied probability is not certainty"

    return _CARD_HTML_TEMPLATE.format(
        headline=_esc(headline),
        question=_esc(question),
        probability_display=prob_display,
        delta_display=delta_display,
        prob_color=prob_color,
        delta_color=delta_color,
        caveat=caveat,
    )


def render_card_svg(spec: dict[str, Any]) -> str:
    """Render a visual spec into an SVG card string."""
    headline = spec.get("headline", "PMN Signal")
    chart = spec.get("chart", {})
    prob = chart.get("current_probability")
    delta = chart.get("delta_points") or 0
    social_score = spec.get("social_score")

    prob_display = f"{prob:.0f}%" if prob is not None else "N/A"
    delta_display = f"+{delta:.0f}pts" if delta > 0 else f"{delta:.0f}pts" if delta < 0 else ""
    color = "#4ade80" if delta > 0 else "#f87171" if delta < 0 else "#e0e0e0"
    score_badge = f"""<text x="1100" y="60" fill="#fbbf24" font-size="14" font-family="monospace" text-anchor="end">SOCIAL SCORE {social_score:.0f}</text>""" if social_score else ""

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="675" viewBox="0 0 1200 675">
  <rect width="1200" height="675" fill="#0a0a0a" stroke="#333" stroke-width="2"/>
  <text x="64" y="60" fill="#888" font-size="14" font-family="monospace" letter-spacing="2">PMN SIGNAL</text>
  {score_badge}
  <text x="64" y="160" fill="#ffffff" font-size="52" font-weight="bold" font-family="system-ui">{_esc(headline)}</text>
  <text x="64" y="480" fill="{color}" font-size="64" font-weight="bold" font-family="system-ui">{prob_display}</text>
  <text x="64" y="540" fill="{color}" font-size="28" font-family="system-ui">{delta_display}</text>
  <text x="64" y="640" fill="#666" font-size="14" font-family="monospace">Market-implied probability is not certainty | PMN</text>
</svg>"""


def save_card(
    post_id: str,
    spec: dict[str, Any],
    out_dir: Path | None = None,
) -> dict[str, Path]:
    """Save HTML and SVG cards to disk. Optionally render PNG if libraries available."""
    dest = Path(out_dir) if out_dir else _cards_dir()
    dest.mkdir(parents=True, exist_ok=True)

    html = render_card_html(spec)
    svg = render_card_svg(spec)

    html_path = dest / f"{post_id}.html"
    svg_path = dest / f"{post_id}.svg"

    write_atomic(html_path, html)
    write_atomic(svg_path, svg)

    result = {"html": html_path, "svg": svg_path}

    # Optional PNG via cairosvg or PIL
    try:
        import cairosvg
        png_path = dest / f"{post_id}.png"
        cairosvg.svg2png(bytestring=svg.encode("utf-8"), write_to=str(png_path))
        result["png"] = png_path
    except Exception:
        pass

    return result


def _esc(text: str) -> str:
    """Minimal XML/HTML escape."""
    return (text or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")
