#!/usr/bin/env python3
"""Scan recent video episodes & upcoming teasers against static_bank/manifest.json.

Identifies visual asset coverage gaps (both `image_bank` and `broll_bank`) from recent
`video/YYYY-MM-DD/video-*.md` files—especially `下期埋钩待填` upcoming hooks—and emits a
structured `asset_plan.json` ready for offline batch generation on Google Colab Pro.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
from pathlib import Path
from typing import Any

MEDIAS_DIR = Path("/Users/caozhaorui/workspace/medias")
VIDEO_DIR = MEDIAS_DIR / "video"
VIDEO_ENGINE_DIR = MEDIAS_DIR / "video-engine"
STATIC_BANK_DIR = VIDEO_ENGINE_DIR / "public" / "assets" / "static_bank"
MANIFEST_PATH = STATIC_BANK_DIR / "manifest.json"
REJECTED_HISTORY_PATH = STATIC_BANK_DIR / "rejected_history.json"

GENERIC_TAGS = {
    "AI实用派",
    "AI技巧",
    "AI实用技巧",
    "效率工具",
    "办公避坑",
    "职场提效",
    "数码科普",
    "科技科普",
    "数码避坑",
    "生活技巧",
    "实用技巧",
    "提示词技巧",
    "科技观察哨",
    "手机技巧",
}

DARK_IMAGE_STYLE_SUFFIX = (
    "Photorealistic dark editorial studio photography (#12151C obsidian backdrop), concrete real-world "
    "hardware/life objects, hand-held action, mood lighting, or sleek matte-black carbon-fiber industrial humanoid robot "
    "(modern realistic engineering design, not cartoonish, no abstract glowing cubes; avoid front-facing crisp phone screens "
    "or dense settings/parameter UI — use shallow depth-of-field blurred screens only), subtle cool cyan (#38BDF8) and warm "
    "amber (#F59E0B) rim lighting, 50mm lens shallow depth of field, vertical 9:16 composition, clean dark "
    "negative space in top 22% and bottom 20% for titles and subtitles, strictly zero text, zero letters, "
    "zero numbers, zero garbled glyphs, zero pseudo-text, zero UI menus, zero logos, zero watermarks."
)

DARK_BROLL_STYLE_SUFFIX = (
    "Photorealistic dark-editorial cinematic macro footage (#12151C obsidian atmosphere) focusing on "
    "real-world physical tech hardware, hand-held gestures, unlock light glows, human/robotic interaction, or tangible studio props "
    "(avoid abstract floating glass cubes, front-facing crisp phone screens, or dense settings/parameter UI — shallow depth-of-field blurred screens only), "
    "subtle cool cyan (#38BDF8) and warm amber (#F59E0B) practical rim lighting, smooth continuous camera dolly-in or orbital pan, "
    "vertical 9:16 framing, high contrast, strictly zero text, zero letters, zero garbled glyphs, zero pseudo-text, zero UI menus, zero logos, zero watermarks."
)

# Diagnostic corrective prompt patches applied automatically on retry after audit rejection
FAILURE_REFINEMENTS: dict[str, tuple[str, str]] = {
    "too_bright": (
        "Strictly dark obsidian studio backdrop (#12151C), deep low-key shadows in top and bottom 25%, NO white paper, NO bright desk, NO daylight.",
        "white paper, bright table, daylight, bright background, overexposed, high-key lighting",
    ),
    "bright_top_safezone": (
        "Keep the top 25% of the frame deep charcoal-black shadow for white title legibility.",
        "bright top edge, white sky, overhead glare",
    ),
    "bright_bottom_safezone": (
        "Keep the bottom 25% of the frame deep charcoal-black shadow for white subtitle legibility.",
        "bright foreground, white paper at bottom, bright floor",
    ),
    "overexposed_or_white_bg": (
        "Low-key moody obsidian lighting with zero blown-out white highlights.",
        "overexposed, pure white background, bright glare",
    ),
    "too_dark": (
        "Brighter luminous electric-blue (#3B82F6) and warm-amber (#FFD60A) glowing 3D centerpiece occupying 45% of the center frame, strong rim light, never pitch black.",
        "pitch black, empty dark void, invisible subject, underexposed",
    ),
    "low_contrast_or_blank": (
        "High-contrast luminous 3D centerpiece with crisp glowing rim lights and rich surface reflections against dark obsidian backdrop.",
        "blank screen, empty gradient, featureless dark frame, flat low contrast",
    ),
    "too_blurry_or_empty": (
        "Razor-sharp macro focus on crisp metallic and glass geometric edges, detailed micro-circuit textures, unmistakable central focal object.",
        "blurry, out of focus, foggy mist, empty dark haze",
    ),
    "static_or_low_motion": (
        "Continuous dynamic camera orbit and forward dolly motion, fast-flowing glowing neon light ribbons and rising luminous energy particles across the full clip.",
        "static frame, frozen video, still image, motionless",
    ),
    "mostly_frozen": (
        "Sustained continuous motion from first frame to last frame with actively moving glowing light trails and rotating 3D tech elements.",
        "frozen frames, stalled motion, static background",
    ),
}


def parse_video_md(md_path: Path) -> dict[str, Any]:
    text = md_path.read_text(encoding="utf-8", errors="ignore")
    date_str = md_path.parent.name
    slot = md_path.stem.replace("video-", "")

    # Header line
    header = ""
    for line in text.splitlines():
        if line.startswith("# "):
            header = line[2:].strip()
            break

    # Main title
    main_title = ""
    m_title = re.search(r"\*\*主标题[^*]*\*\*[：:]\s*\n\s*(.+)", text)
    if m_title:
        main_title = m_title.group(1).strip().strip("`")

    # Upcoming hook (下期埋钩待填)
    next_hook = ""
    m_hook = re.search(r"\*\*下期埋钩待填\*\*[：:]\s*(.+)", text)
    if m_hook:
        val = m_hook.group(1).strip()
        val = re.sub(r"[（(]建议后续[^）)]*[）)]\s*$", "", val).strip()
        if val and not re.match(r"^(无|暂无|N/A|-|已完结|已承接)", val, re.IGNORECASE):
            next_hook = val

    # Tags from Douyin / YouTube / Bilibili lines
    raw_tags: list[str] = []
    for m in re.finditer(r"#([^\s#`]+)", text):
        raw_tags.append(m.group(1).strip())
    m_yt = re.search(r"\*\*YouTube[^*]*\*\*[：:]\s*\n\s*`([^`]+)`", text)
    if m_yt:
        raw_tags.extend(t.strip() for t in m_yt.group(1).split(",") if t.strip())

    # Deduplicate preserving order
    seen: set[str] = set()
    tags: list[str] = []
    for t in raw_tags:
        if t and t not in seen:
            seen.add(t)
            tags.append(t)

    specific_tags = [t for t in tags if t not in GENERIC_TAGS]

    return {
        "date": date_str,
        "slot": slot,
        "path": str(md_path),
        "header": header,
        "title": main_title or header,
        "next_hook": next_hook,
        "tags": tags,
        "specific_tags": specific_tags,
    }


BILINGUAL_SYNONYMS: dict[str, list[str]] = {
    "ai": ["ai", "大模型", "提示词", "翻译", "模型", "智能体", "token", "幻觉"],
    "chip": ["芯片", "gpu", "cpu", "算力", "处理器"],
    "network": ["wifi", "路由器", "5g", "网络", "网速", "信号", "流量", "宽带"],
    "battery": ["电池", "快充", "充电", "充电宝", "续航", "发烫", "发热"],
    "screen": ["屏幕", "oled", "高刷", "频闪", "pwm", "镜头", "摄像头", "拍照", "护眼"],
    "security": ["隐私", "打码", "马赛克", "无痕", "防骗", "偷拍", "密码", "删除"],
    "desk": ["办公", "合同", "写作", "键盘", "职场", "文档", "简历"],
}


def extract_hook_tags(hook: str) -> list[str]:
    """Derive self-matching tags from an upcoming hook text instead of reusing the prior episode's tags."""
    tags: list[str] = []
    seen: set[str] = set()
    lowered = hook.lower()
    for eng_key, zh_list in BILINGUAL_SYNONYMS.items():
        for zh in zh_list:
            if zh in lowered and zh not in seen:
                seen.add(zh)
                tags.append(zh)
        if any(w in lowered for w in zh_list) and eng_key not in seen:
            seen.add(eng_key)
            tags.append(eng_key)
    for tok in re.findall(r"[A-Za-z0-9][A-Za-z0-9.+-]{1,}", hook):
        if tok.lower() not in seen:
            seen.add(tok.lower())
            tags.append(tok)
    # Also include compact Chinese clause fragments so future scans always match the same hook
    clauses = [c.strip() for c in re.split(r"[，。？！?!、：:；;\s]+", hook) if len(c.strip()) >= 2]
    for clause in clauses:
        snippet = clause[:8]
        if snippet.lower() not in seen:
            seen.add(snippet.lower())
            tags.append(snippet)
    if not tags and hook.strip():
        tags.append(hook.strip()[:12])
    return tags[:5]


