"""parse_video_md supports legacy checklist and compact handoff formats."""

from __future__ import annotations

from pathlib import Path

from upload_bilibili import parse_video_md


def test_parse_compact_handoff_md(tmp_path: Path) -> None:
    md = tmp_path / "video-1900.md"
    md.write_text(
        """# 别再对AI客气了！实测越礼貌它越敷衍，直给指令反高4个点

- **栏目归类**：【AI 实用派】

## 视频简介

跟AI说话越客气，它干活反而越敷衍？直给命令式高出4个点。

## 标签

`#AI技巧` `#提示词工程` `#效率工具` `#大模型` `#职场AI`

## 参考来源

- some paper
""",
        encoding="utf-8",
    )
    meta = parse_video_md(md)
    assert meta["title"].startswith("别再对AI客气了")
    assert "高出4个点" in meta["description"]
    assert meta["tags"] == ["AI技巧", "提示词工程", "效率工具", "大模型", "职场AI"]


def test_parse_compact_jianjie_heading_md(tmp_path: Path) -> None:
    """Handoff may use '## 简介' instead of '## 视频简介'."""
    md = tmp_path / "video-1900.md"
    md.write_text(
        """# AI全自动发稿躺赚？发几篇就零流量，这2道查重墙早盯上你了

## 简介
用AI全自动批量写稿发帖，为什么刚发几篇就直接零流量？本期拆解双层标识新规。

## 标签
#AI实用派 #AI写作 #自媒体防限流 #AI标识新规 #内容创作

## 参考来源
- example
""",
        encoding="utf-8",
    )
    meta = parse_video_md(md)
    assert meta["title"].startswith("AI全自动发稿躺赚")
    assert "双层标识新规" in meta["description"]
    assert meta["tags"] == [
        "AI实用派",
        "AI写作",
        "自媒体防限流",
        "AI标识新规",
        "内容创作",
    ]


def test_parse_legacy_checklist_md(tmp_path: Path) -> None:
    md = tmp_path / "video-0945.md"
    md.write_text(
        """# 清单

## 一、推荐标题

- **主标题（抖音 / 百家号 / B站 / YouTube 通用，≤ 30 字）**：
  关了定位权限，App为啥还知道你在哪？这3个后门没关

## 二、分平台直接复制标签

- **B站（选分区：科技 → 软件应用 / AI）**：
  `手机技巧, 隐私保护, 数码避坑, 手机设置, 科技观察哨`

## 三、发布简介与完整口播文案

> 明明把 App 定位权限设成了「不允许」，广告还是精准推送。
>
> **参考来源**：
> - example
>
> 评论区互动：来聊聊
""",
        encoding="utf-8",
    )
    meta = parse_video_md(md)
    assert "定位权限" in meta["title"]
    assert "精准推送" in meta["description"]
    assert "参考来源" not in meta["description"]
    assert meta["tags"][:3] == ["手机技巧", "隐私保护", "数码避坑"]
