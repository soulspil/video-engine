#!/usr/bin/env python3
"""Deterministic pre-review linter for Tech Watchtower short-video voiceover scripts & articles.

Combines:
1. Local konsheng/Sensitive-lexicon scanning (Aho-Corasick) + Advertising Law / platform risk checks
2. AI-slop / boilerplate phrase checks (inspired by ai-slop-detector & tech-content-review)
3. Line-length, storyboard visualType, breath-pause, and 4.0~4.5 chars/s duration/syllable checks
"""

from __future__ import annotations

import argparse
import json
import re
import struct
import sys
from collections import Counter, deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

DEFAULT_LEXICON_DIR = (
    Path(__file__).resolve().parent / "lexicons" / "Sensitive-lexicon" / "Vocabulary"
)

# High-risk lexicons: explicit/political/violent/corrupt/illegal terms
HIGH_RISK_FILES = [
    "暴恐词库.txt",
    "涉枪涉爆.txt",
    "色情词库.txt",
    "色情类型.txt",
    "反动词库.txt",
    "政治类型.txt",
    "贪腐词库.txt",
    "补充词库.txt",
]

# Caution lexicons: ad solicitation / sensitive livelihood / drugs
CAUTION_FILES = [
    "广告类型.txt",
    "民生词库.txt",
]

# Everyday neutral tech/platform nouns present in raw ad lists that cause false positives
TECH_ALLOWLIST = {
    "网络",
    "微信",
    "微博",
    "QQ",
    "淘宝",
    "客服",
    "纠纷",
    "拆迁",
    "打人",
    "盗窃",
    "招聘",
    "复制",
    "刷屏",
    "外挂",
    "自拍",
    "偷拍",
}

# Built-in Chinese Advertising Law & short-video platform traffic-limit rules
PLATFORM_AD_RULES: list[tuple[str, str, str]] = [
    (r"(全网|史上|绝对|全球|宇宙|行业)(第一|最强|最好|最大|最低|最高)", "广告法极限词", "改用具体可核验事实或‘主流/常见/实测’等客观表述"),
    (r"(100%|百分百|绝对)(有效|安全|无风险|赚钱|回本|稳赚)", "保证性绝对承诺", "避免绝对化承诺，改写为适用条件与实际体验"),
    (r"(稳赚不赔|躺赚|暴富|日入[过上]?千|月入[过上]?万|包教包会)", "夸大变现/诱导承诺", "严格禁用夸大收益表述，改写合规辅助场景"),
    (r"(加微[信vV]?|vx|VX|V信|私信领取|点击左下角|关注领资料)", "站外引流/诱导词", "短视频口播应保持内容纯净，避免硬广引流词"),
]

# Zero-tolerance Tier-1 AI boilerplate patterns (any single hit => FAIL)
AI_SLOP_ERRORS: list[tuple[str, str]] = [
    (r"值得注意的是", "AI 腔过渡套话"),
    (r"毫无疑问", "AI 腔断言套话"),
    (r"显而易见", "AI 腔书面套话"),
    (r"总而言之", "AI 腔总结套话"),
    (r"综上所述", "AI 腔总结套话"),
    (r"不言而喻", "AI 腔书面废话"),
    (r"众所周知", "AI 腔废话短语"),
    (r"毋庸置疑", "AI 腔绝对套话"),
    (r"一言以蔽之", "AI 腔文言套话"),
    (r"简而言之", "AI 腔总结套话"),
    (r"全面赋能", "空洞大词/AI 腔"),
    (r"是一把双刃剑", "机械陈词滥调"),
    (r"在这个.{0,8}(飞速发展|日新月异|数字化).{0,4}时代", "机器八股开场白"),
    (r"不仅.{1,25}而且.{1,25}更", "“不仅…而且…更…”机械排比"),
]

# Full 9-category phrase lexicon merged from Playbook check_ai_tone.py (exclude Tier-1 words already checked above)
CHECK_AI_TONE_PHRASES: dict[str, list[str]] = {
    "开场套话": ["让我们", "今天来聊聊", "今天我们来聊", "你有没有想过", "先问一个问题", "你知道吗"],
    "收束套话": ["不难发现", "总的来说", "由此可见", "归根结底"],
    "空心大词": ["赋能", "颠覆", "引领", "打造", "全方位", "无缝", "卓越", "极致", "闭环", "底层逻辑", "抓手", "助力", "生态", "范式", "重塑", "革命性", "里程碑"],
    "金句/对比收束": ["真正重要的是", "这才是关键", "才是关键", "比起", "更关键的是", "本质上"],
    "形容词堆砌": ["令人惊叹", "令人惊艳", "强大的", "独特的", "非凡的", "出色的"],
    "官腔": ["进行优化", "进行了优化", "针对性", "予以", "加以"],
    "直译腔": ["深入探讨", "利用杠杆", "无缝衔接", "游戏规则改变者", "一站式"],
    "背景套话": ["随着", "的发展", "在当今", "在这个时代", "背景下"],
    "假精确": ["用户纷纷表示", "网友纷纷", "据统计", "研究表明"],
    "口语化建议": ["事实上", "换言之", "在某种程度上", "某种意义上", "说实在的", "坦白说", "与此同时", "不得不说"],
}

# Structural regex patterns merged from Playbook check_ai_tone.py (checked per complete sentence across line breaks)
CHECK_AI_TONE_PATTERNS: dict[str, re.Pattern[str]] = {
    "不是A而是B": re.compile(r"不是[^，。！？]{1,20}[，,]?\s*而是"),
    "破折号停顿": re.compile(r"——|--"),
    "冒号架势句": re.compile(r"(关键|核心|答案|原因|逻辑|重点)(在于|是)?[：:]"),
    "首先其次": re.compile(r"首先.*其次|其次.*最后"),
    "既要又要": re.compile(r"既要.{1,15}又要|一边.{1,15}一边"),
    "三连排比": re.compile(r"更[\u4e00-\u9fa5]{1,3}、更[\u4e00-\u9fa5]{1,3}、更[\u4e00-\u9fa5]{1,3}"),
}

# Breath pause tag format: [留白0.4秒给切块动画]
BREATH_PAUSE_RE = re.compile(r"\[留白[^\]]*\]")

# Disallowed formulaic opening ("……？多半没坏/多半不行")
FORMULAIC_OPENING_RE = re.compile(
    r"^[^。！？!?]{2,24}[？?，,]\s*多半(没坏|不行|是|不是|没用)"
)

# Disallowed directory/column-name opening in first 3 seconds ("今天讲X大禁忌 / 官方3步法")
COLUMN_OPENING_RE = re.compile(
    r"^(?:今天|这期|本期|这条视频|咱们今天)?(?:先|来|给你|带你)?(?:讲|聊|说|盘点|分享|拆解|总结)(?:一下)?\s*[一二三四五六七八九十两\d]+\s*(?:大|个|条|种|招|步|坑|误区|禁忌|技巧|方法|铁律)"
    r"|^(?:官方|必看|记住这|收藏这)\s*[一二三四五六七八九十两\d]+\s*(?:大禁忌|步法|个避坑|条铁律|个误区|招)"
)

# Stiff filler transition ("翻开底层文档就知道"); concrete verifiable citations like "XX官方支持文档写了" are allowed & required by Rule 3
STIFF_DOC_TRANSITION_RE = re.compile(r"翻开底层文档就知道")

# Vague official attribution ("官方提醒/官方说") without concrete verifiable doc/standard type nearby
VAGUE_OFFICIAL_SOURCE_RE = re.compile(
    r"(?:官方|有关部门|权威部门|厂家|厂商)(?:提醒|警告|建议|提示|表示|称|说|强调)"
)
CONCRETE_SOURCE_TYPE_RE = re.compile(
    r"支持文档|官方文档|技术文档|开发者文档|帮助中心|说明书|手册|白皮书|国标|GB\s*\d*|国家标准|行业标准|标准|条款|规范|公告|指南|通报|FAQ|论文",
    re.IGNORECASE,
)

# TTS phrase protection: number+unit across line breaks or split inside a line
NUM_UNIT_EDGE_RE = re.compile(r"[零一二三四五六七八九十百千万亿两几半\d%]$")
NUM_UNIT_HEAD_RE = re.compile(
    r"^(?:秒|毫秒|分钟|小时|天|年|次|倍|个|项|步|条|帧|层|核|路|万|亿|赫兹|%|Hz|ms|fps|px|GB|MB)"
)
BROKEN_PHRASE_EDGE_RE = re.compile(r"[会能要把被给让使向往从在对和与跟的地得着了过每]$")
BROKEN_PHRASE_HEAD_RE = re.compile(r"^[\u4e00-\u9fffA-Za-z0-9]")
INLINE_SPLIT_NUM_UNIT_RE = re.compile(
    r"(?:分之[零一二三四五六七八九十百千万亿\d]+|[零一二三四五六七八九十百千万亿两几半\d]+)\s*[，、,\s/]+\s*(?:秒|毫秒|分钟|小时|天|年|次|倍|个|项|步|条|帧|层|核|路|赫兹)"
)
LETTER_ENUM_NOUN_RE = re.compile(
    r"(?<![A-Za-z])[A-Za-z]\s*[、/／]\s*[A-Za-z](?![A-Za-z])[\u4e00-\u9fff]{1,2}"
)
ADV_PREP_SPLIT_RE = re.compile(
    r"(?<=[\u4e00-\u9fffA-Za-z0-9]{2})(?<!全)(全往|都往|全从|都从)(?=[\u4e00-\u9fffA-Za-z])"
)
APPLE_ONLY_SETTING_RE = re.compile(r"降低白点值|辅助功能")
APPLE_PLATFORM_RE = re.compile(r"苹果|iPhone|iOS|iPad", re.IGNORECASE)
ANDROID_ONLY_SETTING_RE = re.compile(r"防闪烁|类\s*DC\s*调光|DC\s*调光")
ANDROID_PLATFORM_RE = re.compile(r"安卓|Android|小米|华为|鸿蒙|OPPO|vivo", re.IGNORECASE)
SYSTEM_SETTING_TERMS_RE = re.compile(
    r"辅助功能|降低白点值|防闪烁|类\s*DC\s*调光|显示设置|控制中心|开发者选项"
)
PLATFORM_TAG_RE = re.compile(
    r"苹果|iPhone|iOS|iPad|安卓|Android|鸿蒙|HarmonyOS|Windows|Mac|macOS|Linux",
    re.IGNORECASE,
)
BIO_MISCONCEPTION_RE = re.compile(
    r"瞳孔[^。！？\n]{0,18}(?:跟着[猛快]?缩|高频收缩|每秒.*缩|随.*闪.*缩)"
)

