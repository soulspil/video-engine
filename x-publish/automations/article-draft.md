# Automation 草稿：科技图文 → X Articles

| Field | Value |
|-------|-------|
| Name | 科技图文 → X |
| Trigger | 手动 / 定时 |
| Tools | 本机 Shell |
| Working dir | `medias/video-engine/x-publish` |

## Prompt

1. `cd /Users/caozhaorui/workspace/medias/video-engine/x-publish`
2. 执行：`python3 -m x_publish article --live --subscription PremiumPlus`
3. 不要调用 Buffer，不要再 finalize。
4. 成功后回报 `workUrl`。
