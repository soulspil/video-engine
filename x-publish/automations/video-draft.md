# Automation 草稿：科技视频 → X

| Field | Value |
|-------|-------|
| Name | 科技视频 → X |
| Trigger | 手动 / 定时 |
| Tools | 本机 Shell |
| Working dir | `medias/video-engine/x-publish` |

## Prompt

1. 执行：`cd /Users/caozhaorui/workspace/medias/video-engine/x-publish && python3 -m x_publish video --live`
2. 不要调用 Buffer，不要发 TikTok，不要再 finalize。
3. 成功后回报 `workUrl`。