# Empirical / non-deterministic assertion guard (warn on absolute wording without boundary/official fallback)
ABSOLUTE_EMPIRICAL_ASSERTION_RE = re.compile(
    r"(?:百分百|100%)\s*(?:是|就是|能判断|能确定|确定|管用|没跑)|(?:一定|肯定|必然|绝对)是(?!不是)"
    r"|一眼就能(?:断定|确定|看出是不是)|不用查就知道|只要[^，。！？\n]{1,10}就一定"
)
EMPIRICAL_BOUNDARY_CUE_RE = re.compile(
    r"多半|大多|通常|往往|可能|也可能|特定条件|例外|不一定|未必|主要看"
)
OFFICIAL_FALLBACK_CUE_RE = re.compile(
    r"官方参数|官网|参数表|规格表|问客服|查客服|客服|说明书|设置里|关于本机|以官方为准"
)
# Tech/spec comparison videos should include a quick "how to check which one you have" pointer
COMPARISON_TOPIC_CUE_RE = re.compile(
    r"(?:对比|区别|差别|不同版本|哪种方案|哪一种|怎么选|选哪个|买哪个|规格表|版本差异)"
)
QUICK_SELF_CHECK_CUE_RE = re.compile(
    r"(?:快速确认|怎么看自己|怎么判断自己|查一下|搜(?:一下|具体)?机型|机型参数|设置里看|系统设置|关于本机|看标识|看铭牌|看标签|看参数|看规格表|对号入座|属于哪一种)"
)

# Farewell / engagement-begging / empty rhetorical-question clichés that weaken the ending
ENDING_CLICHE_FAREWELL_RE = re.compile(
    r"(下期见|下期拆给你看|顺便留个坑|关注不迷路|点赞收藏关注|点赞收藏|求赞|求关注|点个赞|记得点赞|关注我|评论区扣|你学会了吗|你中招了吗|你踩坑了吗|你遇到过吗|是不是很神奇|总结如下|速记清单|我们下期再见)"
)
# Mid-roll re-hook / twist cue expected around 15-20s in longer scripts
MID_REHOOK_CUE_RE = re.compile(
    r"(但是|但其实|不过|更狠的是|最致命|关键在于|其实|90%|别急|真正|反转|真相是|坑的是|问题在于|离谱的是)"
)

# Visual type extraction from storyboard cues ([画面意图: ...] or legacy [画面需求: ...])
CUE_TAG_RE = re.compile(r"\[画面(?:意图|需求)")
# Screen-only prompt display line ([画面提示词: ...] / [提示词展示: ...] / [屏幕提示词: ...]) - not spoken or counted
PROMPT_DISPLAY_LINE_RE = re.compile(
    r"^\[(?:画面提示词|提示词展示|屏幕提示词|屏幕展示提示词|画面展示)\s*[:：]"
)
VISUAL_TYPE_EXPLICIT_RE = re.compile(
    r"(?:visualType|visual_type|类型)\s*[=：:]\s*([^\s,，;；|\]）)]+)",
    re.IGNORECASE,
)
VISUAL_TYPE_KEYWORDS: list[tuple[str, tuple[str, ...]]] = [
    ("doc_spotlight", ("docspotlight", "doc_spotlight", "文档推镜", "截图")),
    ("ai_chat", ("aichatstream", "ai_chat", "流式对话", "打字机")),
    ("token_split", ("tokensplitter", "token_split", "词块", "切分")),
    ("particle_analogy", ("particleanalogy", "particle_analogy", "粒子", "抓米", "倒水", "课桌")),
    ("camera_canvas", ("cameracanvas", "camera_canvas", "大画布", "虚拟镜头")),
    ("code_terminal", ("code_terminal", "codeterminal", "代码", "终端")),
    ("compare", ("compare", "对比")),
]

# Named commercial LLM / AI product names to flag as warnings (prefer generic phrasing in AI drafts)
NAMED_LLM_RE = re.compile(
    r"(?<![A-Za-z])(?:DeepSeek|Kimi|ChatGPT|GPT-\d+(?:\.\d+)?|OpenAI|Claude|Anthropic|Gemini|Grok|Perplexity|Copilot)(?![A-Za-z])"
    r"|豆包|腾讯元宝|通义千问|文心一言|智谱清言|讯飞星火|海螺AI|可灵AI|即梦AI",
    re.IGNORECASE,
)

# Academic / English-title book-quote citations like 《Reasoning best practices》 or 《Do NOT Think That Much for 2+3=?》
ACADEMIC_EN_CITATION_RE = re.compile(r"《[^》\u4e00-\u9fff]*[A-Za-z]{3,}[^》\u4e00-\u9fff]*》")

# Inline polyphone annotation format: {原字|拼音} or {原字|拼音|TTS消歧文本}
POLYPHONE_MARK_RE = re.compile(r"\{([^|{}\n]+)\|([^|{}\n]+)(?:\|([^|{}\n]*))?\}")

# Curated fallback map: (char, tone-numbered or bare pinyin) -> unambiguous homophone for edge-tts
POLYPHONE_TTS_FALLBACK: dict[tuple[str, str], str] = {
    ("行", "xing2"): "形",
    ("行", "xing"): "形",
    ("行", "hang2"): "航",
    ("行", "hang"): "航",
    ("重", "chong2"): "虫",
    ("重", "chong"): "虫",
    ("重", "zhong4"): "众",
    ("重", "zhong"): "众",
    ("调", "tiao2"): "条",
    ("调", "tiao"): "条",
    ("调", "diao4"): "掉",
    ("调", "diao"): "掉",
    ("长", "chang2"): "常",
    ("长", "chang"): "常",
    ("长", "zhang3"): "掌",
    ("长", "zhang"): "掌",
    ("还", "hai2"): "孩",
    ("还", "hai"): "孩",
    ("还", "huan2"): "环",
    ("还", "huan"): "环",
    ("得", "dei3"): "逮",
    ("得", "dei"): "逮",
    ("得", "de2"): "德",
    ("得", "de"): "德",
    ("觉", "jue2"): "决",
    ("觉", "jue"): "决",
    ("觉", "jiao4"): "叫",
    ("觉", "jiao"): "叫",
    ("数", "shu3"): "暑",
    ("数", "shu4"): "树",
    ("发", "fa4"): "珐",
    ("为", "wei2"): "维",
    ("为", "wei4"): "位",
    ("卡", "qia3"): "恰",
    ("卡", "qia"): "恰",
    ("率", "lv4"): "绿",
    ("率", "lv"): "绿",
    ("率", "shuai4"): "帅",
    ("模", "mu2"): "某",
    ("模", "mu"): "某",
    ("模", "mo2"): "磨",
    ("假", "jia3"): "甲",
    ("假", "jia4"): "价",
    ("干", "gan1"): "甘",
    ("干", "gan4"): "赣",
    ("划", "hua2"): "华",
    ("划", "hua4"): "话",
    ("切", "qie1"): "茄",
    ("切", "qie4"): "怯",
    ("给", "ji3"): "挤",
    ("给", "ji"): "挤",
    ("量", "liang2"): "良",
    ("量", "liang4"): "亮",
    ("省", "sheng3"): "审",
    ("省", "xing3"): "醒",
    ("应", "ying1"): "英",
    ("应", "ying4"): "硬",
    ("只", "zhi3"): "纸",
    ("只", "zhi1"): "知",
    ("种", "zhong3"): "肿",
    ("种", "zhong4"): "众",
    ("着", "zhao2"): "招",
    ("着", "zhao"): "招",
    ("着", "zhuo2"): "卓",
    ("弹", "tan2"): "谈",
    ("弹", "tan"): "谈",
    ("弹", "dan4"): "淡",
    ("弹", "dan"): "淡",
    ("塞", "sai1"): "腮",
    ("塞", "sai"): "腮",
    ("塞", "se4"): "瑟",
    ("塞", "se"): "瑟",
    ("塞", "sai4"): "赛",
    ("夹", "jia1"): "家",
    ("夹", "jia"): "家",
    ("夹", "jia2"): "荚",
    ("扎", "zha1"): "渣",
    ("扎", "zha"): "渣",
    ("扎", "za1"): "匝",
    ("扎", "zha2"): "闸",
    ("粘", "zhan1"): "沾",
    ("粘", "zhan"): "沾",
    ("粘", "nian2"): "年",
    ("粘", "nian"): "年",
    ("削", "xiao1"): "消",
    ("削", "xiao"): "消",
    ("削", "xue1"): "薛",
    ("削", "xue"): "薛",
    ("剥", "bo1"): "波",
    ("剥", "bao1"): "包",
    ("倒", "dao3"): "岛",
    ("倒", "dao4"): "到",
    ("处", "chu3"): "楚",
    ("处", "chu4"): "触",
    ("差", "cha4"): "岔",
    ("差", "cha1"): "叉",
    ("差", "chai1"): "拆",
    ("差", "ci1"): "疵",
    ("晃", "huang3"): "谎",
    ("间", "jian1"): "肩",
    ("间", "jian4"): "见",
}

_TONE_DIACRITIC_MAP = str.maketrans({
    "ā": "a1", "á": "a2", "ǎ": "a3", "à": "a4",
    "ē": "e1", "é": "e2", "ě": "e3", "è": "e4",
    "ī": "i1", "í": "i2", "ǐ": "i3", "ì": "i4",
    "ō": "o1", "ó": "o2", "ǒ": "o3", "ò": "o4",
    "ū": "u1", "ú": "u2", "ǔ": "u3", "ù": "u4",
    "ǖ": "v1", "ǘ": "v2", "ǚ": "v3", "ǜ": "v4", "ü": "v",
})

# Critical TTS misread collocations (unmarked -> ERROR so Stage 2 script_lint blocks immediately)
CRITICAL_TTS_POLYPHONES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"塞[进满到入回住中下着在给]|往.{0,2}塞|硬塞|乱塞|死塞|偷塞|胡塞|全塞|都塞|别塞|先塞|再塞|只塞|堵塞|阻塞"), "「塞」极易在 TTS 中误读 sè/sāi，口语“塞东西/塞中间”请标注 {塞|sāi|腮}，书面“堵塞”请标注 {塞|sè|瑟}"),
    (re.compile(r"夹[着在进住到上带杂层心句]|往.{0,2}夹|中间夹"), "「夹」极易误读 jiá/jiā，建议标注 {夹|jiā|家} 或 {夹|jiá|荚}"),
    (re.compile(r"改行|写行|在行|国行|港行|美行|日行|欧行|水行"), "「行」易与前字粘连误读为 háng/xíng，建议标注 {行|xíng|形} 或 {行|háng|航}"),
    (re.compile(r"卡住|卡壳|卡死|卡顿|卡在"), "「卡」在 TTS 中偶有误读 qiǎ/kǎ；无歧义时可不替字，确需消歧请用单音字（严禁用同为多音字的「咔」）"),
    (re.compile(r"粘[住上连贴着]|粘贴"), "「粘」易误读 zhān/nián，建议标注 {粘|zhān|沾} 或 {粘|nián|年}"),
    (re.compile(r"扎[堆根实稳进]|挣扎|包扎"), "「扎」极易误读 zhā/zhá/zā，建议标注 {扎|zhā|渣}、{扎|zhá|闸} 或 {扎|zā|匝}"),
]

