---
name: publish-youtube-video
description: Standalone workflow to publish finished vertical or horizontal videos to YouTube via porjo/youtubeuploader and upload_youtube.py. Automatically extracts title, description, references, and tags from video-{HHMM}.md, uploads with 16 MiB resumable chunks and stall-watchdog retries, and records the resulting YouTube URL.
---

# YouTube 视频自动发布工作流 (Publish YouTube Video)

本 Skill 负责将已通过质检的成品视频自动发布到 YouTube（默认适配 1080×1920 竖屏 Shorts，也可通过参数调整），可独立调用，也可作为 `publish-tech-video` Stage 6 多平台并行发布矩阵中的 YouTube 发布节点。

> **分工说明**：YouTube 视频走本 Skill（YouTube Data API v3 / `youtubeuploader`）；若需自动发布**图文帖子**（YouTube Community Posts / `/posts`），请调用 [publish-youtube-article](file:///Users/caozhaorui/.gemini/config/skills/publish-youtube-article/SKILL.md)（[publish_youtube_post.py](file:///Users/caozhaorui/workspace/medias/video-engine/publish_youtube_post.py) 独立持久化 Chrome 自动化工作流，因官方 Data API v3 未开放 `posts` 写入接口）。

---

## 一、 前置依赖与凭证路径

- **CLI 工具**：`/opt/homebrew/bin/youtubeuploader`（通过 `brew install youtubeuploader` 安装）
- **封装脚本**：[upload_youtube.py](file:///Users/caozhaorui/workspace/medias/video-engine/upload_youtube.py)
- **Python 解释器**：`/Users/caozhaorui/workspace/medias/video-engine/.venv/bin/python3`
- **OAuth 凭证目录**：`~/.config/youtubeuploader/`
  - `client_secrets.json`：已过审的 Google Cloud Desktop OAuth 凭证
  - `request.token`：持久化 OAuth Refresh Token 缓存

---

## 二、 标准执行流程

### Step 1: 前置检查
1. 确认目标视频文件 `video-{HHMM}.mp4` 与发布清单 `video-{HHMM}.md` 均存在。
2. 检查 `~/.config/youtubeuploader/request.token` 是否存在：
   - 若**不存在**：跳过自动上传，输出明确提示，引导用户执行一次 `--privacy private` 上传以完成浏览器 OAuth 授权。

### Step 2: 解析清单并执行上传
调用 `upload_youtube.py`（默认自动从 `video-{HHMM}.md` 提取主标题、发布简介 + 参考来源、多平台标签，附带 `#Shorts #科技科普`，使用 `16 MiB` 分片续传与无进展看门狗自动重试，分类 `28` 科学与技术，语言 `zh-Hans`）：

```bash
/Users/caozhaorui/workspace/medias/video-engine/.venv/bin/python3 /Users/caozhaorui/workspace/medias/video-engine/upload_youtube.py \
  --video /Users/caozhaorui/workspace/medias/video/YYYY-MM-DD/video-{HHMM}.mp4 \
  --privacy public
```

- **常用可选参数**：
  - `--privacy private|unlisted|public`：覆盖默认可见性（流水线默认 `public`，人工试传建议 `private`）
  - `--chunk-size <bytes>`：覆盖分片大小（默认 `16777216` = 16 MiB，弱网/晚高峰勿设过小以免频繁 `308` 边界挂起）
  - `--stall-timeout <sec>` / `--finalize-timeout <sec>` / `--max-retries <n>`：卡死看门狗超时与自动重试次数（默认 `90s` / `240s` / `2` 次）
  - `--no-shorts`：若上传横屏长视频，不自动附加 `#Shorts`
  - `--no-notify`：静默发布，不向订阅者推送通知
  - `--dry-run`：仅解析元数据并打印即将执行的命令，不实际上传

### Step 3: 产物与结果回传
- 上传成功后会在视频同目录生成：
  - `youtube-meta-{HHMM}.json`（本次提交的标题/简介/标签快照）
  - `youtube-uploaded-{HHMM}.json`（YouTube API 返回的视频元数据与 Video ID）
- 向主流程或用户返回标准发布结果：
  - **状态**：`SUCCESS` / `SKIPPED`（未授权）/ `FAILED`（附报错摘要）
  - **YouTube 链接**：`https://youtube.com/shorts/<video_id>`
  - **可见性**：`public` / `private` / `unlisted`