def match_bank_items(
    query_text: str,
    query_tags: list[str],
    bank_items: list[dict[str, Any]],
    source_episode: str | None = None,
) -> list[str]:
    haystack = (query_text + " " + " ".join(query_tags)).lower()
    expanded_tokens = set()
    for eng_key, zh_list in BILINGUAL_SYNONYMS.items():
        if any(w in haystack for w in zh_list):
            expanded_tokens.add(eng_key)
    matched_ids: list[str] = []
    norm_query = query_text.strip().lower()
    for item in bank_items:
        item_topic = str(item.get("topic", "")).strip().lower()
        item_src = str(item.get("source_episode", "")).strip()
        if norm_query and item_topic and item_topic == norm_query:
            matched_ids.append(str(item.get("id")))
            continue
        if source_episode and item_src and item_src == source_episode:
            matched_ids.append(str(item.get("id")))
            continue
        item_tags = [str(t).lower() for t in item.get("tags", []) if str(t).strip()]
        if any((t in haystack) or (t in expanded_tokens) for t in item_tags):
            matched_ids.append(str(item.get("id")))
    return matched_ids


def slugify_id(prefix: str, index: int, text: str) -> str:
    ascii_words = re.findall(r"[a-zA-Z0-9]+", text.lower())
    suffix = "_".join(ascii_words[:3]) if ascii_words else f"topic_{index:02d}"
    return f"{prefix}_{index:02d}_{suffix}"[:42]


