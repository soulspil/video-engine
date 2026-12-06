#!/usr/bin/env python3
"""Render clean, watermark-free 1280x720 (2x DPR) infographics via Playwright using 4 fixed templates.

All text and card elements are constrained inside a centered 720x720 safe zone so neither
Toutiao 3-image covers nor YouTube 1:1 feed previews clip any typography.
"""

from __future__ import annotations

import argparse
import html
import json
import re
import sys
from pathlib import Path
from typing import Any

from playwright.sync_api import sync_playwright

TEMPLATES = ("CompareCard", "FlowSteps", "MythVsFact", "ChecklistCard")
THEMES = ("light", "dark")
FONT_STACK = "'PingFang SC', 'Hiragino Sans GB', 'Microsoft YaHei', sans-serif"

URL_CHECK_RE = re.compile(r"(?:https?://|www\.)", re.IGNORECASE)


def _esc(val: Any) -> str:
    return html.escape(str(val or "").strip())


def _walk_strings(obj: Any) -> list[str]:
    if isinstance(obj, str):
        return [obj]
    if isinstance(obj, list):
        out: list[str] = []
        for item in obj:
            out.extend(_walk_strings(item))
        return out
    if isinstance(obj, dict):
        out = []
        for v in obj.values():
            out.extend(_walk_strings(v))
        return out
    return []


def _theme_vars(theme: str) -> dict[str, str]:
    if theme == "dark":
        return {
            "bg": "#0F172A",
            "grid": "rgba(148, 163, 184, 0.08)",
            "panel": "#1E293B",
            "panel_alt": "#162235",
            "border": "rgba(148, 163, 184, 0.22)",
            "text": "#F8FAFC",
            "muted": "#CBD5E1",
            "accent": "#38BDF8",
            "accent_bg": "rgba(56, 189, 248, 0.14)",
            "good": "#34D399",
            "good_bg": "rgba(52, 211, 153, 0.14)",
            "bad": "#FB7185",
            "bad_bg": "rgba(251, 113, 133, 0.14)",
            "warn": "#FBBF24",
            "warn_bg": "rgba(251, 191, 36, 0.14)",
        }
    return {
        "bg": "#F6F5F0",
        "grid": "rgba(15, 23, 42, 0.045)",
        "panel": "#FFFFFF",
        "panel_alt": "#F1EFE9",
        "border": "rgba(15, 23, 42, 0.12)",
        "text": "#111827",
        "muted": "#4B5563",
        "accent": "#0369A1",
        "accent_bg": "#E0F2FE",
        "good": "#047857",
        "good_bg": "#D1FAE5",
        "bad": "#BE123C",
        "bad_bg": "#FFE4E6",
        "warn": "#B45309",
        "warn_bg": "#FEF3C7",
    }


def _render_compare_card(data: dict[str, Any]) -> str:
    left = data.get("left") or {}
    right = data.get("right") or {}
    left_pts = (left.get("points") or [])[:4]
    right_pts = (right.get("points") or [])[:4]

    def _side_html(side: dict[str, Any], pts: list[Any], cls: str, default_badge: str) -> str:
        badge = _esc(side.get("badge") or default_badge)
        heading = _esc(side.get("heading") or "")
        items = "".join(f"<li>{_esc(p)}</li>" for p in pts)
        return (
            f'<div class="compare-col {cls}">'
            f'  <div class="col-badge">{badge}</div>'
            f'  <div class="col-heading">{heading}</div>'
            f'  <ul class="col-list">{items}</ul>'
            f"</div>"
        )

    return (
        '<div class="compare-grid">'
        + _side_html(left, left_pts, "col-left", "常见误区 / 方案 A")
        + _side_html(right, right_pts, "col-right", "推荐做法 / 方案 B")
        + "</div>"
    )


