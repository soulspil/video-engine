# X 发布工具设计（已批准）

## 目标

- 科技图文 → X `@HE611luck`（全文 + ≤4 图，封面优先，不截断、不拆线程）
- 科技视频 → X + TikTok `soulspil`（≤60s）
- 默认 dry-run；Cursor Automation 以 `--live` 启动即授权实发
- 查重：`日期目录 + 文件 HHMM` 已成功/发送中/不明的平台不得重复提交

## 架构

`x-publish` Python CLI 负责选档、交接、哈希、锁、Litterbox 上传、文案与出站 payload；Buffer 发帖由 Automation Agent 调用 Buffer MCP（`create_post` / `get_post` / `list_posts`），结果回写后 finalize。

## 查重键（批准补充）

按**目录日期 + 文件 HHMM** 查重，键为 `{kind}:{date}:{hhmm}:{platform}`，例如 `article:2026-11-19:1030:x`。  
本地日志该平台为 `SUCCESS` / `SUBMITTING` / `SENT` / `UNKNOWN` / `PENDING_SEND` 即跳过；已发过的同一天同一时刻不要重复发。平台之间独立，禁止整批重发。

## 图床

Litterbox，`expiry=72h`，上传后校验 URL。
