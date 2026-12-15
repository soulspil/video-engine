#!/usr/bin/env python3
"""Render clean, watermark-free 1200x840 (2x DPR) infographics via Playwright using 6 fixed templates.

All text sits inside an elevated 920px editorial card shell (832px inner text width, fitting
inside an 840x840 1:1 center safe zone) for crisp mobile reading and zero thumbnail clipping.
"""

from __future__ import annotations

import argparse
import html
import json
import math
import re
import sys
from pathlib import Path
from typing import Any

from playwright.sync_api import sync_playwright

TEMPLATES = (
    "CompareCard",
    "FlowSteps",
    "MythVsFact",
    "ChecklistCard",
    "BarChartCard",
    "TrendChartCard",
)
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
            "bg": "#090F1C",
            "bg_grad": "linear-gradient(145deg, #090F1C 0%, #111B30 100%)",
            "shell": "#131D31",
            "shell_border": "rgba(148, 163, 184, 0.20)",
            "shell_shadow": "0 24px 56px rgba(0, 0, 0, 0.45)",
            "panel": "#1B2740",
            "panel_alt": "#152036",
            "border": "rgba(148, 163, 184, 0.22)",
            "text": "#F8FAFC",
            "muted": "#CBD5E1",
            "accent": "#38BDF8",
            "accent_bg": "rgba(56, 189, 248, 0.16)",
            "good": "#34D399",
            "good_bg": "rgba(52, 211, 153, 0.16)",
            "bad": "#FB7185",
            "bad_bg": "rgba(251, 113, 133, 0.16)",
            "warn": "#FBBF24",
            "warn_bg": "rgba(251, 191, 36, 0.16)",
        }
    return {
        "bg": "#EEF2F7",
        "bg_grad": "linear-gradient(145deg, #EDF2F7 0%, #E3EAF3 100%)",
        "shell": "#FFFFFF",
        "shell_border": "rgba(15, 23, 42, 0.08)",
        "shell_shadow": "0 20px 48px rgba(15, 23, 42, 0.08)",
        "panel": "#F8FAFC",
        "panel_alt": "#F1F5F9",
        "border": "rgba(15, 23, 42, 0.10)",
        "text": "#0F172A",
        "muted": "#475569",
        "accent": "#0284C7",
        "accent_bg": "#E0F2FE",
        "good": "#059669",
        "good_bg": "#D1FAE5",
        "bad": "#E11D48",
        "bad_bg": "#FFE4E6",
        "warn": "#D97706",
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


def _tone_color(c: dict[str, str], tone: str | None, default: str = "accent") -> tuple[str, str]:
    key = str(tone or default).strip().lower()
    mapping = {
        "accent": (c["accent"], c["accent_bg"]),
        "good": (c["good"], c["good_bg"]),
        "bad": (c["bad"], c["bad_bg"]),
        "warn": (c["warn"], c["warn_bg"]),
        "muted": (c["muted"], c["panel_alt"]),
    }
    return mapping.get(key, mapping[default])


def _fmt_num(val: float) -> str:
    if abs(val - round(val)) < 1e-6:
        return str(int(round(val)))
    return f"{val:.2f}".rstrip("0").rstrip(".")


def _nice_axis_max(raw_max: float) -> float:
    if raw_max <= 0:
        return 10.0
    exp = math.floor(math.log10(raw_max))
    base = 10 ** exp
    norm = raw_max / base
    for step in (1.0, 1.2, 1.5, 2.0, 2.5, 3.0, 4.0, 5.0, 6.0, 8.0, 10.0):
        if norm <= step + 1e-9:
            return step * base
    return 10.0 * base


def _render_bar_chart_card(data: dict[str, Any], c: dict[str, str]) -> str:
    items = (data.get("items") or [])[:6]
    unit = _esc(data.get("unit") or "")
    callout = _esc(data.get("callout") or "")
    baseline = data.get("baseline") or {}
    base_val = baseline.get("value") if isinstance(baseline, dict) else None
    base_label = _esc(baseline.get("label") or "") if isinstance(baseline, dict) else ""

    numeric_vals: list[float] = []
    for item in items:
        try:
            numeric_vals.append(max(0.0, float((item or {}).get("value", 0))))
        except (TypeError, ValueError):
            numeric_vals.append(0.0)
    if base_val is not None:
        try:
            numeric_vals.append(max(0.0, float(base_val)))
        except (TypeError, ValueError):
            base_val = None

    raw_max = max(numeric_vals) if numeric_vals else 10.0
    if data.get("maxValue") is not None:
        try:
            axis_max = max(float(data["maxValue"]), raw_max, 1e-6)
        except (TypeError, ValueError):
            axis_max = _nice_axis_max(raw_max)
    else:
        axis_max = _nice_axis_max(raw_max)

    base_pct = None
    if base_val is not None and axis_max > 0:
        base_pct = max(0.0, min(100.0, (float(base_val) / axis_max) * 100.0))

    rows_html: list[str] = []
    for idx, item in enumerate(items):
        obj = item or {}
        label = _esc(obj.get("label") or f"项目 {idx + 1}")
        val = numeric_vals[idx]
        disp = _esc(obj.get("displayValue") or (f"{_fmt_num(val)} {unit}".strip() if unit else _fmt_num(val)))
        tag = _esc(obj.get("tag") or "")
        fg, bg = _tone_color(c, obj.get("tone"), default="accent")
        pct = 0.0 if val <= 0 else max(2.5, min(100.0, (val / axis_max) * 100.0))
        tag_html = f'<span class="bar-tag" style="background:{bg};color:{fg};">{tag}</span>' if tag else ""
        base_line_html = (
            f'<div class="bar-baseline" style="left:{base_pct:.2f}%;"></div>'
            if base_pct is not None
            else ""
        )
        rows_html.append(
            '<div class="bar-row">'
            '  <div class="bar-head">'
            f'    <div class="bar-label-wrap"><span class="bar-label">{label}</span>{tag_html}</div>'
            f'    <span class="bar-value" style="color:{fg};">{disp}</span>'
            "  </div>"
            '  <div class="bar-track">'
            f'    <div class="bar-fill" style="width:{pct:.2f}%;background:{fg};"></div>'
            f'    {base_line_html}'
            "  </div>"
            "</div>"
        )

    legend_html = ""
    if base_pct is not None and base_label:
        base_num = _fmt_num(float(base_val))
        base_disp = f"{base_num} {unit}".strip() if unit else base_num
        legend_html = (
            '<div class="chart-legend-row">'
            f'  <span class="baseline-chip"><span class="baseline-swatch"></span>参考线：{base_label}（{base_disp}）</span>'
            + (f'<span class="unit-chip">单位：{unit}</span>' if unit else "")
            + "</div>"
        )
    elif unit:
        legend_html = f'<div class="chart-legend-row"><span class="unit-chip">单位：{unit}</span></div>'

    callout_html = f'<div class="chart-callout"><strong>数据结论：</strong>{callout}</div>' if callout else ""
    return '<div class="chart-panel">' + legend_html + '<div class="bar-list">' + "".join(rows_html) + "</div></div>" + callout_html


def _render_trend_chart_card(data: dict[str, Any], c: dict[str, str]) -> str:
    x_labels = [str(x or "") for x in (data.get("xLabels") or [])][:8]
    raw_series = (data.get("series") or [])[:3]
    y_unit = _esc(data.get("yUnit") or "")
    callout = _esc(data.get("callout") or "")

    n_pts = len(x_labels)
    if n_pts < 2 or not raw_series:
        return '<div class="chart-panel"><div class="chart-empty">趋势图至少需要 2 个横轴节点与 1 组数据</div></div>'

    parsed_series: list[dict[str, Any]] = []
    all_vals: list[float] = []
    default_tones = ["bad", "good", "accent"]
    for s_idx, s in enumerate(raw_series):
        sobj = s or {}
        vals: list[float] = []
        raw_vals = sobj.get("values") or []
        raw_disp = sobj.get("displayValues") or []
        for i in range(n_pts):
            try:
                v = float(raw_vals[i]) if i < len(raw_vals) else 0.0
            except (TypeError, ValueError):
                v = 0.0
            vals.append(v)
            all_vals.append(v)
        disp_vals = [
            str(raw_disp[i]) if i < len(raw_disp) and raw_disp[i] is not None else _fmt_num(vals[i])
            for i in range(n_pts)
        ]
        fg, bg = _tone_color(c, sobj.get("tone"), default=default_tones[s_idx % len(default_tones)])
        parsed_series.append(
            {
                "name": _esc(sobj.get("name") or f"曲线 {s_idx + 1}"),
                "fg": fg,
                "bg": bg,
                "vals": vals,
                "disp": disp_vals,
            }
        )

    y_min = 0.0
    min_v = min(all_vals) if all_vals else 0.0
    if min_v < 0:
        y_min = min_v
    raw_max = max(all_vals) if all_vals else 10.0
    y_max = _nice_axis_max(raw_max if raw_max > y_min else y_min + 10.0)
    if data.get("yMax") is not None:
        try:
            y_max = max(float(data["yMax"]), raw_max, y_min + 1e-6)
        except (TypeError, ValueError):
            pass

    svg_w = 628
    svg_h = 304 if callout else 356
    pad_l, pad_r, pad_t, pad_b = 64, 34, 42, 52
    plot_w = svg_w - pad_l - pad_r
    plot_h = svg_h - pad_t - pad_b

    def _x_at(i: int) -> float:
        return pad_l + (plot_w * i / max(1, n_pts - 1))

    def _y_at(v: float) -> float:
        span = max(1e-9, y_max - y_min)
        ratio = (v - y_min) / span
        return pad_t + plot_h * (1.0 - ratio)

    svg_parts: list[str] = []
    # Horizontal grid + 5 Y-ticks (4 intervals -> crisp integer ticks for 10/20/40/60/80/100)
    for tick_i in range(5):
        frac = tick_i / 4.0
        tick_val = y_min + (y_max - y_min) * frac
        yy = _y_at(tick_val)
        dash = ' stroke-dasharray="5,5"' if tick_i > 0 else ""
        stroke = c["border"]
        svg_parts.append(
            f'<line x1="{pad_l}" y1="{yy:.1f}" x2="{svg_w - pad_r}" y2="{yy:.1f}" '
            f'stroke="{stroke}" stroke-width="1.5"{dash} />'
        )
        svg_parts.append(
            f'<text x="{pad_l - 10}" y="{yy + 5:.1f}" text-anchor="end" '
            f'font-size="13" font-weight="600" fill="{c["muted"]}">{_esc(_fmt_num(tick_val))}</text>'
        )

    if y_unit:
        svg_parts.append(
            f'<text x="{pad_l - 10}" y="{pad_t - 18}" text-anchor="end" '
            f'font-size="13" font-weight="700" fill="{c["muted"]}">{y_unit}</text>'
        )

    # X-axis labels
    x_font = 12 if n_pts >= 6 else 13
    for i, xl in enumerate(x_labels):
        xx = _x_at(i)
        anchor = "start" if i == 0 else ("end" if i == n_pts - 1 else "middle")
        svg_parts.append(
            f'<text x="{xx:.1f}" y="{svg_h - 10}" text-anchor="{anchor}" '
            f'font-size="{x_font}" font-weight="700" fill="{c["muted"]}">{_esc(xl)}</text>'
        )

    # Area fill for primary series when single series
    if len(parsed_series) == 1:
        ps = parsed_series[0]
        pts_str = " ".join(f"{_x_at(i):.1f},{_y_at(ps['vals'][i]):.1f}" for i in range(n_pts))
        base_y = _y_at(y_min)
        area_pts = f"{_x_at(0):.1f},{base_y:.1f} {pts_str} {_x_at(n_pts - 1):.1f},{base_y:.1f}"
        svg_parts.append(f'<polygon points="{area_pts}" fill="{ps["fg"]}" fill-opacity="0.13" />')

    # Polylines and markers
    for ps in parsed_series:
        pts_str = " ".join(f"{_x_at(i):.1f},{_y_at(ps['vals'][i]):.1f}" for i in range(n_pts))
        svg_parts.append(
            f'<polyline fill="none" stroke="{ps["fg"]}" stroke-width="4" '
            f'stroke-linecap="round" stroke-linejoin="round" points="{pts_str}" />'
        )
        for i in range(n_pts):
            cx = _x_at(i)
            cy = _y_at(ps["vals"][i])
            svg_parts.append(
                f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="6" fill="{ps["fg"]}" '
                f'stroke="{c["panel"]}" stroke-width="2.5" />'
            )

    # Value labels with anti-collision vertical placement (highest point above, lower point below)
    for i in range(n_pts):
        ordered = sorted(range(len(parsed_series)), key=lambda s_idx: parsed_series[s_idx]["vals"][i], reverse=True)
        prev_ly: float | None = None
        for rank, s_idx in enumerate(ordered):
            ps = parsed_series[s_idx]
            cx = _x_at(i)
            cy = _y_at(ps["vals"][i])
            anchor = "start" if i == 0 else ("end" if i == n_pts - 1 else "middle")
            if rank == 0:
                ly = cy - 13
                if ly < 16:
                    ly = cy + 21
            else:
                ly = cy + 21
                if prev_ly is not None and ly - prev_ly < 18:
                    ly = prev_ly + 18
                max_ly = svg_h - 32
                if ly > max_ly:
                    ly = max_ly
            prev_ly = ly
            svg_parts.append(
                f'<text x="{cx:.1f}" y="{ly:.1f}" text-anchor="{anchor}" '
                f'font-size="13" font-weight="800" fill="{ps["fg"]}">{_esc(ps["disp"][i])}</text>'
            )

    legend_items = "".join(
        f'<span class="series-pill"><span class="series-dot" style="background:{ps["fg"]};"></span>{ps["name"]}</span>'
        for ps in parsed_series
    )
    legend_html = (
        '<div class="chart-legend-row">'
        f'  <div class="series-legend">{legend_items}</div>'
        + (f'  <span class="unit-chip">纵轴：{y_unit}</span>' if y_unit else "")
        + "</div>"
    )
    svg_html = f'<svg class="trend-svg" viewBox="0 0 {svg_w} {svg_h}" width="{svg_w}" height="{svg_h}">{"".join(svg_parts)}</svg>'
    callout_html = f'<div class="chart-callout"><strong>趋势结论：</strong>{callout}</div>' if callout else ""
    return '<div class="chart-panel">' + legend_html + svg_html + "</div>" + callout_html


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
    elif template == "ChecklistCard":
        body_html = _render_checklist_card(data)
    elif template == "BarChartCard":
        body_html = _render_bar_chart_card(data, c)
    else:
        body_html = _render_trend_chart_card(data, c)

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
    width: 1200px;
    height: 840px;
    overflow: hidden;
    font-family: {FONT_STACK};
    background-color: {c["bg"]};
    background-image: {c["bg_grad"]};
    color: {c["text"]};
    display: flex;
    align-items: center;
    justify-content: center;
    -webkit-font-smoothing: antialiased;
  }}
  /* Elevated 920px editorial card shell: 832px inner text fits 840x840 1:1 crop */
  .safe-zone {{
    width: 920px;
    max-height: 760px;
    background: {c["shell"]};
    border: 1.5px solid {c["shell_border"]};
    border-radius: 26px;
    box-shadow: {c["shell_shadow"]};
    padding: 40px 46px;
    display: flex;
    flex-direction: column;
    justify-content: center;
    gap: 24px;
  }}
  .header {{
    border-left: 7px solid {c["accent"]};
    padding-left: 18px;
  }}
  .title {{
    font-size: 36px;
    font-weight: 800;
    line-height: 1.24;
    letter-spacing: -0.01em;
    color: {c["text"]};
  }}
  .subtitle {{
    margin-top: 8px;
    font-size: 20px;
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

  /* BarChartCard & TrendChartCard */
  .chart-panel {{
    background: {c["panel"]};
    border: 2px solid {c["border"]};
    border-radius: 18px;
    padding: 18px 20px;
    display: flex;
    flex-direction: column;
    gap: 14px;
  }}
  .chart-legend-row {{
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    flex-wrap: wrap;
  }}
  .unit-chip, .baseline-chip, .series-pill {{
    display: inline-flex;
    align-items: center;
    gap: 7px;
    font-size: 14px;
    font-weight: 700;
    color: {c["muted"]};
    background: {c["panel_alt"]};
    border: 1px solid {c["border"]};
    border-radius: 999px;
    padding: 4px 12px;
  }}
  .baseline-swatch {{
    width: 14px;
    height: 0;
    border-top: 2px dashed {c["text"]};
  }}
  .series-legend {{
    display: flex;
    align-items: center;
    gap: 8px;
    flex-wrap: wrap;
  }}
  .series-dot {{
    width: 10px;
    height: 10px;
    border-radius: 50%;
    display: inline-block;
  }}
  .bar-list {{
    display: flex;
    flex-direction: column;
    gap: 13px;
  }}
  .bar-row {{
    display: flex;
    flex-direction: column;
    gap: 6px;
  }}
  .bar-head {{
    display: flex;
    align-items: baseline;
    justify-content: space-between;
    gap: 12px;
  }}
  .bar-label-wrap {{
    display: flex;
    align-items: center;
    gap: 8px;
    min-width: 0;
  }}
  .bar-label {{
    font-size: 18px;
    font-weight: 700;
    color: {c["text"]};
    line-height: 1.3;
  }}
  .bar-tag {{
    font-size: 12px;
    font-weight: 800;
    padding: 2px 8px;
    border-radius: 999px;
    white-space: nowrap;
  }}
  .bar-value {{
    font-size: 18px;
    font-weight: 800;
    font-variant-numeric: tabular-nums;
    white-space: nowrap;
  }}
  .bar-track {{
    position: relative;
    width: 100%;
    height: 20px;
    background: {c["panel_alt"]};
    border: 1px solid {c["border"]};
    border-radius: 999px;
    overflow: hidden;
  }}
  .bar-fill {{
    height: 100%;
    border-radius: 999px;
  }}
  .bar-baseline {{
    position: absolute;
    top: 0;
    bottom: 0;
    width: 0;
    border-left: 2px dashed {c["text"]};
    opacity: 0.7;
  }}
  .trend-svg {{
    width: 100%;
    height: auto;
    display: block;
  }}
  .chart-callout {{
    background: {c["accent_bg"]};
    color: {c["text"]};
    border: 2px solid {c["border"]};
    border-radius: 14px;
    padding: 12px 16px;
    font-size: 17px;
    line-height: 1.42;
    font-weight: 600;
  }}
  .chart-callout strong {{
    color: {c["accent"]};
  }}
  .chart-empty {{
    font-size: 17px;
    color: {c["muted"]};
    text-align: center;
    padding: 40px 12px;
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
                viewport={"width": 1200, "height": 840},
                device_scale_factor=dpr,
            )
            page.set_content(html_str, wait_until="load")
            page.screenshot(path=str(out_path), type="png")
        finally:
            browser.close()
    return out_path


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Render 1200x840 (2x DPR) watermark-free infographic PNG using 6 fixed templates."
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
