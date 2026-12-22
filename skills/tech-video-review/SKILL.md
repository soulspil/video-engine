---
name: tech-video-review
description: Two-stage video QC reviewer skill for short vertical tech videos. Stage 5A (visual-qa-reviewer, Gemini 4 Neon High or fallback Neon Medium / Helium High) performs single-shot multi-image inspection of preview/manifest.json + all PNG keyframes before full render and returns structured PASS/FAIL JSON by sceneId. Stage 5B (stateless video-reviewer, Gemini 4 Helium High; 600s timer logs duration without interrupting if still working, fallback to stateless Helium Medium only on high error/stall/tight pool) verifies final MP4 via FFmpeg/ffprobe, qc_check.sh (supporting storyboard-{HHMM}.json / voice_meta.json, 0~0.5s cold-open zero dead-air >= -22 dB, Zone 2 main-stage freezedetect d=2.0, 360x640 contact_sheet.jpg, and scene_summary.txt), representative frame_*.jpg, -14 LUFS loudness, AI/polyphone audio listening, external en.srt (UTF-8 no BOM), elastic 30-55s / <=60s (150-240 chars, <=290 deep-mechanism flex, 4.2-5.8 chars/s), and <=2.0s anti-static multi-beat checks.
---

# 短视频成品双段质检审核员工作流 (Two-Stage Video QC Review Skill)

本 Skill 定义短视频 **Stage 5A（渲染前静帧快审）** 与 **Stage 5B（成片交付终审）** 双段独立验收标准与自动化质检手段，在严控画质与音画品质的同时贯彻全局省额度路由。

---

## 一、 双段角色模型路由与省额度硬开关

| 质检阶段 | 角色名 | 主力显式 Model ID | 降级与会话隔离硬开关 |
| :--- | :--- | :--- | :--- |
| **Stage 5A（渲染前静帧快审）** | `visual-qa-reviewer` | `gemini-4-neon-high` | • **硬开关 4（合并池降级）**：Gemini 合并池水位紧张或 Neon 限流报错时，降级 `gemini-4-neon-medium` 或 `gemini-4-helium-high`<br>• **硬开关 3（强制单次多图合审）**：严禁按幕循环单张调用，必须把 `preview/manifest.json` + 全部 PNG 放进**同一轮请求**一次性合审<br>• **硬开关 2（熔断上限）**：`FAIL` 按 `sceneId` 局部打回 Stage 4B 最多 **2 次**，超限停机交人工 |
| **Stage 5B（成片交付终审）** | `video-reviewer` | `gemini-4-helium-high` | • **硬开关 4（耗时记录与合并池降级）**：第一道异构视觉审美已由 5A（`neon-high`）把关，5B 主打命令行检测 + 听音 + 时序总览；**600 秒计时器到点仅记录实际耗时、不中断正常 `working` 中的审片（仅在 `high` 明确报错/确认停滞或合并池水位紧张时，降级独立无状态 `gemini-4-helium-medium`）**<br>• **硬开关 6（强制无状态隔离）**：必须**新开完全独立的干净会话（严禁复用或 `fork` Stage 4B `video-producer`）**，传成片 MP4（仅 CLI）、`master_audio.mp3`、`qc_frames-{HHMM}/scene_summary.txt`（避免首轮盲读上千行完整 `storyboard` JSON）、`360×640` 拼图 `contact_sheet.jpg`、`intro_02s.jpg` 与 2~3 张代表性原尺寸 `frame_*.jpg`，消除自审盲区并防漏审小字 |

---

## 二、 Stage 5A：渲染前静帧快审 (`visual-qa-reviewer`)

**触发时机**：Stage 4B 完成 `preview_keyframes.py` 静帧抽样后、执行完整 `remotion render` **之前**。

### 1. 输入与“单次多图合审”硬约束（硬开关 3）
- **输入包**：一次性提供 `preview/manifest.json`、`preview/` 目录下全部关键帧 PNG 截图（涵盖 `0.2s` 片头、每幕中点与关键 Beat 帧）以及 `storyboard-{HHMM}.json`。
- **单次请求铁律**：必须用 `read_file` 在**同一轮推理**内批量看完全部 PNG 截图并一次性输出全片合审 JSON；**严禁拆成每张图单独调一次模型**。

