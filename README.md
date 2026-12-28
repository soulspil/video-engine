# Tech Video Engine

基于 **Remotion (React + TypeScript) + FFmpeg + Python** 的竖屏科技短视频与多平台图文自动化生产、质检与分发引擎。

## 核心模块

- **视频合成与视觉渲染**：`src/`（Remotion 4、Tailwind CSS v4、Lottie、Lucide）、`render_intro.py`、`render_infographic.py`、`render_xhs_cards.py`、`preview_keyframes.py`
- **配音与音频管线**：`audio_engine.py`、`mlx_tts_worker.py`、`tts_probe.py`、`bgm_search.py`、`lexicons/`
- **剧本与成片质检**：`script_lint.py`、`storyboard_lint.py`、`topic_dedup.py`、`qc_check.sh`
- **Colab Pro 离线素材工厂**：`scripts/` 下的 `scan_static_bank_gaps.py`、`colab_refresh_assets.py`、`colab_batch_assets.py`、`colab_remote_worker.py`（基于 `FLUX.1-schnell` 生图与 `Wan2.1-T2V-1.3B` 生成 B-roll）、`upscale_image_bank.py`
- **多平台视频与图文分发**：
  - X 直发（图文 Articles / 视频分片上传）：`x-publish/`（`python3 -m x_publish`）
  - 视频上传：`upload_douyin.py`、`upload_bilibili.py`、`upload_baijiahao.py`、`upload_youtube.py`、`publish_xiaohongshu_video.py`（上传视频并暂存小红书草稿，不自动发布）
  - 图文 / 动态 / 社区帖：`publish_article_all.py`、`publish_toutiao.py`、`toutiao_finalize.py`、`publish_douyin_article.py`、`publish_baijiahao_article.py`、`publish_xiaohongshu_article.py`（渲染 3:4 卡片并暂存小红书草稿，不自动发布）、`publish_youtube_post.py`、`upload_bilibili_article.py`、`upload_bilibili_dynamic.py`、`export_article_html.py`

## 目录结构

```text
video-engine/
├── src/                      # Remotion 视频组件、主题与合成入口
├── scripts/                  # Colab 离线素材生成、缺口扫描、Manim 与超分脚本
├── tests/                    # 单元与流程测试
├── lexicons/                 # 发音词典 / 术语配置
├── automations/              # 自动化发布提示词与草稿模板
├── bin/                      # 本地可执行包装脚本（大体积二进制已忽略）
├── audio_engine.py           # 配音、字幕对齐与混音引擎
├── script_lint.py            # 口播稿规则校验
├── storyboard_lint.py        # 分镜与素材匹配校验
├── qc_check.sh               # 成片质量检查脚本
├── x-publish/                # X Articles / 视频直发 CLI（原 buffer-publish）
├── upload_*.py               # 各平台视频/专栏/动态上传脚本
├── publish_*.py              # 各平台图文/社区帖发布脚本
└── package.json              # Remotion 与前端依赖
```

> 注：`.env`、`social-auto-upload/`、`public/`、`.venv/`、`.venv-mlx/`、`node_modules/`、`bin/realesrgan/`、`.tts_cache/` 均已配置在 `.gitignore` 中，不随本仓库提交。

## 环境准备

### 1. 前端与 Remotion

```bash
npm install
npm run typecheck
```

### 2. Python 与系统依赖

- Python 3.12+（本地虚拟环境 `.venv`，Apple Silicon MLX TTS 使用 `.venv-mlx`）
- `ffmpeg` / `ffprobe`

### 3. 第三方发布依赖（`social-auto-upload`）

多平台浏览器自动化上传依赖独立的 [`dreammis/social-auto-upload`](https://github.com/dreammis/social-auto-upload) 仓库，请单独克隆到本项目根目录并完成其 `.venv` 与各平台账号 Cookie 登录：

```bash
git clone https://github.com/dreammis/social-auto-upload.git
```

### 4. 环境变量（`.env`）

在项目根目录创建 `.env`（不会提交到 Git）：

```env
# 用于 Colab 离线素材工厂拉取 Hugging Face 门控模型（如 black-forest-labs/FLUX.1-schnell）
HF_TOKEN=hf_xxxxxxxxxxxxxxxxxxxxxxxxx
```

## 常用命令

```bash
# 启动 Remotion Studio 预览
npm run remotion:studio

# 渲染视频
npm run remotion:render

# 预览 Colab 素材补库计划（不启动 GPU）
.venv/bin/python3 scripts/colab_refresh_assets.py --dry-run

# 执行 Colab 离线素材补库（支持 L4 遇到 503 自动重试与回退至 A100）
.venv/bin/python3 scripts/colab_refresh_assets.py --skip-scan
```
