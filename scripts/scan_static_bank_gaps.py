#!/usr/bin/env python3
"""Scan recent video/article episodes & hooks against static_bank and article_covers manifests.

Identifies visual asset coverage gaps for:
  - `image_bank` (9:16 dark obsidian studio PNGs, including quarantine backfill)
  - `broll_bank` (9:16 dark obsidian motion MP4s)
  - `article_covers` (16:9 natural-light editorial photography PNGs for long articles)

Emits a structured `asset_plan.json` with pure-English, zero-text visual metaphor prompts
ready for offline batch generation on Google Colab Pro.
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
ARTICLE_DIR = MEDIAS_DIR / "article"
VIDEO_ENGINE_DIR = MEDIAS_DIR / "video-engine"
STATIC_BANK_DIR = VIDEO_ENGINE_DIR / "public" / "assets" / "static_bank"
MANIFEST_PATH = STATIC_BANK_DIR / "manifest.json"
QUARANTINE_GARBLED_DIR = STATIC_BANK_DIR / "quarantine_garbled_text"
REJECTED_HISTORY_PATH = STATIC_BANK_DIR / "rejected_history.json"
ARTICLE_COVERS_DIR = MEDIAS_DIR / "assets" / "article_covers"
ARTICLE_COVERS_MANIFEST_PATH = ARTICLE_COVERS_DIR / "manifest.json"

CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")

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

ARTICLE_COVER_STYLE_SUFFIX = (
    "Natural daylight editorial lifestyle photography, bright clean modern workspace or everyday real-world scene, "
    "authentic camera optics, 35mm lens shallow depth of field, crisp balanced exposure, warm neutral tones, "
    "horizontal 16:9 composition, realistic proportions and natural hands, NO dark neon glow, NO cyberpunk background, "
    "NO abstract glowing cubes, NO floating holograms, NO readable UI menus or crisp screen text, "
    "strictly zero text, zero letters, zero numbers, zero logos, zero QR codes, zero watermarks."
)

DARK_BROLL_I2V_MOTION_PROMPT = (
    "Subtle continuous camera dolly-in and gentle orbital parallax around the main subject, "
    "soft drifting cool cyan (#38BDF8) and warm amber (#F59E0B) rim light reflections, "
    "smooth steady cinematic motion across the full shot, locked dark obsidian atmosphere, "
    "strictly zero text, zero letters, zero garbled glyphs, zero camera shake, zero morphing distortion."
)

# Ordered from most specific to broadest; each rule yields a concrete zero-text English visual scene
CONCEPT_SCENE_RULES: list[tuple[tuple[str, ...], str, str]] = [
    (
        ("合并单元格", "串行", "表格", "excel", "spreadsheet", "row", "column"),
        "misaligned translucent slate glass grid tiles on a matte obsidian surface with subtle cyan alignment laser beams sliding out of register, brass calipers beside them",
        "bright clean light-oak desk with neat wooden grid organizer blocks, an out-of-focus laptop seen from behind, a brass ruler, and a ceramic coffee mug in morning window light",
    ),
    (
        ("规矩全忘", "忘记", "多轮", "长对话", "记忆", "遗忘", "context", "memory", "ram"),
        "a row of glowing amber magnetic memory tiles receding into deep charcoal fog where earlier tiles slowly dim out while only the nearest cyan tile stays brightly lit",
        "tidy sunlit study desk showing a row of stacked linen notebooks with the older bottom volumes softly blurred and one open blank page in sharp focus beside a fountain pen",
    ),
    (
        ("越夸", "猛夸", "夸奖", "夸你", "敷衍", "顺着", "迎合", "讨好", "错误前提", "sycophancy", "flatter"),
        "a polished matte-black mechanical balance scale tipping gently off-center under warm amber light while a reflective obsidian mirror bends a cyan laser beam sideways",
        "minimalist bright studio table with a vintage brass balance scale tilted slightly beside smooth ceramic stones and a clean notepad, soft window shadows",
    ),
    (
        ("规矩越多", "越容易漏", "约束", "规则", "漏掉", "instruction", "constraint"),
        "precision machined dark steel sieve layers stacked vertically with thin cyan light threads slipping past misaligned gaps onto an obsidian tray",
        "daylight overhead shot of a clean birch desk with overlapping translucent frosted acrylic templates, brass paperclips, and smooth wooden sorting trays",
    ),
    (
        ("冬天", "关机", "低温", "天冷", "寒冷", "冰冷", "怕冷", "锂电池", "电池", "掉电", "battery", "cold"),
        "frost crystals clinging to a sleek matte-black smartphone resting on cold brushed slate stone, a faint amber heat glow fading inside its metallic edge contour",
        "natural winter daylight photo of a frosted window sill with a gloved hand holding a sleek matte smartphone and a warm insulated thermos beside it",
    ),
    (
        ("马赛克", "打码", "模糊", "隐私", "偷拍", "住址", "定位", "位置", "原图", "pixel", "mosaic", "blur", "privacy", "exif"),
        "a macro frosted fluted glass prism held over an unrecognizable blurred silhouette of a photograph on dark basalt stone, refracting soft cyan and amber optical bokeh",
        "natural daylight editorial shot of a hand placing a thick frosted glass lens block over an out-of-focus printed photograph on a light linen desk",
    ),
    (
        ("叹气", "反话", "语气", "语音", "声音", "转文字", "降噪", "耳机", "voice", "audio", "earbud"),
        "a matte-black studio condenser microphone in dramatic low-key rim light with delicate sculpted translucent ribbon waves rippling smoothly beside it",
        "sunlit minimalist desk with a sleek podcast microphone, matte over-ear headphones resting on a wooden stand, and soft natural plant shadows",
    ),
    (
        ("token", "词块", "分词", "数不清", "计数", "数字", "chunk"),
        "neatly machined anodized aluminum and frosted glass rectangular blocks floating apart over a dark charcoal rail with warm amber light dividing unequal seams",
        "bright architectural table arranged with tactile matte wooden and frosted acrylic modular blocks spaced cleanly apart in warm morning sunlight",
    ),
    (
        ("wifi", "路由器", "路由", "信号", "穿墙", "宽带", "网速", "5g", "network", "router"),
        "a minimalist matte-black wireless router on a dark concrete ledge casting subtle concentric cyan light ripples that softly bend around a charcoal slate partition",
        "bright modern living room shelf featuring a clean white minimalist mesh router next to a ceramic vase and potted green plant in soft daylight",
    ),
    (
        ("快充", "充电", "发烫", "发热", "散热", "charger", "thermal", "heat"),
        "macro close-up of a braided metallic USB cable plugged into a sleek obsidian charger brick resting on dark anodized aluminum heatsink fins catching warm amber rim light",
        "bright clean home office nightstand with a neat braided charging cable, compact matte power adapter, and smartphone placed face down on warm wood",
    ),
    (
        ("云端", "网盘", "备份", "硬盘", "存储", "瘦身", "清理", "内存不足", "缓存", "ssd", "nas", "storage", "cloud"),
        "a precision brushed-titanium portable solid-state drive nestled on dark volcanic slate with soft cyan fiber-optic light threads streaming smoothly into the distance",
        "bright clean wooden workspace with a compact silver portable SSD, neatly coiled cable, sleek closed laptop, and warm daylight through sheer curtains",
    ),
    (
        ("深度伪造", "换脸", "deepfake", "造假", "真假", "防骗", "诈骗", "detect", "scam"),
        "two identical smooth featureless porcelain mannequin profiles split by a razor-thin vertical cyan optical scanning plane in a moody dark obsidian studio",
        "natural light editorial photo of a magnifying glass lens resting on a bright studio desk above layered translucent glass sheets casting clean geometric shadows",
    ),
    (
        ("效率", "省时", "时间", "自动化", "工作流", "workflow", "automation", "time"),
        "a precision matte-black mechanical chronograph movement macro in dark studio lighting with luminous amber gear rims moving in crisp synchronization",
        "bright Scandinavian workspace with a sleek brass desk clock, closed aluminum laptop, clean stacked notebooks, and morning sunlight streaming across oak wood",
    ),
    (
        ("屏幕", "频闪", "oled", "护眼", "亮度", "拍照", "镜头", "camera", "lens", "screen"),
        "macro close-up of precision multi-coated dark camera lens glass elements catching cool cyan and warm amber optical ring reflections against obsidian shadow",
        "natural daylight lifestyle shot of a modern smartphone camera module and mirrorless lens resting on a bright stone desk next to minimalist eyewear",
    ),
    (
        ("芯片", "显卡", "处理器", "算力", "gpu", "cpu", "server", "datacenter", "chip"),
        "macro photography of a sleek matte-black silicon processor wafer and gold-edged circuit pathways lit by shallow cyan and amber side rim lighting",
        "bright modern hardware laboratory desk with clean unlabelled brushed-aluminum heatsink blocks, precision tweezers, and a closed laptop in daylight",
    ),
    (
        ("接单", "合同", "报价", "发票", "职场", "简历", "办公", "写作", "contract", "writing", "desk"),
        "a matte-black fountain pen resting beside blank textured dark slate paper cards and a brushed-steel desk lamp casting warm amber low-key light",
        "bright natural-light wooden desk with an open blank paper notebook, sleek aluminum laptop angled away, metal pen, and ceramic coffee cup",
    ),
    (
        ("编程", "代码", "开发", "工具", "coding", "dev", "keyboard"),
        "sleek low-profile matte mechanical keyboard corner in dramatic moody studio lighting with subtle cyan edge reflections and shallow blurred depth of field",
        "bright minimalist developer desk with an ergonomic matte keyboard, aluminum trackpad, green houseplant, and soft window light",
    ),
    (
        ("大模型", "智能体", "ai", "agent", "模型", "推理", "提示词", "prompt", "llm"),
        "a sleek matte-black carbon-fiber precision optical core suspended above brushed obsidian slate with delicate cyan fiber filaments converging cleanly in soft amber rim light",
        "bright modern creative studio table with a sleek closed silver laptop, tidy glass notebook stand, warm wooden lamp, and soft natural morning light",
    ),
]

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
        "Brighter luminous electric-blue (#3B82F6) and warm-amber (#FFD60A) glowing centerpiece occupying 45% of the center frame, strong rim light, never pitch black.",
        "pitch black, empty dark void, invisible subject, underexposed",
    ),
    "low_contrast_or_blank": (
        "High-contrast luminous centerpiece with crisp glowing rim lights and rich surface reflections against dark obsidian backdrop.",
        "blank screen, empty gradient, featureless dark frame, flat low contrast",
    ),
    "too_blurry_or_empty": (
        "Razor-sharp macro focus on crisp metallic and glass geometric edges, detailed micro-circuit textures, unmistakable central focal object.",
        "blurry, out of focus, foggy mist, empty dark haze",
    ),
    "static_or_low_motion": (
        "Continuous dynamic camera orbit and forward dolly motion, fast-flowing glowing light ribbons and rising luminous energy particles across the full clip.",
        "static frame, frozen video, still image, motionless",
    ),
    "mostly_frozen": (
        "Sustained continuous motion from first frame to last frame with actively moving light trails and rotating precision tech elements.",
        "frozen frames, stalled motion, static background",
    ),
    "garbled_text": (
        "Clean unlabelled matte surfaces with zero screens, zero paper labels, zero engraved symbols, zero printed markings anywhere in frame.",
        "text, letters, digits, signage, labels, interface, watermark, glyphs, characters, typography",
    ),
}

BILINGUAL_SYNONYMS: dict[str, list[str]] = {
    "ai": ["ai", "大模型", "提示词", "翻译", "模型", "智能体", "token", "幻觉"],
    "chip": ["芯片", "gpu", "cpu", "算力", "处理器", "显卡"],
    "network": ["wifi", "路由器", "路由", "5g", "网络", "网速", "信号", "流量", "宽带"],
    "battery": ["电池", "快充", "充电", "充电宝", "续航", "发烫", "发热", "关机", "低温"],
    "screen": ["屏幕", "oled", "高刷", "频闪", "pwm", "镜头", "摄像头", "拍照", "护眼"],
    "security": ["隐私", "打码", "马赛克", "无痕", "防骗", "诈骗", "偷拍", "密码", "删除", "伪造"],
    "storage": ["硬盘", "ssd", "nas", "网盘", "备份", "存储", "云端", "瘦身", "清理", "内存", "缓存"],
    "audio": ["语音", "声音", "语气", "耳机", "降噪", "音频", "麦克风"],
    "desk": ["办公", "合同", "写作", "键盘", "职场", "文档", "简历", "表格", "excel", "接单"],
    "coding": ["编程", "代码", "开发", "cursor", "程序员"],
}


def has_cjk(text: str) -> bool:
    return bool(CJK_RE.search(text))


def strip_cjk(text: str) -> str:
    cleaned = CJK_RE.sub(" ", text)
    cleaned = re.sub(r"[^\x20-\x7E]+", " ", cleaned)
    return re.sub(r"\s+", " ", cleaned).strip()


def build_english_visual_prompt(topic: str, tags: list[str], kind: str) -> str:
    """Build a pure-English, zero-text visual prompt without leaking raw Chinese titles into diffusion models."""
    haystack = (topic + " " + " ".join(tags)).lower()
    dark_scene = ""
    light_scene = ""
    for keywords, d_scene, l_scene in CONCEPT_SCENE_RULES:
        if any(kw in haystack for kw in keywords):
            dark_scene = d_scene
            light_scene = l_scene
            break

    if not dark_scene:
        ascii_hints: list[str] = []
        for tok in re.findall(r"[A-Za-z][A-Za-z0-9-]{2,}", haystack):
            low = tok.lower()
            if low in {"the", "and", "for", "with", "from", "topic", "vimg", "broll", "acov"}:
                continue
            if low not in ascii_hints and low.replace("-", "") not in {x.replace("-", "") for x in ascii_hints}:
                ascii_hints.append(low)
        if ascii_hints:
            hint = " ".join(ascii_hints[:3])
            dark_scene = (
                f"tangible minimalist hardware and optical glass sculpture evoking {hint} "
                "on matte obsidian stone with subtle brushed-metal textures"
            )
            light_scene = (
                f"bright modern everyday workspace evoking {hint} with matte real-world accessories, "
                "clean wooden desk surface, and soft window light"
            )
        else:
            dark_scene = (
                "sleek matte-black anodized aluminum and frosted glass desktop tech instruments "
                "arranged harmoniously on obsidian slate"
            )
            light_scene = (
                "clean bright modern desk with a closed brushed-aluminum laptop, matte notebook, "
                "metal pen, and soft natural morning sunlight"
            )

    if kind == "article_covers":
        return f"Editorial real-world scene: {light_scene}. {ARTICLE_COVER_STYLE_SUFFIX}"
    if kind == "broll_bank":
        return f"Cinematic dark macro motion scene: {dark_scene}. {DARK_BROLL_STYLE_SUFFIX}"
    return f"Editorial dark studio visual metaphor: {dark_scene}. {DARK_IMAGE_STYLE_SUFFIX}"


def clean_domain_tags(text: str, extra_tags: list[str] | None = None, limit: int = 5) -> list[str]:
    """Extract clean English/domain tags without ugly truncated Chinese sentence fragments."""
    tags: list[str] = []
    seen: set[str] = set()

    def _add(val: str) -> None:
        cleaned = val.strip().strip(".,;:!?，。；：！？（）()[]【】\"'`#")
        if not cleaned or len(cleaned) < 2 or cleaned in GENERIC_TAGS:
            return
        # Drop truncated CJK fragments that end mid-clause or contain punctuation
        if re.search(r"[（(【\[,，。？！?!、；;:：]", cleaned):
            return
        key = cleaned.lower()
        if key not in seen:
            seen.add(key)
            tags.append(cleaned)

    lowered = text.lower()
    for eng_key, zh_list in BILINGUAL_SYNONYMS.items():
        matched = False
        for zh in zh_list:
            if zh in lowered:
                matched = True
                if has_cjk(zh):
                    _add(zh)
        if matched:
            _add(eng_key)

    for tok in re.findall(r"[A-Za-z][A-Za-z0-9.+-]{1,}", text):
        if tok.lower() not in {"the", "and", "for", "with", "from", "mb", "gb", "kb", "tb", "hz", "mah", "fps", "px"}:
            _add(tok.lower() if tok.isupper() and len(tok) <= 3 else tok)

    if extra_tags:
        for t in extra_tags:
            if len(t.strip()) <= 8 and not re.search(r"[，。？！?!（）()]", t):
                _add(t)

    # Guarantee at least one compact deterministic keyword for future matching
    if not tags:
        stem_ascii = strip_cjk(text)
        if stem_ascii:
            for w in stem_ascii.split()[:3]:
                _add(w.lower())
        else:
            compact = re.sub(r"[^\u4e00-\u9fffA-Za-z0-9]", "", text)[:6]
            if compact:
                _add(compact)

    return tags[:limit]


def extract_hook_tags(hook: str) -> list[str]:
    """Derive clean self-matching tags from an upcoming hook text instead of reusing prior episode tags."""
    return clean_domain_tags(hook, limit=5)


def parse_video_md(md_path: Path) -> dict[str, Any]:
    text = md_path.read_text(encoding="utf-8", errors="ignore")
    date_str = md_path.parent.name
    slot = md_path.stem.replace("video-", "")

    header = ""
    for line in text.splitlines():
        if line.startswith("# "):
            header = line[2:].strip()
            break

    main_title = ""
    m_title = re.search(r"\*\*主标题[^*]*\*\*[：:]\s*\n\s*(.+)", text)
    if m_title:
        main_title = m_title.group(1).strip().strip("`")

    next_hook = ""
    m_hook = re.search(r"\*\*下期埋钩待填\*\*[：:]\s*(.+)", text)
    if m_hook:
        val = m_hook.group(1).strip()
        val = re.sub(r"[（(]建议后续[^）)]*[）)]\s*$", "", val).strip()
        if val and not re.match(r"^(无|暂无|N/A|-|已完结|已承接)", val, re.IGNORECASE):
            next_hook = val

    raw_tags: list[str] = []
    for m in re.finditer(r"#([^\s#`]+)", text):
        raw_tags.append(m.group(1).strip())
    m_yt = re.search(r"\*\*YouTube[^*]*\*\*[：:]\s*\n\s*`([^`]+)`", text)
    if m_yt:
        raw_tags.extend(t.strip() for t in m_yt.group(1).split(",") if t.strip())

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


def parse_article_md(md_path: Path) -> dict[str, Any]:
    text = md_path.read_text(encoding="utf-8", errors="ignore")
    date_str = md_path.parent.name
    slot = md_path.stem.replace("article-", "").replace("draft-", "")

    title = ""
    for line in text.splitlines():
        if line.startswith("# "):
            title = line[2:].strip()
            break

    raw_tags = [m.group(1).strip() for m in re.finditer(r"#([^\s#`]+)", text)]
    specific_tags = [t for t in raw_tags if t not in GENERIC_TAGS]

    return {
        "date": date_str,
        "slot": slot,
        "path": str(md_path),
        "title": title,
        "tags": raw_tags,
        "specific_tags": specific_tags,
    }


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


def pick_i2v_source_image(
    topic: str,
    tags: list[str],
    image_bank: list[dict[str, Any]],
    used_ids: set[str],
    public_dir: Path = VIDEO_ENGINE_DIR / "public",
) -> dict[str, Any] | None:
    """Select the best matching local image_bank PNG as first frame for I2V B-roll generation."""
    haystack = (topic + " " + " ".join(tags)).lower()
    expanded: set[str] = set()
    for eng_key, zh_list in BILINGUAL_SYNONYMS.items():
        if any(w in haystack for w in zh_list):
            expanded.add(eng_key)

    best_score = -1
    best_item: dict[str, Any] | None = None
    for item in image_bank:
        item_id = str(item.get("id", ""))
        rel_path = str(item.get("path", "")).strip()
        if not item_id or not rel_path:
            continue
        abs_path = public_dir / rel_path
        if not abs_path.is_file():
            continue
        item_tags = [str(t).lower() for t in item.get("tags", []) if str(t).strip()]
        score = sum(2 for t in item_tags if t in haystack or t in expanded)
        if item_id not in used_ids:
            score += 1
        if score > best_score:
            best_score = score
            best_item = {**item, "_abs_path": str(abs_path)}
    return best_item


def build_i2v_prompt(topic: str, tags: list[str]) -> str:
    """Build a pure-English motion-focused prompt for Image-to-Video B-roll generation."""
    base_motion = DARK_BROLL_I2V_MOTION_PROMPT
    haystack = (topic + " " + " ".join(tags)).lower()
    if any(k in haystack for k in ("网络", "wifi", "router", "信号", "network")):
        return f"Gentle concentric cyan light ripples expanding smoothly outward. {base_motion}"
    if any(k in haystack for k in ("语音", "语气", "耳机", "音频", "voice", "audio")):
        return f"Soft translucent soundwave ripples gliding gracefully through the air. {base_motion}"
    if any(k in haystack for k in ("电池", "快充", "发热", "battery", "charge", "thermal")):
        return f"Warm amber energy glow pulsing subtly along metallic edges. {base_motion}"
    return base_motion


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


def find_quarantine_backfill_items(
    quarantine_dir: Path,
    existing_image_bank: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Detect images quarantined for garbled text that are still missing from manifest.json."""
    if not quarantine_dir.is_dir():
        return []
    existing_ids = {str(x.get("id", "")) for x in existing_image_bank}
    results: list[dict[str, Any]] = []
    for png in sorted(quarantine_dir.glob("*.png")):
        asset_id = png.stem
        if asset_id in existing_ids:
            continue
        human_words = re.sub(r"^vimg_\d+_?", "", asset_id).replace("_", " ").strip() or asset_id
        tags = clean_domain_tags(human_words, limit=5)
        prompt, neg_extra, _ = apply_diagnostic_refinement(
            build_english_visual_prompt(human_words, tags, "image_bank"),
            {"all_categories": ["garbled_text"]},
        )
        results.append(
            {
                "id": asset_id,
                "kind": "image_bank",
                "priority": "P0_QUARANTINE_REPLACE",
                "source_episode": f"quarantine:{asset_id}",
                "topic": f"replace garbled {human_words}",
                "tags": tags,
                "retry_attempt": 1,
                "prompt": prompt,
                "negative_prompt_extra": neg_extra,
                "prompt_patches": ["garbled_text"],
            }
        )
    return results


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


