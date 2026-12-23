#!/usr/bin/env python3
"""Shared self-comment extraction, generation, and Patchright posting helpers for YouTube and Toutiao."""

from __future__ import annotations

import re
import time
from pathlib import Path
from typing import Any

SELF_COMMENT_HTML_RE = re.compile(r"<!--\s*SELF_COMMENT\s*:\s*(.*?)\s*-->", re.DOTALL | re.IGNORECASE)
URL_RE = re.compile(r"(?:https?://|www\.)\S+", re.IGNORECASE)
BARE_DOMAIN_RE = re.compile(
    r"\b(?:[a-z0-9-]+\.)+(?:com|cn|net|org|io|ai|app|dev|co|me|tv|cc|vip|info|top|xyz)\b(?:/\S*)?",
    re.IGNORECASE,
)
BANNED_CTA_RE = re.compile(
    r"(?:点赞|点个赞|求关注|关注我|记得关注|一键三连|加群|私信|扫码|点击下方链接|转发给|"
    r"(?:记得|欢迎|点个|顺手|先|赶紧)收藏|收藏(?:起来|备用))"
)
HEADING_H1_RE = re.compile(r"^#\s+(.+)$")
HEADING_H2_RE = re.compile(r"^##\s+(.+)$")
IMG_MD_RE = re.compile(r"!\[[^\]]*\]\([^)]+\)")
MARKDOWN_LINK_RE = re.compile(r"\[([^\]]+)\]\([^)]+\)")
MULTISPACE_RE = re.compile(r"\s+")

TOUTIAO_MANAGE_URL = "https://mp.toutiao.com/profile_v4/graphic/articles"
DEFAULT_COMMENT_TIMEOUT_SECONDS = 300
DEFAULT_YT_POLL_INTERVAL = 10
DEFAULT_TT_POLL_INTERVAL = 15
MAX_COMMENT_CHARS = 140


def sanitize_comment(text: str, max_chars: int = MAX_COMMENT_CHARS) -> str:
    """Normalize a self-comment to a single clean line with no URLs, Markdown, or spam CTAs."""
    cleaned = MARKDOWN_LINK_RE.sub(r"\1", text or "")
    cleaned = IMG_MD_RE.sub("", cleaned)
    cleaned = URL_RE.sub("", cleaned)
    cleaned = BARE_DOMAIN_RE.sub("", cleaned)
    cleaned = re.sub(r"[*_`#>]+", "", cleaned)
    cleaned = MULTISPACE_RE.sub(" ", cleaned).strip()
    cleaned = cleaned.strip("「」\"'“” ")
    if len(cleaned) > max_chars:
        cut = cleaned[:max_chars]
        # Prefer ending on sentence punctuation near the limit
        last_punct = max(cut.rfind("。"), cut.rfind("？"), cut.rfind("！"), cut.rfind("；"), cut.rfind("，"))
        if last_punct >= int(max_chars * 0.6):
            cut = cut[: last_punct + 1].rstrip("，；")
        cleaned = cut.strip()
    return cleaned


def _extract_article_signals(md_text: str) -> dict[str, Any]:
    title = ""
    headings: list[str] = []
    quotes: list[str] = []
    tags: list[str] = []
    has_prompt_vars = False
    has_boundary = False
    has_formula = False

    lines = md_text.splitlines()
    non_empty = [ln.strip() for ln in lines if ln.strip()]
    if non_empty:
        tail_tokens = non_empty[-1].split()
        if tail_tokens and all(t.startswith("#") and len(t) > 1 for t in tail_tokens):
            tags = [t.lstrip("#") for t in tail_tokens]

    for raw in lines:
        s = raw.strip()
        if not s or (s.startswith("<!--") and s.endswith("-->")):
            continue
        if not title:
            m1 = HEADING_H1_RE.match(s)
            if m1:
                title = sanitize_comment(m1.group(1), max_chars=80)
                continue
        m2 = HEADING_H2_RE.match(s)
        if m2:
            h = sanitize_comment(m2.group(1), max_chars=40)
            if h:
                headings.append(h)
                if any(k in h for k in ("适用边界", "不能这么用", "避坑", "底线", "注意", "别踩")):
                    has_boundary = True
            continue
        if s.startswith(">"):
            q = sanitize_comment(re.sub(r"^>\s*", "", s), max_chars=120)
            if q:
                quotes.append(q)
                if "【" in q and "】" in q:
                    has_prompt_vars = True
            continue
        if re.search(r"=[A-Z]{2,}\(", s):
            has_formula = True

    return {
        "title": title,
        "headings": headings,
        "quotes": quotes,
        "tags": tags,
        "has_prompt_vars": has_prompt_vars,
        "has_boundary": has_boundary,
        "has_formula": has_formula,
    }