### 2. 6 条视觉红线逐项核查（竖屏三段式满屏布局 + 纯中文重点字幕）
1. **零延迟首屏钩子与标题对比度**：
   - 默认零延迟冷启动（`videoConfig.introMs = 0`）：`0.2s` 帧即为第 1 幕 `HookImpact` 全屏视觉钩子画面，**优先挂载高冲击 `image_bank` 全屏底图**（`scrimOpacity=0.24`），开场 Hook 窗口自动隐藏顶部 `Zone1Header`（消除三重文字复读）与 `ChapterProgressBar`；仅当显式配置 `introMs > 0` 与 `introBgVideo` 时才核查动态片头过渡。
2. **竖屏三段式满屏布局与 90%~94% 中轴安全区（消灭上下 45% 黑边死区）**：
   - 全片视觉容器以 `1080×1920` 中轴线 `540px` 居中，**Zone 2 中部核心舞台占满 `90%~94%` 屏宽（`992px`）**，全片背景叠加微弱网格纹理 + 缓慢呼吸径向渐变光晕（禁止纯色死黑）；严禁主卡片严重偏左或只放孤立 3 行灰卡导致上下大块黑边死区。
3. **Zone 1 顶部标题区（`5%–21%`）、默认隐藏章节条与底部 15% 净空**：
   - **默认不开启顶部 `ChapterProgressBar`**（仅当显式 `showChapterBar: true` 时出现）；正文幕（非开场 Hook 窗）展示 **Zone 1 大号粗体主标题（`64–80px` 高对比白/黄）+ 章节标签胶囊**（切幕不遮挡 Zone 2）；同时底部 `15%`（`288px`）保持完全净空，不压抖音/TikTok 交互控件。
4. **一屏一焦点、11 模板高密度组件与多 Beat 推进**：
   - 画面独立文字精简（`onScreenText <= 14` 单元），菜单路径/IP/快捷键等长串操作参数已转入画面 HUD 展示，**工具名与对应步骤动作须一一清晰对应，无双工具堆叠歧义**，**开场终端/痛点卡片内部警示文案优先使用通俗中文**（降低前 3 秒阅读门槛，禁堆砌长串英文日志），绝不把口播长句复制进画面，无口播未提及的冗余标准编号（如 `IEEE 1789`）或底部重复结论条；*（注：若 AI 方向视频通过 `ChatDemo.userPrompt` / `ActionCard.promptText` 展示“只画不读”提示词，核查字迹清晰、未截断且严格位于 `540px` 安全区与 `bottomOffset >= 288px` 字幕区上方。）*
   - **高密度组件与模板轮换**：全片须包含 **`>= 2` 个非列表类高密度组件**（`HeroMetric` / `EvidenceCard` / `TerminalLog` / `DiagramFlow` / `DataTrendChart`），任意相邻两幕不得复用同模板；**严禁在片尾硬塞固定 6 秒 `ActionCard` 慢收尾**；
   - **动态数值一致性 & 列表高亮不抢跑**：凡动态数值动画组件（如 `HeroMetric` / `CompareSplit` 占空比），同屏说明文字与底部胶囊必须绑定同一动态变量，**严禁静态副文案写死冲突百分比**；列表组件须按口播先后逐行高亮（`highlightSequence`）；
   - **具象视觉隐喻禁偷懒**：当口播描述具体可见的物理现象（如“滚动黑条纹”、“偏色”、“噪点”）时，**严禁仅用两条抽象进度条敷衍替代**，必须渲染对应的具象对比模拟视觉效果；
   - 展示文档/网页证据走 `EvidenceCard` / `DocZoomFocus`（3D 倾斜/荧光笔动态划重点），**严禁把纯白底整页网页缩成小邮票**；第 1 幕 `HookImpact` 及中段 `VisualMetaphor`/`HeroMetric`/`DiagramFlow` 允许选用 `static_bank` 的 `broll_video`、去背景 `icon_3d` 与竖屏 `image_bank/*.png`（配 Ken Burns 缓动防静帧、禁同片重复），**严禁把亮白 `.jpg/.jpeg` 写实摄影图硬拼进暗黑 UI**；
   - **防静态 <= 2.0 秒**：同一幕多个 Beat 关键帧与微推镜头必须看出视觉变化推进；画面无网址/地址栏/乱码水印，不伪造新闻截图或真人肖像。