def _render_flow_steps(data: dict[str, Any]) -> str:
    steps = (data.get("steps") or [])[:4]
    cards = []
    for idx, step in enumerate(steps, 1):
        if isinstance(step, str):
            num = f"0{idx}"
            heading = step
            desc = ""
        else:
            num = _esc(step.get("num") or f"0{idx}")
            heading = _esc(step.get("heading") or "")
            desc = _esc(step.get("desc") or "")
        cards.append(
            f'<div class="flow-step">'
            f'  <div class="step-num">{num}</div>'
            f'  <div class="step-body">'
            f'    <div class="step-heading">{heading}</div>'
            + (f'    <div class="step-desc">{desc}</div>' if desc else "")
            + "  </div>"
            f"</div>"
        )
    return '<div class="flow-list">' + "".join(cards) + "</div>"


def _render_myth_vs_fact(data: dict[str, Any]) -> str:
    pairs = (data.get("pairs") or [])[:3]
    rows = []
    for pair in pairs:
        myth = _esc((pair or {}).get("myth") or "")
        fact = _esc((pair or {}).get("fact") or "")
        rows.append(
            '<div class="mf-row">'
            '  <div class="mf-box mf-myth">'
            '    <span class="mf-tag tag-bad">误区</span>'
            f'    <div class="mf-text">{myth}</div>'
            "  </div>"
            '  <div class="mf-arrow">➔</div>'
            '  <div class="mf-box mf-fact">'
            '    <span class="mf-tag tag-good">真相</span>'
            f'    <div class="mf-text">{fact}</div>'
            "  </div>"
            "</div>"
        )
    return '<div class="mf-list">' + "".join(rows) + "</div>"


def _render_checklist_card(data: dict[str, Any]) -> str:
    items = (data.get("items") or [])[:4]
    tip = _esc(data.get("tip") or "")
    rows = []
    for idx, item in enumerate(items, 1):
        if isinstance(item, str):
            tag = f"要点 {idx}"
            text = _esc(item)
        else:
            tag = _esc(item.get("tag") or f"要点 {idx}")
            text = _esc(item.get("text") or "")
        rows.append(
            '<div class="ck-item">'
            '  <div class="ck-check">✓</div>'
            '  <div class="ck-content">'
            f'    <span class="ck-tag">{tag}</span>'
            f'    <div class="ck-text">{text}</div>'
            "  </div>"
            "</div>"
        )
    tip_html = f'<div class="ck-tip"><strong>避坑提示：</strong>{tip}</div>' if tip else ""
    return '<div class="ck-list">' + "".join(rows) + "</div>" + tip_html


