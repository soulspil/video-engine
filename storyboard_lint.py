#!/usr/bin/env python3
"""
storyboard_lint.py - Stage 4A 分镜硬校验脚本（纯 Python 3 标准库，零外部依赖）
用法:
  python storyboard_lint.py storyboard-1430.json
  python storyboard_lint.py storyboard-1430.json --script script-1430.md --registry src/remotion/registry.json --json
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

_ENGINE_DIR = str(Path(__file__).resolve().parent)
if _ENGINE_DIR not in sys.path:
    sys.path.insert(0, _ENGINE_DIR)

from script_lint import (  # noqa: E402
    CRITICAL_TTS_POLYPHONES,
    HIGH_RISK_POLYPHONES,
    POLYPHONE_MARK_RE,
    extract_voiceover,
    find_long_unpunctuated_clauses,
    strip_polyphone_marks,
)

DEFAULT_TEMPLATES = {
    "HookImpact",
    "ChatDemo",
    "DocZoomFocus",
    "VisualMetaphor",
    "CompareSplit",
    "ActionCard",
    "HeroMetric",
    "EvidenceCard",
    "TerminalLog",
    "DiagramFlow",
    "DataTrendChart",
    "SettingsSpecCard",
}
HIGH_DENSITY_NON_LIST_TEMPLATES = {
    "HeroMetric",
    "EvidenceCard",
    "TerminalLog",
    "DiagramFlow",
    "DataTrendChart",
    "SettingsSpecCard",
    "VisualMetaphor",
    "ChatDemo",
    "DocZoomFocus",
}
ALLOWED_HIGHLIGHT_STYLES = {"pop_yellow", "pill_red", "pill_accent"}

ALLOWED_SFX = {
    "soft_whoosh",
    "pop",
    "typing",
    "marker_highlight",
    "low_thud",
    "ding",
    "click",
    "particle_pour",
}

ALLOWED_TRIGGERS = {"scene_start", "keyword", "scene_end"}
ALLOWED_ASSET_TYPES = {"doc_screenshot", "ui_mockup", "svg", "none", "broll_video", "icon_3d", "image_bank"}
ALLOWED_PLATFORM_PRESETS = {"bilingual", "zh-only", "clean"}
ALLOWED_THEME_PRESETS = {"cyber_real", "geek_screen", "contrast_split", "editorial_light"}
STATIC_BANK_PREFIX = "assets/static_bank/"
STATIC_BANK_ICONS_PREFIX = "assets/static_bank/icons_3d/"
STATIC_BANK_INTRO_PREFIX = "assets/static_bank/intro_bg/"
STATIC_BANK_IMAGE_PREFIX = "assets/static_bank/image_bank/"
MIDDLE_IMAGE_BANK_TEMPLATES = {
    "HookImpact",
    "VisualMetaphor",
    "CompareSplit",
    "HeroMetric",
    "DiagramFlow",
    "DataTrendChart",
    "SettingsSpecCard",
    "TerminalLog",
    "ChatDemo",
    "ActionCard",
}
RASTER_PHOTO_EXTS = (".jpg", ".jpeg")


def normalize_static_bank_path(raw_path: Any) -> str:
    """Normalize optional public/ or leading slashes on static_bank asset paths."""
    p = str(raw_path or "").strip().replace("\\", "/")
    if "/public/" in p:
        p = p.split("/public/", 1)[1]
    elif p.startswith("public/"):
        p = p[len("public/"):]
    return p.lstrip("/")

MAX_SCREEN_UNITS = 14
MAX_SINGLE_ONSCREEN_UNITS = 10
MAX_ZH_SUBTITLE_CHARS = 14
MAX_EN_SUBTITLE_WORDS = 12
WARN_EN_SUBTITLE_WORDS = 10
MAX_HIGHLIGHT_ZH_CHARS_ERROR = 5
WARN_HIGHLIGHT_ZH_CHARS = 4
MAX_MIXED_HIGHLIGHT_ZH_CHARS = 3
MAX_BGM_VOLUME = 0.18
MIN_SUBTITLE_BOTTOM_OFFSET = 288
MIN_SCRIPT_SIMILARITY = 0.85
MIN_SUBTITLE_NARRATION_SIMILARITY = 0.85
WARN_TOTAL_ZH_CHARS = 240

TRAILING_BAD_ZH = re.compile(r"[，。；：、,.:;]+$")
TRAILING_BAD_EN = re.compile(r"[,.:;，。；：、]+$")
SCRIPT_SECTION_RE = re.compile(r"^##\s+.*(?:口播|分镜|脚本)")
POLYPHONE_RESTORE_RE = re.compile(r"\{([^|{}\n]+)\|[^}]+\}")
STANDARD_CODE_RE = re.compile(
    r"\b(?:IEEE|IEC|ISO|RFC|ANSI|NIST|GB/T|GB|YD/T|ITU)\s*[-/]?\s*\d+(?:[.-]\d+)*\b",
    re.IGNORECASE,
)
PCT_VALUE_RE = re.compile(r"(?<![A-Za-z\d.])(\d+(?:\.\d+)?)\s*%")
TTS_SPLIT_NUM_UNIT_RE = re.compile(
    r"(?:分之[零一二三四五六七八九十百千万亿\d]+|[零一二三四五六七八九十百千万亿两几半\d]+)\s*[，、,\s/]+\s*(?:秒|毫秒|分钟|小时|天|年|次|倍|个|项|步|条|帧|层|核|路|赫兹)"
)
BIO_MISCONCEPTION_RE = re.compile(
    r"瞳孔[^。！？\n]{0,18}(?:跟着[猛快]?缩|高频收缩|每秒.*缩|随.*闪.*缩)"
)
SYSTEM_SETTING_TERMS_RE = re.compile(
    r"辅助功能|降低白点值|防闪烁|类\s*DC\s*调光|显示设置|控制中心|开发者选项"
)
PLATFORM_TAG_RE = re.compile(
    r"苹果|iPhone|iOS|iPad|安卓|Android|鸿蒙|HarmonyOS|Windows|Mac|macOS|Linux",
    re.IGNORECASE,
)
MIN_FINAL_PAUSE_AFTER_MS = 350
# Detect visual directions that risk triggering AI-generated garbled UI/menu text
AI_UI_TEXT_RISK_RE = re.compile(
    r"(?:高清屏幕文字|密集(?:参数|文字|菜单)|手机设置页(?:截图|文字|界面)|系统设置(?:菜单|界面)|参数(?:表|页)(?:截图|文字)|菜单列表文字)"
)
# Non-CLI/non-code scenes must NOT be routed into TerminalLog
NON_CLI_TERMINAL_RISK_RE = re.compile(
    r"(?:手机设置|指纹设置|布光|实拍|核对清单|人工终审|合同终审|开关路径|点击设置|菜单路径|防闪烁|亮度调节|护眼)"
)
TITLE_COUNT_RE = re.compile(r"(?:认准|锁定|记住|看这|只需|必查|就这)\s*([2-9]|[二三四五六七八九两])\s*(?:个|项|条|步|类|款)")
_ZH_NUM_VAL = {"两": 2, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
EN_NUM_TOKEN_RE = re.compile(r"\d+(?:\.\d+)?%?")


def validate_en_srt_alignment(zh_lines: list[str], en_lines: list[str]) -> list[str]:
    """Check numeric/punctuation alignment between Chinese narration lines and English SRT lines."""
    issues: list[str] = []
    if len(zh_lines) != len(en_lines):
        issues.append(f"中英字幕条目数不一致（zh={len(zh_lines)} vs en={len(en_lines)}）")
    for idx, (zh, en) in enumerate(zip(zh_lines, en_lines)):
        zh_nums = Counter(EN_NUM_TOKEN_RE.findall(zh))
        en_nums = Counter(EN_NUM_TOKEN_RE.findall(en))
        missing = zh_nums - en_nums
        if missing:
            issues.append(f"subtitles[{idx}] 英文疑似漏译数字：{dict(missing)}（zh='{zh}' / en='{en}'）")
        if ("？" in zh or "?" in zh) and "?" not in en:
            issues.append(f"subtitles[{idx}] 中文含问号但英文缺少 '?'（en='{en}'）")
    return issues


def _collect_visual_strings(obj: Any, skip_keys: set[str] | None = None) -> list[tuple[str, str]]:
    """Collect (key_path, text) pairs from visual props/onScreenText."""
    results: list[tuple[str, str]] = []
    if skip_keys is None:
        skip_keys = {"narration", "captions", "sfxTriggersMs", "audio", "subtitles", "dynamicRange"}

    def _walk(node: Any, path: str) -> None:
        if isinstance(node, dict):
            for k, v in node.items():
                if k in skip_keys:
                    continue
                _walk(v, f"{path}.{k}" if path else str(k))
        elif isinstance(node, list):
            for idx, item in enumerate(node):
                _walk(item, f"{path}[{idx}]")
        elif isinstance(node, str) and node.strip():
            results.append((path, node.strip()))

    _walk(obj, "")
    return results


def count_display_units(texts: list[str]) -> int:
    joined = " ".join(texts)
    cjk = re.findall(r"[\u4e00-\u9fff]", joined)
    tokens = re.findall(r"[A-Za-z0-9]+(?:[.%:/-][A-Za-z0-9]+)*", joined)
    return len(cjk) + len(tokens)


def normalize_for_compare(text: str) -> str:
    restored = POLYPHONE_RESTORE_RE.sub(r"\1", text)
    return re.sub(r"[\s，。！？、；：,.!?;:\"'“”‘’（）()\[\]【】—\-…·]+", "", restored).lower()


def extract_spoken_polyphone_marks(md_text: str) -> Counter[str]:
    """Extract Counter of raw {char|pinyin(|tts)} marks from spoken voiceover lines."""
    spoken_lines, _ = extract_voiceover(md_text, raw_mode=False)
    marks: Counter[str] = Counter()
    for _, line in spoken_lines:
        for m in POLYPHONE_MARK_RE.finditer(line):
            marks[m.group(0)] += 1
    return marks


def extract_spoken_text_from_script(md_text: str) -> str:
    raw_lines = md_text.splitlines()
    has_script_section = any(SCRIPT_SECTION_RE.match(ln.strip()) for ln in raw_lines)

    lines: list[str] = []
    in_script_section = not has_script_section
    in_code_fence = False
    for raw_line in raw_lines:
        line = raw_line.strip()
        if line.startswith("```"):
            in_code_fence = not in_code_fence
            continue
        if has_script_section and not in_code_fence and re.match(r"^##\s+", line):
            if not in_script_section and SCRIPT_SECTION_RE.match(line):
                in_script_section = True
                continue
            if in_script_section:
                break
        if not in_script_section or in_code_fence:
            continue
        if (
            not line
            or line.startswith("#")
            or line.startswith(">")
            or line.startswith("---")
            or line.startswith("- ")
            or line.startswith("* ")
            or line.startswith("<!--")
        ):
            continue
        line = re.sub(r"\[[^\]]*\]", "", line)
        line = re.sub(r"【[^】]*】", "", line)
        line = POLYPHONE_RESTORE_RE.sub(r"\1", line)
        line = line.strip()
        if line:
            lines.append(line)
    return "".join(lines)


def load_allowed_templates(registry_path: Path | None) -> set[str]:
    if not registry_path or not registry_path.exists():
        return DEFAULT_TEMPLATES
    try:
        data = json.loads(registry_path.read_text(encoding="utf-8"))
        if isinstance(data, list):
            names = {item["name"] for item in data if isinstance(item, dict) and "name" in item}
            return names or DEFAULT_TEMPLATES
        if isinstance(data, dict):
            if "components" in data:
                comps = data["components"]
                if isinstance(comps, list):
                    names = {c["name"] for c in comps if isinstance(c, dict) and "name" in c}
                    return names or DEFAULT_TEMPLATES
                if isinstance(comps, dict):
                    names = {str(k) for k in comps.keys() if str(k).strip()}
                    return names or DEFAULT_TEMPLATES
            return set(data.keys()) or DEFAULT_TEMPLATES
    except Exception:
        return DEFAULT_TEMPLATES
    return DEFAULT_TEMPLATES


class Linter:
    def __init__(self, allowed_templates: set[str]) -> None:
        self.allowed_templates = allowed_templates
        self.errors: list[dict[str, str]] = []
        self.warnings: list[dict[str, str]] = []

    def error(self, path: str, message: str) -> None:
        self.errors.append({"level": "ERROR", "path": path, "message": message})

    def warn(self, path: str, message: str) -> None:
        self.warnings.append({"level": "WARN", "path": path, "message": message})

    def validate(self, data: Any, script_path: Path | None = None, storyboard_path: Path | None = None) -> None:
        if not isinstance(data, dict):
            self.error("$", "根节点必须是 JSON 对象")
            return

        for field in ("episodeId", "title", "videoConfig", "audioConfig", "scenes"):
            if field not in data:
                self.error(f"$.{field}", f"缺少必填字段: {field}")

        vc = data.get("videoConfig")
        if isinstance(vc, dict):
            if vc.get("width") != 1080 or vc.get("height") != 1920:
                self.error("$.videoConfig", "竖屏视频尺寸必须锁定为 1080x1920")
            bottom_offset = vc.get("subtitleBottomOffset")
            if (
                isinstance(bottom_offset, bool)
                or not isinstance(bottom_offset, (int, float))
                or bottom_offset < MIN_SUBTITLE_BOTTOM_OFFSET
            ):
                self.error(
                    "$.videoConfig.subtitleBottomOffset",
                    f"字幕距底安全区必须 >= {MIN_SUBTITLE_BOTTOM_OFFSET}px（避免被 TikTok/Shorts 底部 UI 遮挡）",
                )
            platform_preset = vc.get("platformPreset")
            if platform_preset is not None:
                if (
                    not isinstance(platform_preset, str)
                    or platform_preset not in ALLOWED_PLATFORM_PRESETS
                ):
                    self.error(
                        "$.videoConfig.platformPreset",
                        f"非法字幕预设 '{platform_preset}'，仅允许: {sorted(ALLOWED_PLATFORM_PRESETS)}（v2.1 标准纯中文硬字幕+en.srt 请设为 'zh-only'）",
                    )
            theme_preset = vc.get("themePreset")
            if theme_preset is not None:
                if (
                    not isinstance(theme_preset, str)
                    or theme_preset not in ALLOWED_THEME_PRESETS
                ):
                    self.error(
                        "$.videoConfig.themePreset",
                        f"非法视觉主题预设 '{theme_preset}'，仅允许: {sorted(ALLOWED_THEME_PRESETS)}",
                    )
            if "introBgPath" in vc:
                self.error(
                    "$.videoConfig.introBgPath",
                    "非法字段 introBgPath（渲染层主字段为 introBgVideo），请改用 introBgVideo",
                )
            intro_ms = vc.get("introMs")
            if intro_ms is not None and (isinstance(intro_ms, bool) or not isinstance(intro_ms, (int, float)) or intro_ms < 0):
                self.error(
                    "$.videoConfig.introMs",
                    "videoConfig.introMs 必须为非负数字（推荐 0 零延迟冷启动开口）",
                )
            elif isinstance(intro_ms, (int, float)) and not isinstance(intro_ms, bool) and intro_ms > 0:
                self.warn(
                    "$.videoConfig.introMs",
                    f"当前 videoConfig.introMs={intro_ms} > 0，短视频冷启动推荐设为 0 以消除前 0.5 秒静音跳出风险",
                )
            intro_bg_video = vc.get("introBgVideo")
            if (
                not isinstance(intro_ms, bool)
                and isinstance(intro_ms, (int, float))
                and intro_ms > 0
                and not intro_bg_video
                and not vc.get("introImagePath")
            ):
                self.error(
                    "$.videoConfig",
                    "已开启 introMs > 0 时必须配置有效的 introBgVideo（推荐 static_bank/intro_bg/*.mp4）或 introImagePath",
                )
            if intro_bg_video is not None:
                if not isinstance(intro_bg_video, str) or not intro_bg_video.strip():
                    self.error("$.videoConfig.introBgVideo", "introBgVideo 必须为非空字符串路径")
                else:
                    norm_intro = normalize_static_bank_path(intro_bg_video)
                    if norm_intro.lower().endswith(RASTER_PHOTO_EXTS) or norm_intro.lower().endswith(".png"):
                        self.error("$.videoConfig.introBgVideo", "introBgVideo 严禁使用静态图片（.jpg/.jpeg/.png），必须为 static_bank/intro_bg/*.mp4")
                    elif not (norm_intro.startswith(STATIC_BANK_INTRO_PREFIX) and norm_intro.lower().endswith(".mp4")):
                        self.error(
                            "$.videoConfig.introBgVideo",
                            f"introBgVideo 必须指向 {STATIC_BANK_INTRO_PREFIX}*.mp4，当前值: '{intro_bg_video}'",
                        )
        elif "videoConfig" in data:
            self.error("$.videoConfig", "videoConfig 必须是 JSON 对象")

        ac = data.get("audioConfig")
        if isinstance(ac, dict):
            bgm_vol = ac.get("bgmVolume")
            if (
                isinstance(bgm_vol, bool)
                or not isinstance(bgm_vol, (int, float))
                or bgm_vol > MAX_BGM_VOLUME
                or bgm_vol < 0
            ):
                self.error(
                    "$.audioConfig.bgmVolume",
                    f"BGM 音量必须在 0 ~ {MAX_BGM_VOLUME} 之间，禁止压过人声",
                )
            elif bgm_vol > 0.15:
                self.warn("$.audioConfig.bgmVolume", "建议将 BGM 音量控制在 0.08 ~ 0.15 之间")
        elif "audioConfig" in data:
            self.error("$.audioConfig", "audioConfig 必须是 JSON 对象")

        scenes = data.get("scenes")
        if not isinstance(scenes, list) or len(scenes) == 0:
            self.error("$.scenes", "scenes 必须是非空数组")
            return

        if not (4 <= len(scenes) <= 10):
            self.error("$.scenes", f"分镜幕数应为 4~10 幕，当前为 {len(scenes)} 幕")
        elif not (6 <= len(scenes) <= 8):
            self.warn("$.scenes", f"建议 45 秒科普拆为 6~8 幕，当前为 {len(scenes)} 幕")

        seen_ids: set[str] = set()
        prev_template: str | None = None
        high_density_count = 0
        all_narrations: list[str] = []
        chapter_groups: list[dict[str, Any]] = []
        closed_chapters: set[str] = set()
        scene_visual_entries: list[tuple[str, list[tuple[str, str]]]] = []
        used_image_bank_paths: dict[str, str] = {}
        prev_used_image_bank = False
        mid_has_image_bank = False
        mid_has_visual_asset = False

        for idx, scene in enumerate(scenes):
            prefix = f"$.scenes[{idx}]"
            if not isinstance(scene, dict):
                self.error(prefix, "每个分镜必须是对象")
                continue

            sid = scene.get("sceneId")
            if not isinstance(sid, str) or not sid.strip():
                self.error(f"{prefix}.sceneId", "缺少有效的 sceneId")
            elif sid in seen_ids:
                self.error(f"{prefix}.sceneId", f"sceneId 重复: {sid}")
            else:
                seen_ids.add(sid)

            raw_ch = scene.get("chapter") or scene.get("chapterId")
            if not isinstance(raw_ch, str) or not raw_ch.strip():
                self.error(
                    f"{prefix}.chapter",
                    "缺少必填字段 chapter（如 '痛点'/'原理'/'避坑'），禁止依赖自动比例切分导致顶部章节导航滞后",
                )
            else:
                ch_name = raw_ch.strip()
                if not chapter_groups or chapter_groups[-1]["label"] != ch_name:
                    if ch_name in closed_chapters:
                        self.error(
                            f"{prefix}.chapter",
                            f"章节 '{ch_name}' 顺序回跳（同一章节必须连续聚簇，不得拆散后回跳）",
                        )
                    if chapter_groups:
                        closed_chapters.add(chapter_groups[-1]["label"])
                    chapter_groups.append({"label": ch_name, "start": idx, "end": idx})
                else:
                    chapter_groups[-1]["end"] = idx

            tpl = scene.get("visualTemplate")
            if tpl not in self.allowed_templates:
                self.error(
                    f"{prefix}.visualTemplate",
                    f"非法组件名 '{tpl}'，仅允许: {sorted(self.allowed_templates)}",
                )
            else:
                if tpl in HIGH_DENSITY_NON_LIST_TEMPLATES:
                    tprops_hd = scene.get("templateProps") if isinstance(scene.get("templateProps"), dict) else scene.get("props")
                    if tpl == "DocZoomFocus" and isinstance(tprops_hd, dict) and not (
                        tprops_hd.get("focusBox") or tprops_hd.get("asset") or tprops_hd.get("highlightSequence")
                    ):
                        pass
                    else:
                        high_density_count += 1
                if prev_template == tpl:
                    self.error(
                        f"{prefix}.visualTemplate",
                        f"禁止连续两幕使用相同组件 '{tpl}'（与上一幕重复）",
                    )
                if idx == 0 and tpl not in ("HookImpact", "HeroMetric", "EvidenceCard"):
                    self.warn(f"{prefix}.visualTemplate", "第 1 幕建议使用 HookImpact / HeroMetric / EvidenceCard 制造前 3 秒钩子")
                if idx == len(scenes) - 1 and tpl == "ActionCard":
                    self.warn(f"{prefix}.visualTemplate", "尾幕使用 ActionCard 易出现『总结清单』滑走信号，建议改用 CompareSplit / HeroMetric / HookImpact 强结论快刀收尾")
                if tpl == "TerminalLog":
                    tprops_tl = scene.get("templateProps") if isinstance(scene.get("templateProps"), dict) else scene.get("props")
                    tl_text = " ".join(
                        str(x)
                        for x in (
                            scene.get("zone1Title", ""),
                            scene.get("visualDirection", ""),
                            (tprops_tl.get("title", "") if isinstance(tprops_tl, dict) else ""),
                        )
                    )
                    if NON_CLI_TERMINAL_RISK_RE.search(tl_text) and not re.search(
                        r"终端|命令行|CLI|Shell|Python|JSON|API|脚本|代码|日志|git|curl",
                        tl_text,
                        re.IGNORECASE,
                    ):
                        self.error(
                            f"{prefix}.visualTemplate",
                            "禁止将手机设置/实拍技巧/人工核对清单强套 TerminalLog 终端模板，请改用 SettingsSpecCard / ActionCard / DocZoomFocus",
                        )
                prev_template = tpl

            narration = scene.get("narration")
            if not isinstance(narration, str) or not narration.strip():
                self.error(f"{prefix}.narration", "narration 不能为空")
                narration = ""
                display_narration = ""
            else:
                all_narrations.append(narration)
                for pm in POLYPHONE_MARK_RE.finditer(narration):
                    if not pm.group(1).strip() or not pm.group(2).strip():
                        self.error(
                            f"{prefix}.narration",
                            f"多音字标注格式错误: `{pm.group(0)}`（应为 `{{原字|拼音}}` 或 `{{原字|拼音|TTS替字}}`）",
                        )
                masked_narr = POLYPHONE_MARK_RE.sub("□", narration)
                if "{" in masked_narr or "}" in masked_narr:
                    self.error(
                        f"{prefix}.narration",
                        f"narration 存在格式不完整的多音字花括号: `{narration}`",
                    )
                for pat, tip in CRITICAL_TTS_POLYPHONES:
                    for hm in pat.finditer(masked_narr):
                        self.error(
                            f"{prefix}.narration",
                            f"必标多音字拦截：出现未标注必错词「{hm.group(0)}」（{tip}）",
                        )
                for pat, tip in HIGH_RISK_POLYPHONES:
                    for hm in pat.finditer(masked_narr):
                        self.warn(
                            f"{prefix}.narration",
                            f"多音字提示：出现未标注高危词「{hm.group(0)}」（{tip}）",
                        )
                display_narration = strip_polyphone_marks(narration)

            vdir = scene.get("visualDirection")
            if not isinstance(vdir, str) or len(vdir.strip()) < 12:
                self.error(f"{prefix}.visualDirection", "visualDirection 过于简略，必须写清具体镜头或动画动作")
            else:
                raw_asset_for_dir = scene.get("asset")
                asset_type_for_dir = (
                    raw_asset_for_dir.get("type")
                    if isinstance(raw_asset_for_dir, dict)
                    else None
                )
                if (
                    asset_type_for_dir in {"image_bank", "broll_video"}
                    and tpl not in {"SettingsSpecCard", "DocZoomFocus", "CompareSplit", "ActionCard"}
                    and AI_UI_TEXT_RISK_RE.search(vdir)
                ):
                    self.warn(
                        f"{prefix}.visualDirection",
                        "AI 素材防乱码提示：当前分镜挂载了 AI 图片/视频且描述涉及设置页/参数表/密集屏幕文字，请改用 SettingsSpecCard 等 Remotion 数据驱动组件渲染 UI 文字，AI 底图仅聚焦手持动作/暗光光效/硬件微距/虚化屏幕",
                    )
                narr_zh_len = len(re.findall(r"[\u4e00-\u9fff]", display_narration))
                has_beat_markers = bool(
                    re.search(r"Beat|节拍|->|➔|脉冲|流式|推镜|滚动|高亮|打字|推进|缩放|Lottie", vdir, re.IGNORECASE)
                )
                if narr_zh_len > 9 and not has_beat_markers and len(vdir.strip()) < 20:
                    self.error(
                        f"{prefix}.visualDirection",
                        "本幕预计超过 2.0 秒，visualDirection 必须写明至少 2 个递进动效节拍（禁止静态无变化 > 2.0s）",
                    )
                elif narr_zh_len > 18 and len(vdir.strip()) < 28:
                    self.warn(
                        f"{prefix}.visualDirection",
                        "本幕口播超过 18 字（预计 >4 秒），建议在 visualDirection 中明确写出至少 2 个递进的视觉节拍（Beat）避免静态卡片感",
                    )

            on_screen = scene.get("onScreenText")
            if not isinstance(on_screen, list) or not all(isinstance(x, str) for x in on_screen):
                self.error(f"{prefix}.onScreenText", "onScreenText 必须是字符串数组")
            else:
                total_units = count_display_units(on_screen)
                if total_units > MAX_SCREEN_UNITS:
                    self.error(
                        f"{prefix}.onScreenText",
                        f"屏幕文字超载（{total_units} 单元 > 上限 {MAX_SCREEN_UNITS}），禁止把口播全句搬进画面",
                    )
                if len(on_screen) > 3:
                    self.warn(f"{prefix}.onScreenText", f"单幕文字块偏多（{len(on_screen)} 条），建议不超过 3 条")
                for t_idx, item in enumerate(on_screen):
                    if item.strip().endswith(("。", ".")):
                        self.error(f"{prefix}.onScreenText[{t_idx}]", f"画布大字禁止写成带句号的完整句子: '{item}'")
                    if count_display_units([item]) > MAX_SINGLE_ONSCREEN_UNITS:
                        self.error(
                            f"{prefix}.onScreenText[{t_idx}]",
                            f"单条屏幕文字过长（>{MAX_SINGLE_ONSCREEN_UNITS} 单元）: '{item}'",
                        )

            scene_image_bank_path: str | None = None
            asset = scene.get("asset")
            if asset is None:
                if tpl == "DocZoomFocus":
                    self.error(
                        f"{prefix}.asset",
                        "DocZoomFocus 必须提供所需文档截图路径 (asset.required=true 且 path 非空)",
                    )
                    self.error(
                        f"{prefix}.asset.focusTarget",
                        "DocZoomFocus 必须标明推镜高亮的目标文本/区域 (focusTarget)",
                    )
            else:
                if not isinstance(asset, dict):
                    self.error(f"{prefix}.asset", "asset 必须为对象或 null")
                else:
                    atype = asset.get("type", "none")
                    if atype not in ALLOWED_ASSET_TYPES:
                        self.error(
                            f"{prefix}.asset.type",
                            f"非法素材类型 '{atype}'，仅允许: {sorted(ALLOWED_ASSET_TYPES)}",
                        )
                    raw_path = str(asset.get("path", "")).strip()
                    norm_path = normalize_static_bank_path(raw_path)
                    # v2.2: 允许第 1 幕 (S01 / HookImpact) 挂载 image_bank 全屏底图作为首屏强视觉锚点
                    if tpl == "DocZoomFocus":
                        if asset.get("required") is not True or not str(asset.get("path", "")).strip():
                            self.error(
                                f"{prefix}.asset",
                                "DocZoomFocus 必须提供所需文档截图路径 (asset.required=true 且 path 非空)",
                            )
                        if not str(asset.get("focusTarget", "")).strip():
                            self.error(
                                f"{prefix}.asset.focusTarget",
                                "DocZoomFocus 必须标明推镜高亮的目标文本/区域 (focusTarget)",
                            )
                        norm_doc_p = normalize_static_bank_path(asset.get("path", ""))
                        if atype in {"image_bank", "broll_video", "icon_3d"} or norm_doc_p.startswith(STATIC_BANK_PREFIX):
                            self.error(
                                f"{prefix}.asset",
                                "DocZoomFocus 严禁绑定 static_bank AI 氛围图/挂锁实拍图作为标注底图（易导致悬空红黄标框），请提供真实 ui_mockup/doc_screenshot 或改用 SettingsSpecCard",
                            )
                    if tpl == "VisualMetaphor":
                        if norm_path.lower().endswith(RASTER_PHOTO_EXTS):
                            self.error(
                                f"{prefix}.asset.path",
                                "VisualMetaphor 严禁使用 .jpg/.jpeg 写实照片，仅允许纯代码动效或 assets/static_bank/ 下的 .mp4、icons_3d/*.png 与 image_bank/*.png",
                            )
                        if atype == "broll_video":
                            if not norm_path or not (norm_path.startswith(STATIC_BANK_PREFIX) and norm_path.lower().endswith(".mp4")):
                                self.error(
                                    f"{prefix}.asset.path",
                                    f"broll_video 必须指向 {STATIC_BANK_PREFIX} 下的 .mp4 文件，当前值: '{raw_path}'",
                                )
                            opt_icon = asset.get("iconPath")
                            if opt_icon:
                                norm_icon = normalize_static_bank_path(opt_icon)
                                if norm_icon.lower().endswith(RASTER_PHOTO_EXTS) or not (
                                    norm_icon.startswith(STATIC_BANK_ICONS_PREFIX) and norm_icon.lower().endswith(".png")
                                ):
                                    self.error(
                                        f"{prefix}.asset.iconPath",
                                        f"叠加 iconPath 必须指向 {STATIC_BANK_ICONS_PREFIX}*.png（严禁 .jpg/.jpeg），当前值: '{opt_icon}'",
                                    )
                        elif atype == "icon_3d":
                            if not norm_path or not (norm_path.startswith(STATIC_BANK_ICONS_PREFIX) and norm_path.lower().endswith(".png")):
                                self.error(
                                    f"{prefix}.asset.path",
                                    f"icon_3d 必须指向 {STATIC_BANK_ICONS_PREFIX}*.png（严禁 .jpg/.jpeg），当前值: '{raw_path}'",
                                )
                            opt_broll = asset.get("brollPath")
                            if opt_broll:
                                norm_broll = normalize_static_bank_path(opt_broll)
                                if norm_broll.lower().endswith(RASTER_PHOTO_EXTS) or not (
                                    norm_broll.startswith(STATIC_BANK_PREFIX) and norm_broll.lower().endswith(".mp4")
                                ):
                                    self.error(
                                        f"{prefix}.asset.brollPath",
                                        f"叠加 brollPath 必须指向 {STATIC_BANK_PREFIX}*.mp4（严禁 .jpg/.jpeg），当前值: '{opt_broll}'",
                                    )
                        elif atype == "image_bank":
                            if not norm_path or norm_path.lower().endswith(RASTER_PHOTO_EXTS) or not (
                                norm_path.startswith(STATIC_BANK_IMAGE_PREFIX) and norm_path.lower().endswith(".png")
                            ):
                                self.error(
                                    f"{prefix}.asset.path",
                                    f"image_bank 必须指向 {STATIC_BANK_IMAGE_PREFIX}*.png（严禁 .jpg/.jpeg），当前值: '{raw_path}'",
                                )
                            else:
                                scene_image_bank_path = norm_path
                    elif atype in {"broll_video", "icon_3d"}:
                        self.error(
                            f"{prefix}.asset.type",
                            f"asset.type='{atype}' 仅允许用于 VisualMetaphor 模板",
                        )
                    elif atype == "image_bank":
                        if tpl not in MIDDLE_IMAGE_BANK_TEMPLATES:
                            self.error(
                                f"{prefix}.asset.type",
                                f"asset.type='image_bank' 不支持用于 {tpl} 模板",
                            )
                        elif not norm_path or norm_path.lower().endswith(RASTER_PHOTO_EXTS) or not (
                            norm_path.startswith(STATIC_BANK_IMAGE_PREFIX) and norm_path.lower().endswith(".png")
                        ):
                            self.error(
                                f"{prefix}.asset.path",
                                f"image_bank 必须指向 {STATIC_BANK_IMAGE_PREFIX}*.png（严禁 .jpg/.jpeg），当前值: '{raw_path}'",
                            )
                        else:
                            scene_image_bank_path = norm_path

                    opt_img = asset.get("imagePath")
                    if opt_img:
                        norm_opt_img = normalize_static_bank_path(opt_img)
                        if norm_opt_img.lower().endswith(RASTER_PHOTO_EXTS) or not (
                            norm_opt_img.startswith(STATIC_BANK_IMAGE_PREFIX) and norm_opt_img.lower().endswith(".png")
                        ):
                            self.error(
                                f"{prefix}.asset.imagePath",
                                f"imagePath 必须指向 {STATIC_BANK_IMAGE_PREFIX}*.png（严禁 .jpg/.jpeg），当前值: '{opt_img}'",
                            )
                        elif scene_image_bank_path is None:
                            scene_image_bank_path = norm_opt_img

            tprops_img_check = scene.get("templateProps") if isinstance(scene.get("templateProps"), dict) else scene.get("props")
            if isinstance(tprops_img_check, dict):
                for img_prop_key in ("imageBankPath", "bgImagePath"):
                    img_prop_val = tprops_img_check.get(img_prop_key)
                    if img_prop_val:
                        norm_ip_bg = normalize_static_bank_path(img_prop_val)
                        if tpl not in MIDDLE_IMAGE_BANK_TEMPLATES:
                            self.error(
                                f"{prefix}.templateProps.{img_prop_key}",
                                f"{img_prop_key} 不支持用于 {tpl} 模板",
                            )
                        elif norm_ip_bg.lower().endswith(RASTER_PHOTO_EXTS) or not (
                            norm_ip_bg.startswith(STATIC_BANK_IMAGE_PREFIX) and norm_ip_bg.lower().endswith(".png")
                        ):
                            self.error(
                                f"{prefix}.templateProps.{img_prop_key}",
                                f"{img_prop_key} 必须指向 {STATIC_BANK_IMAGE_PREFIX}*.png（严禁 .jpg/.jpeg），当前值: '{img_prop_val}'",
                            )
                        elif scene_image_bank_path is None:
                            scene_image_bank_path = norm_ip_bg

            if scene_image_bank_path is not None:
                if scene_image_bank_path in used_image_bank_paths:
                    self.error(
                        f"{prefix}",
                        f"禁止在同一视频中重复使用相同 image_bank 配图 '{scene_image_bank_path}'（已在 {used_image_bank_paths[scene_image_bank_path]} 使用）",
                    )
                else:
                    used_image_bank_paths[scene_image_bank_path] = prefix
                if prev_used_image_bank:
                    self.warn(
                        f"{prefix}",
                        "相邻两幕连续使用 image_bank 静态配图，建议与 broll_bank 动态视频或纯代码动效交替混排",
                    )
                prev_used_image_bank = True
            else:
                prev_used_image_bank = False

            if 0 < idx < len(scenes) - 1:
                if scene_image_bank_path is not None:
                    mid_has_image_bank = True
                    mid_has_visual_asset = True
                elif tpl in ("DocZoomFocus", "EvidenceCard"):
                    mid_has_visual_asset = True
                elif isinstance(asset, dict) and asset.get("type") == "broll_video":
                    mid_has_visual_asset = True
                else:
                    _tp = scene.get("templateProps") if isinstance(scene.get("templateProps"), dict) else scene.get("props")
                    if isinstance(_tp, dict) and (
                        _tp.get("brollVideoPath")
                        or (tpl == "VisualMetaphor" and _tp.get("metaphorType") == "dark_collage")
                    ):
                        mid_has_visual_asset = True

            if tpl == "VisualMetaphor":
                tprops = scene.get("templateProps") if isinstance(scene.get("templateProps"), dict) else scene.get("props")
                if isinstance(tprops, dict):
                    broll_prop = tprops.get("brollVideoPath")
                    if broll_prop:
                        norm_bp = normalize_static_bank_path(broll_prop)
                        if norm_bp.lower().endswith(RASTER_PHOTO_EXTS) or not (
                            norm_bp.startswith(STATIC_BANK_PREFIX) and norm_bp.lower().endswith(".mp4")
                        ):
                            self.error(
                                f"{prefix}.templateProps.brollVideoPath",
                                f"brollVideoPath 必须指向 {STATIC_BANK_PREFIX}*.mp4（严禁 .jpg/.jpeg），当前值: '{broll_prop}'",
                            )
                    icon_prop = tprops.get("icon3dPath")
                    if icon_prop:
                        norm_ip = normalize_static_bank_path(icon_prop)
                        if norm_ip.lower().endswith(RASTER_PHOTO_EXTS) or not (
                            norm_ip.startswith(STATIC_BANK_ICONS_PREFIX) and norm_ip.lower().endswith(".png")
                        ):
                            self.error(
                                f"{prefix}.templateProps.icon3dPath",
                                f"icon3dPath 必须指向 {STATIC_BANK_ICONS_PREFIX}*.png（严禁 .jpg/.jpeg），当前值: '{icon_prop}'",
                            )

            pause_ms = scene.get("pauseAfterMs")
            is_last = idx == len(scenes) - 1
            min_p, max_p = (MIN_FINAL_PAUSE_AFTER_MS, 700) if is_last else (220, 420)
            if isinstance(pause_ms, bool) or not isinstance(pause_ms, int) or not (min_p <= pause_ms <= max_p):
                self.error(
                    f"{prefix}.pauseAfterMs",
                    (
                        f"最后一幕须保留 >=350ms 尾音与 BGM 淡出缓冲，停顿气口必须为 {min_p}~{max_p} 之间的整数毫秒，当前值: {pause_ms}"
                        if is_last
                        else f"停顿气口必须为 {min_p}~{max_p} 之间的整数毫秒（同章推荐 220~350ms，跨章推荐 350~420ms），当前值: {pause_ms}"
                    ),
                )

            # TTS phrase integrity & physiological misconception checks on narration
            if display_narration:
                for m_split in TTS_SPLIT_NUM_UNIT_RE.finditer(display_narration):
                    self.error(
                        f"{prefix}.narration",
                        f"TTS 词组防劈断违规：'{m_split.group(0)}' 中数字与单位被空格/标点/斜杠分隔，会导致机械停顿，请连写",
                    )
                for m_bio in BIO_MISCONCEPTION_RE.finditer(display_narration):
                    self.error(
                        f"{prefix}.narration",
                        f"科普事实红线：命中「{m_bio.group(0)}」（人眼瞳孔反应极慢，无法跟随每秒数百次频闪同步收缩，请改用「视网膜/眼部神经高频受刺激」）",
                    )
                for m_brk in re.finditer(r"([会能要把被的])\s*[，,]\s*([\u4e00-\u9fff]{1,4})", display_narration):
                    if m_brk.group(1) in {"会", "把", "被"}:
                        self.error(
                            f"{prefix}.narration",
                            f"台词断句割裂违规：'{m_brk.group(0)}' 在助词/动词后硬插逗号，会导致 TTS 顿挫劈断，请删去逗号连读",
                        )
                    elif m_brk.group(1) == "的":
                        self.warn(
                            f"{prefix}.narration",
                            f"台词断句提示：'{m_brk.group(0)}' 在“的”后有逗号，请确认是否属自然停顿而非短语割裂",
                        )
                for level, cjk_cnt, clause in find_long_unpunctuated_clauses(narration):
                    if level == "error":
                        self.error(
                            f"{prefix}.narration",
                            f"TTS 长意群防劈词违规：'{clause}' 连续 {cjk_cnt} 个汉字无标点停顿（>12），易导致换气失稳，请在自然语义边界加逗号",
                        )
                    else:
                        self.warn(
                            f"{prefix}.narration",
                            f"TTS 意群偏长提示：'{clause}' 连续 {cjk_cnt} 个汉字无标点停顿（>12），建议在自然从句边界加逗号（切勿拆成 3~5 字碎逗号）",
                        )

            # Collect visual strings for data-binding, misconception, and term-consistency checks
            tprops_raw = scene.get("templateProps") if isinstance(scene.get("templateProps"), dict) else scene.get("props")
            vis_pairs: list[tuple[str, str]] = []
            if isinstance(on_screen, list):
                for t_i, t_val in enumerate(on_screen):
                    if isinstance(t_val, str) and t_val.strip():
                        vis_pairs.append((f"onScreenText[{t_i}]", t_val.strip()))
            if isinstance(tprops_raw, dict):
                vis_pairs.extend(_collect_visual_strings(tprops_raw))
            scene_visual_entries.append((prefix, vis_pairs))

            for v_key, v_text in vis_pairs:
                for m_bio in BIO_MISCONCEPTION_RE.finditer(v_text):
                    self.error(
                        f"{prefix}.{v_key}",
                        f"画面文案科普事实红线：命中「{m_bio.group(0)}」（请改用「视网膜高频受刺激 / 强光高频轰炸眼球」）",
                    )

            # Dynamic data-binding anti-hardcoding check (VisualMetaphor / dynamicRange)
            if isinstance(tprops_raw, dict):
                if tpl == "HookImpact":
                    err_logs = tprops_raw.get("errorLogLines")
                    if isinstance(err_logs, list) and err_logs:
                        joined_logs = " ".join(
                            (x.get("text", "") if isinstance(x, dict) else str(x))
                            for x in err_logs
                        )
                        if joined_logs.strip() and not re.search(r"[\u4e00-\u9fff]", joined_logs):
                            self.error(
                                f"{prefix}.templateProps.errorLogLines",
                                "开场终端卡片日志严禁全英文（无中文），请中文化警示文案以降低前 3 秒大众阅读门槛",
                            )
                if tpl == "DocZoomFocus":
                    doc_rows = tprops_raw.get("rows") or tprops_raw.get("logLines")
                    hl_row = tprops_raw.get("highlightRow")
                    hl_seq = tprops_raw.get("highlightSequence")
                    if (
                        isinstance(doc_rows, list)
                        and len(doc_rows) >= 2
                        and isinstance(hl_row, int)
                        and hl_row > 0
                        and not hl_seq
                    ):
                        self.error(
                            f"{prefix}.templateProps.highlightRow",
                            f"多行列表直接聚焦第 {hl_row + 1} 项且未配 highlightSequence，易造成口播讲第 1 项时高亮抢跑，请补全 highlightSequence 按口播顺序依次切换高亮",
                        )
                if tpl == "SettingsSpecCard":
                    sc_rows = tprops_raw.get("rows")
                    if not isinstance(sc_rows, list) or len(sc_rows) == 0:
                        self.error(
                            f"{prefix}.templateProps.rows",
                            "SettingsSpecCard 必须提供非空 rows 数组（1~6 条设置/开关/参数项，由 Remotion 数据驱动渲染，避免 AI 生图出乱码）",
                        )
                    elif len(sc_rows) > 6:
                        self.warn(
                            f"{prefix}.templateProps.rows",
                            f"SettingsSpecCard 建议不超过 6 行（当前 {len(sc_rows)} 行），过多易压缩字号影响竖屏可读性",
                        )
                    hl_row = tprops_raw.get("highlightRow")
                    hl_seq = tprops_raw.get("highlightSequence")
                    if (
                        isinstance(sc_rows, list)
                        and len(sc_rows) >= 2
                        and isinstance(hl_row, int)
                        and hl_row > 0
                        and not hl_seq
                    ):
                        self.error(
                            f"{prefix}.templateProps.highlightRow",
                            f"SettingsSpecCard 直接聚焦第 {hl_row + 1} 项且未配 highlightSequence，易抢跑，请补全 highlightSequence 按口播先后依次切换高亮",
                        )
                if tpl == "DataTrendChart":
                    allowed_tones = {"blue", "red", "green", "yellow"}
                    dt_tone = tprops_raw.get("tone")
                    if dt_tone is not None and dt_tone not in allowed_tones:
                        self.error(
                            f"{prefix}.templateProps.tone",
                            f"DataTrendChart tone='{dt_tone}' 非法，仅支持 {sorted(allowed_tones)}",
                        )
                    th_align = tprops_raw.get("thresholdLabelAlign")
                    if th_align is not None and th_align not in {"left", "right"}:
                        self.error(
                            f"{prefix}.templateProps.thresholdLabelAlign",
                            f"DataTrendChart thresholdLabelAlign='{th_align}' 非法，仅支持 left / right",
                        )
                    dt_points = tprops_raw.get("points")
                    if not isinstance(dt_points, list) or len(dt_points) == 0:
                        self.error(
                            f"{prefix}.templateProps.points",
                            "DataTrendChart 必须提供非空 points 对象数组（含 label 与数值 value）",
                        )
                    else:
                        for pt_idx, pt in enumerate(dt_points):
                            if not isinstance(pt, dict):
                                self.error(
                                    f"{prefix}.templateProps.points[{pt_idx}]",
                                    "DataTrendChart points 项必须为对象（含 label、value）",
                                )
                                continue
                            if not isinstance(pt.get("label"), str) or not str(pt.get("label")).strip():
                                self.error(
                                    f"{prefix}.templateProps.points[{pt_idx}].label",
                                    "DataTrendChart points 项缺少非空字符串 label",
                                )
                            pt_val = pt.get("value")
                            if not isinstance(pt_val, (int, float)) or isinstance(pt_val, bool):
                                self.error(
                                    f"{prefix}.templateProps.points[{pt_idx}].value",
                                    "DataTrendChart points 项 value 必须为数字",
                                )
                            pt_tone = pt.get("tone")
                            if pt_tone is not None and pt_tone not in allowed_tones:
                                self.error(
                                    f"{prefix}.templateProps.points[{pt_idx}].tone",
                                    f"DataTrendChart points[{pt_idx}].tone='{pt_tone}' 非法，仅支持 {sorted(allowed_tones)}",
                                )
                if tpl == "DiagramFlow":
                    allowed_icons = {"cpu", "shield", "check", "alert", "zap", "code", "database", "sparkles", "lock"}
                    allowed_status = {"normal", "active", "alert", "success"}
                    df_nodes = tprops_raw.get("nodes")
                    if not isinstance(df_nodes, list) or len(df_nodes) == 0 or len(df_nodes) > 4:
                        self.error(
                            f"{prefix}.templateProps.nodes",
                            "DiagramFlow 必须提供 1~4 个节点对象（推荐 2~4 个，含 label、可选 sublabel/icon/status）",
                        )
                    else:
                        for n_idx, node in enumerate(df_nodes):
                            if not isinstance(node, dict):
                                self.error(
                                    f"{prefix}.templateProps.nodes[{n_idx}]",
                                    "DiagramFlow nodes 项必须为对象（label/sublabel/icon/status）",
                                )
                                continue
                            bad_keys = [k for k in ("title", "subtitle", "badge") if k in node]
                            if bad_keys:
                                self.error(
                                    f"{prefix}.templateProps.nodes[{n_idx}]",
                                    f"DiagramFlow nodes 项包含无效字段 {bad_keys}（组件仅读取 label/sublabel/icon/status，传错会导致卡片空白）",
                                )
                            if not isinstance(node.get("label"), str) or not str(node.get("label")).strip():
                                self.error(
                                    f"{prefix}.templateProps.nodes[{n_idx}].label",
                                    "DiagramFlow nodes 项缺少非空字符串 label（否则节点卡片渲染为空白）",
                                )
                            n_icon = node.get("icon")
                            if n_icon is not None and n_icon not in allowed_icons:
                                self.error(
                                    f"{prefix}.templateProps.nodes[{n_idx}].icon",
                                    f"DiagramFlow icon='{n_icon}' 非法，仅支持 {sorted(allowed_icons)}",
                                )
                            n_status = node.get("status")
                            if n_status is not None and n_status not in allowed_status:
                                self.error(
                                    f"{prefix}.templateProps.nodes[{n_idx}].status",
                                    f"DiagramFlow status='{n_status}' 非法，仅支持 {sorted(allowed_status)}",
                                )
                if tpl == "VisualMetaphor" and "collageItems" in tprops_raw:
                    c_items = tprops_raw.get("collageItems")
                    if not isinstance(c_items, list):
                        self.error(
                            f"{prefix}.templateProps.collageItems",
                            "VisualMetaphor.collageItems 必须为纯字符串数组 string[]（否则 DarkCollageStage 会渲染 [object Object]）",
                        )
                    else:
                        for c_idx, c_val in enumerate(c_items):
                            if not isinstance(c_val, str) or not c_val.strip():
                                self.error(
                                    f"{prefix}.templateProps.collageItems[{c_idx}]",
                                    f"VisualMetaphor.collageItems[{c_idx}] 必须为非空字符串（当前为 {type(c_val).__name__}，否则会渲染 [object Object]）",
                                )
                # Title numeric count vs list length consistency (e.g. "认准2个标签" with 3 rows)
                list_items = tprops_raw.get("rows") or tprops_raw.get("steps") or tprops_raw.get("collageItems")
                if isinstance(list_items, list) and list_items:
                    title_str = str(
                        scene.get("zone1Title")
                        or tprops_raw.get("title")
                        or tprops_raw.get("headerTitle")
                        or ""
                    )
                    m_cnt = TITLE_COUNT_RE.search(title_str)
                    if m_cnt:
                        raw_n = m_cnt.group(1)
                        expected_n = int(raw_n) if raw_n.isdigit() else _ZH_NUM_VAL.get(raw_n, 0)
                        if expected_n > 0 and expected_n != len(list_items):
                            self.error(
                                f"{prefix}",
                                f"卡片标题数字与列表条数矛盾：标题写明「{m_cnt.group(0)}」（期望 {expected_n} 条），但实际列表有 {len(list_items)} 条；避坑项请独立为 footerNote/警示条",
                            )
                dyn_range = tprops_raw.get("dynamicRange")
                if dyn_range is not None:
                    for static_field in ("metricLabel", "badgeText", "warningLabel", "caption", "footerText"):
                        sval = tprops_raw.get(static_field)
                        if isinstance(sval, str) and sval.strip():
                            # Allow explicit transition/range expressions like "50% → 10%" or "90% / 10%"
                            if not re.search(r"[→↔/~-]", sval) and PCT_VALUE_RE.search(sval):
                                self.error(
                                    f"{prefix}.templateProps.{static_field}",
                                    f"动态动画组件严禁在静态说明字段 {static_field}='{sval}' 中写死百分比数字（易与帧动画实时数值同屏冲突），请去掉静态数字或改为动态绑定文案",
                                )

                if tpl != "CompareSplit":
                    standalone_pcts: list[tuple[str, str]] = []
                    for v_key, v_text in vis_pairs:
                        if v_key.startswith("steps") or v_key.startswith("rows") or v_key.startswith("logLines"):
                            continue
                        if re.search(r"[→↔/~-]", v_text):
                            continue
                        pcts = PCT_VALUE_RE.findall(v_text)
                        if len(pcts) == 1:
                            standalone_pcts.append((v_key, pcts[0]))
                    distinct_pcts = {p for _, p in standalone_pcts}
                    if len(distinct_pcts) >= 2 and dyn_range is not None:
                        detail = ", ".join(f"{k}={v}%" for k, v in standalone_pcts)
                        self.error(
                            f"{prefix}",
                            f"同屏动态数值冲突检测：同一动态分镜内存在相互矛盾的静态百分比（{detail}），请统一绑定动态状态变量",
                        )

            sfx_cues = scene.get("sfxCues")
            if not isinstance(sfx_cues, list) or not (1 <= len(sfx_cues) <= 3):
                self.error(f"{prefix}.sfxCues", "每幕必须绑定 1~3 个微音效")
            else:
                for s_idx, cue in enumerate(sfx_cues):
                    c_path = f"{prefix}.sfxCues[{s_idx}]"
                    if not isinstance(cue, dict):
                        self.error(c_path, "音效条目必须是对象")
                        continue
                    sound = cue.get("sound")
                    trigger = cue.get("trigger")
                    if sound not in ALLOWED_SFX:
                        self.error(f"{c_path}.sound", f"非法音效 '{sound}'，仅允许: {sorted(ALLOWED_SFX)}")
                    if trigger not in ALLOWED_TRIGGERS:
                        self.error(f"{c_path}.trigger", f"非法触发类型 '{trigger}'，仅允许: {sorted(ALLOWED_TRIGGERS)}")
                    if trigger == "keyword":
                        kw = cue.get("triggerKeyword")
                        if not isinstance(kw, str) or not kw.strip():
                            self.error(f"{c_path}.triggerKeyword", "trigger='keyword' 时必须填写 triggerKeyword")
                        elif display_narration and strip_polyphone_marks(kw) not in display_narration:
                            self.error(
                                f"{c_path}.triggerKeyword",
                                f"触发词 '{kw}' 未出现在本幕 narration 中，会导致音频引擎无法命中",
                            )

            # Zone 1 title presence, <=14 CJK single-line constraint & card-title deduplication
            tprops_z1 = scene.get("templateProps") if isinstance(scene.get("templateProps"), dict) else scene.get("props")
            hero_title_cfg = vc.get("heroTitle") if isinstance(vc, dict) and isinstance(vc.get("heroTitle"), dict) else {}
            tprops_dict = tprops_z1 if isinstance(tprops_z1, dict) else {}
            if idx == 0:
                title_candidates: list[tuple[str, Any]] = [
                    ("zone1Title", scene.get("zone1Title")),
                    ("scene.title", scene.get("title")),
                    ("videoConfig.heroTitle.title", hero_title_cfg.get("title")),
                    ("root.title", data.get("title")),
                    ("templateProps.headline", tprops_dict.get("headline")),
                ]
            else:
                title_candidates = [
                    ("zone1Title", scene.get("zone1Title")),
                    ("scene.title", scene.get("title")),
                    ("templateProps.headline", tprops_dict.get("headline")),
                    ("templateProps.headerLabel", tprops_dict.get("headerLabel")),
                    ("templateProps.headerTitle", tprops_dict.get("headerTitle")),
                    ("templateProps.title", tprops_dict.get("title")),
                    ("templateProps.calloutLabel", tprops_dict.get("calloutLabel")),
                    ("onScreenText[0]", on_screen[0] if isinstance(on_screen, list) and on_screen else None),
                    ("root.title", data.get("title")),
                ]

            effective_top_title = ""
            effective_source = ""
            for src_key, raw_val in title_candidates:
                if isinstance(raw_val, str) and raw_val.strip():
                    effective_top_title = raw_val.strip()
                    effective_source = src_key
                    break

            has_explicit_zone1 = isinstance(scene.get("zone1Title"), str) and bool(scene["zone1Title"].strip())
            has_explicit_scene_title = isinstance(scene.get("title"), str) and bool(scene["title"].strip())

            if not has_explicit_zone1:
                if has_explicit_scene_title:
                    self.error(
                        f"{prefix}.title",
                        "未显式设置 zone1Title，仅填写了 scene.title（渲染层主字段为 zone1Title），请改用不重复的 zone1Title（<=14汉字）",
                    )
                elif effective_source.startswith("templateProps."):
                    self.error(
                        f"{prefix}.zone1Title",
                        "未显式设置 zone1Title，回退复用了卡片内部标题导致页面内完全重复，请显式填写不重复的 zone1Title（<=14汉字）",
                    )
                elif not effective_top_title:
                    self.error(
                        prefix,
                        "缺少 Zone 1 顶部主标题来源（请提供 zone1Title（<=14汉字））",
                    )

            if effective_top_title:
                cjk_cnt = len(re.findall(r"[\u4e00-\u9fff]", effective_top_title))
                if cjk_cnt > 14:
                    err_path = (
                        f"$.{effective_source}"
                        if effective_source.startswith(("root.", "videoConfig."))
                        else f"{prefix}.{effective_source.removeprefix('scene.')}"
                    )
                    self.error(
                        err_path,
                        f"每幕顶部主标题必须控制在 14 个汉字以内（单行显示），当前 {cjk_cnt} 个汉字：'{effective_top_title}'",
                    )

                top_title_norm = re.sub(r"\s+", "", effective_top_title)
                if isinstance(tprops_z1, dict):
                    _card_title_keys = (
                        "title",
                        "heading",
                        "cardTitle",
                        "subtitle",
                        "headerTitle",
                        "headline",
                        "subTitle",
                        "cardHeading",
                        "headerLabel",
                        "calloutLabel",
                    )
                    for ck in _card_title_keys:
                        if effective_source == f"templateProps.{ck}":
                            continue
                        cval = tprops_z1.get(ck)
                        if isinstance(cval, str) and cval.strip():
                            if re.sub(r"\s+", "", cval) == top_title_norm:
                                self.error(
                                    f"{prefix}.templateProps.{ck}",
                                    f"卡片内部小标题与本幕顶部主标题完全重复（'{cval.strip()}'），请删去重复标题或改为补充副标题",
                                )
                    for pkey, pval in tprops_z1.items():
                        if isinstance(pval, dict):
                            for ck in _card_title_keys:
                                cval = pval.get(ck)
                                if isinstance(cval, str) and cval.strip() and re.sub(r"\s+", "", cval) == top_title_norm:
                                    self.error(
                                        f"{prefix}.templateProps.{pkey}.{ck}",
                                        f"卡片内部小标题与本幕顶部主标题完全重复（'{cval.strip()}'），请删去重复标题或改为补充副标题",
                                    )
                        elif isinstance(pval, list):
                            for item_idx, item in enumerate(pval):
                                if isinstance(item, dict):
                                    for ck in _card_title_keys:
                                        cval = item.get(ck)
                                        if isinstance(cval, str) and cval.strip() and re.sub(r"\s+", "", cval) == top_title_norm:
                                            self.error(
                                                f"{prefix}.templateProps.{pkey}[{item_idx}].{ck}",
                                                f"卡片内部小标题与本幕顶部主标题完全重复（'{cval.strip()}'），请删去重复标题或改为补充副标题",
                                            )

            subtitles = scene.get("subtitles")
            if not isinstance(subtitles, list) or len(subtitles) == 0:
                self.error(f"{prefix}.subtitles", "每幕必须包含至少 1 条纯中文重点字幕切片")
            else:
                zh_joined: list[str] = []
                scene_highlights = 0
                for sub_idx, sub in enumerate(subtitles):
                    sub_path = f"{prefix}.subtitles[{sub_idx}]"
                    if not isinstance(sub, dict):
                        self.error(sub_path, "字幕条目必须是对象")
                        continue

                    zh = sub.get("zh", "")
                    en = sub.get("en", "")
                    highlights = sub.get("highlights", [])

                    if not isinstance(zh, str) or not zh.strip():
                        self.error(f"{sub_path}.zh", "中文字幕不能为空")
                    else:
                        zh_clean = zh.strip()
                        zh_joined.append(zh_clean)
                        if POLYPHONE_MARK_RE.search(zh_clean) or "{" in zh_clean or "}" in zh_clean:
                            self.error(
                                f"{sub_path}.zh",
                                f"中文字幕禁止保留多音字花括号标注（只能填纯展示字，标注仅保留在 narration 中）：'{zh_clean}'",
                            )
                        if TRAILING_BAD_ZH.search(zh_clean):
                            self.error(f"{sub_path}.zh", f"中文字幕末尾必须剥离标点（仅可保留？/！）：'{zh_clean}'")
                        zh_display_len = len(re.sub(r"[，。！？；：、,.!?;:\s]+", "", zh_clean))
                        if zh_display_len > MAX_ZH_SUBTITLE_CHARS:
                            self.error(
                                f"{sub_path}.zh",
                                f"单条中文字幕过长（{zh_display_len} 字 > {MAX_ZH_SUBTITLE_CHARS}），请拆分为两条短意群",
                            )

                    if not isinstance(en, str) or not en.strip():
                        self.error(f"{sub_path}.en", "英文字幕不能为空（用于自动导出外挂 en.srt）")
                    else:
                        en_clean = en.strip()
                        if TRAILING_BAD_EN.search(en_clean):
                            self.error(f"{sub_path}.en", f"英文字幕末尾禁止带逗号/句号/冒号（仅可保留?/!）：'{en_clean}'")
                        stripped_en = en_clean.lstrip("\"'“‘(")
                        if (
                            stripped_en
                            and stripped_en[0].isascii()
                            and stripped_en[0].isalpha()
                            and not stripped_en[0].isupper()
                        ):
                            self.error(f"{sub_path}.en", f"英文字幕必须首字母大写（消除残句机翻感）：'{en_clean}'")
                        en_words = en_clean.split()
                        if len(en_words) > MAX_EN_SUBTITLE_WORDS:
                            self.error(
                                f"{sub_path}.en",
                                f"英文字幕过长（{len(en_words)} 词 > {MAX_EN_SUBTITLE_WORDS}），请精简外挂英文字幕",
                            )
                        elif len(en_words) > WARN_EN_SUBTITLE_WORDS:
                            self.warn(
                                f"{sub_path}.en",
                                f"英文字幕偏长（{len(en_words)} 词），建议精炼到 {WARN_EN_SUBTITLE_WORDS} 词以内",
                            )

                    if not isinstance(highlights, list):
                        self.error(f"{sub_path}.highlights", "highlights 必须是数组（元素为字符串或 {word, style} 对象）")
                    else:
                        scene_highlights += len(highlights)
                        if len(highlights) > 2:
                            self.error(f"{sub_path}.highlights", f"单条字幕 highlights 最多 2 个（当前 {len(highlights)} 个，严禁整句高亮）")
                        for h_item in highlights:
                            h_occ: int | None = None
                            h_start_idx: int | None = None
                            if isinstance(h_item, str):
                                h_word = h_item
                                h_style = "pop_yellow"
                            elif isinstance(h_item, dict):
                                h_word = str(h_item.get("word") or "")
                                h_style = str(h_item.get("style") or "pop_yellow")
                                if h_style not in ALLOWED_HIGHLIGHT_STYLES:
                                    self.error(
                                        f"{sub_path}.highlights",
                                        f"非法高亮动效样式 '{h_style}'，仅允许: {sorted(ALLOWED_HIGHLIGHT_STYLES)}",
                                    )
                                raw_occ = h_item.get("occurrence")
                                if raw_occ is not None:
                                    if isinstance(raw_occ, bool) or not isinstance(raw_occ, int) or raw_occ < 0:
                                        self.error(
                                            f"{sub_path}.highlights",
                                            f"高亮词 '{h_word}' 的 occurrence 必须为非负整数",
                                        )
                                    else:
                                        h_occ = raw_occ
                                raw_si = h_item.get("startIdx")
                                if raw_si is not None:
                                    if isinstance(raw_si, bool) or not isinstance(raw_si, int) or raw_si < 0:
                                        self.error(
                                            f"{sub_path}.highlights",
                                            f"高亮词 '{h_word}' 的 startIdx 必须为非负整数",
                                        )
                                    else:
                                        h_start_idx = raw_si
                            else:
                                self.error(f"{sub_path}.highlights", "highlights 元素必须为字符串或 {word, style} 对象")
                                continue

                            h_clean = h_word.strip()
                            if not h_clean:
                                self.error(f"{sub_path}.highlights", "highlights 不能包含空词")
                            elif isinstance(zh, str) and h_clean not in zh:
                                self.error(
                                    f"{sub_path}.highlights",
                                    f"高亮词 '{h_clean}' 未出现在对应中文字幕 '{zh}' 中",
                                )
                            else:
                                if isinstance(zh, str):
                                    matches: list[int] = []
                                    cursor = 0
                                    while cursor <= len(zh) - len(h_clean):
                                        pos = zh.find(h_clean, cursor)
                                        if pos < 0:
                                            break
                                        matches.append(pos)
                                        cursor = pos + 1
                                    if h_occ is not None and h_occ >= len(matches):
                                        self.error(
                                            f"{sub_path}.highlights",
                                            f"高亮词 '{h_clean}' 的 occurrence={h_occ} 越界（字幕 '{zh}' 仅匹配 {len(matches)} 处）",
                                        )
                                    if h_start_idx is not None and h_start_idx not in matches:
                                        self.error(
                                            f"{sub_path}.highlights",
                                            f"高亮词 '{h_clean}' 的 startIdx={h_start_idx} 未命中字幕 '{zh}'（有效起始位置: {matches}）",
                                        )
                                    if len(matches) > 1 and h_occ is None and h_start_idx is None:
                                        self.warn(
                                            f"{sub_path}.highlights",
                                            f"高亮词 '{h_clean}' 在字幕 '{zh}' 中存在 {len(matches)} 处重叠或重复匹配（易跨词错位如「字数数数」），请补充 occurrence/startIdx 或改选无歧义核心词",
                                        )
                                zh_chars = len(re.findall(r"[\u4e00-\u9fff]", h_clean))
                                has_ascii = bool(re.search(r"[A-Za-z0-9]", h_clean))
                                if zh_chars >= MAX_HIGHLIGHT_ZH_CHARS_ERROR:
                                    self.error(
                                        f"{sub_path}.highlights",
                                        f"高亮词 '{h_clean}' 含 {zh_chars} 个汉字过长（禁止整句/长短语标黄），请精炼为 1 个 2~3 字核心词",
                                    )
                                elif has_ascii and zh_chars >= MAX_MIXED_HIGHLIGHT_ZH_CHARS:
                                    self.error(
                                        f"{sub_path}.highlights",
                                        f"高亮词 '{h_clean}' 存在中英文跨词粘连（如「原件发AI」），请拆选单一核心词（如「原件」或「发AI」）",
                                    )
                                elif zh_chars == WARN_HIGHLIGHT_ZH_CHARS and not has_ascii:
                                    self.warn(
                                        f"{sub_path}.highlights",
                                        f"高亮词 '{h_clean}' 含 4 个汉字，请确认是否为不可拆分术语（如「霸王条款」）；若为动宾/并列组合（如「扣光押金」），请精简为单一 2~3 字核心词（如「扣光」或「押金」）",
                                    )

                if scene_highlights == 0:
                    self.warn(f"{prefix}.subtitles", "本幕字幕未标注 highlights，建议标出 1~2 个核心关键词增强节奏")

                if narration and zh_joined:
                    norm_narr = normalize_for_compare(narration)
                    norm_subs = normalize_for_compare("".join(zh_joined))
                    sim = SequenceMatcher(None, norm_narr, norm_subs).ratio()
                    if sim < MIN_SUBTITLE_NARRATION_SIMILARITY:
                        self.error(
                            f"{prefix}.subtitles",
                            f"字幕拼接文本与 narration 差异过大（相似度 {sim:.2f} < {MIN_SUBTITLE_NARRATION_SIMILARITY}），会导致音画错字",
                        )

        if high_density_count < 2:
            self.error(
                "$.scenes",
                f"全片至少包含 2 个非列表类高密度组件（HeroMetric/EvidenceCard/TerminalLog/DiagramFlow/DataTrendChart/SettingsSpecCard/VisualMetaphor/ChatDemo/DocZoomFocus），当前仅 {high_density_count} 个",
            )

        if len(scenes) >= 3:
            if not mid_has_visual_asset:
                self.error(
                    "$.scenes",
                    "中段场景（scenes[1:-1]）既无 image_bank 竖屏配图，也无 broll_video / dark_collage / 实证截图（DocZoomFocus/EvidenceCard），严禁全片仅用纯代码文字卡片",
                )
            elif not mid_has_image_bank:
                self.warn(
                    "$.scenes",
                    "中段场景（scenes[1:-1]）尚未使用 image_bank 竖屏配图；建议核查 static_bank/manifest.json（含 vimg_33~40 通用图），优先挂在 VisualMetaphor 或 HeroMetric/DiagramFlow 与动态组件混排",
                )

        full_narration = "".join(all_narrations)
        full_display_narration = strip_polyphone_marks(full_narration)
        zh_total = len(re.findall(r"[\u4e00-\u9fff]", full_display_narration))
        if zh_total > WARN_TOTAL_ZH_CHARS:
            self.warn(
                "$.scenes",
                f"全片口播中文约 {zh_total} 字，超过常规推荐 {WARN_TOTAL_ZH_CHARS} 字（深度机制拆解弹性余量 ≤290 字且总时长 ≤60s、零注水可放行）",
            )

        # Chapter sync check: forbid mismatched hardcoded videoConfig.chapters / root chapters
        explicit_chapters = data.get("chapters") or (
            vc.get("chapters") if isinstance(vc, dict) else None
        )
        if isinstance(explicit_chapters, list) and chapter_groups:
            if len(explicit_chapters) != len(chapter_groups):
                self.error(
                    "$.videoConfig.chapters",
                    f"顶部章节配置数量（{len(explicit_chapters)}）与 scenes[].chapter 自动聚簇（{len(chapter_groups)}）不一致，建议直接由 scenes[].chapter 自动绑定",
                )
            else:
                for ch_idx, (exp_ch, grp) in enumerate(zip(explicit_chapters, chapter_groups)):
                    if not isinstance(exp_ch, dict):
                        self.error(f"$.videoConfig.chapters[{ch_idx}]", "章节配置必须是对象")
                        continue
                    if "startFrame" in exp_ch or "endFrame" in exp_ch:
                        self.error(
                            f"$.videoConfig.chapters[{ch_idx}]",
                            "禁止在章节导航中手动硬编码 startFrame/endFrame（会导致跨章滞后），请删除帧号改由 scene.chapter 自动绑定",
                        )
                    exp_label = str(exp_ch.get("label") or "").strip()
                    if exp_label and exp_label != grp["label"]:
                        self.error(
                            f"$.videoConfig.chapters[{ch_idx}].label",
                            f"章节标签 '{exp_label}' 与 scenes[{grp['start']}..{grp['end']}].chapter '{grp['label']}' 不一致",
                        )
                    s_idx = exp_ch.get("startSceneIndex", exp_ch.get("startScene"))
                    e_idx = exp_ch.get("endSceneIndex", exp_ch.get("endScene"))
                    if s_idx is not None and s_idx != grp["start"]:
                        self.error(
                            f"$.videoConfig.chapters[{ch_idx}]",
                            f"章节起始幕索引 {s_idx} 与 scenes[].chapter 实际起幕 {grp['start']} 不一致",
                        )
                    if e_idx is not None and e_idx != grp["end"]:
                        self.error(
                            f"$.videoConfig.chapters[{ch_idx}]",
                            f"章节结束幕索引 {e_idx} 与 scenes[].chapter 实际终幕 {grp['end']} 不一致",
                        )

        # Script-to-Visual term consistency: forbid unmentioned spec/standard codes in visual cards
        norm_full_narr = re.sub(r"\s+", "", full_display_narration).lower()
        for s_prefix, vis_pairs in scene_visual_entries:
            for v_key, v_text in vis_pairs:
                for m_std in STANDARD_CODE_RE.finditer(v_text):
                    std_raw = m_std.group(0)
                    std_compact = re.sub(r"\s+", "", std_raw).lower()
                    if std_compact not in norm_full_narr:
                        self.error(
                            f"{s_prefix}.{v_key}",
                            f"口播-画面术语一致性违规：画面中出现了口播完全未提及的标准/代号「{std_raw}」，严禁堆砌多余专业术语",
                        )

        # Multi-platform OS setting differentiation check across full video
        all_text_joined = full_display_narration + " " + " ".join(
            vt for _, vp in scene_visual_entries for _, vt in vp
        )
        if SYSTEM_SETTING_TERMS_RE.search(all_text_joined) and not PLATFORM_TAG_RE.search(all_text_joined):
            self.warn(
                "$.scenes",
                "多平台设置提示：全片涉及系统设置功能，但未明确标注适用平台（如苹果 / iPhone vs 安卓），建议在口播与画面中明确标注",
            )
        if re.search(r"降低白点值|辅助功能", all_text_joined) and not re.search(r"苹果|iPhone|iOS|iPad", all_text_joined, re.IGNORECASE):
            self.error(
                "$.scenes",
                "平台归属漏标违规：涉及「降低白点值 / 辅助功能」但全片未点明「苹果 / iPhone / iOS」，易误导安卓用户",
            )
        if re.search(r"防闪烁|类\s*DC\s*调光|DC\s*调光", all_text_joined) and not re.search(r"安卓|Android|小米|华为|鸿蒙|OPPO|vivo", all_text_joined, re.IGNORECASE):
            self.error(
                "$.scenes",
                "平台归属漏标违规：涉及「防闪烁 / 类 DC 调光」但全片未点明「安卓」等对应机型",
            )

        # Validate zh<->en subtitle numeric/punctuation alignment per scene
        for idx_s, sc_s in enumerate(scenes):
            if not isinstance(sc_s, dict) or not isinstance(sc_s.get("subtitles"), list):
                continue
            zh_list = [str(x.get("zh") or "") for x in sc_s["subtitles"] if isinstance(x, dict)]
            en_list = [str(x.get("en") or "") for x in sc_s["subtitles"] if isinstance(x, dict)]
            if zh_list and en_list:
                for align_issue in validate_en_srt_alignment(zh_list, en_list):
                    self.warn(f"$.scenes[{idx_s}].subtitles", f"字幕对齐提醒：{align_issue}")

        # Same-day cross-session asset_id / image_bank mutual-exclusion check
        if storyboard_path is not None and storyboard_path.parent.is_dir() and used_image_bank_paths:
            for sib in sorted(storyboard_path.parent.glob("storyboard-*.json")):
                if sib.resolve() == storyboard_path.resolve():
                    continue
                try:
                    sib_data = json.loads(sib.read_text(encoding="utf-8"))
                except Exception:
                    continue
                sib_assets: set[str] = set()
                for s_sc in sib_data.get("scenes") or []:
                    if not isinstance(s_sc, dict):
                        continue
                    s_asset = s_sc.get("asset")
                    if isinstance(s_asset, dict) and s_asset.get("path"):
                        sib_assets.add(normalize_static_bank_path(s_asset["path"]))
                    s_tp = s_sc.get("templateProps") or s_sc.get("props")
                    if isinstance(s_tp, dict):
                        for k in ("imageBankPath", "bgImagePath", "brollVideoPath"):
                            if s_tp.get(k):
                                sib_assets.add(normalize_static_bank_path(s_tp[k]))
                for cur_p, cur_ref in used_image_bank_paths.items():
                    if cur_p in sib_assets:
                        self.error(
                            cur_ref,
                            f"同日跨场次撞图拦截：素材 '{cur_p}' 已被同日另一场分镜 {sib.name} 使用，请更换其他 image_bank 素材",
                        )

        if script_path is not None:
            if not script_path.exists():
                self.error("--script", f"找不到指定的口播定稿文件: {script_path}")
            else:
                raw_script = script_path.read_text(encoding="utf-8")
                expected = normalize_for_compare(extract_spoken_text_from_script(raw_script))
                actual = normalize_for_compare(full_narration)
                if expected:
                    sim = SequenceMatcher(None, expected, actual).ratio()
                    if sim < MIN_SCRIPT_SIMILARITY:
                        self.error(
                            "$.scenes",
                            f"分镜口播总和与锁稿文件 {script_path.name} 偏离过大（相似度 {sim:.2f} < {MIN_SCRIPT_SIMILARITY}），禁止擅自改稿",
                        )
                expected_marks = extract_spoken_polyphone_marks(raw_script)
                actual_marks: Counter[str] = Counter(
                    m.group(0) for n in all_narrations for m in POLYPHONE_MARK_RE.finditer(n)
                )
                missing_marks = expected_marks - actual_marks
                if missing_marks:
                    missing_desc = ", ".join(
                        f"{mark}×{cnt}" if cnt > 1 else mark for mark, cnt in missing_marks.items()
                    )
                    self.error(
                        "$.scenes",
                        f"分镜 narration 丢失或篡改了 {script_path.name} 中的多音字标注（会导致 TTS 误读）：{missing_desc}，请在对应 narration 中原样保留 `{{原字|拼音|TTS替字}}`",
                    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Stage 4A 分镜 JSON 硬校验工具")
    parser.add_argument("storyboard", type=Path, help="storyboard-{HHMM}.json 文件路径")
    parser.add_argument("--script", type=Path, default=None, help="Stage 3 锁定的 script-{HHMM}.md（可选，用于防改稿校验）")
    parser.add_argument("--registry", type=Path, default=None, help="Remotion 组件注册表 registry.json（可选）")
    parser.add_argument("--strict", action="store_true", help="严格模式：出现 Warning 也返回非零退出码")
    parser.add_argument("--json", action="store_true", dest="as_json", help="以 JSON 格式输出结果，方便 Swarm Agent 解析")
    args = parser.parse_args()

    if not args.storyboard.exists():
        msg = f"找不到分镜文件: {args.storyboard}"
        if args.as_json:
            print(
                json.dumps(
                    {
                        "status": "FAIL",
                        "errorCount": 1,
                        "warningCount": 0,
                        "errors": [{"level": "ERROR", "path": "$", "message": msg}],
                        "warnings": [],
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
        else:
            print(f"[ERROR] {msg}", file=sys.stderr)
        return 1

    try:
        data = json.loads(args.storyboard.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        msg = f"JSON 语法错误: {exc}"
        if args.as_json:
            print(
                json.dumps(
                    {
                        "status": "FAIL",
                        "errorCount": 1,
                        "warningCount": 0,
                        "errors": [{"level": "ERROR", "path": "$", "message": msg}],
                        "warnings": [],
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
        else:
            print(f"[ERROR] {msg}", file=sys.stderr)
        return 1

    allowed_templates = load_allowed_templates(args.registry)
    linter = Linter(allowed_templates=allowed_templates)
    linter.validate(data, script_path=args.script, storyboard_path=args.storyboard)

    passed = len(linter.errors) == 0 and (not args.strict or len(linter.warnings) == 0)

    if args.as_json:
        print(
            json.dumps(
                {
                    "status": "PASS" if passed else "FAIL",
                    "errorCount": len(linter.errors),
                    "warningCount": len(linter.warnings),
                    "errors": linter.errors,
                    "warnings": linter.warnings,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
    else:
        for w in linter.warnings:
            print(f"[WARN]  {w['path']}: {w['message']}")
        for e in linter.errors:
            print(f"[ERROR] {e['path']}: {e['message']}", file=sys.stderr)
        status_text = "PASS" if passed else "FAIL"
        print(f"\nStoryboard Lint Result: {status_text} ({len(linter.errors)} errors, {len(linter.warnings)} warnings)")

    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