5. **Zone 3 纯中文重点字幕（`76%–85%`）与高亮动效**：
   - 底边抬高在 **`bottomOffset = 310px`**（`>= 288px`，严守底部 `15%` 净空）水平居中；
   - **仅渲染纯中文硬字幕**（单行 `<= 14` 字，`54~60px Bold` 粗体纯白 + 深色描边/半透明深色胶囊，**禁在画面渲染英文翻译行**，已剥离句尾 `, . : ; ， 。 ； ： 、`，仅保留 `?` / `!`）；每句 `highlights` 仅 `0~2` 个精确子串（支持 `pop_yellow` `#FFD60A` 弹性放大与 `pill_red`/`pill_accent` 扫色块），`display: inline-block` 防相邻字挤压抖动、无换行截断、无半透明叠字脏帧。
6. **画面纯净度铁律**：
   - **严禁底部进度条（进度条仅允许在 Zone 1 顶部轻量呈现）**，**严禁右下角叠加“实拍图：… / 来源：…”角标文字**，不放多余品牌 logo 装饰，无黑边拉伸穿帮。

### 3. 规范 JSON 输出与局部打回/熔断（硬开关 2）
审核员必须输出如下格式的结构化 JSON（严禁输出含糊评语）：
```json
{
  "stage": "5A",
  "verdict": "PASS | FAIL",
  "checks": {
    "intro_template": "PASS | FAIL",
    "three_zone_full_layout": "PASS | FAIL",
    "high_density_and_beats": "PASS | FAIL",
    "single_focus_and_assets": "PASS | FAIL",
    "zh_keyword_subtitle": "PASS | FAIL",
    "screen_purity": "PASS | FAIL"
  },
  "failedScenes": [
    {
      "sceneId": "scene_03",
      "reason": "具体问题描述（如：白色网页未暗化推镜 / 文字超出居中安全区）",
      "fixInstruction": "仅针对该幕的具体修复指令"
    }
  ],
  "summary": "简明合审结论"
}
```
- **`PASS`**：正式放行 Stage 4B 执行完整 `remotion render` 输出成片 MP4。
- **`FAIL`**：仅将 `failedScenes` 列表中的 `sceneId` 与 `fixInstruction` 打回 Stage 4B 局部修改，修改后仅重抽关键帧并复审；**最多打回 2 次**，超过 2 次仍 `FAIL` 立即熔断停机并输出完整报错交人工介入。

---

## 三、 Stage 5B：成片交付终审 (`video-reviewer` · 无状态 `gemini-4-helium-high`)

**触发时机**：Stage 5A `PASS` 且 Stage 4B 完成完整 `remotion render` 与 `qc_check.sh` 之后。

### 1. 强制无状态隔离与防漏审 3 项补强（硬开关 6）
- 主控必须**新开完全独立、不继承 Stage 4B `video-producer` 任何上下文的干净会话（严禁复用或 `fork` `video-producer`）**，通过 `swarm(action="add", name="video-reviewer", model="gemini-4-helium-high", ...)` 显式锁定 `gemini-4-helium-high` 执行终审（第一道跨家族视觉把关已由 Stage 5A `gemini-4-neon-high` 完成；**600 秒计时器到点仅记录实际耗时与状态、不中断仍在 `working` 的实例，仅当 `high` 明确报错/确认停滞或合并池水位紧张时才降级独立无状态 `gemini-4-helium-medium`**）；
- **仅传入（防长 JSON/源码拖垮推理，同时堵住小字/音画对齐盲区）**：
  - 成片 `video-{HHMM}.mp4`（仅供 `ffprobe`/`ffmpeg` 与 `qc_check.sh` 命令行检测，**严禁对 `.mp4` 调用 `read_file`，亦严禁读取 `qc_check.sh` 或 `.tsx` 源码**）；
  - 轻量混音轨 `audio-{HHMM}/master_audio.mp3`（供 `read_file` 试听）；
  - **`qc_frames-{HHMM}/scene_summary.txt`**（由 `qc_check.sh` 自动生成的 15~25 行幕次时间摘要，替代首轮盲读上千行完整 `storyboard-{HHMM}.json`；仅当某幕异常需查 props 细节时再按行号局部读取 `storyboard-{HHMM}.json`）；
  - **`qc_frames-{HHMM}/`**：必读 `contact_sheet.jpg`（`360×640`/格高清拼图）、`intro_02s.jpg`，**并抽看 2~3 张覆盖前/中/后段的原尺寸 `frame_*.jpg`**（尤其 4B 改过 `.tsx` 源码或拼图疑似有小字模糊/截断/叠字时必看原图）；
  - `qc_check.sh` 报告与 `video-{HHMM}.md` 发布清单。