# High-risk Chinese TTS polyphone / cross-word segmentation collider patterns (unmarked -> WARNING)
HIGH_RISK_POLYPHONES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"一行|排行"), "「行」易与前字粘连误读为 háng/xíng，建议标注 {行|xíng|形} 或 {行|háng|航}"),
    (re.compile(r"弹[出窗回]|反弹|回弹"), "「弹」易在口语中误读 dàn/tán，建议标注 {弹|tán|谈}"),
    (re.compile(r"调[出取用整]|微调"), "「调」易误读 tiáo/diào，建议标注 {调|diào|掉} 或 {调|tiáo|条}"),
    (re.compile(r"重[来开装写算]"), "「重」易误读 zhòng/chóng，建议标注 {重|chóng|虫}"),
    (re.compile(r"长[得大成出短]|太长|多长|拉长"), "「长」易误读 zhǎng/cháng，建议标注 {长|zhǎng|掌} 或 {长|cháng|常}"),
    (re.compile(r"还[给钱清]"), "「还」易与后字粘连误读 huán/hái，建议标注 {还|hái|孩} 或 {还|huán|环}"),
    (re.compile(r"得[先用看靠等把]|总得|非得"), "「得」在口语中易误读 de/dé/děi，建议确认读音并标注 {得|děi|逮} 或 {得|de}"),
    (re.compile(r"睡着|着[火急凉迷]"), "「着」易误读 zhe/zháo/zhuó，建议标注 {着|zháo|招} 或 {着|zhe}"),
    (re.compile(r"数[不来清了]|倒数"), "「数」易误读 shǔ/shù，建议标注 {数|shǔ|暑} 或 {数|shù|树}"),
    (re.compile(r"供给"), "「给」易误读 gěi/jǐ，建议标注 {给|jǐ|挤}"),
    (re.compile(r"露[面馅出脸]"), "「露」易误读 lòu/lù，建议标注 {露|lòu} 或 {露|lù}"),
    (re.compile(r"背[包着负起]"), "「背」易误读 bēi/bèi，建议标注 {背|bēi} 或 {背|bèi}"),
    (re.compile(r"干[嘛活]"), "「干」易误读 gān/gàn，建议标注 {干|gàn|赣} 或 {干|gān|甘}"),
    (re.compile(r"没收|沉没"), "「没」易误读 méi/mò，建议标注 {没|mò}"),
    (re.compile(r"下载|加载|记载"), "「载」易误读 zài/zǎi，建议标注 {载|zài} 或 {载|zǎi}"),
    (re.compile(r"削[减弱皮]|剥削"), "「削」易误读 xiāo/xuē，建议标注 {削|xuē|薛} 或 {削|xiāo|消}"),
    (re.compile(r"倒[腾手贴挂立]|倒[是来]"), "「倒」易误读 dǎo/dào，建议确认读音并标注 {倒|dǎo|岛} 或 {倒|dào|到}"),
    (re.compile(r"差[不点别远]|参差|出差"), "「差」易误读 chà/chā/chāi/cī，建议标注 {差|chà|岔}、{差|chā|叉} 或 {差|chāi|拆}"),
    (re.compile(r"扫描全能王"), "工具专有名词「扫描全能王」易被 TTS 拆词停顿为「扫描 / 全能王」，写稿时请给出连读/断句指示（如 {扫描全能王|sǎo miáo quán néng wáng|，扫描全能王} 或前后加逗号隔开前序动词）"),
    (re.compile(r"(?<![A-Za-z])(?:WPS|OCR|PDF|NAS|SSH|URL|VPN)(?![A-Za-z])"), "英文缩写易被 TTS 怪读或吞音，写稿时请用 {原词|字母读法|TTS替字} 给出读音指示（如 {WPS|w p s|达不溜P S}、{OCR|o c r|O C R}）"),
]

PUNCT_RE = re.compile(r"[，。！？、；：“”‘’（）()《》【】\[\]—…·,.;:!?\"'\s-]")
CJK_RE = re.compile(r"[\u4e00-\u9fff]")
ENG_WORD_RE = re.compile(r"[A-Za-z]+")
DIGIT_RE = re.compile(r"\d")

MD_IMAGE_RE = re.compile(r"!\[([^\]]*)\]\(([^)]+)\)")
MD_LINK_RE = re.compile(r"(?<!!)\[([^\]]+)\]\(([^)]+)\)")
HTML_LINK_RE = re.compile(r"<a\b[^>]*>|href\s*=", re.IGNORECASE)
URL_RE = re.compile(r"(?:https?://|ftp://|www\.)[^\s<>()\[\]\"'，。！？、；：“”‘’]+", re.IGNORECASE)
BARE_DOMAIN_RE = re.compile(
    r"(?<![A-Za-z0-9_.-])(?:[A-Za-z0-9-]+\.)+(?:com\.cn|org\.cn|net\.cn|gov\.cn|edu\.cn|com|cn|org|net|io|ai|dev|app|tools|me|co|cc|tv|edu|gov|info|xyz|top|site|tech|wiki|gg|ly|so|to|fm|im|sh)\b",
    re.IGNORECASE,
)

# Article-mode constants & patterns (Phase 3 hard rules)
ARTICLE_MIN_IMAGES = 2
ARTICLE_MIN_IMAGE_WIDTH = 600
ARTICLE_MAX_CHARS_ERROR = 2200
ARTICLE_MIN_CHARS_WARN = 600
ARTICLE_MAX_PARAGRAPH_CHARS_WARN = 65
ARTICLE_MAX_PARAGRAPH_CHARS_ERROR = 80
ARTICLE_MAX_BULLET_CHARS_WARN = 85
ARTICLE_MIN_HASHTAGS = 4
ARTICLE_MAX_HASHTAGS = 6
ARTICLE_MIN_BOLD_CONCLUSIONS = 2

ARTICLE_TABLE_SEP_RE = re.compile(r"^\s*\|?(?:\s*:?-+:?\s*\|)+\s*:?-+:?\s*\|?\s*$")
ARTICLE_HTML_TABLE_RE = re.compile(r"<table\b", re.IGNORECASE)
ARTICLE_IMG_LINE_RE = re.compile(r"^!\[(?P<alt>[^\]]*)\]\((?P<src>[^)]+)\)\s*$")
ARTICLE_IMG_SPEC_RE = re.compile(r"<!--\s*IMG_SPEC\b", re.IGNORECASE)
ARTICLE_PREFIX_FILE_RE = re.compile(r"^(?:article|draft)-(\d{4})\.md$")
ARTICLE_RELATIVE_TIME_RE = re.compile(r"(今年|去年|明年|上个月|下个月|上星期|前不久|前几天)")
ARTICLE_SPAM_CTA_RE = re.compile(r"(关注公众号|点个在看|点赞收藏关注|加群领取|私信领取|点击下方链接|扫码关注|长按二维码)")
ARTICLE_SOURCE_PHRASE_RE = re.compile(
    r"(?:[\u4e00-\u9fffA-Za-z0-9]{2,14}(?:官方中文(?:技术|支持)?文档|官方文档|技术文档|支持文档))"
    r"|(?:(?:央视|新华网|人民网|澎湃新闻|36氪|BBC|谷歌|微软|苹果)[^\s，。；！？]{0,8}(?:报道过|指出|说明|称|表示|采访))"
)
ARTICLE_RAW_JARGON_RE = re.compile(r"(硬件中断|S0\s*状态|S3\s*睡眠|RLHF|Tokenizer|注册表路径)")
ARTICLE_GEEK_SECTION_RE = re.compile(r"^##\s+.*(?:极客进阶|命令行|终端自查)")
ARTICLE_OVERPROMISE_TITLE_RE = re.compile(r"(?:10|十)\s*秒搞定|一键完成|零门槛")
ARTICLE_HIGH_THRESHOLD_OP_RE = re.compile(
    r"(?:另存为[^。\n]{0,12}\.ics|保存类型[^。\n]{0,10}所有文件|选择[^。\n]{0,8}所有文件|改(?:文件)?后缀|修改(?:文件)?后缀|后缀名|UTF-?8\s*编码|改为?\s*UTF-?8|敲命令行)",
    re.IGNORECASE,
)
ARTICLE_TECH_VALUE_RE = re.compile(
    r"(?:\d+(?:\.\d+)?\s*(?:dBm|mW|毫瓦|MHz|GHz|Mbps|Gbps)\b|\d+\s*个?\s*tokens?\b)",
    re.IGNORECASE,
)
ARTICLE_DATA_REF_CUE_RE = re.compile(
    r"(?:相当于|好比|平时|日常|满格|普通|一般|对比|相比|不到|只有|超过|几倍|十倍|百倍|千倍|倍|大约|差不多)"
)
ARTICLE_BOLD_SPAN_RE = re.compile(r"\*\*([^*]+)\*\*")
ARTICLE_AI_DISCLOSURE_RE = re.compile(r"^(?:注[：:]\s*)?(?:本文|内容)?含\s*AI\s*(?:辅助|协助)?生成内容")
ARTICLE_FLOW_IMG_SRC_RE = re.compile(r"(?:^|[-_/])flow(?:[-_.]|steps|$)", re.IGNORECASE)
ARTICLE_CHECKLIST_IMG_SRC_RE = re.compile(r"(?:^|[-_/])checklist(?:[-_.]|card|$)", re.IGNORECASE)
ARTICLE_FORBIDDEN_CLICHES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"常见\s*AI\s*(?:对话助手|工具)"), "禁用生硬泛化词「常见 AI 对话助手/工具」，请改为「手机里的 AI 助手」等自然口语"),
    (re.compile(r"主流大模型"), "禁用生硬泛化词「主流大模型」，请改为具象场景演示视角与自然口语"),
    (re.compile(r"有(?:研究)?团队实测过"), "禁用官话「有团队实测过」，请改为具象场景演示视角"),
    (re.compile(r"(?:公开|官方)技术说明里提到"), "禁用官话「公开/官方技术说明里提到」，请改用自然转述或给出具体信源"),
    (re.compile(r"业内通常认为"), "禁用官话「业内通常认为」，请改用具体场景或有出处的客观描述"),
]
ARTICLE_FUZZY_PERCENT_RE = re.compile(
    r"(?:(?:准确率|识别率|成功率|正确率|提升幅度|误判率)[^。！？\n]{0,12}\d+(?:\.\d+)?%\s*(?:[~～—-]\s*\d+(?:\.\d+)?%|以上|左右))"
    r"|(?:\d+(?:\.\d+)?%\s*[~～—-]\s*\d+(?:\.\d+)?%)"
)


@dataclass
class AhoNode:
    children: dict[str, int] = field(default_factory=dict)
    fail: int = 0
    outputs: list[tuple[str, str]] = field(default_factory=list)


class AhoAutomaton:
    """Minimal zero-dependency Aho-Corasick multi-pattern matcher."""

    def __init__(self) -> None:
        self.nodes: list[AhoNode] = [AhoNode()]

    def add(self, word: str, category: str) -> None:
        cur = 0
        for ch in word:
            nxt = self.nodes[cur].children.get(ch)
            if nxt is None:
                nxt = len(self.nodes)
                self.nodes.append(AhoNode())
                self.nodes[cur].children[ch] = nxt
            cur = nxt
        self.nodes[cur].outputs.append((word, category))

    def build(self) -> None:
        q: deque[int] = deque()
        for nxt in self.nodes[0].children.values():
            q.append(nxt)
        while q:
            u = q.popleft()
            for ch, v in self.nodes[u].children.items():
                f = self.nodes[u].fail
                while f and ch not in self.nodes[f].children:
                    f = self.nodes[f].fail
                self.nodes[v].fail = self.nodes[f].children.get(ch, 0)
                if self.nodes[self.nodes[v].fail].outputs:
                    self.nodes[v].outputs.extend(self.nodes[self.nodes[v].fail].outputs)
                q.append(v)

    def search(self, text: str) -> list[tuple[str, str]]:
        hits: list[tuple[str, str]] = []
        seen: set[tuple[str, str]] = set()
        cur = 0
        for ch in text:
            while cur and ch not in self.nodes[cur].children:
                cur = self.nodes[cur].fail
            cur = self.nodes[cur].children.get(ch, 0)
            for item in self.nodes[cur].outputs:
                if item not in seen:
                    seen.add(item)
                    hits.append(item)
        return hits