def next_sequence_index(bank_items: list[dict[str, Any]], prefix: str) -> int:
    max_num = len(bank_items)
    pat = re.compile(rf"^{re.escape(prefix)}_(\d+)")
    for item in bank_items:
        m = pat.match(str(item.get("id", "")))
        if m:
            max_num = max(max_num, int(m.group(1)))
    return max_num + 1


def load_rejected_history() -> list[dict[str, Any]]:
    if not REJECTED_HISTORY_PATH.is_file():
        return []
    try:
        data = json.loads(REJECTED_HISTORY_PATH.read_text(encoding="utf-8"))
        return data.get("entries", []) if isinstance(data, dict) else []
    except Exception:
        return []


def find_rejection_record(
    history: list[dict[str, Any]],
    bank: str,
    topic: str,
    source_episode: str,
) -> dict[str, Any] | None:
    norm_topic = topic.strip().lower()
    for rec in history:
        if rec.get("bank") != bank:
            continue
        rec_topic = str(rec.get("topic", "")).strip().lower()
        rec_src = str(rec.get("source_episode", "")).strip()
        if norm_topic and rec_topic and rec_topic == norm_topic:
            return rec
        if source_episode and rec_src and rec_src == source_episode:
            return rec
    return None


def apply_diagnostic_refinement(base_prompt: str, rej_rec: dict[str, Any] | None) -> tuple[str, str, list[str]]:
    if not rej_rec:
        return base_prompt, "", []
    categories = list(rej_rec.get("all_categories") or [])
    pos_patches: list[str] = []
    neg_patches: list[str] = []
    applied: list[str] = []
    for cat in categories:
        if cat in FAILURE_REFINEMENTS:
            pos, neg = FAILURE_REFINEMENTS[cat]
            if pos not in pos_patches:
                pos_patches.append(pos)
            if neg not in neg_patches:
                neg_patches.append(neg)
            applied.append(cat)
    if not pos_patches:
        return base_prompt, "", []
    refined = f"{base_prompt} [AUTO-FIX FROM PRIOR AUDIT]: {' '.join(pos_patches)}"
    return refined, ", ".join(neg_patches), applied