- **严禁对 `.mp4` 调用 `read_file`（防流超时红线）**：`video-{HHMM}.mp4` 通常超过 10 MB，直接 `read_file` 极易触发上游 API `stream idle timeout (10m0s)` 卡死！画面一律审阅 `qc_frames/` 抽帧图片，音轨一律读取轻量 `.mp3` 试听。

### 2. 借鉴 GitHub 开源质检体系与自动化命令清单
复用 `rendiffdev/rendiff-probe`、`FarisHijazi/deblack`、`hasanhalacli/video-silence-detection` 质检思路，逐项执行并核验：

1. **基础规格与时长核验（`ffprobe`）**：
   ```bash
   ffprobe -v error -show_format -show_streams -of json <video_path>
   ```
   - 必须同时存在 H.264（`libx264`）视频流与 AAC 音频流；竖屏 `1080x1920`（9:16），帧率 `>= 24fps`；
   - **弹性时长 30–55 秒（轻技巧 30–42s、深度机制 42–55s），总时长硬上限 `<= 60.0 秒`**（严禁为凑短砍核心事实）。
2. **黑屏与 Zone 2 主舞台防静止 `<= 2.0s` 检测（`ffmpeg`，已内置于 `qc_check.sh`）**：
   ```bash
   ffmpeg -i <video_path> -vf "blackdetect=d=1.0:pix_th=0.1,freezedetect=n=-60dB:d=2.0" -f null -
   ffmpeg -i <video_path> -vf "crop=1080:1018:0:422,freezedetect=n=-55dB:d=2.0" -f null -
   ```
   - 除必要片尾转场外，正片不得出现 `>= 1.0s` 的非预期黑屏或 Zone 2 主舞台（`crop=1080:1018:0:422`，排除顶部 Zone 1 与底部 Zone 3 字幕区干扰）**`>= 2.0s` 的静止无变化死图**（任意时刻画面静态无变化时长严格 **`<= 2.0s`**）。
3. **音频静音与响度检测（`ffmpeg` / `loudnorm`）**：
   ```bash
   ffmpeg -i <video_path> -af "silencedetect=noise=-35dB:d=1.5,volumedetect" -f null -
   ```
   - 人声响度严格标准化在 **`-14 LUFS ± 1`**（`-15.0 ~ -13.0 LUFS`），正片期间不得出现 `>= 1.5s` 异常无声断层及词组内 **`> 300ms` 异常停顿**（幕间气口保留 `250~350ms`、片段首尾启用 `15ms afade` 消除爆音）。