def load_lexicon(lexicon_dir: Path, files: Iterable[str]) -> AhoAutomaton:
    ac = AhoAutomaton()
    for fname in files:
        fpath = lexicon_dir / fname
        if not fpath.exists():
            continue
        cat = fname.removesuffix(".txt")
        for raw in fpath.read_text(encoding="utf-8", errors="ignore").splitlines():
            w = raw.strip()
            if not w or w in TECH_ALLOWLIST:
                continue
            # Skip ultra-short tokens (<2 CJK/mixed chars or <4 pure ASCII) to avoid stray noise
            if w.isascii():
                if len(w) < 4:
                    continue
            elif len(w) < 2:
                continue
            ac.add(w.lower(), cat)
    ac.build()
    return ac


def _normalize_visual_type(raw_val: str) -> str:
    low = raw_val.strip().strip("\"'`").lower()
    compact = low.replace("_", "").replace("-", "")
    for canonical, keywords in VISUAL_TYPE_KEYWORDS:
        if low == canonical:
            return canonical
        for kw in keywords:
            kw_compact = kw.replace("_", "").replace("-", "")
            if kw in low or kw_compact in compact:
                return canonical
    return low


def extract_visual_type(cue_line: str) -> str | None:
    """Extract canonical visualType from `[画面意图: ...]` or legacy `[画面需求: ...]`."""
    m = VISUAL_TYPE_EXPLICIT_RE.search(cue_line)
    if m:
        val = m.group(1).strip().strip("\"'`")
        if val:
            return _normalize_visual_type(val)
    # Lightweight Stage 2 `[画面意图: ...]` cues without explicit `visualType=`
    # defer template choice to Stage 4A and must not trigger consecutive-type errors.
    if "[画面意图" in cue_line:
        return None
    low = cue_line.lower()
    for canonical, keywords in VISUAL_TYPE_KEYWORDS:
        if any(kw in low for kw in keywords):
            return canonical
    return None


def _iter_script_lines(md_text: str, raw_mode: bool) -> Iterable[tuple[int, str]]:
    """Yield (line_no, stripped_line) within the script body (including storyboard cues).

    Fenced code blocks (```), blockquotes (>), and explicit screen-only prompt lines
    ([画面提示词: ...]) are skipped so on-screen prompts never count as spoken lines.
    """
    lines = md_text.splitlines()
    in_code_fence = False
    if raw_mode:
        for i, ln in enumerate(lines, 1):
            s = ln.strip()
            if s.startswith("```"):
                in_code_fence = not in_code_fence
                continue
            if in_code_fence:
                continue
            if (
                not s
                or s.startswith("#")
                or s.startswith(">")
                or PROMPT_DISPLAY_LINE_RE.match(s)
            ):
                continue
            yield i, s
        return

    in_script_section = False
    for i, ln in enumerate(lines, 1):
        s = ln.strip()
        if s.startswith("```"):
            in_code_fence = not in_code_fence
            continue
        if re.match(r"^##\s+", s) and not in_code_fence:
            if not in_script_section and any(k in s for k in ("口播", "分镜脚本", "脚本")):
                in_script_section = True
                continue
            if in_script_section:
                break
        if not in_script_section or in_code_fence:
            continue
        if CUE_TAG_RE.search(s):
            yield i, s
            continue
        if (
            not s
            or s.startswith("#")
            or s.startswith(">")
            or s.startswith("---")
            or s.startswith("- ")
            or s.startswith("* ")
            or s.startswith("<!--")
            or PROMPT_DISPLAY_LINE_RE.match(s)
        ):
            continue
        yield i, s


def extract_script_metadata(md_text: str, raw_mode: bool) -> tuple[int, list[str | None]]:
    """Return (breath_pause_count, per_cue_visual_types) for video-script linting."""
    breath_pause_count = 0
    for _, s in _iter_script_lines(md_text, raw_mode=raw_mode):
        if CUE_TAG_RE.search(s):
            continue
        breath_pause_count += len(BREATH_PAUSE_RE.findall(s))

    cue_visual_types = [
        extract_visual_type(ln)
        for ln in md_text.splitlines()
        if CUE_TAG_RE.search(ln)
    ]
    return breath_pause_count, cue_visual_types


def extract_voiceover(md_text: str, raw_mode: bool) -> tuple[list[tuple[int, str]], int]:
    """Return ([(line_no, spoken_line)], storyboard_cue_count)."""
    lines = md_text.splitlines()
    cue_count = sum(1 for ln in lines if CUE_TAG_RE.search(ln))
    spoken: list[tuple[int, str]] = []

    for i, s in _iter_script_lines(md_text, raw_mode=raw_mode):
        if CUE_TAG_RE.search(s):
            continue
        if BREATH_PAUSE_RE.search(s):
            cleaned = re.sub(r"\s{2,}", " ", BREATH_PAUSE_RE.sub("", s)).strip()
            if not cleaned or not cleaned.strip("` "):
                continue
            s = cleaned
        spoken.append((i, s))
    return spoken, cue_count


def _normalize_pinyin_key(py: str) -> str:
    """Normalize tone-marked or numbered pinyin like 'xíng' or 'xing2' -> 'xing2'."""
    s = py.strip().lower().translate(_TONE_DIACRITIC_MAP)
    digits = "".join(ch for ch in s if ch.isdigit())
    letters = "".join(ch for ch in s if ch.isalpha())
    return f"{letters}{digits}"


def strip_polyphone_marks(text: str) -> str:
    """Strip inline {char|pinyin(|tts)} annotations to clean display text for subtitles & counting."""
    return POLYPHONE_MARK_RE.sub(lambda m: m.group(1), text)


def render_tts_text(text: str) -> str:
    """Convert inline {char|pinyin(|tts)} annotations into unambiguous TTS input for edge-tts."""

    def _replace(m: re.Match[str]) -> str:
        orig = m.group(1).strip()
        py = m.group(2).strip()
        override = (m.group(3) or "").strip() if m.group(3) is not None else ""
        if override:
            return override
        norm_py = _normalize_pinyin_key(py)
        bare_py = "".join(ch for ch in norm_py if ch.isalpha())
        mapped = POLYPHONE_TTS_FALLBACK.get((orig, norm_py)) or POLYPHONE_TTS_FALLBACK.get((orig, bare_py))
        if mapped:
            return mapped
        # Safe word-boundary break fallback when no homophone override is listed
        return f" {orig}"

    return POLYPHONE_MARK_RE.sub(_replace, text)


def count_syllables(line: str) -> int:
    clean_line = strip_polyphone_marks(line)
    cjk = len(CJK_RE.findall(clean_line))
    digits = len(DIGIT_RE.findall(clean_line))
    eng_tokens = ENG_WORD_RE.findall(clean_line)
    # AI/ChatGPT/DeepSeek average ~2 syllables in Mandarin voiceover
    eng_syl = sum(2 if len(tok) <= 8 else 3 for tok in eng_tokens)
    return cjk + digits + eng_syl


_CLAUSE_SPLIT_RE = re.compile(r"[，。！？；：、,.!?;:（）()《》【】\[\]“”‘’\"'—…·]+")


def find_long_unpunctuated_clauses(
    text: str,
    warn_syllables: int = 14,
    error_syllables: int = 18,
    max_cjk_chars: int = 12,
) -> list[tuple[str, int, str]]:
    """Detect long unpunctuated clauses (>12 consecutive CJK chars) that cause TTS prosody splits."""
    clean_text = strip_polyphone_marks(text)
    hits: list[tuple[str, int, str]] = []
    for raw_clause in _CLAUSE_SPLIT_RE.split(clean_text):
        clause = re.sub(r"\s+", " ", raw_clause).strip()
        if not clause:
            continue
        cjk_count = len(CJK_RE.findall(clause))
        if cjk_count > max_cjk_chars:
            hits.append(("error", cjk_count, clause))
    return hits