def collect_recent_articles(article_dir: Path, days: int | None) -> list[dict[str, Any]]:
    cutoff: dt.date | None = None
    if days is not None and days > 0:
        cutoff = dt.date.today() - dt.timedelta(days=days)

    articles: list[dict[str, Any]] = []
    if not article_dir.is_dir():
        return articles

    for day_dir in sorted(article_dir.iterdir()):
        if not day_dir.is_dir() or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day_dir.name):
            continue
        if cutoff is not None:
            try:
                d = dt.date.fromisoformat(day_dir.name)
                if d < cutoff:
                    continue
            except ValueError:
                continue
        for md_file in sorted(day_dir.glob("article-*.md")):
            articles.append(parse_article_md(md_file))
    return articles


def load_article_covers(manifest_path: Path = ARTICLE_COVERS_MANIFEST_PATH) -> list[dict[str, Any]]:
    if not manifest_path.is_file():
        return []
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
        return data.get("covers", []) if isinstance(data, dict) else []
    except Exception:
        return []


def build_article_cover_plan_items(
    articles: list[dict[str, Any]],
    existing_covers: list[dict[str, Any]],
    limit: int,
) -> list[dict[str, Any]]:
    """Plan natural-light 16:9 editorial cover images for recent article topics lacking exact coverage."""
    next_idx = next_sequence_index(existing_covers, "acov")
    items: list[dict[str, Any]] = []
    seen_concepts: set[str] = set()

    # Prioritize newest articles first; generate distinct concept scenes rather than reusing identical prompts
    for art in reversed(articles):
        if len(items) >= limit:
            break
        title = art.get("title", "").strip()
        if not title:
            continue
        src_ep = f"article:{art['date']}-{art['slot']}"
        tags = clean_domain_tags(title, art.get("specific_tags", []), limit=5)
        prompt = build_english_visual_prompt(title, tags, "article_covers")
        # Deduplicate by rendered scene prompt so one batch covers diverse article themes
        if prompt in seen_concepts:
            continue
        seen_concepts.add(prompt)
        asset_id = slugify_id("acov", next_idx, " ".join(t for t in tags if not has_cjk(t)) or title)
        items.append(
            {
                "id": asset_id,
                "kind": "article_covers",
                "priority": "P1_ARTICLE_COVER",
                "source_episode": src_ep,
                "topic": title,
                "tags": tags,
                "retry_attempt": 1,
                "prompt": prompt,
            }
        )
        next_idx += 1
    return items


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Scan recent video/article episodes & hooks for asset coverage gaps and emit asset_plan.json"
    )
    parser.add_argument("--days", type=int, default=30, help="Scan episodes from the last N days (0 = all)")
    parser.add_argument("--limit", type=int, default=12, help="Max planned assets to emit (default 12)")
    parser.add_argument(
        "--kind",
        choices=("image_bank", "broll_bank", "both", "article_covers", "all"),
        default="both",
        help="Target asset bank(s) to plan for",
    )
    parser.add_argument(
        "--broll-mode",
        choices=("t2v", "i2v"),
        default="t2v",
        help="B-roll generation mode: t2v (Wan2.1 text-to-video) or i2v (image_bank first-frame to video)",
    )
    parser.add_argument(
        "--no-quarantine",
        action="store_true",
        help="Skip P0 backfill jobs for PNGs sitting in quarantine_garbled_text/",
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
    article_covers = load_article_covers()
    rejected_history = load_rejected_history()

    want_image = args.kind in ("image_bank", "both", "all")
    want_broll = args.kind in ("broll_bank", "both", "all")
    want_article = args.kind in ("article_covers", "all")

    episodes = collect_recent_episodes(VIDEO_DIR, None if args.days <= 0 else args.days) if (want_image or want_broll) else []
    articles = collect_recent_articles(ARTICLE_DIR, None if args.days <= 0 else args.days) if want_article else []
    next_img_idx = next_sequence_index(image_bank, "vimg")
    next_broll_idx = next_sequence_index(broll_bank, "colab_broll")
    used_i2v_sources: set[str] = set()

    plan_items: list[dict[str, Any]] = []
    skipped_circuit: list[str] = []
    seen_topics: set[str] = set()

    def make_plan_item(
        *, kind: str, asset_id: str, priority: str, src_ep: str, topic: str, tags: list[str]
    ) -> dict[str, Any] | None:
        rej_rec = find_rejection_record(rejected_history, kind, topic, src_ep)
        prior_attempts = int(rej_rec.get("attempts", 0)) if rej_rec else 0
        if args.max_retries > 0 and prior_attempts >= args.max_retries:
            skipped_circuit.append(f"[{kind}] {src_ep} ({topic[:24]}...) failed {prior_attempts}x >= max_retries={args.max_retries}")
            return None
        base_prompt = build_english_visual_prompt(topic, tags, kind)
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

    # Priority 0: Backfill images quarantined for garbled text
    if want_image and not args.no_quarantine:
        for q_item in find_quarantine_backfill_items(QUARANTINE_GARBLED_DIR, image_bank):
            if len(plan_items) >= args.limit:
                break
            plan_items.append(q_item)

    # Priority 1: Upcoming teased hooks (`下期埋钩待填`) from newest to oldest
    for ep in reversed(episodes):
        hook = ep.get("next_hook", "")
        if not hook or hook in seen_topics:
            continue
        src_ep = f"{ep['date']}-{ep['slot']}"
        img_hits = match_bank_items(hook, [], image_bank, source_episode=src_ep)
        if want_image and len(img_hits) == 0 and len(plan_items) < args.limit:
            item = make_plan_item(
                kind="image_bank",
                asset_id=slugify_id("vimg", next_img_idx, hook),
                priority="P1_UPCOMING_HOOK",
                src_ep=src_ep,
                topic=hook,
                tags=extract_hook_tags(hook),
            )
            if item is not None:
                plan_items.append(item)
                next_img_idx += 1
            seen_topics.add(hook)

    # Priority 2: Recent video episodes with zero image_bank or zero broll_bank match
    for ep in reversed(episodes):
        title = ep["title"]
        if not title or title in seen_topics:
            continue
        src_ep = f"{ep['date']}-{ep['slot']}"
        img_hits = match_bank_items(title, ep["specific_tags"], image_bank, source_episode=src_ep)
        broll_hits = match_bank_items(title, ep["specific_tags"], broll_bank, source_episode=src_ep)
        clean_tags = clean_domain_tags(title, ep["specific_tags"], limit=5)

        if want_image and len(img_hits) == 0 and len(plan_items) < args.limit:
            item = make_plan_item(
                kind="image_bank",
                asset_id=slugify_id("vimg", next_img_idx, " ".join(t for t in clean_tags if not has_cjk(t)) or title),
                priority="P2_EPISODE_GAP",
                src_ep=src_ep,
                topic=title,
                tags=clean_tags,
            )
            if item is not None:
                plan_items.append(item)
                next_img_idx += 1
            seen_topics.add(title)

        if want_broll and len(broll_hits) == 0 and len(plan_items) < args.limit:
            src_img = (
                pick_i2v_source_image(title, clean_tags, image_bank, used_i2v_sources)
                if args.broll_mode == "i2v"
                else None
            )
            if src_img is not None:
                used_i2v_sources.add(str(src_img["id"]))
                item = make_plan_item(
                    kind="broll_bank",
                    asset_id=slugify_id("colab_broll", next_broll_idx, " ".join(t for t in clean_tags if not has_cjk(t)) or title),
                    priority="P2_BROLL_I2V_GAP",
                    src_ep=src_ep,
                    topic=title,
                    tags=clean_tags,
                )
                if item is not None:
                    item["mode"] = "i2v"
                    item["source_image_id"] = str(src_img["id"])
                    item["source_image_path"] = str(src_img["_abs_path"])
                    item["prompt"] = build_i2v_prompt(title, clean_tags)
                    plan_items.append(item)
                    next_broll_idx += 1
                seen_topics.add(title)
            else:
                item = make_plan_item(
                    kind="broll_bank",
                    asset_id=slugify_id("colab_broll", next_broll_idx, " ".join(t for t in clean_tags if not has_cjk(t)) or title),
                    priority="P2_BROLL_GAP",
                    src_ep=src_ep,
                    topic=title,
                    tags=clean_tags,
                )
                if item is not None:
                    item["mode"] = "t2v"
                    plan_items.append(item)
                    next_broll_idx += 1
                seen_topics.add(title)

    # Article covers (16:9 natural daylight photography)
    if want_article and len(plan_items) < args.limit:
        remaining = args.limit - len(plan_items)
        plan_items.extend(build_article_cover_plan_items(articles, article_covers, limit=remaining))

    for msg in skipped_circuit:
        print(f"[SKIP][CIRCUIT-BREAKER] {msg}")

    payload = {
        "generatedAt": dt.datetime.now().isoformat(timespec="seconds"),
        "scannedEpisodes": len(episodes),
        "scannedArticles": len(articles),
        "existingCounts": {
            "image_bank": len(image_bank),
            "broll_bank": len(broll_bank),
            "article_covers": len(article_covers),
        },
        "plannedCount": len(plan_items),
        "items": plan_items,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(f"[SCAN] Scanned {len(episodes)} video episodes, {len(articles)} articles (last {args.days} days)")
    print(f"[BANK] Existing image_bank={len(image_bank)}, broll_bank={len(broll_bank)}, article_covers={len(article_covers)}")
    print(f"[PLAN] Wrote {len(plan_items)} candidate asset jobs -> {args.out}")
    for item in plan_items[:12]:
        print(f"  - [{item['kind']}] {item['id']} ({item['priority']} / {item['source_episode']}): {item['topic']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