4. **一键质检脚本（支持 `storyboard-{HHMM}.json` / `voice_meta.json` + `360×640` `contact_sheet.jpg` + `scene_summary.txt`）**：
   ```bash
   /Users/caozhaorui/workspace/medias/video-engine/qc_check.sh <video_path> [qc_frames_dir] [storyboard_or_voice_meta_json]
   ```
   - 自动抽取 `intro_02s.jpg`（0.2s）、每 5 秒原尺寸 `frame_*.jpg`、**`360×640`/格高清 `contact_sheet.jpg`**、**Zone 2 主舞台裁剪 `freezedetect(d=2.0)`** 及 **`scene_summary.txt`**；
   - 核验 **0~0.5s 冷启动零死寂（`mean_volume >= -22.0 dB`）**、**动态范围 `LRA >= 4.0 LU` 与视觉硬切 `scene_cuts >= 6` 次**（`QC_STRICT_PACING=1` 启硬阻断）、元数据中的净字数（`150~240` 弹性目标，`240~290` 深度机制弹性余量且严禁注水，`<= 290` 硬上限）、净语速 `chars_per_sec`（总含留白 **`4.2~5.8`**，`<= 6.2` 硬上限）、幕间 **`>= 250ms`（`250~350ms` 气口）**、`>=2` 个非列表高密度组件、`-14 LUFS ± 1` 人声响度、`bgm_ducking`（`-20 ~ -28 dB` / `sidechaincompress`）、内部最大异常间隙 `<= 300ms` 与 **`en.srt`**（UTF-8 无 BOM + 标准英文逗号 `,` 毫秒时间轴）；
   - 审核员必须用 `read_file` 查看 **`contact_sheet.jpg`**、**`intro_02s.jpg`**、**2~3 张代表性原尺寸 `frame_*.jpg`** 与 **`scene_summary.txt`** 核对全片视觉连贯性与纯中文重点字幕清晰度；有条件时可跑本地 `stable-ts`/Whisper 回核吞字与错读。

### 3. 成片终审一票否决核验清单
1. **弹性时长、有效字数、4.2~5.8 字/秒节奏与禁注水**：
   - 遵循**事实完整度 > 视频时长**：采用弹性时长 **30–55 秒**（轻技巧 30–42s、深度机制 42–55s，硬上限 `<= 60.0s`），去标点有效字数 **150–240 字**（深度机制弹性余量 `<= 290` 字）；严禁为了凑短而砍核心事实，只砍废话、0.5s 开头静音和拖沓收尾（存在明显注水或 `> 290` 字 / `> 60.0s` 一律 `REJECT`）；含留白参考语速 **`4.2~5.8 字/秒`**；幕间 `0.25~0.35s`（默认 `300ms`）气口节奏紧凑自然。
2. **三音色 `--ref-audio` 轮换、原生语速（禁 `--mlx-atempo 0.88`）、整幕 TTS 与外挂 `en.srt`**：
   - 确认按选题传入对应 `--ref-audio`（默认 `ref.wav`、隐私/避坑/强反差 `ref_punchy.wav`、硬件/硬核长拆解 `ref_steady.wav`），且未使用旧的 `--mlx-atempo 0.88`；确认 0~0.5s 冷启动无静音（`>= -22.0 dB`）；
   - **严禁按短字幕逐条合成 TTS**：必须按完整分镜幕一次性合成（优先 `mlx_clone`，不可用时降级 `edge-tts` `rate="+18%"`），再按**「先 `silero-vad` 静音压缩 + `15ms afade` + `-14 LUFS` `loudnorm` → 后 `stable-ts` 字级强制对齐（含 Whisper 低置信度自动高步数重试）」**顺序执行；确认无词组间 `> 300ms` 异常停顿；
   - **严禁直接对 `.mp4` 成片调用 `read_file`**：多音字发现与标注主责在 Stage 2（写手 + `script_lint.py`）与 Stage 3（`content-reviewer`），Stage 5B 试听轻量音轨（`audio-{HHMM}/master_audio.mp3`）作最终兜底核查：**确认 `AI` 原生标准读出 `/eɪˈaɪ/`（严禁替换为 `诶爱`/`爱诶`）**，核对已标 `{原字|拼音}` 处及明显怪读无误，**检查“一秒/千分之一秒/1/1000秒”等数量词+单位、单字母+汉字（如 `C盘`/`D盘`）、副词+介词（如 `全往`/`都往`）及专有名词/动宾短语（结合 `qc_check.sh` 中的 `whisper_qa_warnings` 与 `phrase_warnings`）连贯读出无词中劈断、跨句粘连或接缝爆音（凡试听发现上述拆词/明显顿挫一律判 `FAIL` 阻断并要求单幕改写/重合成，严禁仅写备注放行）**，**确认末尾留有 `>= 350ms` 尾音缓冲且干脆收尾（无 6 秒 `ActionCard` 慢收尾）**，且画面仅渲染纯中文硬字幕（同时外挂 **`en.srt`** UTF-8 无 BOM + 英文逗号 `,` 毫秒格式已落盘与音轨同步）。