def collect_recent_episodes(video_dir: Path, days: int | None) -> list[dict[str, Any]]:
    cutoff: dt.date | None = None
    if days is not None and days > 0:
        cutoff = dt.date.today() - dt.timedelta(days=days)

    episodes: list[dict[str, Any]] = []
    if not video_dir.is_dir():
        return episodes

    for day_dir in sorted(video_dir.iterdir()):
        if not day_dir.is_dir() or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day_dir.name):
            continue
        if cutoff is not None:
            try:
                d = dt.date.fromisoformat(day_dir.name)
                if d < cutoff:
                    continue
            except ValueError:
                continue
        for md_file in sorted(day_dir.glob("video-*.md")):
            episodes.append(parse_video_md(md_file))
    return episodes


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Scan recent video episodes & hooks for static_bank coverage gaps and emit asset_plan.json"
    )
    parser.add_argument("--days", type=int, default=30, help="Scan episodes from the last N days (0 = all)")
    parser.add_argument("--limit", type=int, default=12, help="Max planned assets to emit (default 12)")
    parser.add_argument(
        "--kind",
        choices=("image_bank", "broll_bank", "both"),
        default="both",
        help="Target asset bank(s) to plan for",
    )
    parser.add_argument(
        "--max-retries",
        type=int,
        default=3,
        help="Max failed audit attempts per topic before circuit-breaker skips it (0 = unlimited, default: 3)",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=VIDEO_ENGINE_DIR / "scripts" / "asset_plan.json",
        help="Output asset plan JSON path",
    )
    args = parser.parse_args()

    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    image_bank = manifest.get("image_bank", [])
    broll_bank = manifest.get("broll_bank", [])
    rejected_history = load_rejected_history()

    episodes = collect_recent_episodes(VIDEO_DIR, None if args.days <= 0 else args.days)
    next_img_idx = next_sequence_index(image_bank, "vimg")
    next_broll_idx = next_sequence_index(broll_bank, "colab_broll")

    plan_items: list[dict[str, Any]] = []
    skipped_circuit: list[str] = []
    seen_topics: set[str] = set()
    gap_rows: list[dict[str, Any]] = []

    def make_plan_item(
        *, kind: str, asset_id: str, priority: str, src_ep: str, topic: str, tags: list[str], base_prompt: str
    ) -> dict[str, Any] | None:
        rej_rec = find_rejection_record(rejected_history, kind, topic, src_ep)
        prior_attempts = int(rej_rec.get("attempts", 0)) if rej_rec else 0
        if args.max_retries > 0 and prior_attempts >= args.max_retries:
            skipped_circuit.append(f"[{kind}] {src_ep} ({topic[:24]}...) failed {prior_attempts}x >= max_retries={args.max_retries}")
            return None
        prompt, neg_extra, applied = apply_diagnostic_refinement(base_prompt, rej_rec)
        item: dict[str, Any] = {
            "id": asset_id,
            "kind": kind,
            "priority": priority,
            "source_episode": src_ep,
            "topic": topic,
            "tags": tags,
            "retry_attempt": prior_attempts + 1,
            "prompt": prompt,
        }
        if neg_extra:
            item["negative_prompt_extra"] = neg_extra
        if applied:
            item["prompt_patches"] = applied
        return item

    # Priority 1: Upcoming teased hooks (`下期埋钩待填`) from newest to oldest
    for ep in reversed(episodes):
        hook = ep.get("next_hook", "")
        if not hook or hook in seen_topics:
            continue
        src_ep = f"{ep['date']}-{ep['slot']}"
        # Match solely against the upcoming hook text (plus recorded topic/source_episode) so old tags don't mask a gap
        img_hits = match_bank_items(hook, [], image_bank, source_episode=src_ep)
        broll_hits = match_bank_items(hook, [], broll_bank, source_episode=src_ep)
        gap_rows.append(
            {
                "priority": "P1_UPCOMING_HOOK",
                "source": src_ep,
                "topic": hook,
                "image_hits": len(img_hits),
                "broll_hits": len(broll_hits),
            }
        )
        if args.kind in ("image_bank", "both") and len(img_hits) == 0 and len(plan_items) < args.limit:
            item = make_plan_item(
                kind="image_bank",
                asset_id=slugify_id("vimg", next_img_idx, hook),
                priority="P1_UPCOMING_HOOK",
                src_ep=src_ep,
                topic=hook,
                tags=extract_hook_tags(hook),
                base_prompt=f"Conceptual visual metaphor illustrating: {hook}. {DARK_IMAGE_STYLE_SUFFIX}",
            )
            if item is not None:
                plan_items.append(item)
                next_img_idx += 1
            seen_topics.add(hook)

    # Priority 2: Recent episodes with zero image_bank or zero broll_bank match
    for ep in reversed(episodes):
        title = ep["title"]
        if not title or title in seen_topics:
            continue
        src_ep = f"{ep['date']}-{ep['slot']}"
        img_hits = match_bank_items(title, ep["specific_tags"], image_bank, source_episode=src_ep)
        broll_hits = match_bank_items(title, ep["specific_tags"], broll_bank, source_episode=src_ep)
        gap_rows.append(
            {
                "priority": "P2_EPISODE_GAP",
                "source": src_ep,
                "topic": title,
                "image_hits": len(img_hits),
                "broll_hits": len(broll_hits),
            }
        )
        if args.kind in ("image_bank", "both") and len(img_hits) == 0 and len(plan_items) < args.limit:
            item = make_plan_item(
                kind="image_bank",
                asset_id=slugify_id("vimg", next_img_idx, " ".join(ep["specific_tags"]) or title),
                priority="P2_EPISODE_GAP",
                src_ep=src_ep,
                topic=title,
                tags=ep["specific_tags"][:5] or [title[:8]],
                base_prompt=f"Conceptual visual metaphor illustrating: {title}. {DARK_IMAGE_STYLE_SUFFIX}",
            )
            if item is not None:
                plan_items.append(item)
                next_img_idx += 1
            seen_topics.add(title)

        if args.kind in ("broll_bank", "both") and len(broll_hits) == 0 and len(plan_items) < args.limit:
            item = make_plan_item(
                kind="broll_bank",
                asset_id=slugify_id("colab_broll", next_broll_idx, " ".join(ep["specific_tags"]) or title),
                priority="P2_BROLL_GAP",
                src_ep=src_ep,
                topic=title,
                tags=ep["specific_tags"][:5] or [title[:8]],
                base_prompt=f"Abstract dark tech motion backdrop inspired by: {title}. {DARK_BROLL_STYLE_SUFFIX}",
            )
            if item is not None:
                plan_items.append(item)
                next_broll_idx += 1
            seen_topics.add(title)

    for msg in skipped_circuit:
        print(f"[SKIP][CIRCUIT-BREAKER] {msg}")

    payload = {
        "generatedAt": dt.datetime.now().isoformat(timespec="seconds"),
        "scannedEpisodes": len(episodes),
        "existingCounts": {
            "image_bank": len(image_bank),
            "broll_bank": len(broll_bank),
        },
        "plannedCount": len(plan_items),
        "items": plan_items,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(f"[SCAN] Scanned {len(episodes)} episodes (last {args.days} days)")
    print(f"[BANK] Existing image_bank={len(image_bank)}, broll_bank={len(broll_bank)}")
    print(f"[PLAN] Wrote {len(plan_items)} candidate asset jobs -> {args.out}")
    for item in plan_items[:10]:
        print(f"  - [{item['kind']}] {item['id']} ({item['priority']} / {item['source_episode']}): {item['topic']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