def build_html(template: str, data: dict[str, Any], theme: str) -> str:
    if template not in TEMPLATES:
        raise ValueError(f"Unsupported template '{template}'. Must be one of: {', '.join(TEMPLATES)}")
    if theme not in THEMES:
        raise ValueError(f"Unsupported theme '{theme}'. Must be one of: {', '.join(THEMES)}")

    for text_val in _walk_strings(data):
        if URL_CHECK_RE.search(text_val):
            raise ValueError(f"Infographic text must not contain URLs: '{text_val}'")

    c = _theme_vars(theme)
    title = _esc(data.get("title") or "核心要点拆解")
    subtitle = _esc(data.get("subtitle") or "")

    if template == "CompareCard":
        body_html = _render_compare_card(data)
    elif template == "FlowSteps":
        body_html = _render_flow_steps(data)
    elif template == "MythVsFact":
        body_html = _render_myth_vs_fact(data)
    else:
        body_html = _render_checklist_card(data)

    subtitle_html = f'<div class="subtitle">{subtitle}</div>' if subtitle else ""

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<style>
  * {{
    box-sizing: border-box;
    margin: 0;
    padding: 0;
  }}
  html, body {{
    width: 1280px;
    height: 720px;
    overflow: hidden;
    font-family: {FONT_STACK};
    background-color: {c["bg"]};
    background-image:
      linear-gradient({c["grid"]} 1px, transparent 1px),
      linear-gradient(90deg, {c["grid"]} 1px, transparent 1px);
    background-size: 32px 32px;
    color: {c["text"]};
    display: flex;
    align-items: center;
    justify-content: center;
    -webkit-font-smoothing: antialiased;
  }}
  /* Centered 720x720 safe zone (padded to 672x672 so 1:1 center crops never touch text) */
  .safe-zone {{
    width: 672px;
    height: 672px;
    display: flex;
    flex-direction: column;
    justify-content: center;
    gap: 20px;
  }}
  .header {{
    border-left: 7px solid {c["accent"]};
    padding-left: 18px;
  }}
  .title {{
    font-size: 34px;
    font-weight: 800;
    line-height: 1.24;
    letter-spacing: -0.01em;
    color: {c["text"]};
  }}
  .subtitle {{
    margin-top: 8px;
    font-size: 19px;
    font-weight: 500;
    line-height: 1.4;
    color: {c["muted"]};
  }}

  /* CompareCard */
  .compare-grid {{
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 18px;
  }}
  .compare-col {{
    background: {c["panel"]};
    border: 2px solid {c["border"]};
    border-radius: 18px;
    padding: 22px 20px;
    display: flex;
    flex-direction: column;
    gap: 12px;
  }}
  .col-left {{
    border-top: 6px solid {c["bad"]};
  }}
  .col-right {{
    border-top: 6px solid {c["good"]};
  }}
  .col-badge {{
    align-self: flex-start;
    font-size: 14px;
    font-weight: 700;
    padding: 4px 12px;
    border-radius: 999px;
  }}
  .col-left .col-badge {{
    background: {c["bad_bg"]};
    color: {c["bad"]};
  }}
  .col-right .col-badge {{
    background: {c["good_bg"]};
    color: {c["good"]};
  }}
  .col-heading {{
    font-size: 24px;
    font-weight: 800;
    line-height: 1.3;
  }}
  .col-list {{
    list-style: none;
    display: flex;
    flex-direction: column;
    gap: 12px;
    margin-top: 4px;
  }}
  .col-list li {{
    font-size: 18px;
    font-weight: 500;
    line-height: 1.45;
    color: {c["muted"]};
    padding-left: 16px;
    position: relative;
  }}
  .col-list li::before {{
    content: "•";
    position: absolute;
    left: 0;
    font-weight: 800;
    color: {c["accent"]};
  }}

  /* FlowSteps */
  .flow-list {{
    display: flex;
    flex-direction: column;
    gap: 14px;
  }}
  .flow-step {{
    background: {c["panel"]};
    border: 2px solid {c["border"]};
    border-radius: 16px;
    padding: 16px 20px;
    display: flex;
    align-items: center;
    gap: 18px;
  }}
  .step-num {{
    min-width: 54px;
    height: 54px;
    border-radius: 14px;
    background: {c["accent_bg"]};
    color: {c["accent"]};
    font-size: 24px;
    font-weight: 800;
    display: flex;
    align-items: center;
    justify-content: center;
  }}
  .step-heading {{
    font-size: 22px;
    font-weight: 800;
    line-height: 1.3;
  }}
  .step-desc {{
    margin-top: 4px;
    font-size: 17px;
    line-height: 1.45;
    color: {c["muted"]};
  }}

  /* MythVsFact */
  .mf-list {{
    display: flex;
    flex-direction: column;
    gap: 14px;
  }}
  .mf-row {{
    display: grid;
    grid-template-columns: 1fr 28px 1fr;
    align-items: stretch;
    gap: 8px;
  }}
  .mf-box {{
    background: {c["panel"]};
    border: 2px solid {c["border"]};
    border-radius: 16px;
    padding: 15px 16px;
    display: flex;
    flex-direction: column;
    gap: 8px;
  }}
  .mf-myth {{
    border-left: 5px solid {c["bad"]};
  }}
  .mf-fact {{
    border-left: 5px solid {c["good"]};
  }}
  .mf-tag {{
    align-self: flex-start;
    font-size: 13px;
    font-weight: 800;
    padding: 3px 10px;
    border-radius: 999px;
  }}
  .tag-bad {{
    background: {c["bad_bg"]};
    color: {c["bad"]};
  }}
  .tag-good {{
    background: {c["good_bg"]};
    color: {c["good"]};
  }}
  .mf-text {{
    font-size: 18px;
    font-weight: 600;
    line-height: 1.42;
  }}
  .mf-arrow {{
    display: flex;
    align-items: center;
    justify-content: center;
    font-size: 20px;
    font-weight: 800;
    color: {c["accent"]};
  }}

  /* ChecklistCard */
  .ck-list {{
    display: flex;
    flex-direction: column;
    gap: 12px;
  }}
  .ck-item {{
    background: {c["panel"]};
    border: 2px solid {c["border"]};
    border-radius: 16px;
    padding: 14px 18px;
    display: flex;
    align-items: flex-start;
    gap: 14px;
  }}
  .ck-check {{
    min-width: 34px;
    height: 34px;
    border-radius: 10px;
    background: {c["good_bg"]};
    color: {c["good"]};
    font-size: 20px;
    font-weight: 800;
    display: flex;
    align-items: center;
    justify-content: center;
    margin-top: 2px;
  }}
  .ck-tag {{
    display: inline-block;
    font-size: 14px;
    font-weight: 800;
    color: {c["accent"]};
    margin-bottom: 3px;
  }}
  .ck-text {{
    font-size: 18px;
    font-weight: 600;
    line-height: 1.42;
  }}
  .ck-tip {{
    background: {c["warn_bg"]};
    color: {c["warn"]};
    border: 2px solid {c["border"]};
    border-radius: 14px;
    padding: 12px 16px;
    font-size: 17px;
    line-height: 1.42;
    font-weight: 600;
  }}
