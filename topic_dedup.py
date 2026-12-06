#!/usr/bin/env python3
"""Cross-carrier 30-day topic deduplication gate for Tech Watchtower (article + video).

Scans the past N days (default 30) across BOTH:
  - /Users/caozhaorui/workspace/medias/article/YYYY-MM-DD/
  - /Users/caozhaorui/workspace/medias/video/YYYY-MM-DD/

Blocks (exit code 1) when a candidate topic overlaps with any recent article or video by:
  1. Same reference/source URL (excluding bare homepages and own YouTube Shorts links)
  2. High title/keyword similarity (CJK bigrams + alphanumeric entities)
  3. Shared distinctive concrete topic phrase (e.g. "13个鸡蛋", "无痕模式", "手机进水")

Warns (exit code 0 with WARNING) when an adjacent/related concept appears in recent history
(e.g. "不会数数" across text tokens vs image diffusion) so the researcher can verify angle separation.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import urlparse

DEFAULT_MEDIAS_ROOT = Path("/Users/caozhaorui/workspace/medias")

# Generic clickbait/interrogative phrases stripped before title similarity comparison
TITLE_NOISE_PATTERNS = [
    r"为什么",
    r"为啥",
    r"怎么",
    r"如何",
    r"其实",
    r"居然",
    r"竟然",
    r"到底",
    r"千万别",
    r"千万不要",
    r"别再",
    r"不要再",
    r"一定要",
    r"教你",
    r"小心",
    r"防不胜防",
    r"别急",
    r"原来是",
    r"其实是",
    r"这\d+个",
    r"这\d+步",
    r"这\d+招",
    r"这\d+种",
    r"几个",
    r"这些",
    r"那些",
    r"根本",
    r"压根",
    r"总是",
    r"老是",
    r"顺手",
    r"反而",
    r"越.*越",
    r"还是",
    r"是不是",
    r"真的能?",
    r"还能",
    r"才要防",
    r"一定要做",
    r"就好",
    r"有用吗",
]

# Ultra-common platform/domain tokens that alone do NOT mean two topics are duplicates
GENERIC_TOKENS = {
    "ai",
    "手机",
    "电脑",
    "软件",
    "工具",
    "功能",
    "设置",
    "开关",
    "技巧",
    "方法",
    "原因",
    "真相",
    "问题",
    "结果",
    "模型",
    "大模型",
    "提示词",
    "对话",
    "文章",
    "视频",
    "科普",
    "日常",
    "科技",
    "默认",
    "官方",
    "主流",
    "常见",
    "普通人",
    "东西",
    "事情",
    "时候",
    "地方",
    "一次",
    "一下",
    "一个",
    "两个",
    "三个",
    "一种",
    "不会",
    "不对",
    "不能",
    "不用",
    "不是",
    "没有",
    "变成",
    "出现",
    "发现",
    "知道",
    "以为",
    "觉得",
    "记住",
    "排查",
    "核验",
    "翻车",
    "踩坑",
    "避坑",
    "防坑",
}

OWN_OR_GENERIC_URL_HOSTS = {
    "youtube.com",
    "www.youtube.com",
    "youtu.be",
    "studio.youtube.com",
}


@dataclass
class HistoryItem:
    carrier: str  # "article" or "video"
    day: str  # YYYY-MM-DD
    slot: str  # e.g. "1700", "0945", "1900", "default"
    path: Path
    title: str
    alt_titles: list[str] = field(default_factory=list)
    urls: list[str] = field(default_factory=list)
    core_text: str = ""
    track: str = ""


def extract_track_from_text(text: str) -> str:
    m = re.search(r"(?:选题类型|所属池别|赛道)[^\n]*?[：:]\s*(.+)", text)
    if not m:
        return ""
    raw = re.sub(r"[`*]", "", m.group(1)).strip()
    raw = re.sub(r"^(?:图文文章|短视频)\s*[·•]\s*", "", raw).strip()
    raw = re.split(r"[（(]", raw, maxsplit=1)[0].strip()
    return raw[:36]


def normalize_url(raw_url: str) -> str | None:
    raw_url = raw_url.strip().rstrip(".,;:)>\"'`】）")
    if not raw_url.startswith(("http://", "https://")):
        return None
    try:
        parsed = urlparse(raw_url)
    except Exception:
        return None
    host = parsed.netloc.lower()
    if not host or host in OWN_OR_GENERIC_URL_HOSTS:
        return None
    path = parsed.path.rstrip("/")
    # Ignore bare homepages without specific article/paper path
    if not path or path in ("/", "/abs"):
        return None
    return f"{host}{path}".lower()


def extract_urls(text: str) -> list[str]:
    urls: list[str] = []
    seen: set[str] = set()
    for m in re.finditer(r"https?://[^\s<>\"'`\)\]]+", text):
        norm = normalize_url(m.group(0))
        if norm and norm not in seen:
            seen.add(norm)
            urls.append(norm)
    return urls


def clean_title_text(title: str) -> str:
    # Remove parenthetical annotations like （15字，适配...） or (<=20字)
    t = re.sub(r"[（(][^）)]*(?:字|适配|备选|标题|严格|场次|AI|科技)[^）)]*[）)]", "", title)
    # Remove trailing alternative notes like ；备选：《...》
    t = re.split(r"[；;]\s*备选", t)[0]
    t = t.strip().strip("《》\"'“”`")
    return t


def extract_alt_titles_from_topic(text: str) -> list[str]:
    alts: list[str] = []
    m = re.search(r"备选[：:]\s*([^\n）)]+)", text)
    if m:
        for part in re.split(r"[/|、，,]", m.group(1)):
            cleaned = clean_title_text(part)
            if len(cleaned) >= 4:
                alts.append(cleaned)
    return alts


def tokenize_for_similarity(text: str) -> tuple[set[str], set[str]]:
    """Return (cjk_bigrams, entity_tokens) for robust Chinese/English overlap detection."""
    cleaned = clean_title_text(text).lower()
    for pat in TITLE_NOISE_PATTERNS:
        cleaned = re.sub(pat, " ", cleaned)

    # Extract alphanumeric/tech tokens (keep e.g. 13, 300, wi-fi, pdf, 80%, 199, c)
    entities: set[str] = set()
    for m in re.finditer(r"[a-z0-9]+(?:[-_.%][a-z0-9]+)*", cleaned):
        tok = m.group(0)
        if tok in GENERIC_TOKENS:
            continue
        # Ignore isolated 1-digit numbers unless paired with unit/percent
        if tok.isdigit() and len(tok) == 1:
            continue
        entities.add(tok)

    # Extract CJK segments and generate bigrams
    bigrams: set[str] = set()
    for seg in re.findall(r"[\u4e00-\u9fff]+", cleaned):
        if len(seg) == 1:
            continue
        for i in range(len(seg) - 1):
            bg = seg[i : i + 2]
            if bg not in GENERIC_TOKENS:
                bigrams.add(bg)

    # Also keep 2+ char distinctive nouns as entities if helpful
    return bigrams, entities


def extract_topic_card_fields(path: Path) -> tuple[str, list[str], list[str], str]:
    text = path.read_text(encoding="utf-8", errors="ignore")
    title = ""
    m = re.search(r"拟定标题[^\n]*?[：:]\s*(.+)", text)
    if m:
        title = clean_title_text(m.group(1))
    if not title:
        m2 = re.search(r"^#\s+(.+)$", text, re.M)
        if m2:
            title = clean_title_text(m2.group(1))
    alts = extract_alt_titles_from_topic(text)
    urls = extract_urls(text)
    # Grab pain point / core fact summary for secondary concept check
    core_lines: list[str] = []
    for line in text.splitlines():
        if any(k in line for k in ("拟定标题", "核心可核对事实", "日常卡点", "核心解法提纲", "高阶懂行技巧")):
            core_lines.append(line)
    return title, alts, urls, "\n".join(core_lines)


def parse_history_slot(carrier: str, day_dir: Path, ref_date: date, days: int) -> list[HistoryItem]:
    day_str = day_dir.name
    try:
        d = datetime.strptime(day_str, "%Y-%m-%d").date()
    except ValueError:
        return []
    if d < ref_date - timedelta(days=days) or d > ref_date + timedelta(days=1):
        return []

    items_by_slot: dict[str, HistoryItem] = {}

    if carrier == "article":
        # Priority order per slot: article-{HHMM}.md > draft-{HHMM}.md > topic-{HHMM}.md > article.md
        candidates = sorted(day_dir.glob("*.md"))
        for p in candidates:
            name = p.name
            if name.startswith("article-"):
                slot = name.removeprefix("article-").removesuffix(".md")
                prio = 3
            elif name == "article.md":
                slot = "default"
                prio = 3
            elif name.startswith("draft-"):
                slot = name.removeprefix("draft-").removesuffix(".md")
                prio = 2
            elif name.startswith("topic-"):
                slot = name.removeprefix("topic-").removesuffix(".md")
                prio = 1
            else:
                continue

            text = p.read_text(encoding="utf-8", errors="ignore")
            title = ""
            m = re.search(r"^#\s+(.+)$", text, re.M)
            if m:
                title = clean_title_text(m.group(1))
            if not title or "选题立项卡" in title:
                m2 = re.search(r"拟定标题[^\n]*?[：:]\s*(.+)", text)
                if m2:
                    title = clean_title_text(m2.group(1))
            urls = extract_urls(text)
            alts = extract_alt_titles_from_topic(text)
            track = extract_track_from_text(text)

            existing = items_by_slot.get(slot)
            if existing is None:
                items_by_slot[slot] = HistoryItem(
                    carrier="article",
                    day=day_str,
                    slot=slot,
                    path=p,
                    title=title,
                    alt_titles=alts,
                    urls=urls,
                    core_text=text[:1500],
                    track=track,
                )
            else:
                # Merge URLs and alt titles, upgrade title/path if higher priority
                existing.urls = list(dict.fromkeys(existing.urls + urls))
                existing.alt_titles = list(dict.fromkeys(existing.alt_titles + alts))
                if track and not existing.track:
                    existing.track = track
                if prio == 3 and title:
                    existing.title = title
                    existing.path = p
                    existing.core_text = text[:1500]
    else:
        # Video carrier: video-{HHMM}.md > script-{HHMM}.md > topic-{HHMM}.md
        candidates = sorted(day_dir.glob("*.md"))
        for p in candidates:
            name = p.name
            if name.startswith("video-"):
                slot = name.removeprefix("video-").removesuffix(".md")
                prio = 3
            elif name.startswith("script-"):
                slot = name.removeprefix("script-").removesuffix(".md")
                prio = 2
            elif name.startswith("topic-"):
                slot = name.removeprefix("topic-").removesuffix(".md")
                prio = 1
            else:
                continue

            text = p.read_text(encoding="utf-8", errors="ignore")
            title = ""
            m_main = re.search(r"主标题[^\n]*?\n\s*(.+)", text)
            if m_main and not m_main.group(1).strip().startswith("-"):
                title = clean_title_text(m_main.group(1))
            if not title:
                m_inline = re.search(r"(?:主标题|拟定标题)[^\n]*?[：:]\s*(.+)", text)
                if m_inline:
                    title = clean_title_text(m_inline.group(1))
            urls = extract_urls(text)
            alts = extract_alt_titles_from_topic(text)
            # Also collect 备选标题 / 小红书短标题 from video-{HHMM}.md
            m_xhs = re.search(r"小红书短标题[^\n]*?\n\s*(.+)", text)
            if m_xhs:
                alts.append(clean_title_text(m_xhs.group(1)))
            track = extract_track_from_text(text)

            existing = items_by_slot.get(slot)
            if existing is None:
                items_by_slot[slot] = HistoryItem(
                    carrier="video",
                    day=day_str,
                    slot=slot,
                    path=p,
                    title=title,
                    alt_titles=alts,
                    urls=urls,
                    core_text=text[:1500],
                    track=track,
                )
            else:
                existing.urls = list(dict.fromkeys(existing.urls + urls))
                existing.alt_titles = list(dict.fromkeys(existing.alt_titles + alts))
                if track and not existing.track:
                    existing.track = track
                if prio >= 2 and title:
                    existing.title = title
                    existing.path = p
                    existing.core_text = text[:1500]

    return list(items_by_slot.values())


def collect_history(medias_root: Path, ref_date: date, days: int) -> list[HistoryItem]:
    items: list[HistoryItem] = []
    for carrier in ("article", "video"):
        root = medias_root / carrier
        if not root.is_dir():
            continue
        for sub in sorted(root.iterdir()):
            if sub.is_dir() and re.fullmatch(r"\d{4}-\d{2}-\d{2}", sub.name):
                items.extend(parse_history_slot(carrier, sub, ref_date, days))
    return items


def infer_candidate_slot(topic_path: Path | None) -> tuple[str, str, str] | None:
    if topic_path is None:
        return None
    parts = topic_path.resolve().parts
    for i, part in enumerate(parts):
        if part in ("article", "video") and i + 2 < len(parts):
            day_str = parts[i + 1]
            fname = parts[i + 2]
            m = re.match(r"(?:topic|draft|script|article|video)-(\d{4})\.md$", fname)
            if m and re.fullmatch(r"\d{4}-\d{2}-\d{2}", day_str):
                return (part, day_str, m.group(1))
    return None


def compare_titles(cand_titles: list[str], hist_titles: list[str]) -> tuple[float, float, list[str], list[str]]:
    best_overlap = 0.0
    best_jaccard = 0.0
    best_shared_bg: list[str] = []
    best_shared_ent: list[str] = []

    for ct in cand_titles:
        c_bg, c_ent = tokenize_for_similarity(ct)
        c_all = c_bg | c_ent
        if not c_all:
            continue
        for ht in hist_titles:
            h_bg, h_ent = tokenize_for_similarity(ht)
            h_all = h_bg | h_ent
            if not h_all:
                continue
            shared_bg = sorted(c_bg & h_bg)
            shared_ent = sorted(c_ent & h_ent)
            shared_all = c_all & h_all
            overlap = len(shared_all) / min(len(c_all), len(h_all))
            jaccard = len(shared_all) / len(c_all | h_all)
            if (overlap, jaccard) > (best_overlap, best_jaccard):
                best_overlap = overlap
                best_jaccard = jaccard
                best_shared_bg = shared_bg
                best_shared_ent = shared_ent

    return best_overlap, best_jaccard, best_shared_bg, best_shared_ent


def check_candidate(
    cand_title: str,
    cand_alts: list[str],
    cand_urls: list[str],
    history: list[HistoryItem],
    self_slot: tuple[str, str, str] | None = None,
) -> tuple[str, list[dict], list[dict]]:
    fails: list[dict] = []
    warns: list[dict] = []

    cand_titles = [t for t in [cand_title, *cand_alts] if t]
    cand_url_set = set(cand_urls)

    for item in history:
        if self_slot and (item.carrier, item.day, item.slot) == self_slot:
            continue

        # 1. Exact source URL match
        shared_urls = sorted(cand_url_set & set(item.urls))
        if shared_urls:
            fails.append(
                {
                    "reason": "URL_DUPLICATE",
                    "carrier": item.carrier,
                    "day": item.day,
                    "slot": item.slot,
                    "history_title": item.title,
                    "history_path": str(item.path),
                    "shared_urls": shared_urls,
                }
            )
            continue

        # 2. Title & entity overlap
        hist_titles = [t for t in [item.title, *item.alt_titles] if t]
        overlap, jaccard, shared_bg, shared_ent = compare_titles(cand_titles, hist_titles)

        # Fail if strong overlap (>=0.40 overlap or >=0.28 jaccard) OR (>=2 shared entities/bigrams including a concrete entity)
        if overlap >= 0.40 or jaccard >= 0.28 or (len(shared_ent) >= 1 and len(shared_bg) >= 2) or len(shared_bg) >= 3:
            fails.append(
                {
                    "reason": "TITLE_TOPIC_OVERLAP",
                    "carrier": item.carrier,
                    "day": item.day,
                    "slot": item.slot,
                    "history_title": item.title,
                    "history_path": str(item.path),
                    "overlap": round(overlap, 3),
                    "jaccard": round(jaccard, 3),
                    "shared_bigrams": shared_bg,
                    "shared_entities": shared_ent,
                }
            )
        elif overlap >= 0.25 or len(shared_bg) >= 2:
            warns.append(
                {
                    "reason": "CONCEPT_NEAR_OVERLAP",
                    "carrier": item.carrier,
                    "day": item.day,
                    "slot": item.slot,
                    "history_title": item.title,
                    "history_path": str(item.path),
                    "overlap": round(overlap, 3),
                    "shared_bigrams": shared_bg,
                    "shared_entities": shared_ent,
                }
            )

    verdict = "FAIL" if fails else ("PASS_WITH_WARNINGS" if warns else "PASS")
    return verdict, fails, warns


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Cross-carrier 30-day deduplication check against article/ and video/ history."
    )
    parser.add_argument("--topic", type=Path, help="Path to topic-{HHMM}.md")
    parser.add_argument("--title", type=str, help="Candidate title (optional if --topic is given)")
    parser.add_argument("--urls", nargs="*", default=[], help="Candidate source URLs")
    parser.add_argument("--medias-root", type=Path, default=DEFAULT_MEDIAS_ROOT)
    parser.add_argument("--days", type=int, default=30)
    parser.add_argument("--ref-date", type=str, help="Reference YYYY-MM-DD (default: inferred or today)")
    parser.add_argument("--list-history", action="store_true", help="Print compact 30d cross-carrier history summary and exit")
    parser.add_argument("--json", action="store_true", help="Print JSON output")
    args = parser.parse_args()

    if args.list_history:
        ref_date = datetime.strptime(args.ref_date, "%Y-%m-%d").date() if args.ref_date else date.today()
        history = collect_history(args.medias_root, ref_date, args.days)
        history_sorted = sorted(history, key=lambda x: (x.day, x.slot, x.carrier), reverse=True)
        if args.json:
            payload = [
                {
                    "day": h.day,
                    "carrier": h.carrier,
                    "slot": h.slot,
                    "track": h.track,
                    "title": h.title,
                    "path": str(h.path),
                }
                for h in history_sorted
            ]
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            print(f"=== Topic History ({args.days}d across article/ + video/: {len(history_sorted)} items up to {ref_date.isoformat()}) ===")
            for h in history_sorted:
                track_part = f" [{h.track}]" if h.track else ""
                print(f"- {h.day} | {h.carrier:<7} | {h.slot:<7}{track_part} | {h.title}")
        return 0

    if not args.topic and not args.title:
        parser.error("Must specify either --topic or --title (or --list-history)")

    cand_title = args.title or ""
    cand_alts: list[str] = []
    cand_urls = [u for raw in args.urls if (u := normalize_url(raw))]
    self_slot = None

    if args.topic:
        if not args.topic.exists():
            print(f"ERROR: Topic file not found: {args.topic}", file=sys.stderr)
            return 2
        t_title, t_alts, t_urls, _ = extract_topic_card_fields(args.topic)
        if not cand_title:
            cand_title = t_title
        cand_alts.extend(t_alts)
        cand_urls = list(dict.fromkeys(cand_urls + t_urls))
        self_slot = infer_candidate_slot(args.topic)

    if args.ref_date:
        ref_date = datetime.strptime(args.ref_date, "%Y-%m-%d").date()
    elif self_slot:
        ref_date = datetime.strptime(self_slot[1], "%Y-%m-%d").date()
    else:
        ref_date = date.today()

    history = collect_history(args.medias_root, ref_date, args.days)
    verdict, fails, warns = check_candidate(cand_title, cand_alts, cand_urls, history, self_slot)

    result = {
        "verdict": verdict,
        "candidate_title": cand_title,
        "candidate_urls": cand_urls,
        "window_days": args.days,
        "ref_date": ref_date.isoformat(),
        "scanned_history_count": len(history),
        "fails": fails,
        "warnings": warns,
    }

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(f"=== Topic Dedup Check ({args.days}d across article/ + video/): {verdict} ===")
        print(f"Candidate: {cand_title}")
        print(f"Scanned history items: {len(history)} (up to {ref_date.isoformat()})")
        for f in fails:
            print(
                f"  [FAIL] ({f['reason']}) vs [{f['carrier']} {f['day']} {f['slot']}] "
                f"«{f['history_title']}» -> {f['history_path']}"
            )
            if f.get("shared_urls"):
                print(f"         shared_urls={f['shared_urls']}")
            if f.get("shared_bigrams") or f.get("shared_entities"):
                print(
                    f"         overlap={f.get('overlap')} shared_bigrams={f.get('shared_bigrams')} "
                    f"shared_entities={f.get('shared_entities')}"
                )
        for w in warns:
            print(
                f"  [WARN] ({w['reason']}) vs [{w['carrier']} {w['day']} {w['slot']}] "
                f"«{w['history_title']}» (shared={w.get('shared_bigrams')})"
            )
        if not fails and not warns:
            print("All clear: no duplicate or near-duplicate topics in past 30 days.")

    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
