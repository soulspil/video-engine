# X publish

科技图文 / 视频发 X。默认 dry-run；`--live` 才上传并发帖。

## 快速使用

```bash
cd /Users/caozhaorui/workspace/medias/video-engine/x-publish
chmod +x scripts/*.sh

# 图文 → X Articles（默认 dry-run）
./scripts/publish-article.sh --now 11:00
./scripts/publish-article.sh --live

# 视频 → X（CLI 分片上传，不发 TikTok）
./scripts/publish-video.sh --now 10:00
./scripts/publish-video.sh --live
```

底层：

```bash
python3 -m x_publish article --live --subscription PremiumPlus
python3 -m x_publish video --live
```

## 查重

键：`{kind}:{date}:{hhmm}:{platform}`。  
本地日志中该平台为 `SUCCESS` / `SUBMITTING` / `SENT` / `UNKNOWN` / `PENDING_SEND` 时跳过。

## 测试

```bash
python3 -m unittest tests.test_x_publish -v
```