def generate_self_comment_from_md(md_text: str, platform: str = "") -> str:
    """Deterministically craft a concise, natural, article-specific self-comment."""
    sig = _extract_article_signals(md_text)
    title = sig["title"]
    headings = sig["headings"]
    is_ai = any(k in (title + " ".join(sig["tags"])) for k in ("AI", "提示词", "对话", "助手", "智能"))

    # Pick a concrete anchor phrase from a non-boundary heading if available
    anchor_heading = ""
    for h in headings:
        cleaned_h = re.sub(r"^[一二三四五六七八九十0-9]+[、.．:：\s]*", "", h).strip()
        if cleaned_h and not any(k in cleaned_h for k in ("适用边界", "不能这么用", "结尾", "总结")):
            if 4 <= len(cleaned_h) <= 18:
                anchor_heading = cleaned_h
                break

    if sig["has_prompt_vars"]:
        comment = (
            "补个实操小贴士：照抄文里模板时，把【】里的背景和限制条件写得越具体，一次成稿的概率越高。"
            "你平时用这类方法最常卡在哪一步？评论区说说具体场景，我挑高频的补一条改写示例。"
        )
    elif sig["has_formula"]:
        comment = (
            "补充提醒一句：文里公式贴过去如果报错，优先检查引号是不是英文半角、单元格行号有没有对齐。"
            "你手头的表格还有哪类重复核对最耗时间？聊聊看。"
        )
    elif sig["has_boundary"] and anchor_heading:
        comment = (
            f"补一句容易漏掉的细节：按「{anchor_heading}」这套思路上手前，先用无关紧要的小样本试一遍最稳妥。"
            "你遇到过哪种看着能用、真落到自己设备上却翻车的情况？欢迎丢出来一起拆解。"
        )
    elif is_ai:
        comment = (
            "补个上手细节：第一次试的时候别指望一步到位，先喂一份脱敏的真实小样看输出有没有跑偏，再微调约束。"
            "你平时最想省掉哪件重复性的文字或整理活？评论区聊聊。"
        )
    elif anchor_heading:
        comment = (
            f"再补个小提醒：不同品牌和系统版本的菜单名字可能差几个字，按「{anchor_heading}」的思路找对应入口就行。"
            "你手头的设备试下来是更省心还是踩了别的坑？说说型号和现象。"
        )
    else:
        topic_hint = title[:16].rstrip("？?，,：: ") if title else "这个方法"
        comment = (
            f"补充一句：遇到「{topic_hint}」这类问题，先排查最省事的默认设置，往往比折腾复杂步骤管用。"
            "你平时怎么处理的？有更顺手的土办法也欢迎分享。"
        )

    cleaned = sanitize_comment(comment)
    if BANNED_CTA_RE.search(cleaned):
        cleaned = sanitize_comment(BANNED_CTA_RE.sub("", cleaned))
    return cleaned


def extract_or_generate_self_comment(
    md_path: Path,
    *,
    override: str = "",
    platform: str = "",
) -> tuple[str, str]:
    """Resolve self-comment text and origin: override -> <!-- SELF_COMMENT: ... --> -> auto_generated."""
    if override and override.strip():
        cleaned = sanitize_comment(override)
        if cleaned:
            return cleaned, "override"

    md_text = md_path.read_text(encoding="utf-8")
    m = SELF_COMMENT_HTML_RE.search(md_text)
    if m:
        cleaned = sanitize_comment(m.group(1))
        if cleaned and not BANNED_CTA_RE.search(cleaned):
            return cleaned, "html_comment"

    return generate_self_comment_from_md(md_text, platform=platform), "auto_generated"


def _snippet_for_match(comment_text: str) -> str:
    compact = MULTISPACE_RE.sub("", comment_text)
    return compact[:12] if len(compact) >= 12 else compact


def _has_captcha_on_page(page: Any) -> bool:
    try:
        return bool(
            page.evaluate(
                """() => {
                    const txt = (document.body?.innerText || '').slice(0, 4000);
                    if (/请完成下列验证|拖动滑块|安全验证|点击图中/.test(txt)) return true;
                    return !!document.querySelector('.secsdk-captcha, [class*="captcha_verify"], iframe[src*="captcha"]');
                }"""
            )
        )
    except Exception:
        return False