def lint_script(path: Path, lexicon_dir: Path, raw_mode: bool = False) -> dict:
    text = path.read_text(encoding="utf-8")
    spoken_lines, cue_count = extract_voiceover(text, raw_mode=raw_mode)
    breath_pause_count, cue_visual_types = extract_script_metadata(text, raw_mode=raw_mode)
    visual_types = [vt for vt in cue_visual_types if vt is not None]

    errors: list[str] = []
    warnings: list[str] = []

    if not spoken_lines:
        errors.append("未能提取到口播正文行（请检查是否包含 `## 三、...口播分镜脚本` 章节，或改用 `--raw`）。")

    if not raw_mode and cue_count == 0:
        errors.append("缺少 `[画面意图: ...]`（或 `[画面需求: ...]`）分镜画面标注。")

    # Consecutive storyboard visualType anti-fatigue check
    prev_vt: str | None = None
    for vt in cue_visual_types:
        if vt is not None and prev_vt == vt:
            errors.append(
                f"视觉节奏防疲劳违规：连续两个分镜使用了相同的 visualType「{vt}」，请交替使用不同视觉形态。"
            )
        prev_vt = vt

    # Validate & inspect polyphone annotations, and strip them before subtitle/char checks
    polyphone_marks_count = 0
    unmarked_polyphone_hits: list[str] = []
    display_lines: list[tuple[int, str]] = []
    for line_no, raw_line in spoken_lines:
        cleaned_raw = re.sub(r"\s{2,}", " ", BREATH_PAUSE_RE.sub("", raw_line)).strip()
        if not cleaned_raw:
            continue
        marks = list(POLYPHONE_MARK_RE.finditer(cleaned_raw))
        polyphone_marks_count += len(marks)
        for m in marks:
            if not m.group(1).strip() or not m.group(2).strip():
                errors.append(f"第 {line_no} 行多音字标注格式错误：`{m.group(0)}`（应为 `{{原字|拼音}}` 或 `{{原字|拼音|TTS替字}}`）")
        # Check stray unclosed or unpiped braces outside valid annotations
        masked_line = POLYPHONE_MARK_RE.sub("□", cleaned_raw)
        if "{" in masked_line or "}" in masked_line:
            errors.append(f"第 {line_no} 行存在格式不完整的多音字花括号：`{cleaned_raw}`（标准格式为 `{{原字|拼音}}` 或 `{{原字|拼音|TTS替字}}`）")
        for pat, tip in CRITICAL_TTS_POLYPHONES:
            for hm in pat.finditer(masked_line):
                errors.append(f"必标多音字拦截：第 {line_no} 行出现未标注必错词「{hm.group(0)}」（{tip}）")
        for pat, tip in HIGH_RISK_POLYPHONES:
            for hm in pat.finditer(masked_line):
                unmarked_polyphone_hits.append(f"多音字提示：第 {line_no} 行出现未标注高危词「{hm.group(0)}」（{tip}）")
        display_lines.append((line_no, strip_polyphone_marks(cleaned_raw)))

    warnings.extend(unmarked_polyphone_hits)

    # Stats & per-line length check (<= 15 chars without punctuation, using clean display lines)
    no_punct_chars = 0
    with_punct_chars = 0
    total_syllables = 0
    long_lines: list[tuple[int, int, str]] = []

    for idx_line, (line_no, line) in enumerate(display_lines):
        clean = PUNCT_RE.sub("", line)
        no_punct_chars += len(clean)
        with_punct_chars += len(line)
        total_syllables += count_syllables(line)
        if len(clean) > 14:
            long_lines.append((line_no, len(clean), line))

        for level, cjk_cnt, clause in find_long_unpunctuated_clauses(line):
            if level == "error":
                errors.append(
                    f"TTS 无标点长句拦截：第 {line_no} 行「{clause}」连续 {cjk_cnt} 个汉字无标点停顿（>12），请按自然呼吸气口补全逗号。"
                )

        for m_split in INLINE_SPLIT_NUM_UNIT_RE.finditer(line):
            errors.append(
                f"TTS 词组防劈断违规：第 {line_no} 行「{m_split.group(0)}」把数字与单位隔开，会导致 TTS 机械停顿，请连写。"
            )
        for m_enum in LETTER_ENUM_NOUN_RE.finditer(line):
            warnings.append(
                f"TTS 字母枚举防跨句粘连提醒：第 {line_no} 行「{m_enum.group(0)}」含单字母顿号/斜杠枚举+汉字，F5-TTS 易在字母与名词间停顿并把名词甩进下一句，建议展开写为完整词（如「C盘和D盘」）。"
            )
        for m_ap in ADV_PREP_SPLIT_RE.finditer(line):
            warnings.append(
                f"TTS 易劈断副词+介词提醒：第 {line_no} 行「{line}」中的「{m_ap.group(1)}」在无标点分句中易被拆成两拍，建议在前面补逗号自然停顿（如「……，{m_ap.group(1)}……」）。"
            )
        if idx_line + 1 < len(display_lines):
            next_line_no, next_line = display_lines[idx_line + 1]
            cur_stripped = line.rstrip()
            nxt_stripped = next_line.lstrip()
            if (
                cur_stripped
                and nxt_stripped
                and NUM_UNIT_EDGE_RE.search(cur_stripped)
                and NUM_UNIT_HEAD_RE.search(nxt_stripped)
            ):
                errors.append(
                    f"TTS 词组防劈断违规：第 {line_no} 行尾与第 {next_line_no} 行首将「{cur_stripped[-4:]}{nxt_stripped[:4]}」跨行拆分，会导致 TTS 停顿，请合并到同一行。"
                )
            elif (
                cur_stripped
                and nxt_stripped
                and BROKEN_PHRASE_EDGE_RE.search(cur_stripped)
                and BROKEN_PHRASE_HEAD_RE.search(nxt_stripped)
            ):
                errors.append(
                    f"台词断句割裂拦截：第 {line_no} 行尾「{cur_stripped[-3:]}」与第 {next_line_no} 行首「{nxt_stripped[:3]}」在助词/动词处跨行劈开，会导致朗读停顿割裂，请在意群边界重排断句。"
                )

    for line_no, line in display_lines:
        if "；" in line:
            errors.append(
                f"第 {line_no} 行含中文分号 `；`（TTS 极易无停顿滑连导致粘句），请改为逗号 `，` 或句号 `。`：`{line}`"
            )
    for line_no, length, line in long_lines:
        errors.append(f"第 {line_no} 行超 14 字字幕上限（{length} 字）：`{line}`")

    if no_punct_chars > 290:
        warnings.append(
            f"口播总字数（去标点）{no_punct_chars} 字偏多（硬上限 ≤290 字 / ≤60 秒，请确认无跑题或废话注水）。"
        )
    elif no_punct_chars < 130 and display_lines:
        warnings.append(
            f"口播总字数（去标点）偏少（{no_punct_chars} 字），弹性区间建议 150~240 字（轻技巧 30~42s，深度机制 42~55s）。"
        )
    elif no_punct_chars > 240 and display_lines:
        warnings.append(
            f"口播总字数（去标点）{no_punct_chars} 字，已启用 240~290 字深度机制弹性余量；请确认核心事实完整、零废话注水且总时长 ≤60 秒。"
        )

    if breath_pause_count == 0 and not raw_mode:
        warnings.append("缺少 [留白0.4秒...] 画面喘息点标注，建议在核心动效爆发处插入 0.4 秒呼吸留白。")

    # Estimate duration at 5.0 syllables/sec (doubao_tts 4-tier calibrated speech ~4.94-5.23 no-punct chars/s) + 0.28s per breath/scene pause + 0s cold-open intro
    effective_pauses = breath_pause_count if breath_pause_count > 0 else max(0, cue_count - 1)
    est_speech_s = (
        (total_syllables / 5.0)
        + (0.28 * effective_pauses)
        + (0.04 * max(0, len(display_lines) - 1))
    )
    est_total_s = round(est_speech_s + 0.35, 1) if display_lines else 0.0
    chars_per_sec = round(no_punct_chars / est_speech_s, 2) if est_speech_s > 0 else 0.0
    if est_total_s > 60.0:
        warnings.append(
            f"预估全片总时长 {est_total_s}s > 60.0s 参考时长，请确认仅含必要事实拆解且无跑题/废话注水（严禁因语速/自然气口盲目砍核心事实）。"
        )

    # Check opening rules & first sentence length (<= 18 chars recommended)
    joined_spoken = "\n".join(ln for _, ln in display_lines)
    joined_flat = "".join(ln.strip() for _, ln in display_lines)
    seen_long_clauses = {
        clause
        for _, ln in display_lines
        for _, _, clause in find_long_unpunctuated_clauses(ln)
    }
    if joined_flat:
        for level, cjk_cnt, clause in find_long_unpunctuated_clauses(joined_flat):
            if level == "error" and clause not in seen_long_clauses:
                errors.append(
                    f"TTS 跨行无标点长句拦截：「{clause}」连续 {cjk_cnt} 个汉字无标点停顿（>12），请按自然呼吸气口补全逗号。"
                )
    first_sentence_chars = 0
    first_sentence_exempt = False
    if joined_flat:
        parts_s = re.split(r"(?<=[。！？!?])", joined_flat)
        first_chunk = parts_s[0] if parts_s else joined_flat
        first_sentence_chars = len(PUNCT_RE.sub("", first_chunk))
        if FORMULAIC_OPENING_RE.match(joined_flat):
            errors.append(
                "开场前 2 秒禁用「……？多半没坏/多半不行」模板泄底句式，请改用具体荒诞痛点细节 + 反常识悬念钩子。"
            )
        elif COLUMN_OPENING_RE.match(first_chunk.strip()):
            errors.append(
                f"开场避坑：前 3 秒严禁以目录/栏目名起手（「{first_chunk.strip()}」），请直接用打破常识的冲突结论或具体痛点切入，再展开清单。"
            )
        elif first_sentence_chars > 18:
            warnings.append(
                f"首句偏长（{first_sentence_chars} 字 > 18 字建议上限）：「{first_chunk}」，建议把长背景放到第二句，前 3 秒直接用具体荒诞痛点细节 + 反常识钩子抓人。"
            )

    for _ in STIFF_DOC_TRANSITION_RE.finditer(joined_flat):
        errors.append(
            "禁用生硬过渡词「翻开底层文档就知道」，请直接顺滑说出可核验的出处类型（如「XX官方支持文档写了」「XX国标规定」）及核心结论。"
        )
    for m_vague in VAGUE_OFFICIAL_SOURCE_RE.finditer(joined_flat):
        ctx_start = max(0, m_vague.start() - 12)
        ctx_end = min(len(joined_flat), m_vague.end() + 12)
        if not CONCRETE_SOURCE_TYPE_RE.search(joined_flat[ctx_start:ctx_end]):
            errors.append(
                f"权威出处过于模糊：命中「{m_vague.group(0)}」且上下文未写明可核验出处类型；请补全具体出处（如「XX官方支持文档明确写了」「XX国标规定」），无法核验一手官方出处时须降级为「多数维修/行业经验」或「实测现象」。"
            )

    for m_bio in BIO_MISCONCEPTION_RE.finditer(joined_flat):
        errors.append(
            f"科普事实红线：命中「{m_bio.group(0)}」（人眼瞳孔括约肌反应极慢，无法跟随每秒数百次频闪同步收缩，请改用「视网膜/眼部神经高频受刺激」等准确表述）。"
        )

    # Empirical / non-deterministic assertion guard: avoid presenting heuristics as 100% certain conclusions
    for m_abs in ABSOLUTE_EMPIRICAL_ASSERTION_RE.finditer(joined_flat):
        warnings.append(
            f"经验判断禁绝对化提示：命中「{m_abs.group(0)}」——凡属经验倾向/体感自检或非 100% 唯一归因，请改用「经验倾向 + 例外边界 + 最稳妥兜底核验」句式（如“多半是 A，但 B 在特定条件下也可能出现，最稳妥还是查官方参数或问客服”）。"
        )
    if (
        re.search(r"自检|怎么判断|怎么分辨|测一下|肉眼|体感|看一眼|多半", joined_flat)
        and not EMPIRICAL_BOUNDARY_CUE_RE.search(joined_flat)
    ):
        warnings.append(
            "经验自检边界提示：稿件涉及经验/体感判断，但未见例外边界词（如“多半/通常/特定条件下也可能/不一定”），请补齐适用边界避免绝对化。"
        )
    if (
        re.search(r"自检|怎么判断|怎么分辨|多半|大概率|看一眼|体感", joined_flat)
        and not OFFICIAL_FALLBACK_CUE_RE.search(joined_flat)
    ):
        warnings.append(
            "官方兜底核验提示：涉及经验倾向或非唯一归因判断，建议补一句兜底核验路径（如“最稳妥还是查官方参数/规格表或问客服”）。"
        )

    # Comparison videos: recommend a concise "快速对号入座" self-check guide
    if COMPARISON_TOPIC_CUE_RE.search(joined_flat) and not QUICK_SELF_CHECK_CUE_RE.search(joined_flat):
        warnings.append(
            "对比类快速自查提示：本稿含方案/规格/版本对比表述，但未检测到「快速对号入座」自查指引（如查系统设置入口、搜具体机型参数、看标识/规格表），建议切入避坑动作前补一句。"
        )

    if SYSTEM_SETTING_TERMS_RE.search(joined_flat) and not PLATFORM_TAG_RE.search(joined_flat):
        warnings.append(
            "多平台设置提示：口播涉及系统设置功能，但未明确标注适用平台（如苹果 / iPhone vs 安卓），请补全平台区分避免误导。"
        )
    if APPLE_ONLY_SETTING_RE.search(joined_flat) and not APPLE_PLATFORM_RE.search(joined_flat):
        errors.append(
            "平台归属漏标违规：口播提及「降低白点值 / 辅助功能」，但未点明「苹果 / iPhone / iOS」专属适用范围，易误导安卓用户。"
        )
    if ANDROID_ONLY_SETTING_RE.search(joined_flat) and not ANDROID_PLATFORM_RE.search(joined_flat):
        errors.append(
            "平台归属漏标违规：口播提及「防闪烁 / 类 DC 调光」，但未点明「安卓」等对应机型适用范围。"
        )

    # Tier-1 zero-tolerance AI slop & Platform ad rules (checked across joined sentences)
    sentences = [s.strip() for s in re.split(r"(?<=[。！？!?])", joined_flat) if s.strip()]
    if sentences and ENDING_CLICHE_FAREWELL_RE.search(sentences[-1]):
        warnings.append(
            "结尾检测到告别词/求赞求关注/空泛反问，请控制在 1 句话内干脆收尾，按选题二选一（不并存）：实操/急救类用 1 句可执行动作清单收口；认知/避坑类用 1 个与内容强相关的「A 还是 B」具体习惯二选一提问。"
        )
    if no_punct_chars >= 170 and len(sentences) >= 4:
        mid_body = "".join(sentences[1:-1])
        if not MID_REHOOK_CUE_RE.search(mid_body):
            warnings.append(
                "中段（约 15–20s）缺少二次留存反转词（如『但是/更狠的是/关键在于/真相是』），建议在中段埋入一个反常识转折拉回注意力。"
            )
    for pat, reason in AI_SLOP_ERRORS:
        for m in re.finditer(pat, joined_flat):
            errors.append(f"AI 禁用套话 [{reason}]：命中 `{m.group(0)}`")

    ai_tone_hits: list[tuple[str, str, str]] = []
    for sent in sentences:
        for cat, words in CHECK_AI_TONE_PHRASES.items():
            for w in words:
                if w in sent:
                    ai_tone_hits.append((cat, w, sent[:45]))
        for cat, rx in CHECK_AI_TONE_PATTERNS.items():
            m = rx.search(sent)
            if m:
                ai_tone_hits.append((cat, m.group(0)[:20], sent[:45]))

    # 17-item Playbook scoring rule: >= 3 hits => FAIL (return for rewrite); 1-2 => WARN
    if len(ai_tone_hits) >= 3:
        errors.append(f"check_ai_tone 套话/句式命中 {len(ai_tone_hits)} 处（≥3 处触发退回重写）：")
        for cat, hit, ctx in ai_tone_hits:
            errors.append(f"  · [{cat}] 「{hit}」 … {ctx}")
    elif ai_tone_hits:
        for cat, hit, ctx in ai_tone_hits:
            warnings.append(f"check_ai_tone 提示（{len(ai_tone_hits)}/3 处）[{cat}]：「{hit}」 … {ctx}")

    for pat, reason, fix in PLATFORM_AD_RULES:
        for m in re.finditer(pat, joined_flat):
            errors.append(f"平台/广告法风险 [{reason}]：命中 `{m.group(0)}`（建议：{fix}）")

    named_llm_hits, academic_hits, style_warnings = _collect_style_warnings(joined_spoken)
    warnings.extend(style_warnings)

    # Local Sensitive-lexicon scan
    high_hits: list[tuple[str, str]] = []
    caution_hits: list[tuple[str, str]] = []
    if lexicon_dir.exists():
        low_text = joined_spoken.lower()
        ac_high = load_lexicon(lexicon_dir, HIGH_RISK_FILES)
        high_hits = ac_high.search(low_text)
        for word, cat in high_hits:
            errors.append(f"Sensitive-lexicon 高危词 [{cat}]：命中 `{word}`")

        ac_caution = load_lexicon(lexicon_dir, CAUTION_FILES)
        caution_hits = ac_caution.search(low_text)
        for word, cat in caution_hits:
            warnings.append(f"Sensitive-lexicon 提示词 [{cat}]：命中 `{word}`（请人工确认上下文无违规）")
    else:
        warnings.append(f"未找到本地 Sensitive-lexicon 目录：{lexicon_dir}")

    verdict = "FAIL" if errors else ("PASS_WITH_WARNINGS" if warnings else "PASS")
    return {
        "file": str(path),
        "verdict": verdict,
        "metrics": {
            "spoken_lines": len(spoken_lines),
            "storyboard_cues": cue_count,
            "breath_pauses": breath_pause_count,
            "visual_types": visual_types,
            "first_sentence_chars": first_sentence_chars,
            "first_sentence_exempt": first_sentence_exempt,
            "ai_tone_hits": len(ai_tone_hits),
            "named_llm_hits": len(named_llm_hits),
            "academic_citation_hits": len(academic_hits),
            "polyphone_marks": polyphone_marks_count,
            "unmarked_polyphones": len(unmarked_polyphone_hits),
            "chars_no_punct": no_punct_chars,
            "chars_with_punct": with_punct_chars,
            "syllables": total_syllables,
            "chars_per_sec": chars_per_sec,
            "est_total_seconds_1_25x": est_total_s,
        },
        "errors": errors,
        "warnings": warnings,
    }


