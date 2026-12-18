# `video-{HHMM}.md` 标准发布清单模板

> **供 `video-producer` 生成发布清单时直接套用**（严禁擅自更改一级/二级标题或去掉 `主标题` / 反引号标签 / `> ` 引用块，否则 `upload_youtube.py`、`upload_douyin.py`、`upload_baijiahao.py` 将无法解析标题、简介与标签）。

```markdown
# 多平台发布清单：{YYYY-MM-DD} 科技观察哨（{HHMM} 场次）

- **对应成片**：[video-{HHMM}.mp4](file:///Users/caozhaorui/workspace/medias/video/{YYYY-MM-DD}/video-{HHMM}.mp4)
- **外挂英文字幕（`en.srt` 路径）**：`/Users/caozhaorui/workspace/medias/video/{YYYY-MM-DD}/en.srt`
- **时长 / 规格**：{duration}s（{frames} 帧）· 1080×1920 竖屏 · 30fps · H.264 + AAC · 纯中文关键词强调字幕（`zh-only`）+ 外挂 `en.srt`
- **本期 BGM 记录**：`{bgm_filename}`（已压 `-27.0 dB` `sidechaincompress`，响度 `{master_lufs} LUFS`）
- **下期埋钩待填**：{hook_question_or_无}

---

## 一、推荐标题（适配各平台字数限制）

- **主标题（抖音 / 百家号 / B站 / YouTube 通用，≤ 30 字）**：
  {main_title_le_30_chars}
- **小红书短标题（严格 ≤ 20 字）**：
  {xhs_title_le_20_chars}
- **备选标题**：
  1. {alt_title_1}
  2. {alt_title_2}

---

## 二、分平台直接复制标签（严格卡平台上限防限流）

- **抖音（≤ 5 个话题）**：
  `#标签1 #标签2 #标签3 #标签4 #科技观察哨`
- **快手（≤ 4 个话题）**：
  `#标签1 #标签2 #标签3 #科技观察哨`
- **小红书（放在正文末尾）**：
  `#标签1 #标签2 #标签3 #标签4 #标签5 #科技观察哨`
- **B站（选分区：科技 → 软件应用 / AI）**：
  `标签1, 标签2, 标签3, 标签4, 科技观察哨`
- **YouTube Shorts（Tags）**：
  `标签1, 标签2, 标签3, 标签4, 科技观察哨`

---

## 三、发布简介与完整口播文案

> {summary_paragraph_1}
>
> {summary_paragraph_2_or_steps}
>
> **参考来源**：
> - {reference_item_with_url}
>
> {interaction_question}

### 完整口播文案

{optional_full_script_lines}

---

## 四、发布前 4 项必查（防限流 / 合规）

- [x] **勾选「内容由 AI 生成」声明**：本片配音与动效含 AI 辅助合成内容，发布至抖音、百家号时需完成 AI 生成声明勾选。
- [x] **禁用「独家 / 首发」**：多平台同步分发时，均不勾选任何平台“独家”或“首发”。
- [x] **片头与安全区**：`1080×1920` 竖屏安全区居中，纯中文关键词强调字幕，外挂 `en.srt` 已归档至 `/Users/caozhaorui/workspace/medias/video/{YYYY-MM-DD}/en.srt`。
- [x] **成片自检核验**：`qc_check.sh` 已执行，待 Stage 5B 终审确认。

---

## 五、多平台发布记录

- **外挂英文字幕（`en.srt`）**：`/Users/caozhaorui/workspace/medias/video/{YYYY-MM-DD}/en.srt`
```