def post_youtube_self_comment(
    page: Any,
    post_url: str,
    comment_text: str,
    *,
    source: str = "auto_generated",
    max_wait_seconds: int = DEFAULT_COMMENT_TIMEOUT_SECONDS,
    poll_interval: int = DEFAULT_YT_POLL_INTERVAL,
) -> dict[str, Any]:
    """Poll a published YouTube Community Post until comment box is ready, then submit one self-comment."""
    clean_text = sanitize_comment(comment_text)
    if not clean_text:
        return {"status": "SKIPPED_EMPTY", "post_url": post_url, "comment": "", "source": source}

    snippet = _snippet_for_match(clean_text)
    started = time.monotonic()
    deadline = started + max(0, max_wait_seconds)
    attempts = 0
    last_reason = ""

    while True:
        attempts += 1
        try:
            page.goto(post_url, wait_until="domcontentloaded", timeout=45000)
            page.wait_for_timeout(3000)
            # Scroll down gently so lazy comment renderer mounts
            try:
                page.mouse.wheel(0, 600)
            except Exception:
                pass
            page.wait_for_timeout(1500)

            state = page.evaluate(
                """(snippet) => {
                    const bodyText = (document.body?.innerText || '').replace(/\\s+/g, '');
                    const hasSimplebox = !!document.querySelector('#simplebox-placeholder');
                    const hasAvatar = !!document.querySelector('#avatar-btn');
                    const signInBtn = !!document.querySelector('a[href*="accounts.google.com/ServiceLogin"], ytd-masthead a[aria-label*="登录"], ytd-masthead a[aria-label*="Sign in"]');
                    const threadEls = Array.from(document.querySelectorAll('ytd-comment-thread-renderer'));
                    const threadText = threadEls.map(el => (el.innerText || '').replace(/\\s+/g, '')).join('|');
                    const already = snippet ? threadText.includes(snippet) : false;
                    return {
                        hasSimplebox,
                        hasAvatar,
                        signInBtn,
                        threadCount: threadEls.length,
                        already,
                        bodyLen: bodyText.length,
                    };
                }""",
                snippet,
            )

            if state.get("already"):
                return {
                    "status": "ALREADY_COMMENTED",
                    "post_url": post_url,
                    "comment": clean_text,
                    "source": source,
                    "attempts": attempts,
                    "waited_seconds": round(time.monotonic() - started, 1),
                }

            if state.get("signInBtn") and not state.get("hasAvatar"):
                return {
                    "status": "LOGIN_REQUIRED",
                    "post_url": post_url,
                    "comment": clean_text,
                    "source": source,
                    "attempts": attempts,
                    "waited_seconds": round(time.monotonic() - started, 1),
                    "message": "YouTube 评论区检测到未登录状态",
                }

            if state.get("hasSimplebox"):
                before_count = int(state.get("threadCount", 0))
                placeholder = page.locator("#simplebox-placeholder").first
                placeholder.scroll_into_view_if_needed(timeout=5000)
                placeholder.click(timeout=5000)
                page.wait_for_timeout(1200)

                editor = page.locator("#contenteditable-root").first
                editor.wait_for(state="visible", timeout=10000)
                editor.click(timeout=5000)
                page.keyboard.insert_text(clean_text)
                try:
                    editor.evaluate(
                        "el => { el.dispatchEvent(new Event('input', { bubbles: true })); "
                        "el.dispatchEvent(new Event('change', { bubbles: true })); }"
                    )
                except Exception:
                    pass
                page.wait_for_timeout(600)

                submit_btn = page.locator("ytd-button-renderer#submit-button button, #submit-button button").first
                submit_btn.wait_for(state="visible", timeout=10000)
                for _ in range(12):
                    dis = submit_btn.get_attribute("disabled")
                    aria_dis = submit_btn.get_attribute("aria-disabled")
                    if dis is None and aria_dis != "true":
                        break
                    page.wait_for_timeout(400)

                submit_btn.click(timeout=10000)

                confirmed = False
                for _ in range(15):
                    page.wait_for_timeout(1000)
                    check = page.evaluate(
                        """(arg) => {
                            const threadEls = Array.from(document.querySelectorAll('ytd-comment-thread-renderer'));
                            const joined = threadEls.map(el => (el.innerText || '').replace(/\\s+/g, '')).join('|');
                            const ed = document.querySelector('#contenteditable-root');
                            const edEmpty = !ed || !(ed.innerText || '').trim();
                            return {
                                count: threadEls.length,
                                found: arg.snippet ? joined.includes(arg.snippet) : false,
                                edEmpty,
                            };
                        }""",
                        {"snippet": snippet},
                    )
                    if check.get("found") or int(check.get("count", 0)) > before_count:
                        confirmed = True
                        break

                return {
                    "status": "COMMENTED" if confirmed else "SUBMITTED_UNCONFIRMED",
                    "post_url": post_url,
                    "comment": clean_text,
                    "source": source,
                    "attempts": attempts,
                    "waited_seconds": round(time.monotonic() - started, 1),
                    "confirmed": confirmed,
                }

            last_reason = "评论框 #simplebox-placeholder 尚未加载"
        except Exception as exc:
            last_reason = str(exc)

        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        sleep_s = min(max(1, poll_interval), remaining)
        page.wait_for_timeout(int(sleep_s * 1000))

    return {
        "status": "TIMEOUT",
        "post_url": post_url,
        "comment": clean_text,
        "source": source,
        "attempts": attempts,
        "waited_seconds": round(time.monotonic() - started, 1),
        "message": last_reason or "超过最大等待时间仍未检测到评论框",
    }


def _find_toutiao_article_status(page: Any, pgc_id: str) -> dict[str, Any]:
    """Read article review status from mp.toutiao.com/profile_v4/graphic/articles."""
    return page.evaluate(
        """(pgcId) => {
            const links = Array.from(document.querySelectorAll(`a[href*="/item/${pgcId}"], a[href*="/article/${pgcId}"]`));
            if (!links.length) {
                return { found: false, statusText: '', href: '' };
            }
            const href = links[0].href || '';
            let node = links[0];
            let cardText = '';
            const statusRe = /(已发布|审核中|未通过|审核不通过|不通过|已删除|仅自己可见|草稿)/;
            for (let i = 0; i < 6 && node; i++) {
                const txt = (node.innerText || '').replace(/\\s+/g, ' ').trim();
                if (txt.length >= 10 && txt.length <= 450 && statusRe.test(txt)) {
                    cardText = txt;
                    break;
                }
                node = node.parentElement;
            }
            const m = cardText.match(statusRe);
            return {
                found: true,
                statusText: m ? m[1] : '',
                cardText: cardText.slice(0, 200),
                href,
            };
        }""",
        str(pgc_id),
    )


