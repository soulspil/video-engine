---
name: publish-douyin-video
description: Standalone workflow to publish finished vertical or horizontal videos to Douyin (抖音) via dreammis/social-auto-upload (`sau`) and upload_douyin.py. Automatically extracts title (<=30 chars), summary, <=5 Douyin tags from video-{HHMM}.md, applies "内容由AI生成" self-declaration, supports immediate or scheduled publishing, and records upload result JSON.
---

# 抖音视频自动发布工作流 (Publish Douyin Video)

本 Skill 负责将已通过质检的成品视频全自动发布到抖音创作者平台，可独立调用，也可作为 `publish-tech-video` Stage 6 多平台并行发布矩阵中的抖音发布节点。

---

## 一、 前置依赖与凭证路径

- **底层工具**：[social-auto-upload](file:///Users/caozhaorui/workspace/medias/video-engine/social-auto-upload)（Python 3.12 + `patchright` Chromium）
- **CLI 入口**：`/Users/caozhaorui/workspace/medias/video-engine/social-auto-upload/.venv/bin/sau`
- **封装脚本**：[upload_douyin.py](file:///Users/caozhaorui/workspace/medias/video-engine/upload_douyin.py)
- **Python 解释器**：`/Users/caozhaorui/workspace/medias/video-engine/.venv/bin/python3`
- **Cookie 凭证目录**：`/Users/caozhaorui/workspace/medias/video-engine/social-auto-upload/cookies/`
  - 默认账号文件路径：`douyin_default.json`

---

## 二、 标准执行流程

### Step 1: 前置检查
1. 确认目标视频文件 `video-{HHMM}.mp4` 与发布清单 `video-{HHMM}.md` 均存在。
2. 检查 Cookie 状态（`upload_douyin.py` 会自动先跑 `sau douyin check`）：
   - 若账号未登录或 Cookie 失效（脚本退出码 `2` 并提示 `SKIPPED`）：跳过自动上传，引导用户执行一次扫码登录：
     ```bash
     /Users/caozhaorui/workspace/medias/video-engine/social-auto-upload/.venv/bin/sau douyin login --account default --headed
     ```

### Step 2: 解析清单并全自动发布
调用 `upload_douyin.py`（自动从 `video-{HHMM}.md` 提取主标题并截断至抖音上限 30 字、提取简介摘要（自动剔除“参考依据/参考来源”与“评论区互动”段落）、提取抖音专属标签 `≤ 5` 个，默认加入合集 `科技观察哨` 并自动勾选平台自主声明 `内容由AI生成`）：

```bash
/Users/caozhaorui/workspace/medias/video-engine/.venv/bin/python3 /Users/caozhaorui/workspace/medias/video-engine/upload_douyin.py \
  --video /Users/caozhaorui/workspace/medias/video/YYYY-MM-DD/video-{HHMM}.mp4
```

- **常用可选参数**：
  - `--account <name>`：指定多账号名称（默认 `default`，对应 `cookies/douyin_<name>.json`）
  - `--schedule "YYYY-MM-DD HH:MM"`：使用抖音定时发布（不传则立即发布）
  - `--thumbnail <image-path>`：显式传入 3:4 竖版封面图
  - `--collection "<合集名>"`：覆盖默认合集（默认 `科技观察哨`，传空字符串 `""` 跳过）
  - `--declaration "<声明>"`：覆盖默认自主声明（默认为 `内容由AI生成`）
  - `--headed`：以有头浏览器模式运行（首次调试或遇风控时使用）
  - `--dry-run`：仅解析元数据并打印将执行的 `sau` 命令，不实际上传

### Step 3: 产物与结果回传
- 上传提交成功后会在视频同目录生成：
  - `douyin-meta-{HHMM}.json`（本次提交的标题/简介/标签/声明快照）
  - `douyin-uploaded-{HHMM}.json`（抖音上传提交记录）
- 向主流程或用户返回标准发布结果：
  - **状态**：`SUCCESS` / `SKIPPED`（未登录或 Cookie 失效）/ `FAILED`（附报错摘要）
  - **账号**：`default`（或指定账号）
  - **发布方式**：`immediate` / `YYYY-MM-DD HH:MM`