def _find_unique_regex_hits(pattern: re.Pattern[str], text: str) -> list[str]:
    """Return unique regex matches in order of first appearance (case-insensitive dedup)."""
    seen: set[str] = set()
    hits: list[str] = []
    for m in pattern.finditer(text):
        token = m.group(0)
        key = token.lower()
        if key not in seen:
            seen.add(key)
            hits.append(token)
    return hits


def _collect_style_warnings(text: str) -> tuple[list[str], list[str], list[str]]:
    """Collect shared warnings for named LLM brands and overly academic English citations."""
    named_llm_hits = _find_unique_regex_hits(NAMED_LLM_RE, text)
    academic_hits = _find_unique_regex_hits(ACADEMIC_EN_CITATION_RE, text)
    warns: list[str] = [
        f"品牌中立提示：命中 `{hit}`（允许保留具体软件/协议真名以防自造黑话，建议并列 2 个常见入口保持客观中立，勿拉踩单一厂商）"
        for hit in named_llm_hits
    ]
    warns.extend(
        f"学术化/英文引用提示：命中 `{hit}`（尽量不写生硬论文或英文文档原标题，改用「官方明确指出 / 有研究团队测过」等自然口语表达）"
        for hit in academic_hits
    )
    return named_llm_hits, academic_hits, warns


def read_image_dimensions(path: Path) -> tuple[int, int] | None:
    """Read PNG / JPEG / WEBP pixel dimensions using Python stdlib only."""
    try:
        data = path.read_bytes()
    except OSError:
        return None
    if len(data) < 24:
        return None

    # PNG
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        w, h = struct.unpack(">II", data[16:24])
        return w, h

    # WEBP
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        chunk = data[12:16]
        if chunk == b"VP8X" and len(data) >= 30:
            w = 1 + int.from_bytes(data[24:27], "little")
            h = 1 + int.from_bytes(data[27:30], "little")
            return w, h
        if chunk == b"VP8 " and len(data) >= 30:
            w, h = struct.unpack("<HH", data[26:30])
            return w & 0x3FFF, h & 0x3FFF
        if chunk == b"VP8L" and len(data) >= 25:
            b0, b1, b2, b3 = data[21:25]
            w = 1 + (((b1 & 0x3F) << 8) | b0)
            h = 1 + (((b3 & 0x0F) << 10) | (b2 << 2) | ((b1 & 0xC0) >> 6))
            return w, h

    # JPEG
    if data[:2] == b"\xff\xd8":
        i = 2
        while i + 9 < len(data):
            if data[i] != 0xFF:
                i += 1
                continue
            while i < len(data) and data[i] == 0xFF:
                i += 1
            if i >= len(data):
                break
            marker = data[i]
            i += 1
            if marker in (0xD8, 0xD9, 0x01) or (0xD0 <= marker <= 0xD7):
                continue
            if i + 2 > len(data):
                break
            seg_len = struct.unpack(">H", data[i : i + 2])[0]
            if seg_len < 2:
                break
            if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                if i + 7 <= len(data):
                    h, w = struct.unpack(">HH", data[i + 3 : i + 7])
                    return w, h
                break
            i += seg_len

    return None


def _find_article_link_errors(text: str) -> tuple[list[str], int]:
    """Detect any hyperlinks, URLs, or bare domains in article Markdown (excluding local image paths)."""
    link_errors: list[str] = []
    hits = 0

    for m in MD_IMAGE_RE.finditer(text):
        ref = m.group(2).strip()
        if ref.lower().startswith(("http://", "https://", "ftp://", "//", "www.")) or BARE_DOMAIN_RE.search(ref):
            hits += 1
            link_errors.append(f"违反零网址铁律：配图引用必须使用本地相对路径（如 images/xxx.jpg），禁止使用外链/网址 `{ref}`。")

    # Keep image alt text while stripping image refs (ref URLs were already checked above)
    scan_text = MD_IMAGE_RE.sub(lambda m: m.group(1), text)

    for m in MD_LINK_RE.finditer(scan_text):
        hits += 1
        link_errors.append(f"违反零链接铁律：正文发现 Markdown 超链接 `[{m.group(1)}]({m.group(2)})`，请删除链接仅保留文字。")

    for m in HTML_LINK_RE.finditer(scan_text):
        hits += 1
        link_errors.append(f"违反零链接铁律：正文发现 HTML 链接标签或属性 `{m.group(0)}`。")

    url_spans: list[tuple[int, int]] = []
    for m in URL_RE.finditer(scan_text):
        hits += 1
        url_spans.append((m.start(), m.end()))
        link_errors.append(f"违反零网址铁律：正文发现网址 `{m.group(0)}`。")

    for m in BARE_DOMAIN_RE.finditer(scan_text):
        if any(s <= m.start() and m.end() <= e for s, e in url_spans):
            continue
        hits += 1
        link_errors.append(f"违反零网址铁律：正文发现域名/网址 `{m.group(0)}`（请改写为平台或工具名称）。")

    return link_errors, hits