def post_toutiao_self_comment(
    page: Any,
    pgc_id: str,
    comment_text: str,
    *,
    source: str = "auto_generated",
    max_wait_seconds: int = DEFAULT_COMMENT_TIMEOUT_SECONDS,
    poll_interval: int = DEFAULT_TT_POLL_INTERVAL,
    skip_review_check: bool = False,
) -> dict[str, Any]:
    """Poll Toutiao creator list up to max_wait_seconds until 已发布, then post one self-comment."""
    clean_text = sanitize_comment(comment_text)
    if not clean_text:
        return {"status": "SKIPPED_EMPTY", "pgc_id": str(pgc_id), "comment": "", "source": source}
    if not pgc_id:
        return {
            "status": "SKIPPED_NO_PGC_ID",
            "pgc_id": "",
            "comment": clean_text,
            "source": source,
            "message": "发布结果缺少 pgc_id，跳过自评论",
        }

    article_url = f"https://www.toutiao.com/article/{pgc_id}/"
    item_url = f"https://www.toutiao.com/item/{pgc_id}/"
    snippet = _snippet_for_match(clean_text)
    started = time.monotonic()
    deadline = started + max(0, max_wait_seconds)
    attempts = 0
    last_status = ""
    last_reason = ""

    # Phase A: Wait until article shows 已发布 (max_wait_seconds), unless caller already confirmed approval
    approved = bool(skip_review_check)
    if skip_review_check:
        last_status = "跳过审核轮询"
    while not approved:
        attempts += 1
        try:
            page.goto(TOUTIAO_MANAGE_URL, wait_until="domcontentloaded", timeout=45000)
            page.wait_for_timeout(3500)
            if "/auth/" in page.url or "login" in page.url.lower():
                return {
                    "status": "LOGIN_REQUIRED",
                    "pgc_id": str(pgc_id),
                    "article_url": article_url,
                    "comment": clean_text,
                    "source": source,
                    "attempts": attempts,
                    "waited_seconds": round(time.monotonic() - started, 1),
                    "message": "头条登录态失效，无法轮询过审状态",
                }
            if _has_captcha_on_page(page):
                return {
                    "status": "CAPTCHA_REQUIRED",
                    "pgc_id": str(pgc_id),
                    "article_url": article_url,
                    "comment": clean_text,
                    "source": source,
                    "attempts": attempts,
                    "waited_seconds": round(time.monotonic() - started, 1),
                    "message": "头条作品管理页出现安全验证，已跳过自动评论",
                }

            st = _find_toutiao_article_status(page, str(pgc_id))
            last_status = st.get("statusText", "")
            if last_status == "已发布":
                approved = True
                break
            if last_status in ("未通过", "审核不通过", "不通过", "已删除"):
                return {
                    "status": "ARTICLE_REJECTED",
                    "pgc_id": str(pgc_id),
                    "article_url": article_url,
                    "article_status": last_status,
                    "comment": clean_text,
                    "source": source,
                    "attempts": attempts,
                    "waited_seconds": round(time.monotonic() - started, 1),
                    "message": f"文章状态为「{last_status}」，跳过自动评论",
                }
            last_reason = f"当前状态：{last_status or '列表暂未出现该文章'}"
        except Exception as exc:
            last_reason = str(exc)

        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        sleep_s = min(max(1, poll_interval), remaining)
        page.wait_for_timeout(int(sleep_s * 1000))

    if not approved:
        return {
            "status": "TIMEOUT",
            "pgc_id": str(pgc_id),
            "article_url": article_url,
            "article_status": last_status,
            "comment": clean_text,
            "source": source,
            "attempts": attempts,
            "waited_seconds": round(time.monotonic() - started, 1),
            "message": f"等待过审超时（{max_wait_seconds}s）：{last_reason}",
        }

    # Phase B: Open public article page and submit comment
    target_url = article_url
    for candidate_url in (article_url, item_url):
        target_url = candidate_url
        try:
            page.goto(candidate_url, wait_until="domcontentloaded", timeout=45000)
            page.wait_for_timeout(4000)
            if _has_captcha_on_page(page):
                return {
                    "status": "CAPTCHA_REQUIRED",
                    "pgc_id": str(pgc_id),
                    "article_url": candidate_url,
                    "article_status": "已发布",
                    "comment": clean_text,
                    "source": source,
                    "attempts": attempts,
                    "waited_seconds": round(time.monotonic() - started, 1),
                    "message": "头条文章页触发安全验证，已跳过自动评论",
                }

            try:
                page.mouse.wheel(0, 3200)
            except Exception:
                pass
            page.wait_for_timeout(2000)

            dom = page.evaluate(
                """(snippet) => {
                    const ta = document.querySelector('.comment-textarea');
                    const commentRoot = document.querySelector('.detail-interaction-comment, #comment-area, .comment-area');
                    const existing = ((commentRoot && commentRoot.innerText) || '').replace(/\\s+/g, '');
                    const already = snippet ? existing.includes(snippet) : false;
                    const hasLoginBtn = /登录/.test((document.querySelector('header, nav')?.innerText || ''));
                    return {
                        hasInput: !!ta,
                        already,
                        hasLoginBtn,
                    };
                }""",
                snippet,
            )

            if dom.get("already"):
                return {
                    "status": "ALREADY_COMMENTED",
                    "pgc_id": str(pgc_id),
                    "article_url": candidate_url,
                    "article_status": "已发布",
                    "comment": clean_text,
                    "source": source,
                    "attempts": attempts,
                    "waited_seconds": round(time.monotonic() - started, 1),
                }

            if not dom.get("hasInput"):
                last_reason = "文章页未找到 .comment-textarea 评论输入框"
                continue

            if dom.get("hasLoginBtn"):
                return {
                    "status": "LOGIN_REQUIRED",
                    "pgc_id": str(pgc_id),
                    "article_url": candidate_url,
                    "article_status": "已发布",
                    "comment": clean_text,
                    "source": source,
                    "attempts": attempts,
                    "waited_seconds": round(time.monotonic() - started, 1),
                    "message": "头条前台文章页未处于登录态，跳过自动评论",
                }

            ta = page.locator(".comment-textarea").first
            ta.scroll_into_view_if_needed(timeout=5000)
            ta.click(timeout=5000)
            page.wait_for_timeout(400)
            try:
                page.keyboard.insert_text(clean_text)
            except Exception:
                page.keyboard.type(clean_text, delay=20)
            try:
                ta.evaluate(
                    "el => { el.dispatchEvent(new Event('input', { bubbles: true })); "
                    "el.dispatchEvent(new Event('change', { bubbles: true })); }"
                )
            except Exception:
                pass
            page.wait_for_timeout(800)

            submit_btn = page.locator("button.submit-btn").first
            submit_btn.wait_for(state="visible", timeout=10000)
            enabled = False
            for _ in range(10):
                cls = submit_btn.get_attribute("class") or ""
                if "disable" not in cls.split() and submit_btn.get_attribute("disabled") is None:
                    enabled = True
                    break
                page.wait_for_timeout(400)
            if not enabled:
                # Fallback: send a real space+backspace to nudge React controlled input
                try:
                    page.keyboard.type(" ")
                    page.keyboard.press("Backspace")
                    page.wait_for_timeout(600)
                    cls = submit_btn.get_attribute("class") or ""
                    enabled = "disable" not in cls.split()
                except Exception:
                    pass
            if not enabled:
                return {
                    "status": "FAILED",
                    "pgc_id": str(pgc_id),
                    "article_url": candidate_url,
                    "article_status": "已发布",
                    "comment": clean_text,
                    "source": source,
                    "attempts": attempts,
                    "waited_seconds": round(time.monotonic() - started, 1),
                    "message": "填入评论后「评论」按钮仍处于 disable 状态",
                }

            submit_btn.click(timeout=10000)

            confirmed = False
            captcha_hit = False
            for _ in range(10):
                page.wait_for_timeout(800)
                if _has_captcha_on_page(page):
                    captcha_hit = True
                    break
                check = page.evaluate(
                    """(snippet) => {
                        const ta = document.querySelector('.comment-textarea');
                        const taEmpty = !ta || !(ta.innerText || ta.value || '').trim();
                        const root = document.querySelector('.detail-interaction-comment, #comment-area, .comment-area');
                        const txt = ((root && root.innerText) || '').replace(/\\s+/g, '');
                        const found = snippet ? txt.includes(snippet) : false;
                        const toastOk = /评论成功|发布成功/.test((document.body?.innerText || '').slice(-800));
                        return { taEmpty, found, toastOk };
                    }""",
                    snippet,
                )
                if check.get("found") or check.get("toastOk") or check.get("taEmpty"):
                    confirmed = True
                    break

            if captcha_hit:
                return {
                    "status": "CAPTCHA_REQUIRED",
                    "pgc_id": str(pgc_id),
                    "article_url": candidate_url,
                    "article_status": "已发布",
                    "comment": clean_text,
                    "source": source,
                    "attempts": attempts,
                    "waited_seconds": round(time.monotonic() - started, 1),
                    "message": "点击评论后触发安全验证",
                }

            return {
                "status": "COMMENTED" if confirmed else "SUBMITTED_UNCONFIRMED",
                "pgc_id": str(pgc_id),
                "article_url": candidate_url,
                "article_status": "已发布",
                "comment": clean_text,
                "source": source,
                "attempts": attempts,
                "waited_seconds": round(time.monotonic() - started, 1),
                "confirmed": confirmed,
            }
        except Exception as exc:
            last_reason = str(exc)

    return {
        "status": "FAILED",
        "pgc_id": str(pgc_id),
        "article_url": target_url,
        "article_status": "已发布",
        "comment": clean_text,
        "source": source,
        "attempts": attempts,
        "waited_seconds": round(time.monotonic() - started, 1),
        "message": last_reason or "打开文章页提交评论失败",
    }


