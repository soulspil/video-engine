---
name: publish-kuaishou-video
description: Standalone workflow to publish finished vertical or horizontal videos to Kuaishou (快手) via dreammis/social-auto-upload (`sau`) and upload_kuaishou.py. Automatically extracts title (<=30 chars), summary (<=450 chars total with tags), <=4 Kuaishou tags from video-{HHMM}.md, applies "内容为AI生成" author declaration, selects collection "科技观察哨", supports immediate or scheduled publishing, and records upload result JSON.
---

# 快手视频自动发布工作流 (Publish Kuaishou Video)

本 Skill 负责将已通过质检的成品视频全自动发布到快手创作者平台，可独立调用，也可作为 `publish-tech-video` Stage 6 多平台并行发布矩阵中的快手发布节点。

---

## 一、 前置依赖与凭证路径

- **底层工具**：[social-auto-upload](file:///Users/caozhaorui/workspace/medias/video-engine/social-auto-upload)（Python 3.12 + `patchright` Chromium）
- **CLI 入口**：`/Users/caozhaorui/workspace/medias/video-engine/social-auto-upload/.venv/bin/sau`
- **封装脚本**：[upload_kuaishou.py](file:///Users/caozhaorui/workspace/medias/video-engine/upload_kuaishou.py)
- **Python 解释器**：`/Users/caozhaorui/workspace/medias/video-engine/.venv/bin/python3`
- **Cookie 凭证目录**：`/Users/caozhaorui/workspace/medias/video-engine/social-auto-upload/cookies/`
  - 默认账号文件路径：`kuaishou_default.json`

---

## 二、 标准执行流程

### Step 1: 前置检查
1. 确认目标视频文件 `video-{HHMM}.mp4` 与发布清单 `video-{HHMM}.md` 均存在。
2. 检查 Cookie 状态与单平台故障隔离（`upload_kuaishou.py` 会自动先跑 `sau kuaishou check`）：
   - **未登录或 Cookie 失效（退出码 `2`）**：视为 `SKIPPED`，**严禁阻断其他平台发布**；在汇总报告中提示用户执行以下命令重新扫码登录：
     ```bash
     /Users/caozhaorui/workspace/medias/video-engine/social-auto-upload/.venv/bin/sau kuaishou login --account default --headed
     ```
   - **超时（退出码 `124`）或其他失败**：记为 `FAILED`，记录错误日志并继续执行其他平台。

### Step 2: 解析清单并全自动发布
调用 `upload_kuaishou.py`（自动读取同目录同名的 `video-{HHMM}.md`，提取主标题并截断至 `≤ 30` 字、提取简介摘要并去除 Markdown 链接与参考来源、按正文+话题总长 `≤ 450` 字按句截断以避开快手 500 字限制、优先提取 `## 二、` 中「快手」行标签并最多保留 `4` 个 `#话题`（无则自动回退「抖音 / 短视频」行），默认加入合集 `科技观察哨` 并自动勾选作者声明 `内容为AI生成`，底层已完成 10–20 秒随机防风控停留）：

```bash
/Users/caozhaorui/workspace/medias/video-engine/.venv/bin/python3 \
  /Users/caozhaorui/workspace/medias/video-engine/upload_kuaishou.py \
  --video /Users/caozhaorui/workspace/medias/video/YYYY-MM-DD/video-{HHMM}.mp4
```

- **常用可选参数**：
  - `--account <name>`：指定多账号名称（默认 `default`，对应 `cookies/kuaishou_<name>.json`）
  - `--thumbnail <image-path>`：显式传入封面图（如有）
  - `--schedule "YYYY-MM-DD HH:MM"`：使用快手定时发布（不传则立即发布）
  - `--collection "<合集名>"`：覆盖默认合集（默认 `科技观察哨`，传空字符串 `""` 跳过）
  - `--declaration "<声明>"`：覆盖默认作者声明（默认 `内容为AI生成`，传空字符串 `""` 跳过）
  - `--headed`：以有头浏览器模式运行（首次调试或遇风控时使用）
  - `--timeout <seconds>`：上传超时上限（默认 `300` 秒，超时返回 `124`）
  - `--dry-run`：仅解析元数据并打印将执行的 `sau` 命令，不实际上传

### Step 3: 产物与结果回传
- 上传提交成功后（退出码 `0`）会在视频同目录生成：
  - `kuaishou-meta-{HHMM}.json`（本次提交的标题/简介/标签/声明快照）
  - `kuaishou-uploaded-{HHMM}.json`（快手上传提交记录）
- 向主流程或用户返回标准发布结果：
  - **状态**：`SUCCESS` / `SKIPPED`（退出码 `2`，附重新扫码命令）/ `FAILED`（退出码 `124` 或其他错误，附报错摘要）
  - **账号**：`default`（或指定账号）
  - **合集与声明**：`科技观察哨`、`内容为AI生成`