3. **9 首科技感 CC0 BGM 关键词路由、Sidechain Ducking 与点睛 Micro-SFX**：
   - BGM 来自 `/Users/caozhaorui/workspace/medias/templates/bgm_choices/` **9 首 CC0 曲目**（`01`~`09` 号，含 `03`~`09` 快节奏科技感曲库，由 `audio_engine.py` 按 `audioConfig.bgmStyle` 关键词自动匹配且错开上期，**严禁已停用的 `04_Upbeat_Marimba_Pop.mp3`**）；压低至 **`-20 ~ -28 dB` + `sidechaincompress` 闪避**，留白平滑回升；保留关键节点精简微音效（4s 冷却防泛滥）卡点精准无脱节。
4. **`<= 2.0 秒` 防静态多节拍验收、首屏底图与默认隐藏章节条**：
   - 结合 `qc_frames-{HHMM}/scene_summary.txt` 与 `contact_sheet.jpg` / 关键帧截图，确认**任意画面静态无变化时长严格 `<= 2.0 秒`**（`> 2.0 秒` 或 `> 9 字` 幕均含 `≥ 2` 个阶段性 Beat 动效 + 微推镜头），**全片含 `>= 2` 个非列表高密度组件**（`HeroMetric` / `EvidenceCard` / `TerminalLog` / `DiagramFlow` / `DataTrendChart`），相邻幕 `visualTemplate` 无连续重复，第 1 幕 `HookImpact` 优先挂载 `image_bank` 全屏底图，默认未开启顶部 `ChapterProgressBar`，使用 `@remotion/transitions` `slide`/`wipe` 干脆切幕，且满足三段式布局 + 底部 15% 净空。
5. **口播规范、参数入 HUD/置顶评论、科普常识与交付物齐全**：
   - **长串参数入 HUD 与干脆结尾**：确认菜单路径/IP/快捷键等长串操作参数已尽量转入画面 HUD / `video-{HHMM}.md` 置顶评论而非口播报菜名；确认无结尾固定 6 秒 `ActionCard` 慢收尾；动态动画同屏百分比上下一致无打架；无口播未提的冗余标准号；具象物理现象无“仅用抽象进度条敷衍”；
   - **科普事实与多平台标注兜底**：终审抽查无违背生理/物理常识表述，涉及系统设置时口播与画面均已区分平台（如苹果 vs 安卓）；
   - 无禁用前 2 秒“……？多半没坏/多半不行”泄底句式、无生硬“XX官方文档写了 / 翻开底层文档就知道”转场；AI 稿泛化不乱点名实名大模型；
   - **AI 方向涉提示词“只画不读”核验**：若本期 AI 方向视频涉及提示词，核查 `qc_frames/` 中已清晰展示对应提示词画面，且 `master_audio.mp3` 与字幕中**未逐字朗读该提示词、未将其计入口播字数**；
   - 确认多平台发布清单 **`video-{HHMM}.md`** 与外挂字幕 **`en.srt`** 已同步归档（含主标题 + 备选标题含小红书 ≤20 字版、分平台标签数量限制如抖音 ≤5/快手 ≤4、简介与来源、**本期选用 BGM 曲目记录**、勾选「AI 生成」声明提醒、禁“独家/首发”提醒）。

### 4. 终审裁决与熔断机制
- **`REJECT`（打回返工）**：列出具体时间点、总览图/关键帧位置、音频/语速/响度/`AI` 读音问题、`>2.0s` 静态幕编号或 `en.srt` / 元数据违规项，退回给 Stage 4B `video-producer` 修正后重跑质检与复审；**返工最多 2 轮**，同一问题连续失败 2 次或 2 轮复核仍不通过，立刻停止硬磨并按 `Blocked`（试了什么 / 卡在哪 / 建议换题或交人工接手）上报。
- **`PASS`（终审放行）**：输出完整终审报告摘要（时长、分辨率、净字数与净语速、`-14 LUFS` 响度与气口、`AI`/多音字试听确认、BGM `-27 LUFS` 与闪避、Micro-SFX、`<=2.0s` 多 Beat 与高密度组件确认、Zone 3 纯中文重点字幕与外挂 `en.srt` 核对、`video-{HHMM}.md` 确认），正式放行进入 Stage 6 多平台并行发布。