BAIJIAHAO_CONTENT_URL = "https://baijiahao.baidu.com/builder/rc/content?type=news"
DOUYIN_COMMENT_MANAGE_URL = "https://creator.douyin.com/creator-micro/interactive/comment"


def _normalize_match_text(text: str) -> str:
    return re.sub(r"[\s\"'“”‘’。，、？！?!：:；;（）()\[\]【】]+", "", (text or "")).lower()


def _title_matches(candidate: str, expected: str) -> bool:
    cand = _normalize_match_text(candidate)
    exp = _normalize_match_text(expected)
    if not exp:
        return True
    if not cand:
        return False
    if exp in cand or cand in exp:
        return True
    # Allow matching long H1 against shortened Douyin title (e.g. tail/core 10+ chars)
    if len(exp) >= 10:
        for span in (exp[:12], exp[-12:], exp[len(exp) // 4 : len(exp) // 4 + 10]):
            if len(span) >= 8 and span in cand:
                return True
    return False


def find_baijiahao_article_url_by_title(
    page: Any,
    title: str,
    *,
    max_wait_seconds: int = 30,
    poll_interval: int = 5,
) -> dict[str, Any]:
    """Locate a published Baijiahao article URL from content management by title."""
    started = time.monotonic()
    deadline = started + max(0, max_wait_seconds)
    last_reason = ""
    while True:
        try:
            page.goto(BAIJIAHAO_CONTENT_URL, wait_until="domcontentloaded", timeout=45000)
            page.wait_for_timeout(4000)
            if "passport.baidu.com" in page.url or "login" in page.url.lower():
                return {"status": "LOGIN_REQUIRED", "message": "百家号登录态失效，请重新登录。"}

            links = page.evaluate(
                """() => {
                    return Array.from(document.querySelectorAll('a[href*="baijiahao.baidu.com/s?id="]'))
                        .map(a => ({
                            text: (a.innerText || '').trim(),
                            href: a.href || '',
                        }))
                        .filter(it => it.href);
                }"""
            )
            norm_title = _normalize_match_text(title)
            for item in links:
                item_text = (item.get("text") or "").strip()
                if item_text and _title_matches(item_text, norm_title):
                    href = str(item["href"]).replace("http://", "https://", 1)
                    return {"status": "FOUND", "article_url": href, "matched_title": item_text}
            if not norm_title and links:
                href = str(links[0]["href"]).replace("http://", "https://", 1)
                return {"status": "FOUND", "article_url": href, "matched_title": links[0].get("text", "")}
            last_reason = f"未在百家号列表找到匹配标题：{title}"
        except Exception as exc:
            last_reason = str(exc)

        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        page.wait_for_timeout(int(min(max(1, poll_interval), remaining) * 1000))
    return {"status": "NOT_FOUND", "message": last_reason or "未找到百家号文章"}


def post_baijiahao_self_comment(
    page: Any,
    article_url: str,
    comment_text: str,
    *,
    title: str = "",
    source: str = "override",
    max_wait_seconds: int = 30,
    poll_interval: int = 5,
) -> dict[str, Any]:
    """Post one self-comment on a published Baijiahao article page."""
    clean_text = sanitize_comment(comment_text)
    if not clean_text:
        return {"status": "SKIPPED_EMPTY", "article_url": article_url, "comment": "", "source": source}

    started = time.monotonic()
    target_url = (article_url or "").strip().replace("http://", "https://", 1)
    if not target_url:
        found = find_baijiahao_article_url_by_title(
            page,
            title,
            max_wait_seconds=max_wait_seconds,
            poll_interval=poll_interval,
        )
        if found.get("status") != "FOUND":
            return {
                "status": found.get("status", "FAILED"),
                "article_url": "",
                "comment": clean_text,
                "source": source,
                "waited_seconds": round(time.monotonic() - started, 1),
                "message": found.get("message", "未找到百家号文章链接"),
            }
        target_url = str(found["article_url"])

    snippet = _snippet_for_match(clean_text)
    try:
        page.goto(target_url, wait_until="domcontentloaded", timeout=45000)
        page.wait_for_timeout(4000)
        if _has_captcha_on_page(page):
            return {
                "status": "CAPTCHA_REQUIRED",
                "article_url": target_url,
                "comment": clean_text,
                "source": source,
                "waited_seconds": round(time.monotonic() - started, 1),
                "message": "百家号文章页出现安全验证，已跳过自动评论",
            }
        for _ in range(3):
            try:
                page.mouse.wheel(0, 4500)
            except Exception:
                pass
            page.wait_for_timeout(1200)

        dom = page.evaluate(
            """(snippet) => {
                const ta = document.querySelector('textarea.text-area[placeholder*="神评"], textarea.text-area');
                const bodyCompact = (document.body?.innerText || '').replace(/\\s+/g, '');
                const already = snippet ? bodyCompact.includes(snippet) : false;
                return { hasInput: !!ta, already };
            }""",
            snippet,
        )
        if dom.get("already"):
            return {
                "status": "ALREADY_COMMENTED",
                "article_url": target_url,
                "comment": clean_text,
                "source": source,
                "waited_seconds": round(time.monotonic() - started, 1),
            }
        if not dom.get("hasInput"):
            return {
                "status": "FAILED",
                "article_url": target_url,
                "comment": clean_text,
                "source": source,
                "waited_seconds": round(time.monotonic() - started, 1),
                "message": "百家号文章页未找到评论输入框 textarea.text-area",
            }

        ta = page.locator('textarea.text-area[placeholder*="神评"], textarea.text-area').first
        ta.scroll_into_view_if_needed(timeout=5000)
        ta.click(timeout=5000)
        page.wait_for_timeout(400)
        try:
            page.keyboard.insert_text(clean_text)
        except Exception:
            page.keyboard.type(clean_text, delay=20)
        try:
            ta.evaluate(
                "el => { el.dispatchEvent(new Event('input', { bubbles: true })); "
                "el.dispatchEvent(new Event('change', { bubbles: true })); }"
            )
        except Exception:
            pass
        page.wait_for_timeout(700)

        submit_btn = page.locator("span.send").first
        submit_btn.wait_for(state="visible", timeout=10000)
        enabled = False
        for _ in range(10):
            cls = submit_btn.get_attribute("class") or ""
            if "disabled" not in cls.split():
                enabled = True
                break
            page.wait_for_timeout(400)
        if not enabled:
            try:
                page.keyboard.type(" ")
                page.keyboard.press("Backspace")
                page.wait_for_timeout(600)
                cls = submit_btn.get_attribute("class") or ""
                enabled = "disabled" not in cls.split()
            except Exception:
                pass
        if not enabled:
            return {
                "status": "FAILED",
                "article_url": target_url,
                "comment": clean_text,
                "source": source,
                "waited_seconds": round(time.monotonic() - started, 1),
                "message": "填入评论后百家号「发表」按钮仍为 disabled",
            }

        submit_btn.click(timeout=10000)
        confirmed = False
        captcha_hit = False
        for _ in range(10):
            page.wait_for_timeout(900)
            if _has_captcha_on_page(page):
                captcha_hit = True
                break
            check = page.evaluate(
                """(snippet) => {
                    const ta = document.querySelector('textarea.text-area[placeholder*="神评"], textarea.text-area');
                    const taEmpty = !ta || !(ta.value || '').trim();
                    const body = (document.body?.innerText || '').replace(/\\s+/g, '');
                    const found = snippet ? body.includes(snippet) : false;
                    const toastOk = /发表成功|评论成功|发布成功/.test(body.slice(-1200));
                    return { taEmpty, found, toastOk };
                }""",
                snippet,
            )
            if check.get("found") or check.get("toastOk") or check.get("taEmpty"):
                confirmed = True
                break
        if captcha_hit:
            return {
                "status": "CAPTCHA_REQUIRED",
                "article_url": target_url,
                "comment": clean_text,
                "source": source,
                "waited_seconds": round(time.monotonic() - started, 1),
                "message": "点击发表后触发安全验证",
            }
        return {
            "status": "COMMENTED" if confirmed else "SUBMITTED_UNCONFIRMED",
            "article_url": target_url,
            "comment": clean_text,
            "source": source,
            "waited_seconds": round(time.monotonic() - started, 1),
            "confirmed": confirmed,
        }
    except Exception as exc:
        return {
            "status": "FAILED",
            "article_url": target_url,
            "comment": clean_text,
            "source": source,
            "waited_seconds": round(time.monotonic() - started, 1),
            "message": str(exc),
        }


def _select_douyin_work_if_needed(page: Any, title: str) -> dict[str, Any]:
    """Ensure the currently selected work on Douyin creator comment page matches title."""
    current = page.evaluate(
        """() => {
            const el = document.querySelector('[class*="title-"]');
            return (el && el.innerText || '').trim();
        }"""
    )
    if not title or _title_matches(current, title):
        return {"ok": True, "matched_title": current[:120]}

    # Attempt clicking 选择作品 to pick the matching item
    try:
        switcher = page.get_by_text("选择作品", exact=True).first
        switcher.click(timeout=5000)
        page.wait_for_timeout(1500)
        candidates = page.evaluate(
            """() => {
                return Array.from(document.querySelectorAll('[role="dialog"] [class*="title-"], [class*="modal"] [class*="title-"], [class*="drawer"] [class*="title-"]'))
                    .map((el, idx) => ({ idx, text: (el.innerText || '').trim() }));
            }"""
        )
        for cand in candidates:
            if _title_matches(cand.get("text", ""), title):
                page.locator('[role="dialog"] [class*="title-"], [class*="modal"] [class*="title-"], [class*="drawer"] [class*="title-"]').nth(cand["idx"]).click(timeout=5000)
                page.wait_for_timeout(2000)
                return {"ok": True, "matched_title": cand["text"][:120], "switched": True}
    except Exception as exc:
        return {"ok": False, "current": current[:120], "message": f"切换抖音作品失败：{exc}"}

    return {"ok": False, "current": current[:120], "message": f"未在抖音评论管理页找到匹配作品：{title}"}


def post_douyin_self_comment(
    page: Any,
    comment_text: str,
    *,
    title: str = "",
    source: str = "override",
    max_wait_seconds: int = 30,
    poll_interval: int = 5,
) -> dict[str, Any]:
    """Post one self-comment via Douyin creator center interactive/comment page."""
    clean_text = sanitize_comment(comment_text)
    if not clean_text:
        return {"status": "SKIPPED_EMPTY", "comment": "", "source": source}

    snippet = _snippet_for_match(clean_text)
    started = time.monotonic()
    deadline = started + max(0, max_wait_seconds)
    last_reason = ""
    page_url = DOUYIN_COMMENT_MANAGE_URL

    while True:
        try:
            page.goto(DOUYIN_COMMENT_MANAGE_URL, wait_until="domcontentloaded", timeout=45000)
            page.wait_for_timeout(4500)
            page_url = page.url
            if "login" in page.url.lower() or "sso" in page.url.lower():
                return {
                    "status": "LOGIN_REQUIRED",
                    "url": page_url,
                    "comment": clean_text,
                    "source": source,
                    "waited_seconds": round(time.monotonic() - started, 1),
                    "message": "抖音登录态失效，请重新运行 publish_douyin_article.py --login",
                }
            if _has_captcha_on_page(page):
                return {
                    "status": "CAPTCHA_REQUIRED",
                    "url": page_url,
                    "comment": clean_text,
                    "source": source,
                    "waited_seconds": round(time.monotonic() - started, 1),
                    "message": "抖音评论管理页触发安全验证，已跳过自动评论",
                }

            sel = _select_douyin_work_if_needed(page, title)
            if not sel.get("ok"):
                last_reason = sel.get("message", "当前作品与目标标题不匹配")
            else:
                dom = page.evaluate(
                    """(snippet) => {
                        const ed = document.querySelector('[contenteditable="true"][placeholder*="有爱评论"], [contenteditable="true"][aria-placeholder*="有爱评论"]');
                        const body = (document.body?.innerText || '').replace(/\\s+/g, '');
                        const already = snippet ? body.includes(snippet) : false;
                        return { hasInput: !!ed, already };
                    }""",
                    snippet,
                )
                if dom.get("already"):
                    return {
                        "status": "ALREADY_COMMENTED",
                        "url": page_url,
                        "matched_title": sel.get("matched_title", ""),
                        "comment": clean_text,
                        "source": source,
                        "waited_seconds": round(time.monotonic() - started, 1),
                    }
                if dom.get("hasInput"):
                    ed = page.locator('[contenteditable="true"][placeholder*="有爱评论"], [contenteditable="true"][aria-placeholder*="有爱评论"]').first
                    ed.scroll_into_view_if_needed(timeout=5000)
                    ed.click(timeout=5000)
                    page.wait_for_timeout(400)
                    try:
                        page.keyboard.insert_text(clean_text)
                    except Exception:
                        page.keyboard.type(clean_text, delay=20)
                    try:
                        ed.evaluate(
                            "el => { el.dispatchEvent(new Event('input', { bubbles: true })); "
                            "el.dispatchEvent(new Event('change', { bubbles: true })); }"
                        )
                    except Exception:
                        pass
                    page.wait_for_timeout(800)

                    send_btn = page.locator('button:has-text("发送")').first
                    send_btn.wait_for(state="visible", timeout=10000)
                    enabled = False
                    for _ in range(10):
                        dis = send_btn.get_attribute("disabled")
                        aria_dis = send_btn.get_attribute("aria-disabled")
                        if dis is None and aria_dis != "true":
                            enabled = True
                            break
                        page.wait_for_timeout(400)
                    if not enabled:
                        return {
                            "status": "FAILED",
                            "url": page_url,
                            "matched_title": sel.get("matched_title", ""),
                            "comment": clean_text,
                            "source": source,
                            "waited_seconds": round(time.monotonic() - started, 1),
                            "message": "填入评论后抖音「发送」按钮仍为 disabled",
                        }

                    send_btn.click(timeout=10000)
                    confirmed = False
                    captcha_hit = False
                    for _ in range(10):
                        page.wait_for_timeout(900)
                        if _has_captcha_on_page(page):
                            captcha_hit = True
                            break
                        check = page.evaluate(
                            """(snippet) => {
                                const ed = document.querySelector('[contenteditable="true"][placeholder*="有爱评论"], [contenteditable="true"][aria-placeholder*="有爱评论"]');
                                const edEmpty = !ed || !(ed.innerText || '').trim();
                                const body = (document.body?.innerText || '').replace(/\\s+/g, '');
                                const found = snippet ? body.includes(snippet) : false;
                                const toastOk = /发送成功|评论成功|发布成功/.test(body.slice(-1200));
                                return { edEmpty, found, toastOk };
                            }""",
                            snippet,
                        )
                        if check.get("found") or check.get("toastOk") or check.get("edEmpty"):
                            confirmed = True
                            break
                    if captcha_hit:
                        return {
                            "status": "CAPTCHA_REQUIRED",
                            "url": page_url,
                            "matched_title": sel.get("matched_title", ""),
                            "comment": clean_text,
                            "source": source,
                            "waited_seconds": round(time.monotonic() - started, 1),
                            "message": "点击发送后触发安全验证",
                        }
                    return {
                        "status": "COMMENTED" if confirmed else "SUBMITTED_UNCONFIRMED",
                        "url": page_url,
                        "matched_title": sel.get("matched_title", ""),
                        "comment": clean_text,
                        "source": source,
                        "waited_seconds": round(time.monotonic() - started, 1),
                        "confirmed": confirmed,
                    }
                last_reason = "抖音评论管理页未找到评论输入框"
        except Exception as exc:
            last_reason = str(exc)

        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        page.wait_for_timeout(int(min(max(1, poll_interval), remaining) * 1000))

    return {
        "status": "FAILED",
        "url": page_url,
        "comment": clean_text,
        "source": source,
        "waited_seconds": round(time.monotonic() - started, 1),
        "message": last_reason or "抖音自评失败",
    }