</style>
</head>
<body>
  <div class="safe-zone">
    <div class="header">
      <div class="title">{title}</div>
      {subtitle_html}
    </div>
    {body_html}
  </div>
</body>
</html>
"""


def render_infographic(
    template: str,
    data: dict[str, Any],
    out_path: Path,
    theme: str = "light",
    dpr: int = 2,
) -> Path:
    html_str = build_html(template=template, data=data, theme=theme)
    out_path = out_path.resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            page = browser.new_page(
                viewport={"width": 1280, "height": 720},
                device_scale_factor=dpr,
            )
            page.set_content(html_str, wait_until="load")
            page.screenshot(path=str(out_path), type="png")
        finally:
            browser.close()
    return out_path


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Render 1280x720 (2x DPR) watermark-free infographic PNG using 4 fixed templates."
    )
    parser.add_argument("--template", required=True, choices=TEMPLATES, help="Fixed infographic template name")
    parser.add_argument("--data", help="JSON string payload for the template")
    parser.add_argument("--json-file", type=Path, help="Path to JSON file payload for the template")
    parser.add_argument("--theme", choices=THEMES, default="light", help="Color theme (light or dark)")
    parser.add_argument("--dpr", type=int, default=2, choices=(1, 2), help="Device pixel ratio (default: 2)")
    parser.add_argument("--out", required=True, type=Path, help="Output PNG path")
    args = parser.parse_args()

    if not args.data and not args.json_file:
        print("[ERROR] Must provide either --data or --json-file", file=sys.stderr)
        return 1

    raw_json = args.json_file.read_text(encoding="utf-8") if args.json_file else args.data
    try:
        payload = json.loads(raw_json)
    except json.JSONDecodeError as exc:
        print(f"[ERROR] Invalid JSON payload: {exc}", file=sys.stderr)
        return 1

    out = render_infographic(
        template=args.template,
        data=payload,
        out_path=args.out,
        theme=args.theme,
        dpr=args.dpr,
    )
    print(f"Rendered infographic ({args.template}, {args.theme}, {args.dpr}x): {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