def lint_article(path: Path, lexicon_dir: Path) -> dict:
    """Lint long-form article Markdown against Phase 3 hard rules, Sensitive-lexicon, and check_ai_tone."""
    resolved_path = path.resolve()
    base_dir = resolved_path.parent
    text = resolved_path.read_text(encoding="utf-8")
    lines = text.splitlines()
    errors: list[str] = []
    warnings: list[str] = []

    non_empty_indices = [idx for idx, ln in enumerate(lines) if ln.strip()]
    if not non_empty_indices:
        return {
            "file": str(path),
            "mode": "article",
            "verdict": "FAIL",
            "metrics": {
                "images": 0,
                "has_table": False,
                "link_url_hits": 0,
                "ai_tone_hits": 0,
                "named_llm_hits": 0,
                "academic_citation_hits": 0,
                "chars_no_punct": 0,
                "h1_count": 0,
                "h2_count": 0,
                "blockquote_lines": 0,
                "bold_conclusions": 0,
            },
            "errors": ["[L1] (empty_file): 文章内容为空"],
            "warnings": [],
        }

    link_errors, link_url_hits = _find_article_link_errors(text)
    errors.extend(link_errors)

    prefix_match = ARTICLE_PREFIX_FILE_RE.match(resolved_path.name)
    expected_hhmm = prefix_match.group(1) if prefix_match else None

    h1_count = 0
    h1_title = ""
    h2_count = 0
    image_count = 0
    blockquote_lines = 0
    bold_conclusions = 0
    has_md_table = False
    has_html_table = False
    in_code_fence = False
    source_mentions: list[tuple[int, str]] = []
    prose_lines: list[str] = []
    char_count_lines: list[str] = []
    flow_imgs: list[str] = []
    checklist_imgs: list[str] = []
    high_threshold_hits: list[str] = []
    visible_body_lines: list[str] = []

    for idx, raw in enumerate(lines):
        lineno = idx + 1
        s = raw.strip()

        if s.startswith(chr(96) * 3):
            in_code_fence = not in_code_fence
            continue

        if ARTICLE_IMG_SPEC_RE.search(s):
            errors.append(
                f"[L{lineno}] (leaked_img_spec): 正文残留未替换的配图占位注释 `<!-- IMG_SPEC ... -->`，请先完成 Phase 2B 配图替换。"
            )

        if re.search(r"抖音短标题\s*[：:=]", s):
            errors.append(
                f"[L{lineno}] (douyin_title_in_article): 正文及注释中严禁写入「抖音短标题」，否则会带入其他平台；请在抖音发布时由脚本自动生成或通过 --douyin-title 传入"
            )

        if not in_code_fence and (ARTICLE_TABLE_SEP_RE.match(s) or ARTICLE_HTML_TABLE_RE.search(s)):
            has_md_table = has_md_table or bool(ARTICLE_TABLE_SEP_RE.match(s))
            has_html_table = has_html_table or bool(ARTICLE_HTML_TABLE_RE.search(s))
            errors.append(f"[L{lineno}] (zero_table): 触发零表格铁律：严禁 Markdown 表格或 HTML <table>，请改用加粗列表。")

        img_match = ARTICLE_IMG_LINE_RE.match(s) if not in_code_fence else None
        if img_match:
            image_count += 1
            alt = img_match.group("alt").strip()
            src = img_match.group("src").strip()

            if not alt:
                errors.append(f"[L{lineno}] (image_alt): 配图缺少描述文字 alt")
            if URL_RE.search(alt) or BARE_DOMAIN_RE.search(alt):
                errors.append(f"[L{lineno}] (zero_url_in_alt): 配图描述中严禁含网址或域名: '{alt}'")

            if URL_RE.search(src) or BARE_DOMAIN_RE.search(src) or not src.startswith("images/"):
                errors.append(f"[L{lineno}] (local_image_only): 配图路径必须为本地 images/ 相对路径，禁止外链: '{src}'")
            else:
                if expected_hhmm and not src.startswith(f"images/{expected_hhmm}-"):
                    errors.append(
                        f"[L{lineno}] (image_prefix_mismatch): 场次文件 `{resolved_path.name}` 的配图路径必须以 `images/{expected_hhmm}-` 开头，当前为 `{src}`"
                    )
                img_file = (base_dir / src).resolve()
                if not img_file.exists():
                    errors.append(f"[L{lineno}] (image_missing): 本地配图文件不存在: {src}")
                else:
                    dims = read_image_dimensions(img_file)
                    if dims and dims[0] < ARTICLE_MIN_IMAGE_WIDTH:
                        warnings.append(
                            f"[L{lineno}] (image_low_res): 配图 {src} 宽度仅 {dims[0]}px（建议 >= {ARTICLE_MIN_IMAGE_WIDTH}px）"
                        )

            next_idx = idx + 1
            while next_idx < len(lines) and not lines[next_idx].strip():
                next_idx += 1
            cap = ""
            if next_idx >= len(lines) or not lines[next_idx].strip().startswith("▲"):
                errors.append(f"[L{lineno}] (missing_caption): 配图 {src} 下方缺少统一的 `▲ 一句话图注` 行")
            else:
                cap = lines[next_idx].strip().lstrip("▲").strip()
                if not (4 <= len(cap) <= 50):
                    warnings.append(f"[L{next_idx + 1}] (caption_length): 图注长度建议 6~45 字，当前 {len(cap)} 字")
                if URL_RE.search(cap) or BARE_DOMAIN_RE.search(cap):
                    errors.append(f"[L{next_idx + 1}] (zero_url_in_caption): 图注中严禁含网址或域名: '{cap}'")

            meta_label = f"{alt} {cap}"
            if ARTICLE_FLOW_IMG_SRC_RE.search(src) or "流程图" in meta_label or "FlowSteps" in meta_label:
                flow_imgs.append(src)
            if ARTICLE_CHECKLIST_IMG_SRC_RE.search(src) or "自查清单" in meta_label or "ChecklistCard" in meta_label:
                checklist_imgs.append(src)
            continue

        if not in_code_fence:
            if s.startswith("# ") and not s.startswith("##"):
                h1_count += 1
                if not h1_title:
                    h1_title = s[2:].strip()
            elif s.startswith("## ") and not s.startswith("###"):
                h2_count += 1
                if ARTICLE_GEEK_SECTION_RE.match(s):
                    errors.append(
                        f"[L{lineno}] (no_geek_module): 大众科普定位禁止在文末塞入「极客进阶/命令行」模块 '{s}'，请改为贴合普通人的日常提醒"
                    )
            elif re.match(r"^#{3,6}\s+", s):
                errors.append(
                    f"[L{lineno}] (heading_level): 正文小标题必须统一使用 `##`，禁止使用 `{s.split()[0]}`: '{s}'"
                )

            if s.startswith(">"):
                blockquote_lines += 1

        rt = ARTICLE_RELATIVE_TIME_RE.search(s)
        if rt:
            errors.append(
                f"[L{lineno}] (relative_time): 禁止易过期相对时间词 '{rt.group(0)}'，请改为具体年月（如 2026 年 5 月）或“近期”"
            )

        cta = ARTICLE_SPAM_CTA_RE.search(s)
        if cta:
            errors.append(f"[L{lineno}] (no_spam_cta): 禁止推销/关注导流话术: '{cta.group(0)}'")

        for cliche_rx, cliche_tip in ARTICLE_FORBIDDEN_CLICHES:
            cm = cliche_rx.search(s)
            if cm:
                errors.append(f"[L{lineno}] (forbidden_cliche): 命中禁用官话 '{cm.group(0)}'（{cliche_tip}）")

        fuzzy_pct = ARTICLE_FUZZY_PERCENT_RE.search(s)
        if fuzzy_pct and not s.startswith("<!--"):
            warnings.append(
                f"[L{lineno}] (unverified_percentage): 检测到百分比或区间数据 '{fuzzy_pct.group(0)}'，请核对是否有明确权威信源出处（无出处严禁编造模糊百分比，须改回定性描述）"
            )

        for m in ARTICLE_SOURCE_PHRASE_RE.finditer(s):
            source_mentions.append((lineno, m.group(0)))

        jargon = ARTICLE_RAW_JARGON_RE.search(s)
        if jargon:
            warnings.append(
                f"[L{lineno}] (raw_jargon): 检测到偏底层术语 '{jargon.group(0)}'，大众科普严禁直接甩出未做生活化解释的硬核术语，请用生活类比改写"
            )

        if not s.startswith("<!--"):
            visible_body_lines.append(s)
            if not (s.startswith("# ") and not s.startswith("##")):
                for hm in ARTICLE_HIGH_THRESHOLD_OP_RE.finditer(s):
                    if hm.group(0) not in high_threshold_hits:
                        high_threshold_hits.append(hm.group(0))

        is_last_line = idx == non_empty_indices[-1]
        is_ai_disclosure = bool(ARTICLE_AI_DISCLOSURE_RE.match(s))
        if (
            s
            and not in_code_fence
            and not is_last_line
            and not is_ai_disclosure
            and not s.startswith(("#", "▲", ">", "!", "---", "<!--"))
        ):
            clean_len = len(re.sub(r"[*`]", "", s))
            if re.match(r"^[-*]\s+", s):
                if clean_len > ARTICLE_MAX_BULLET_CHARS_WARN:
                    warnings.append(
                        f"[L{lineno}] (dense_bullet): 无序列表单条偏长（{clean_len} 字 > {ARTICLE_MAX_BULLET_CHARS_WARN}），移动端不易扫读，建议精简或拆分"
                    )
            else:
                for bm in ARTICLE_BOLD_SPAN_RE.finditer(s):
                    if len(re.sub(r"\s+", "", bm.group(1))) >= 5:
                        bold_conclusions += 1
                if clean_len > ARTICLE_MAX_PARAGRAPH_CHARS_ERROR:
                    errors.append(
                        f"[L{lineno}] (dense_paragraph): 单段文字过长（{clean_len} 字 > {ARTICLE_MAX_PARAGRAPH_CHARS_ERROR} 字移动端上限），必须拆分为 ≤ {ARTICLE_MAX_PARAGRAPH_CHARS_ERROR} 字短段（手机端 3~4 行）"
                    )
                elif clean_len > ARTICLE_MAX_PARAGRAPH_CHARS_WARN:
                    warnings.append(
                        f"[L{lineno}] (dense_paragraph): 单段文字接近上限（{clean_len} 字，硬上限 {ARTICLE_MAX_PARAGRAPH_CHARS_ERROR} 字），建议控制在 3~4 行以内"
                    )

            for tv in ARTICLE_TECH_VALUE_RE.finditer(s):
                prev_s = lines[idx - 1].strip() if idx > 0 else ""
                next_s = lines[idx + 1].strip() if idx + 1 < len(lines) else ""
                window_text = " ".join((prev_s, s, next_s))
                if not ARTICLE_DATA_REF_CUE_RE.search(window_text):
                    warnings.append(
                        f"[L{lineno}] (missing_data_reference): 专业参数/数值 '{tv.group(0)}' 附近未检测到日常参照物或倍数对比（需紧跟补充外行能看懂的量级对比）"
                    )

        if not in_code_fence and s and not is_ai_disclosure and not s.startswith(("#", "![", "---", "<!--")):
            prose_lines.append(s)
            # Prompt templates / quote blocks (>) and code fences do not count toward article word-count limit.
            if not s.startswith(">"):
                char_count_lines.append(s)

    if h1_count != 1:
        errors.append(f"[GLOBAL] (h1_count): 全文必须且只能有 1 个一级标题 `# `，当前为 {h1_count} 个")
    if h1_title:
        h1_compact = re.sub(r"\s+", " ", h1_title).strip()
        h1_compact = re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[A-Za-z0-9])", "", h1_compact)
        h1_compact = re.sub(r"(?<=[A-Za-z0-9])\s+(?=[\u4e00-\u9fff])", "", h1_compact)
        if len(h1_compact) > 64:
            errors.append(
                f"[GLOBAL] (title_too_long): 主标题压缩空格后为 {len(h1_compact)} 字（严禁超过 64 字）：'{h1_compact}'"
            )
        elif len(h1_compact) > 40:
            warnings.append(
                f"[GLOBAL] (title_length): 主标题压缩空格后为 {len(h1_compact)} 字（建议 ≤ 40 字，抖音发布时将自动生成 ≤ 30 字短标题）：'{h1_compact}'"
            )
    if high_threshold_hits:
        visible_joined = "\n".join(visible_body_lines)
        has_edition_split = ("极简版" in visible_joined) and ("进阶版" in visible_joined)
        if h1_title:
            om = ARTICLE_OVERPROMISE_TITLE_RE.search(h1_title)
            if om:
                errors.append(
                    f"[GLOBAL] (title_threshold_mismatch): 标题含过度承诺词 '{om.group(0)}'，但正文出现高门槛操作 '{high_threshold_hits[0]}'，标题承诺与步骤门槛打架"
                )
        if not has_edition_split:
            errors.append(
                f"[GLOBAL] (novice_threshold_unsplit): 检测到高门槛操作 '{high_threshold_hits[0]}'；大众教程禁止在普通步骤中混入改后缀/改编码/命令行/.ics 操作，若客观绕不开必须拆分为「手机直接能用的极简版」与「电脑进阶版」"
            )
    if h2_count < 2:
        warnings.append(f"[GLOBAL] (h2_count): 正文二级标题 `## ` 偏少（当前 {h2_count} 个），建议 2~6 个提升移动端扫读体验")
    if image_count < ARTICLE_MIN_IMAGES:
        errors.append(
            f"[GLOBAL] (min_images): 本地配图不足 {ARTICLE_MIN_IMAGES} 张（当前 {image_count} 张），请按内容密度与数据需求配置至少 {ARTICLE_MIN_IMAGES} 张高增量配图（不设上限，可多配数据图/实景图）"
        )
    if flow_imgs and checklist_imgs:
        errors.append(
            f"[GLOBAL] (image_flow_checklist_mutex): 触发配图互斥红线：同一篇文章中流程图（{', '.join(flow_imgs)}）与自查清单图（{', '.join(checklist_imgs)}）严格二选一，禁止同时出现"
        )
    if bold_conclusions < ARTICLE_MIN_BOLD_CONCLUSIONS:
        warnings.append(
            f"[GLOBAL] (visual_pacing_bold): 正文普通段落仅检测到 {bold_conclusions} 处加粗核心结论句（每篇至少需 2～3 处以形成视觉停顿，禁止匀速短段平铺）"
        )
    if blockquote_lines == 0:
        errors.append(
            "[GLOBAL] (missing_saveable_anchor): 缺少至少 1 个 `>` 可收藏锚点引用框（带 `【】` 变量的提示词模板 / 副作用与避坑提醒 / 速查清单）"
        )
    if re.search(r"提示词|Prompt", text, re.IGNORECASE):
        anchor_blocks = [ln for ln in lines if ln.strip().startswith(">")] + re.findall(r"```[\s\S]*?```", text)
        if not any("【" in blk and "】" in blk for blk in anchor_blocks):
            warnings.append(
                "[GLOBAL] (prompt_placeholder_tip): 文章涉及提示词，请确认在 `>` 引用块或代码块中已用 `【】` 标出用户需替换的变量，并在正文给出具体「输入 vs 输出」微案例"
            )

    if len(source_mentions) >= 4:
        warnings.append(
            f"[L{source_mentions[0][0]}] (press_release_tone): 全文密集出现 {len(source_mentions)} 处“官方/媒体播报句式”，疑似新闻通稿味过重，请改为自然转述"
        )
    phrase_counter = Counter(p for _, p in source_mentions)
    for phrase, cnt in phrase_counter.items():
        if cnt >= 2:
            errors.append(
                f"[GLOBAL] (repetitive_source): 同一信源前缀 '{phrase}' 在全文重复出现 {cnt} 次（上限 1 次），请删除机械复读"
            )

    last_line_idx = non_empty_indices[-1]
    last_line = lines[last_line_idx].strip()
    tags = last_line.split()
    if not tags or not all(t.startswith("#") and len(t) > 1 for t in tags):
        errors.append(f"[L{last_line_idx + 1}] (missing_hashtags): 文章最后一行必须是空格分隔的 4~6 个 `#话题标签`")
    elif not (ARTICLE_MIN_HASHTAGS <= len(tags) <= ARTICLE_MAX_HASHTAGS):
        errors.append(
            f"[L{last_line_idx + 1}] (hashtag_count): 文末标签数量必须为 {ARTICLE_MIN_HASHTAGS}~{ARTICLE_MAX_HASHTAGS} 个，当前为 {len(tags)} 个"
        )

    joined_flat = "".join(prose_lines)
    clean_chars = len(PUNCT_RE.sub("", "".join(char_count_lines)))
    if clean_chars > ARTICLE_MAX_CHARS_ERROR:
        errors.append(
            f"篇幅超出硬上限：正文去标点 {clean_chars} 字 > {ARTICLE_MAX_CHARS_ERROR} 字上限（常规实用篇推荐 1100~1500 字，数据/深度展开篇可写至 1500~{ARTICLE_MAX_CHARS_ERROR} 字），请精简。"
        )
    elif clean_chars < ARTICLE_MIN_CHARS_WARN:
        warnings.append(f"篇幅偏短：正文去标点 {clean_chars} 字，建议充实至 1100~1500 字。")

    for pat, reason in AI_SLOP_ERRORS:
        for m in re.finditer(pat, joined_flat):
            errors.append(f"AI 禁用套话 [{reason}]：命中 `{m.group(0)}`")

    sentences = [s.strip() for s in re.split(r"(?<=[。！？!?])", joined_flat) if s.strip()]
    ai_tone_hits: list[tuple[str, str, str]] = []
    for sent in sentences:
        for cat, words in CHECK_AI_TONE_PHRASES.items():
            for w in words:
                if w in sent:
                    ai_tone_hits.append((cat, w, sent[:45]))
        for cat, rx in CHECK_AI_TONE_PATTERNS.items():
            m = rx.search(sent)
            if m:
                ai_tone_hits.append((cat, m.group(0)[:20], sent[:45]))

    if len(ai_tone_hits) >= 3:
        errors.append(f"check_ai_tone 套话/句式命中 {len(ai_tone_hits)} 处（≥3 处触发退回重写）：")
        for cat, hit, ctx in ai_tone_hits:
            errors.append(f"  · [{cat}] 「{hit}」 … {ctx}")
    elif ai_tone_hits:
        for cat, hit, ctx in ai_tone_hits:
            warnings.append(f"check_ai_tone 提示（{len(ai_tone_hits)}/3 处）[{cat}]：「{hit}」 … {ctx}")

    for pat, reason, fix in PLATFORM_AD_RULES:
        for m in re.finditer(pat, joined_flat):
            errors.append(f"平台/广告法风险 [{reason}]：命中 `{m.group(0)}`（建议：{fix}）")

    # Scan headings, prose, and image alt captions (excluding code fences and image paths)
    article_visible_text = MD_IMAGE_RE.sub(lambda m: m.group(1), re.sub(r"```[\s\S]*?```", "", text))
    named_llm_hits, academic_hits, style_warnings = _collect_style_warnings(article_visible_text)
    warnings.extend(style_warnings)

    if lexicon_dir.exists():
        low_text = joined_flat.lower()
        for word, cat in load_lexicon(lexicon_dir, HIGH_RISK_FILES).search(low_text):
            errors.append(f"Sensitive-lexicon 高危词 [{cat}]：命中 `{word}`")
        for word, cat in load_lexicon(lexicon_dir, CAUTION_FILES).search(low_text):
            warnings.append(f"Sensitive-lexicon 提示词 [{cat}]：命中 `{word}`（请人工确认上下文无违规）")
    else:
        warnings.append(f"未找到本地 Sensitive-lexicon 目录：{lexicon_dir}")

    verdict = "FAIL" if errors else ("PASS_WITH_WARNINGS" if warnings else "PASS")
    return {
        "file": str(path),
        "mode": "article",
        "verdict": verdict,
        "metrics": {
            "images": image_count,
            "has_table": has_md_table or has_html_table,
            "link_url_hits": link_url_hits,
            "ai_tone_hits": len(ai_tone_hits),
            "named_llm_hits": len(named_llm_hits),
            "academic_citation_hits": len(academic_hits),
            "chars_no_punct": clean_chars,
            "h1_count": h1_count,
            "h2_count": h2_count,
            "blockquote_lines": blockquote_lines,
            "bold_conclusions": bold_conclusions,
        },
        "errors": errors,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Lint short-video script or tech article Markdown.")
    parser.add_argument("script_path", type=Path, help="Path to script/article Markdown or txt file")
    parser.add_argument("--mode", choices=["video-script", "article"], default="video-script")
    parser.add_argument("--lexicon-dir", type=Path, default=DEFAULT_LEXICON_DIR)
    parser.add_argument("--raw", action="store_true", help="Treat entire file as raw spoken lines (video-script mode)")
    parser.add_argument("--emit-dual", action="store_true", help="Print display vs TTS lines after polyphone normalization")
    parser.add_argument("--strict", action="store_true", help="Treat warnings as failures (non-zero exit code)")
    parser.add_argument("--json", action="store_true", help="Output JSON")
    args = parser.parse_args()

    if args.emit_dual:
        spoken_lines, _ = extract_voiceover(args.script_path.read_text(encoding="utf-8"), raw_mode=args.raw)
        dual = [
            {
                "line_no": ln_no,
                "raw": ln,
                "display_text": strip_polyphone_marks(ln),
                "tts_text": render_tts_text(ln),
            }
            for ln_no, ln in spoken_lines
        ]
        print(json.dumps(dual, ensure_ascii=False, indent=2))
        return 0

    if args.mode == "article":
        result = lint_article(args.script_path, args.lexicon_dir)
    else:
        result = lint_script(args.script_path, args.lexicon_dir, raw_mode=args.raw)
    strict_fail = bool(args.strict and result["warnings"])
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        m = result["metrics"]
        print(f"=== Script Lint ({args.mode}): {result['verdict']} ===")
        if args.mode == "article":
            print(
                f"Images: {m['images']} | Tables: {m['has_table']} | Links/URLs: {m['link_url_hits']} | "
                f"H1/H2: {m['h1_count']}/{m['h2_count']} | BlockquoteLines: {m['blockquote_lines']} | "
                f"AI-Tone Hits: {m['ai_tone_hits']} | NamedLLMs: {m['named_llm_hits']} | "
                f"AcademicEnCite: {m['academic_citation_hits']} | Chars(clean): {m['chars_no_punct']}"
            )
        else:
            vtypes_summary = " -> ".join(m["visual_types"]) if m["visual_types"] else "none"
            print(
                f"Lines: {m['spoken_lines']} | Cues: {m['storyboard_cues']} | "
                f"BreathPauses: {m['breath_pauses']} | VisualTypes: [{vtypes_summary}] | "
                f"FirstSent: {m['first_sentence_chars']}字{'(豁免)' if m['first_sentence_exempt'] else ''} | "
                f"AI-Tone Hits: {m['ai_tone_hits']} | NamedLLMs: {m['named_llm_hits']} | "
                f"AcademicEnCite: {m['academic_citation_hits']} | "
                f"PolyphoneMarks: {m['polyphone_marks']}(unmarked:{m['unmarked_polyphones']}) | "
                f"Chars(clean/all): {m['chars_no_punct']}/{m['chars_with_punct']} | "
                f"Pace: {m['chars_per_sec']}字/s | Syllables: {m['syllables']} | "
                f"Est Duration(4.55 syl/s+pauses+0.5s intro): {m['est_total_seconds_1_25x']}s"
            )
        if result["errors"]:
            print("\n[ERRORS - 必须修正]")
            for e in result["errors"]:
                print(f"  - {e}")
        if result["warnings"]:
            print("\n[WARNINGS - 建议人工核对]")
            for w in result["warnings"]:
                print(f"  - {w}")
        if not result["errors"] and not result["warnings"]:
            print("All checks passed cleanly.")
    return 1 if (result["verdict"] == "FAIL" or strict_fail) else 0


if __name__ == "__main__":
    raise SystemExit(main())
