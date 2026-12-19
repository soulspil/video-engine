---
name: publish-tech-video
description: End-to-end daily short-video creation workflow (09:45 morning tech & 19:00 evening AI schedule). Coordinates Stage 1-7 with explicit model routing and 6 quota-saving hard switches: Medium research, High script + script_lint (<=14 chars/line, 150-240 chars elastic 30-55s / <=290 chars <=60s cap, mid-roll re-hook & farewell cliche check) + stateless Opus (or Carbon High after both weekly & 5h Claude quotas exhaust) content review, Neon High storyboard-director + storyboard_lint.py (zero-latency introMs=0, HookImpact image_bank full-bleed backdrop, ChapterProgressBar hidden by default, 4 themePreset presets w/ cyber_real Tech default, 11-template registry incl. DataTrendChart, >=2 high-density non-list components, 3-zone vertical layout), stateless Helium High 4A-Review storyboard semantic gate, slim Helium High video-producer + audio_engine.py (--ref-audio 3-voice rotation, default atempo=1.00, 9-track CC0 BGM keyword routing, whole-scene TTS -> silero-vad + 15ms afade + -14 LUFS loudnorm -> stable-ts alignment + Whisper low-confidence retry + en.srt export) + Zone 3 pure-Chinese keyword emphasis subtitles, preview_keyframes.py single-shot multi-image Neon High 5A QA, stateless Helium High 5B final MP4 QC (600s timer logs duration without interrupting if still working; fallback to stateless Helium Medium only on high error/stall/tight pool), optional 3:4 XHS video cover (render_xhs_cards.py --storyboard), parallel multi-platform publishing, and whitelist cleanup keeping video-{HHMM}.mp4, en.srt, and video-{HHMM}.md.
---

# 大众科技短视频自动化制作工作流 (Publish Tech Video Workflow)

本 Skill 负责每日两次定时（**上午 `09:45` 科技方向 `0945` 场次** + **晚上 `19:00` AI 方向 `1900` 场次**）产出可直接发布的竖屏科技科普口播短视频，严格串联 **Stage 1（选题调研）➔ Stage 2（写口播稿）➔ Stage 3（无状态审稿）➔ Stage 4A（分镜导演）➔ Stage 4A-Review（无状态分镜语义复审）➔ Stage 4B（瘦身工程制作）➔ Stage 5A（渲染前静帧快审）➔ Stage 5B（成片无状态终审）➔ Stage 6（多平台并行发布）➔ Stage 7（收尾清理）** 全流程。

---

## 一、 核心模型路由与 6 条省额度硬开关

### 1. 精确模型 ID 路由表（严禁留空走默认）

每次唤醒任何角色（`swarm` 或 `sidecar`）必须显式传入下表对应的精确 `Model ID`，严禁省略参数走默认模型：

| 阶段节点 | 负责角色 | 主力显式 Model ID | 额度水位/失败时降级与升级路由 |
| :--- | :--- | :--- | :--- |
| **Swarm 主控调度** | Coordinator / Sidecar `--model` | `gemini-4-helium-medium` | 无 |
| **Stage 1（选题调研）** | `topic-researcher` (`tech-topic-research`) | `gemini-4-helium-medium` | 无 |
| **Stage 2（写口播稿）** | `script-writer` | `gemini-4-helium-high` | 5h 额度紧张时降 `gemini-4-helium-medium` |
| **Stage 3（审口播稿）** | 无状态 `content-reviewer` | `claude-opus-5-5-high` *(全链路唯一占用 Claude 池节点)* | 仅当确认 Claude **周额度与 5 小时额度均已用尽**后切换 **`gemini-4-carbon-high`**（Gemini 合并池高水位紧张时降 `gemini-4-carbon-medium` / 无状态 `gemini-4-helium-high`） |
| **Stage 4A（分镜导演）** | `storyboard-director` | `gemini-4-neon-high` | 合并池水位紧张或 Neon 限流报错时降级 `gemini-4-neon-medium` 或 `gemini-4-helium-medium` |
| **Stage 4A-Review（分镜语义复审）** | 无状态 `storyboard-reviewer` | `gemini-4-helium-high` | 仅在 `storyboard_lint.py` PASS 后触发；合并池水位紧张或高档限流时降 `gemini-4-helium-medium`，最多返工 2 轮 |
| **Stage 4B（工程制作）** | 瘦身 `video-producer` | `gemini-4-helium-high` | • 模板稳定后常规填参或合并池水位紧张时降档 `gemini-4-helium-medium`<br>• **严禁路由至 Claude**<br>• 同一编译/构图问题连续 2 次失败时临时升级调用 1 次 `gemini-4-argon-high` 救场 |
| **Stage 5A（静帧快审）** | `visual-qa-reviewer` | `gemini-4-neon-high` | 合并池水位紧张或 Neon 限流报错时降级 `gemini-4-neon-medium` 或 `gemini-4-helium-high` |
| **Stage 5B（成片终审）** | 独立无状态 `video-reviewer` | `gemini-4-helium-high` | 5A 已由 `neon-high` 异构把关；**600 秒计时器仅记录实际耗时不中断（仍在 `working` 时等其审完），仅 `high` 明确报错/确认停滞或合并池水位紧张时降级独立无状态 `gemini-4-helium-medium`** |
| **Stage 6（多平台发布）** | `video-publisher` | `gemini-4-helium-medium` | 无 |

### 2. 必须严格执行的 6 条省额度硬开关

1. **Stage 4B 分级降档与救场兜底**：日常默认 `gemini-4-helium-high`；11 大标准模板稳定后常规纯填参期数或 5h 池紧张时可降为 `gemini-4-helium-medium`；**严禁调 Claude**；连续 2 次编译或 5A 构图修复失败才临时升级 1 次 `gemini-4-argon-high` 救场。
2. **自愈循环熔断上限**：Stage 4A `storyboard_lint.py` 自动修正最多 **3 次**；Stage 5A 静帧快审打回 Stage 4B 局部修复最多 **2 次**；超限立即停机并输出详细报错交人工介入，严禁死循环烧额度。
3. **Stage 5A 强制“单次多图合审”**：严禁循环单张调用！必须把 `preview/manifest.json` 与 `preview/` 下全部 PNG 截图打包放进**同一轮请求**里一次性全片合审输出 JSON，把 Argon High 消耗压到每期最多 1 次。
4. **额度耗尽与合并池备胎路由**：主控开场前先调 `swarm(action="models")` 检查 `quota_remaining`：
   - **Claude 池（Stage 3 专用）**：仅当确认 Claude **周额度与 5 小时额度均已用尽**后，才允许将 Stage 3 切换至 `gemini-4-carbon-high`（若合并池高水位紧张再降 `gemini-4-carbon-medium` / 独立无状态 `gemini-4-helium-high`）；
   - **Gemini 合并池（全系 Gemini 共享同一额度池）**：不再假定跨系列 `high` 拥有独立额度——当合并池水位紧张或高档限流报错时，Stage 4A `gemini-4-neon-high` 降 `gemini-4-neon-medium` 或 `gemini-4-helium-medium`，Stage 4A-Review `gemini-4-helium-high` 降 `gemini-4-helium-medium`，Stage 4B `gemini-4-helium-high` 降 `gemini-4-helium-medium`，Stage 5A `gemini-4-neon-high` 降 `gemini-4-neon-medium`（或 `gemini-4-helium-high`），Stage 5B `gemini-4-helium-high` **仅在 `high` 明确报错、确认停滞或合并池紧张时降级独立无状态 `gemini-4-helium-medium`（600s 计时器到点只记录实际耗时，不中断正常 `working` 中的审片）**。
5. **Stage 3 无状态极简投喂**：仅在 `script_lint.py` 返回 `PASS`（退出码 `0`）后才启动 `content-reviewer`；新开干净单轮上下文（禁止 `fork`），仅投喂《选题立项卡》核心核验行与 `script-{HHMM}.md` 定稿，严禁携带 Stage 1 搜索历史或 Stage 2 废稿记录。
6. **Stage 5B 强制无状态隔离与轻量防漏审**：Stage 5B 启动 `video-reviewer`（`gemini-4-helium-high`）时必须**新开完全独立的干净会话（严禁复用或 `fork` `video-producer`）**，传成片 MP4（仅 CLI）、`master_audio.mp3`、`qc_frames-{HHMM}/scene_summary.txt`（替代首轮盲读上千行完整 `storyboard` JSON）、`360×640`/格 `contact_sheet.jpg`、`intro_02s.jpg` 与 2~3 张代表性原尺寸 `frame_*.jpg`，既省上下文又堵住小字、音画对齐与主舞台静止盲区。

> **Swarm 按段投喂铁律（禁主控与各角色全文盲读本 Skill）**：本 `SKILL.md` 超过 33 KB。**主控（Coordinator）开局应优先读取轻量化 [coordinator-cheat-sheet.md](file:///Users/caozhaorui/.gemini/config/skills/publish-tech-video/references/coordinator-cheat-sheet.md)（~1.8 KB）按图索骥**，且全程严禁主控自己盲读 `topic/script/video.md` 全文或代改稿代跑 lint；通过 `swarm` 唤醒各阶段 Worker 时，必须在 `brief` 中直接给出本阶段关键约束或仅指定本阶段行号区间，**严禁让任何角色开局无行号全文重读整份 `publish-tech-video/SKILL.md`**。
>
> **流程与定时任务联动同步铁律**：凡修改本 Skill（或共享 `tech-*` 子 Skill）的模型路由、看门狗、脚本约束或阶段职责，必须顺手检查并同步更新 [coordinator-cheat-sheet.md](file:///Users/caozhaorui/.gemini/config/skills/publish-tech-video/references/coordinator-cheat-sheet.md)、`/Users/caozhaorui/workspace/medias/.agents/agents/media-video-*.md` 以及定时任务 `/Users/caozhaorui/.gemini/config/sidecars/daily-tech-ai-video{,-morning}/sidecar.json`，避免次日定时任务跑回旧提示词。

---

## 二、 标准执行流水线 (Execution Pipeline)

### Stage 1: 共享选题调研 (`topic-researcher` · `gemini-4-helium-medium`)
- **调度方式**：主控先调用 `swarm(action="models")` 检查各模型 `quota_remaining`，再通过 `swarm(action="add", name="topic-researcher", model="gemini-4-helium-medium", ...)` 启动选题调研。
- 激活并严格遵循 [tech-topic-research](file:///Users/caozhaorui/.gemini/config/skills/tech-topic-research/SKILL.md) Skill，产出当天《选题立项卡》并落盘为 `topic-{HHMM}.md`（检查近 3 天同场次 `video-{HHMM}.md` 的 `下期埋钩待填`——刻意错开次日连播同款，优先在 **2～3 天内**承接未填钩子；完成**近 30 天 `video/` 与 `article/` 双库全量交叉去重**含当日各场次，符合七大标准及“AI选题从需求出发”要求，并**强制附带固定格式《热度证据》行**，无此行不送审）。
- **去重硬门禁**：落盘 `topic-{HHMM}.md` 后，**必须运行** `topic_dedup.py --topic <topic-{HHMM}.md>`，仅当退出码为 `0`（`PASS`）时才允许进入 Stage 2；返回 `1`（`FAIL`）则直接换题重选。
- **短视频高回报选题池**（早场科技四赛道 + 晚场 AI 四赛道双轮换；**严禁连续两期同场次选同一赛道**）：
  1. **晚场 AI 四赛道轮换池（`19:00` 晚场专用，先查上期 `video-1900.md` 强制轮换）**：
     - **池 1A · AI 实用工具与自动化工作流（`30%`）**：普通人可直接复用的 AI 自动化工具、工作流串联与实用效率工具（演清“触发 ➔ AI 拆解 ➔ 自动执行/安全兜底”流转与省时账，禁纯菜单点按录屏）。
     - **池 1B · AI 提效技巧与使用误区防坑（`30%`）**：高频提效实操技巧、提示词正反实测对比（`ChatDemo` / `CompareSplit`）、AI 联网造假/投毒/隐私开关避坑。
     - **池 1C · AI 反常识翻车与实用冷知识（`15%`）**：大模型底层机制反常识与 AI 实用冷知识（如上下文失忆、RLHF 讨好、采样概率、Token 切分）。
     - **池 1D · 普通人合规辅助变现与实战场景（`25%`）**：普通人可落地的 AI 辅助提效/接单变现场景与防割韭菜避坑（严禁夸大收益）。
  2. **早场科技四赛道轮换池（`09:45` 早场专用，先查上期 `video-0945.md` 强制轮换）**：
     - **池 2A · 硬件与系统底层原理（`30%`）**：看不见的硬件/系统机制（如恒流恒压快充曲线、E-Marker 芯片、LTPO 降频、蓝牙通话协议、S0 休眠发烫）。
     - **池 2B · 数码提效工具与空间/网络调优（`30%`）**：C 盘/微信瘦身、Wi-Fi 调优与流量偷跑排查、系统自带效率神器（用前后对比/流转动画演清，禁纯菜单录屏）。
     - **池 2C · 数码反常识纠偏与实用冷知识（`15%`）**：推翻日常误区（如进水别放米袋、上滑清后台更费电、充到 80% 护电池、无痕模式真相）。
     - **池 2D · 隐私安全、消费避坑与防骗指南（`25%`）**：公共充电“信任”弹窗、照片 EXIF 泄露、线材/充电头/存储卡参数避坑、700 来电与伪基站防骗。
  3. **池 3 · 48 小时热点技术翻译官（机动抢发）**：新模型、新架构、新工具或新硬件发布后 48 小时内，用 45 秒 + 生活类比把它讲成人话。
- **两条短视频选题红线（任意一条不满足直接淘汰）**：
  1. **① 能否画出“一眼懂”的核心 3 秒动效？**（能画出 Token 切块、充电曲线、芯片针脚的拍；**纯讲菜单设置步骤的题直接砍掉**——手机操作录屏 3 秒比代码动画更合适。）
  2. **② 看完有没有“社交货币”或“收藏价值”？**（能让观众感叹“难怪！”或转发给同事的优先做；平淡说明书式冷知识慎选。）

### Stage 2: 口播文案撰写与三步去 AI 味 (`script-writer` · `gemini-4-helium-high`)
- **调度方式**：`swarm(action="add", name="script-writer", model="gemini-4-helium-high", ...)`（5h 池紧张时降档 `gemini-4-helium-medium`）。**严禁 `script-writer` 读取 `publish-tech-video/SKILL.md` 与 `tech-content-review/SKILL.md`**，由主控在派单中直接提供约束与 `script_lint.py` 调用命令（`/Users/caozhaorui/workspace/medias/video-engine/.venv/bin/python3 /Users/caozhaorui/workspace/medias/video-engine/script_lint.py <script_path>`）。
- **严格执行三步去 AI 味写稿工作流（`de-ai-zh-write`）**：
  1. **动笔（`open-writing-skill`）**：先读 [open-writing-skill/voices/voiceover.md](file:///Users/caozhaorui/.gemini/config/skills/open-writing-skill/voices/voiceover.md) 口播音色卡与 [banned-words.md](file:///Users/caozhaorui/.gemini/config/skills/open-writing-skill/references/banned-words.md)，**单轮一口气写完**，绝不先列“一、二、三”大纲再填空。
  2. **去水保真（`shuorenhua`）**：用 [说人话 Skill](file:///Users/caozhaorui/.gemini/config/skills/shuorenhua/SKILL.md) 对初稿最小化删水，保住事实、数字、条件与骨架（**不编新材料，不靠硬塞网络梗装真人**）。
  3. **17 条点数自改 + 本地脚本预检**：对照 [de-ai-zh-checklist](file:///Users/caozhaorui/.gemini/config/skills/de-ai-zh-checklist/SKILL.md) 17 条逐条自检（兼顾 `humanizer-zh`），并先跑 `script_lint.py` 确认无套话命中、敏感词与节奏问题后再交付 Stage 3（**严禁用 `read_file` 读取 `script_lint.py` 源码**，直接运行脚本并根据输出结果修改）。
- **高完播率“动画脚本思维”硬规矩（爆款弹性节奏版）**：
  - **全局最高优先级红线（事实完整度 > 视频时长）与弹性时长/字数区间**：保持“科技”题材不变，科普视频第一要务是把事实、前提和逻辑讲清楚、讲透，**采用弹性时长 30–55 秒（轻技巧 30–42s、深度机制 42–55s，硬上限 `<= 60s`），有效字数（去标点与标记）150–240 字，深度机制弹性余量 `<= 290` 字**。**严禁为了凑短而砍核心事实**，只砍废话、0.5s 开头静音和拖沓收尾；凡因讲清核心机制或自然气口导致的时长增量，直接忽略（若听感偏拖沓，仅允许优化多余空白静音或微调语速，禁倒逼砍干货）。参考节奏：成片含留白 `4.2～5.8` 字/秒，显示字幕与口播断句分离，单行中文 **≤ 14 字**（不含标点），留出 `0.25~0.35` 秒自然气口停顿。
  - **长串操作参数转入画面 HUD / 置顶评论**：菜单路径（如多品牌设置步数）、IP 地址、快捷键组合等长串操作参数**尽量转入画面 HUD / 局部标注或置顶评论**，口播只讲核心判断与结论，避免在口播里逐字“报菜名”。
  - **开场黄金 3 秒禁区**：**严禁前 2 秒使用“……？多半没坏 / 多半不行”模板泄底句式**，也禁止“你知道吗 / 你有没有想过 / 今天来聊聊”等空泛开场，**同时严禁以“昨天……上线了 / 某手机刚升级 / 最近发布了……”等新闻播报或平铺陈述句开头直接进正文**；前 3 秒（`S01`）不急着交代背景，而是**先把具体痛点的荒诞细节拉满 + 抛出反常识悬念或直击利益的强反问钩子**（如“让AI写300字，它硬给你憋出600字，末尾还理直气壮标一行：‘共计298字’。它真不是不听话——是压根看不见‘字’。”），上线时间、版本号等背景交代一律后移至 `S02` 之后。
  - **删掉生硬书面文档转场**：**禁用“XX官方文档写了 / 官方支持文档写了 / 翻开底层文档就知道”生硬转场**，把官方文档背书交给视觉推镜高亮文档完成，口播直接顺滑说因果或结论；出处整条只念 1 次且去学术化（不念英文论文或文档原标题），其余来源只写进简介与发片说明；**标题不放术语、破折号和英文**。
  - **事实完整度保护、多平台区分与反紧缩书面词**：严禁为了画面感编造违背生理/物理常识的表述（如“瞳孔跟着每秒几百次频闪猛缩”等）；涉及多平台操作（如 `苹果 / iOS` vs `安卓`）或核心原理机制时，**必须把前提与归属讲清，严禁为省字数省略关键定语**；**反紧缩书面词规范**：严禁为省字数使用低频 2 字动宾紧缩词（如“点灭”“护电芯”），必须还原为自然口语表达（如“关掉”“保护电芯”）。
  - **TTS“数字+单位”与长意群防劈断**：写 ≤14 字显示短行或口播长句时，**严禁在专有名词、动宾短语或“一秒”、“千分之一秒”、“1/1000秒”、“50%”等数量词+单位中间换行或加空格/标点**（例如禁切 `原|件`、`发AI|前`、`能扫出|老红点`，`script_lint.py` 会直接报错拦截）；同时**连续超过 12 个汉字无任何标点符号的句子直接拦截，须按自然呼吸气口补全逗号**（保持自然语流、仅在自然气口/从句边界停顿，禁拆成 3~5 字碎逗号导致机器一顿一顿；配音时按整幕长句连读合成，字幕则在显示层切分）。
  - **「一步一工具」与严禁自造黑话**：撰写 AI 方向口播稿时，保持客观中立（不吹捧或拉踩单一厂商），**允许并鼓励点出普通人搜得到、用得上的真实软件入口或通用协议名**（如 `MCP`、`WPS`、`Excel` 等常见工具），**并严格遵守「一步一工具」：口播讲到具体动作时，每个步骤只点 `1` 个代表性工具并紧跟它负责的动作，严禁连续并列说出两个工具名却不交代各自分工**；如需保持品牌中立，将备选工具名统一写入 `video-{HHMM}.md` 简介或置顶评论；**严禁把具体工具或协议替换成“通用连接器”“某桌面工具”“主流大模型”等没人搜得到的自造泛称黑话**。
  - **成因必带适用条件/依据（红线）**：口播交代技术成因（如“AI 容易看错/漏看/跳过”）时，必须用半句大白话说明在什么扫描清晰度、文档长度或特定场景条件下容易触发（或给出可核实依据），**严禁裸甩“一定会看错/会跳过”类无条件绝对化断言**。
  - **AI 实操/提效类视频标准骨架**：推荐按「**标题承诺落点 → 先做哪一步（预处理）→ 再喂什么/怎么约束 → 最后人工复核哪几项**」组织正片节奏，确保标题承诺的核心动作在正片中有明确落点。
  - **AI 方向涉提示词“只画不读”铁律（不计口播字数）**：以后凡 **AI 方向**的视频任务只要涉及到提示词（Prompt），**必须将具体提示词放到视频画面里显示**；在 `script-{HHMM}.md` 口播分镜章节中，将提示词放进 **`>` 引用块**、**```` ``` ```` 代码块**或 **`[画面提示词: ...]`** 行单独标注（`script_lint.py` 与 `storyboard_lint.py` 会自动剥离，**不计入口播净字数，不占 180～210 / ≤240 字与单行 ≤14 字限制**）。**不需要口播逐字读出提示词，只作为视频画面展示**，口播台词只需自然引导看屏幕即可（如“直接把屏幕上这几行约束写进指令”）。
  - **单核具体案例 + 1 句核心避坑（降概念密度）**：30–55 秒内只讲透 **1 个具体操作案例**（讲清“以前怎么折腾 → 现在用具体什么入口怎么 1 步搞定”的前后对比），**严禁塞入 4~5 条并列说明书式避坑清单或口播念长串菜单路径/IP/快捷键**（长串参数转入画面 HUD 或置顶评论）；安全/权限提醒最多只留 **1 句最致命的红线**，搭配 **1 个真正懂行的高阶小窍门（制造“还能这样！”的收藏点）** 即可。
  - **干脆收尾与结尾互动钩子（取消拖沓慢收尾）**：**彻底取消固定 6 秒 `ActionCard` 慢收尾及“总结如下/下期见/留个坑/点赞关注”等拖沓预告词**；结尾改为 **1 句反常识收束或强争议互动钩子**（紧扣本集核心冲突的站队吐槽或认知反转金句），落音后干脆收尾/无缝回环，不给尾段留划走窗口。
  - **4 条防深奥与大白话红线（初稿写完花 30 秒必查）**：
    1. **大白话复述测试**：不看画面、不查百科，普通人听完前 15 秒能不能一句话复述出“今天教我用什么东西、解决什么具体麻烦”？听完只剩抽象比喻和泛称的直接重写。
    2. **初中生测试**：凡是需要用括号解释的专业名词直接删掉或用生活类比演透（不说“模型幻觉”说“一本正经瞎编”，不说“上下文窗口稀释”说“小课桌放满纸把最早那张挤掉”）。
    3. **一集只讲 1 个反常识 + 1 个具体案例**：绝不贪多塞 5~7 个半截概念，把 1 个核心疑问和 1 个具体操作前后对比讲透、画爽即可。
    4. **落点永远回到“明天就能用上”**：前半段长见识，后半段必须落到具体搜得到、点得到的实操动作。
  - **多音字、跨词粘连、工具专有名词与英文缩写行内标音（前置拦截，不留给 5B 靠听音发现）**：① 遇到易在中文 TTS 分词中误读的多音字或跨词粘连组合（尤其单音节口语高频动词如 **`塞`** `塞中间/塞进`、`夹` `夹句/夹着`、`扎`、`粘`、`削`、`倒`、`差`、`卡`、`行`、`弹`、`调`、`重`、`长`、`还`、`得`、`数`、`露` 等），必须在 `script-{HHMM}.md` 口播正文行内主动用 **`{原字|拼音|TTS替字}`** 标出读音（如 `{塞|sāi|腮}中间`、`{夹|jiā|家}句要求`、`改{行|xíng|形}不行`）；② **中文分词歧义排查**：重点排查“名词尾字 + 高频副词/助词”相连的易歧义边界（如 `地址+能` 易读成 `地/只能`、`清水+锂` 易读成 `清水里`），加逗号隔开或替换为无歧义口语词；③ **工具专有名词与英文缩写读音指示**：遇到含动宾前缀的软件工具名（如 `扫描全能王`、`剪映专业版`）或易怪读的英文缩写（如 `WPS`、`OCR`、`PDF`、`NAS`、`SSH`、`URL`、`VPN`），写稿时必须同步给出 `{原词|拼音或字母|TTS替字}` 读音/连读指示（如 `{扫描全能王|sǎo miáo quán néng wáng|，扫描全能王}` 隔开前序动词避免拆成 `扫描 / 全能王`、`{WPS|w p s|达不溜P S}` 防止怪读），严禁裸写留给 5B 听音。写完须把 `script_lint.py` 的全部 `多音字提示` 清零后再交稿，屏幕字幕自动剥离标记只留原汉字。
- **呼吸留白与轻量 `[画面意图: ...]` 标注（职责解耦）**：
  - 在核心动效爆发处或分镜切换处，单独成行（或行内）标注 **`[留白0.3秒给XX动画]`**（兼容旧 `[留白0.4秒...]`，`script_lint.py` 会自动从台词与字数统计中剥离该标记，并计入 0.3s 场景切换呼吸时长）。
  - 写手阶段使用轻量 **`[画面意图: ...]`** 只描述想佐证或演清的意图（如 `[画面意图: 展示底层文档佐证0.6词块]`），**不再由写手硬指定组件名或 `visualType`**（具体的 6～8 幕拆解与 `visualTemplate` 轮换交由 Stage 4A 专业分镜导演负责），同时守住“一屏一焦点、不往画面抄口播长句”原则。

### Stage 3: 自动化扫雷与无状态文案审稿 (`content-reviewer` · `claude-opus-5-5-high`)
- **先跑自动化硬规则扫雷（硬开关 5 前置门禁）**：
  ```bash
  /Users/caozhaorui/workspace/medias/video-engine/.venv/bin/python3 /Users/caozhaorui/workspace/medias/video-engine/script_lint.py <script_path>
  ```
  统一核验本地 `konsheng/Sensitive-lexicon` 敏感词、广告法极限词、`check_ai_tone.py` 套话（命中 ≥3 处即 `FAIL`）、**连续 >12 个汉字无标点长句拦截**、单行 ≤14 字、禁用“多半没坏/官方文档写了”及紧缩书面词、**结尾告别套话（“下期见/留个坑/总结如下/速记清单”等）与长稿（`>=170` 字）中段 Re-hook 反转词检查**、`[留白...]` 呼吸点与多音字/分词歧义拦截（弹性 30–55s / 150–240 字、深度机制 `<= 290` 字/`<= 60s` 硬上限，**不再按固定时长/字数硬砍核心事实**）。
- **硬开关 4 & 5（无状态极简投喂 + 唯一 Claude 池节点）**：
  - **仅在 `script_lint.py` 返回 `PASS`（退出码 `0`）后才启动 `content-reviewer`**；若退出码为 `1`（`FAIL`），直接打回 `script-writer` 修改，绝不浪费审稿额度。
  - **新开完全干净的单轮上下文（严禁 `fork`）**：`swarm(action="add", name="content-reviewer", model="claude-opus-5-5-high", ...)`（**不传 `fork`**），**仅投喂《选题立项卡》核心核验行与 `script-{HHMM}.md` 定稿**，严禁携带 Stage 1 搜索历史或 Stage 2 废稿记录。
  - 若确认 Claude **周额度与 5 小时额度均已用尽**，切换 `gemini-4-carbon-high`（合并池高水位紧张时降 `gemini-4-carbon-medium` 或独立无状态 `gemini-4-helium-high`）。
- 调用 [tech-content-review](file:///Users/caozhaorui/.gemini/config/skills/tech-content-review/SKILL.md) Skill（`mode: video-script`，**责任前置铁律：所有文案级与台词级问题必须在 Stage 3 清零，严禁流入 4B/5B**；**贯彻“事实完整度 > 视频时长”红线：仅在事实残缺、省略关键前提/平台归属、跑题或注水废话时打回，严禁按固定字数硬砍口播**；按 `de-ai-zh-write` 审稿路线执行：事实与科普常识优先于文风——**必输出①科普事实挑刺 Fact-Check、②多平台设置与原理前提完整度（禁省关键定语与“点灭/护电芯”等紧缩词）、③逐句 TTS 连读断句扫雷（连续 >12 汉字无标点直接拦截补逗号，助词/动词/数字+单位无割裂）、④词表外口语多音字及“名词尾字+高频副词/助词”分词歧义扫雷四项显式核验结论**，跳过第 1 步，用 `shuorenhua` 小改 + 17 条点数 ≥3 退回）。
- 审核 `REJECT` 则立即打回修改重审（**最多返工 2 轮**），**必须拿到 `PASS` 后才允许交给 Stage 4A 分镜导演**。

### Stage 4A: 专业分镜导演与结构校验 (`storyboard-director` · `gemini-4-neon-high`)
- **调度与降级路由（硬开关 4）**：通过 `swarm(action="add", name="storyboard-director", model="gemini-4-neon-high", ...)` 启动分镜导演（合并池水位紧张或 Neon 限流报错时降级 `gemini-4-neon-medium` 或 `gemini-4-helium-medium`）。
- **输入**：`PASS` 后的 `script-{HHMM}.md`、《选题立项卡》（含背景线索/实录/官方出处截图来源）、`/Users/caozhaorui/workspace/medias/video-engine/src/remotion/registry.json`（**11 大标准组件注册表**：含原 6 类基础模板 + 5 类高密度动效组件）以及 **`/Users/caozhaorui/workspace/medias/video-engine/public/assets/static_bank/manifest.json`**（离线暗黑视觉素材库索引，含 `intro_bg/*.mp4`、`broll_bank/*.mp4`、`icons_3d/*.png`、`image_bank/*.png`）。
- **`storyboard-director` System Prompt 核心约束（必含条款）**：
  1. **幕数、零延迟冷启动 (`introMs: 0`) 与 `S01` 钩子破题**：将口播稿拆分为 **6～8 幕（Scenes）**；**`videoConfig.introMs` 默认设为 `0`（零延迟冷启动，不再强制 500ms 无声片头）**，如需动态背景仍可由 `videoConfig.introBgVideo`（严禁写 `introBgPath`）补充，**第 1 幕 `S01`（`HookImpact`）优先挂载高冲击 `image_bank` 全屏底图（`scrimOpacity=0.24`，开场 Hook 窗口自动隐藏顶部 `Zone1Header` 以消除三重文字复读）**并配 `>=2` 个 Beat 先声夺人破题；幕间 **`pauseAfterMs` 固定 `250～350ms`（默认 `300ms`）**，**最后一幕设置 `pauseAfterMs >= 350`（`350~500ms`）留足尾音缓冲（取消固定 6 秒 `ActionCard` 慢收尾，结尾改为 1 句反常识收束或强争议互动钩子的干脆收尾）**；遵循**事实完整度 > 视频时长**（弹性时长 **30–55 秒**，轻技巧 30–42s、深度机制 42–55s，硬上限 `<= 60s`，有效字数 150–240 字、深度机制 `<= 290` 字，严禁为凑短砍核心事实）。**每幕必须同时包含 Zone 1 顶部主标题（`zone1Title`，开场 Hook 窗自动隐身）、Zone 2 核心视觉组件（`visualTemplate`，禁止孤岛 3 行灰卡，长串菜单路径/IP/快捷键转入画面 HUD）与 Zone 3 纯中文重点字幕（`subtitles`），并显式填写连续单调的 `chapter` 字段（`ChapterProgressBar` 默认不开启，仅在显式配置 `videoConfig.showChapterBar: true` 时启用）**，**严禁在 `videoConfig.chapters` 中手动硬编码错位的 `startFrame`/`endFrame`**。
  2. **防静态硬规（<= 2.0 秒状态变化 / >9 字或 >2 秒必拆 Beat）与高密度组件门禁**：任一画面静态无变化时长严格 **`<= 2.0 秒`**——凡单幕口播净字数 **`> 9` 字**或预估持续 **`> 2.0` 秒**，必须拆分为 **`≥ 2` 个阶段性 Beat 动效**（全片配合 1.5~2.0s 微推镜头 `scale 1.0->1.03` 与背景网格呼吸光晕）。**全片至少使用 `2` 个非列表类高密度组件**（`HeroMetric` / `EvidenceCard` / `TerminalLog` / `DiagramFlow` / `DataTrendChart`）。**动态组件严禁写死静态副文案**：凡包含百分比/占空比/计数动画的场景，同屏副标题、角标、胶囊禁止写死与动画帧冲突的静态百分比数字；**当口播描述具体可见的物理现象（如“滚动黑条纹”、“偏色”、“噪点”）时，禁止使用纯抽象进度条替代，必须配置或渲染对应的具象对比模拟视觉效果**。
  3. **三段式满屏布局（1080×1920）、HUD 参数展示与底部 15% 净空**：
     - **Zone 1（`5%–21%` 顶部钩子标题区）**：大号粗体主标题（`zone1Title`，`64–80px` 白/黄高对比，**开场 Hook 窗自动隐藏防三重文字叠罗汉**，**每幕显式填写 `zone1Title` 且强制控制在 14 个汉字以内并单行显示，卡片内部小标题严禁与 `zone1Title` 文字完全重复**）+ 章节标签胶囊；**默认不开启顶部 `ChapterProgressBar`**（除非显式 `videoConfig.showChapterBar: true`）；
     - **Zone 2（`22%–75%` 中部核心舞台区）**：占满 **`90%–94%` 屏宽**（`992px`），每幕 `onScreenText <= 14` 单元；菜单路径、IP、快捷键等长串操作参数优先放进画面 HUD 展示（口播只讲核心判断与结论）；**画面工具-动作 1:1 映射硬规**：流程/步骤卡片（`DiagramFlow` / `ActionCard` / `CompareSplit` / `DocZoomFocus`）凡出现工具名，必须与它负责的那一步动作 `1:1` 同屏绑定显示（例如“盖章页比对 → 福昕像素叠图”），**严禁同一动作卡片并列塞入多个无分工工具名**；严禁只放孤立 3 行列表或添口播未提及的冗余标准编号（如 `IEEE 1789`）；开场痛点/终端文案优先通俗中文，系统设置区分平台（`苹果` vs `安卓`）；AI 方向涉提示词优先填入 `ChatDemo.userPrompt` / `ActionCard.promptText`（不进 `narration` 与 `subtitles`）；
     - **Zone 3（`76%–85%` 纯中文重点字幕区）**：`bottomOffset >= 288px`（默认 `310px`），**严格避开底部 `15%`（`288px`）抖音/TikTok 遮挡区**，禁止底部来源角标。
  4. **11 大标准模板轮换（严禁相邻重复，含 5 类高密度组件）**：从 `src/remotion/registry.json` 提供的 11 大标准组件中为每幕精确指派 `visualTemplate`（全片必含 **≥2 个** 高密度非列表组件）：
     - **`HeroMetric`** *(高密度)*：环形进度仪表盘 + `spring()` 数字滚轮（Number Ticker）+ `SpotlightCard` 边框流光，适合强痛点数据/对比倍率/耗时量化冲击；
     - **`EvidenceCard`** *(高密度)*：真实产品图/网页截图/聊天证据卡片 + SVG `stroke-dashoffset` 动态荧光笔划重点 + 红框脉冲聚焦 + `SpotlightCard` 聚焦光泽；
     - **`TerminalLog`** *(高密度)*：模拟命令行/AI 对话打字机流式日志，带光标闪烁与 `PASS / ALERT` 状态徽章；
     - **`DiagramFlow`** *(高密度)*：`lucide-react` 矢量节点流程图 + `AnimatedBeam` 动态光束连线 + `@remotion/lottie` 微动效，适合原理解析与步骤链路；
     - **`DataTrendChart`** *(高密度)*：通用数据趋势与分布图表组件（`variant: "line" | "bar" | "histogram" | "step"`），带渐进曲线/柱图动画、峰值脉冲与阈值参考线，凡涉及曲线/分布/柱状趋势优先复用本模板，禁往 `VisualMetaphor.tsx` 硬写一次性图表；
     - **`HookImpact`**：开场零延迟反常识冲击钩子与痛点反差卡片（**优先挂载高冲击 `image_bank` 全屏底图**，终端告警文案优先中文化）；
     - **`ChatDemo`**：AI 对话流式输出、打字翻车现场演示（用 `userPrompt` 展示提示词）；
     - **`DocZoomFocus`**：文档/网页证据与结构化对比表展示（多条列表按顺序讲到时必须配 `highlightSequence` 同步切换高亮；禁纯白网页缩成小邮票）；
     - **`VisualMetaphor`**：**优先从 `static_bank/manifest.json` 选用 `broll_bank/*.mp4`、`icons_3d/*.png` 或按文案关键词匹配 `image_bank/*.png`（支持第 1 幕 `HookImpact` 及中段讲解幕 `S02`～`S06` 挂载 `asset.type="image_bank"` 与 `broll_bank` 交替混排，渲染层自动叠加 Ken Burns 缓动防静帧；严禁同片重复）；当缺少贴题 `broll_bank` 或需要多要素拆解/反转拼装时，可直接传 `metaphorType: "dark_collage"` + `collageItems`（可选叠 `icons_3d` 贴纸与 `broll_bank` 底图）触发 10fps 暗黑定格剪报动效**，禁硬拼亮白 `.jpg/.jpeg`；
     - **`CompareSplit`**：新旧做法/误区拆解对比（具体物理现象须用具象模拟，禁空进度条敷衍）；
     - **`ActionCard`**：仅在确需展示高密度操作清单/AI 提示词时按需选用（**严禁在片尾硬塞固定 6 秒 `ActionCard` 慢收尾**；禁双重编号；AI 提示词用 `promptText` + `promptLabel`）。
     **铁律：严禁相邻两幕使用相同的 `visualTemplate`**。
  5. **零延迟冷启动、多套视觉主题预设（`themePreset`）自动路由、首屏 `image_bank` 强冲击与中段混排**：
     - **`videoConfig.introMs` 默认设为 `0`（零延迟冷启动，不再强制 500ms 片头，消除前 0.5s 静音跳出）**；第 1 幕 `S01`（`HookImpact`）**优先从 `static_bank/manifest.json` 的 `image_bank` 按 `tags` 挂载高冲击全屏底图**（`scrimOpacity=0.24`），中段讲解幕（`scenes[1:-1]`）同样避免全片纯代码文字卡片，优先匹配 `image_bank` 竖屏 `.png`（优先挂在 `HookImpact`/`VisualMetaphor`/`HeroMetric`/`DiagramFlow`，避免挂在 `TerminalLog`/`ChatDemo`/`CompareSplit` 等全宽不透明主卡后方被遮挡），并与 `broll_bank` 动态视频 / `dark_collage` / 实证截图交替混排、严禁同片重复；仅在关键数字冲击/重点警告等少而精动作配标准 SFX 与 `triggerKeyword`（同类转场音带 4s 冷却防泛滥，保持全片微音效点睛）。
     - **多套视觉主题预设自动路由（`videoConfig.themePreset`）**：`src/theme.ts` 内置 4 套主题预设并由 `storyboard_lint.py` 校验——保持 **`cyber_real`**（赛博纪实风，深炭主色）为 Tech 默认主色，另提供 **`geek_screen`**（极客录屏实操风）、**`contrast_split`**（强对比吐槽风，高饱和暗紫红）、**`editorial_light`**（浅杂志暖灰风，暖炭高对比）供按选题自动路由与跨期轮换，打破全期单一视觉指纹防同质化降权（默认/常规 Tech 仍优先 `cyber_real`）；尾幕禁止再挂 `ActionCard` 慢收尾。
     - **快节奏 BGM 风格路由（`audioConfig.bgmStyle`）**：`templates/bgm_choices/` 已扩充至 9 首 CC0 曲目（含 `03`–`09` 号快节奏科技感曲目），分镜可显式指定 `audioConfig.bgmStyle`（如 `upbeat_tech`、`upbeat`、`synthwave`、`cyberpunk`、`tech_house`、`glitch_beat`、`energetic` 等关键词）交由 `audio_engine.py` 自动匹配曲目。
  6. **纯中文硬字幕重点词高亮、外挂 `en.srt` 与多音字透传**：
     - **画面仅渲染纯中文硬字幕**：为每幕每句生成清洗后的中文主字幕（剥离句尾 `, . : ; ， 。 ； ： 、`，保留 `?` / `!`，**单行 `<= 14` 字**，**`subtitles[].zh` 仅填纯展示字，严禁带 `{...}` 标音**）；`videoConfig.platformPreset` 默认设为 **`"zh-only"`**（仅允许 `"zh-only" | "clean" | "bilingual"`）；
     - **重点词动效 `highlights`（每句 `0~2` 个，严禁整句高亮或跨词粘连）**：支持字符串或 `{ "word": "精确子串", "style": "pop_yellow" | "pill_red" | "pill_accent" }`，每个 `word` 必须为 `subtitles[].zh` 精确子串（未匹配或缺失时静默降级为普通字幕，绝不中断渲染）；
     - **保留英文翻译行 `subtitles[].en` 专供自动导出外挂 `en.srt`**：英文仅用于 `audio_engine.py` 根据最终音轨时间戳生成同目录 `en.srt`（UTF-8 无 BOM、标准逗号 `,` 毫秒），**不烧录进视频画面**；
     - **`scenes[].narration` 按整幕/整段写完整标点长句**：1:1 原样保留 `{原字|拼音|TTS替字}` 标音（含多音字、易拆词工具专有名词如 `{扫描全能王|sǎo miáo quán néng wáng|，扫描全能王}` 及易怪读英文缩写如 `{WPS|w p s|达不溜P S}`），单段无标点意群 `<= 14` 音节（自然连读，禁强插 3~5 字碎逗号），**严禁将 `AI` 替换为 `诶爱`**（TTS 阶段整幕一次性合成，禁止按短字幕逐条拼接）。
  7. **三级素材线索落实**：优先选题内实录/关键证据截图（交由 `DocZoomFocus` 局部特写），其次高匹配搜索/干净无乱码生图（严禁伪造新闻截图或真人肖像，画面内无网址/地址栏）。
- **输出与最多 3 次自愈校验（硬开关 2）**：
  - **严禁用 `read_file` 读取 `storyboard_lint.py` 或 `audio_engine.py` 源码**；产出 `storyboard-{HHMM}.json`（落盘于工作目录，如 `/Users/caozhaorui/workspace/medias/video/YYYY-MM-DD/storyboard-{HHMM}.json`）后，导演必须自行运行 `storyboard_lint.py` 校验：
    ```bash
    /Users/caozhaorui/workspace/medias/video-engine/.venv/bin/python3 /Users/caozhaorui/workspace/medias/video-engine/storyboard_lint.py \
      <storyboard-{HHMM}.json> \
      --script <script-{HHMM}.md> \
      --registry /Users/caozhaorui/workspace/medias/video-engine/src/remotion/registry.json \
      --json
    ```
  - 若不通过，根据 JSON 报错自动修正并重跑，**最多自动修正 3 次**；超过 3 次仍不通过立即停机并输出完整报错交人工介入，严禁死循环烧额度。

### Stage 4A-Review: 无状态分镜语义前置复审 (`storyboard-reviewer` · `gemini-4-helium-high`)
- **前置门禁**：仅在 `storyboard_lint.py` 返回 `PASS`（退出码 `0`）后触发，旨在 Stage 4B 跑耗时的配音与抽帧之前拦截“正则查不出的分镜语义敷衍与 4A 新编文案硬伤”。
- **无状态极简调度**：`swarm(action="add", name="storyboard-reviewer", model="gemini-4-helium-high", ...)`（合并池水位紧张或高档限流时降 `gemini-4-helium-medium`，严禁 `fork` 导演会话，严禁调用 Claude），**仅投喂 `storyboard-{HHMM}.json` 路径**（禁止读取 `.py`/`.tsx` 源码），调用 [tech-content-review](file:///Users/caozhaorui/.gemini/config/skills/tech-content-review/SKILL.md) `mode: storyboard` 在单轮内完成 5 条红线复审：
  1. **视觉隐喻禁敷衍**：具体可见物理现象（如滚动黑条纹、屏幕偏色）必须配具象对比模拟效果，严禁用纯抽象进度条替代；
  2. **4A 新编文案质量**：开场终端中文化、无多余标准号或术语堆砌、无科普常识错误；
  3. **多行列表高亮不抢跑**：对照 `narration` 先后顺序核查 `highlightSequence`；
  4. **动态数值与平台标注**：同幕无矛盾状态表述，系统设置画面文案明确标注苹果/安卓；
  5. **章节 `chapter`、主标题与纯中文重点字幕高亮**：每幕显式填写 Zone 1 顶部主标题 `zone1Title`（`<= 14` 个汉字且单行显示），卡片内部小标题严禁与 `zone1Title` 文字完全重复；章节语义准确，Zone 3 中文单行 `<= 14` 字、`highlights` 仅 `0~2` 个精确子串（`pop_yellow`/`pill_red`/`pill_accent`，未跨词粘连），`en` 翻译完整供 `en.srt` 导出。
- **打回上限**：`REJECT` 按 `sceneId` 退回 `storyboard-director` 修改并重跑 `storyboard_lint.py`（**最多返工 2 轮**），拿到 `PASS` 后放行 Stage 4B。

### Stage 4B: 瘦身工程制作 (`video-producer` · `gemini-4-helium-high`)
- **调度与分级降档/救场（硬开关 1）**：通过 `swarm(action="add", name="video-producer", model="gemini-4-helium-high", ...)` 启动瘦身 `video-producer`：
  - 11 大标准模板稳定后常规纯填参期数或 5h 池紧张时，可降档 `gemini-4-helium-medium`；
  - **严禁路由至 Claude**；
  - **轻量接力防 `200K+` 慢推理雪崩**：当 `video-producer` 进入第 2 轮及以上返工且上下文已偏重（`>150K` 或此前已 `read_file` 注入过音频后再次改代码），或 `300s` 看门狗触发后查其 `transcript` 最后一步已超过 6~8 分钟无新工具调用且无子进程（巡检进程一律用 `ps -eo pid,etime,comm` 或 `pgrep -l`，**严禁无过滤 `ps aux` 把后台 Cron 长命令行塞进上下文**），优先 `kill` 原实例并新开干净 `video-producer-2`（仍保持 `gemini-4-helium-high` 冷启动接力）；仅当同一编译、渲染或构图问题连续失败 **2 次**时，才允许临时升级调用 **1 次** `gemini-4-argon-high`（或 `gemini-4-neon-high`）救场。
- **瘦身施工规范（严禁越权改稿、严禁手搓廉价组件、先看骨架再按行读源码、严控步数水位）**：
  0. **先看代码骨架再按行号切片精读（禁盲读主 Skill 与脚本源码，严控音频注入）**：
     - **严禁用 `read_file` 读取 36KB `publish-tech-video/SKILL.md` 及 `audio_engine.py`、`storyboard_lint.py`、`preview_keyframes.py`、`qc_check.sh` 等脚本源码**，直接按主控派单中的命令行调用；
     - **严禁边改代码边连续 `read_file` 多段 `.wav`/`.mp3`（防 `200K+` 推理卡死）**：音频尾音平滑衰减、前导静音或吞字排查优先用 Python 检测 dB 包络与 `mlx-whisper` 转写文本指标（零多模态载荷），仅在全幕合成无警告后、执行完整渲染前 `read_file` 试听 **1 次** `audio-{HHMM}/master_audio.mp3`（或仅对触发 `[TTS QA WARN]` 的单幕 `.wav` 点对点试听）；
     - 读取 `storyboard-{HHMM}.json` 应分段按需读取或用极简 `python3 -c` 抽取目标字段，严禁在多轮中反复盲读整份 JSON / `manifest.json`；
     - `/Users/caozhaorui/workspace/medias/video-engine/src/remotion/` 下核心组件源码超 5,800 行。常规期数优先**纯填参复用不改 `.tsx`**；确需核对组件 Props 或排查编译/构图报错时，**必须先运行** `node "$HOME/.gemini/config/plugins/agy-tokless/tools/repo-skeleton/cli.js" /Users/caozhaorui/workspace/medias/video-engine/src/remotion --depth 2` 获取 `[L起-L止]` 行号地图，再按需用 `read_file(Path, StartLine, EndLine)` 精准读取；并发合并工具调用、减少零碎 `update_focus` 轮次，避免上下文水位滚雪球。
  1. **唯一输入真源**：严格且唯一地依据 Stage 4A 通过校验的 `storyboard-{HHMM}.json` 施工，**严禁私自修改双语字幕文本、高亮词 `highlights`、`visualTemplate` 选型或往画面里抄口播长句**；若 `storyboard-{HHMM}.json` 在 `ChatDemo.templateProps.userPrompt` 或 `ActionCard.templateProps.promptText` 中附带了画面展示提示词，原样透传给对应组件渲染（绝不喂给 `edge-tts` 朗读）。
  2. **先跑 `audio_engine.py`（按选题传 `--ref-audio` 三音色轮换，不再传 `--mlx-atempo 0.88`）并回填 `scenes[].audio`**：
     ```bash
     /Users/caozhaorui/workspace/medias/video-engine/.venv/bin/python3 /Users/caozhaorui/workspace/medias/video-engine/audio_engine.py \
       --storyboard <storyboard-{HHMM}.json> \
       --out-dir <audio_out_dir> \
       --bgm <bgm_path> \
       --ref-audio /Users/caozhaorui/workspace/medias/templates/voice_ref/<ref_wav>
     ```
     - **3 音色按选题自动轮换表（`--ref-audio`，单条视频内固定单一音色）**，且**不再传旧的 `--mlx-atempo 0.88`**（`audio_engine.py` 默认已调整为原生语速 `1.00`、`steps=24`）：
       - 默认主声 **`ref.wav`**（AI 生产力、日常工具提效、大众实用避坑）；
       - 强钩子/避坑 **`ref_punchy.wav`**（隐私泄密、防骗揭秘、强冲突反常识反转）；
       - 硬核深度 **`ref_steady.wav`**（硬件芯片/电池原理、苹果/旗舰新功能深度测评）。
     - **严禁按短字幕逐条合成 TTS（整幕合成 → 气口裁切/标准化 → 后置 `stable-ts` 强制对齐 → Whisper 低置信度自动重试 → 导出 `en.srt`）**：`audio_engine.py` 按完整分镜幕（30~80 字长句）一次性合成干声（默认优先 `mlx_clone` 顺序子进程 `f5-tts-mlx` + `--ref-audio` 对应音色及 `templates/voice_ref/ref.txt`，不可与 Remotion 并发；若缺失或报错自动降级 `edge-tts`，`rate="+18%"` / `atempo=1.18`）。然后严格按顺序先经 `silero-vad` 压缩长静音（句内 `80~150ms`、换气 `180~280ms`、幕间 `250~350ms`）、加 `15ms afade` 消除接缝爆音、`ffmpeg loudnorm` 两遍标准化人声至 **`-14 LUFS`（±1）**，最后对**最终音轨**调用 **`stable-ts` / Whisper** 执行字级强制对齐与置信度质检（产出 `<14` 字/行中文块、`highlightTimings` 与 UTF-8 无 BOM 标准逗号格式 **`en.srt`**；若某幕词级平均置信度 `<0.55` 或低置信词占比 `>0.35`，`audio_engine.py` 自动触发高步数 `steps=32` + 新随机种子单幕重试）。**严禁将 `AI` 替换为 `诶爱`、`爱诶`**；若 `[TTS QA WARN]` 相似度 `<0.92`，可加逗号清缓存重合成；
     - **单次整幕合成 + MD5 缓存**：按完整分镜幕（Scene）一次性合成与缓存（`.tts_cache/` 绑定 `ref_audio` 哈希与双轨分离），**严禁先对齐后裁切静音（否则字级时间戳全部偏移）**；
     - **9 首科技感 CC0 BGM 关键词自动路由与 Sidechain Ducking**：停用已归档的 `04_Upbeat_Marimba_Pop.mp3`，`/Users/caozhaorui/workspace/medias/templates/bgm_choices/` 现已扩充至 **9 首 CC0 曲目**（原 `01_Chill_Beat_Tech_CC0.mp3`、`02_Minimal_Lofi_Tech_CC0.mp3` + 新增快节奏科技感 `03_Upbeat_Tech_BeatOne_CC0.mp3`、`04_Synthwave_Pulse_Arpent_CC0.mp3`、`05_Tech_House_Drive_Backbeat_CC0.mp3`、`06_Cyberpunk_Glitch_BeatThee_CC0.mp3`、`07_Glitch_Beat_BitBitLoop_CC0.mp3`、`08_Energetic_Tech_Chronos_CC0.mp3`、`09_Upbeat_Pulse_Fireworks_CC0.mp3`）；未显式传 `--bgm` 时，`audio_engine.py` 会依据 `audioConfig.bgmStyle`（`upbeat_tech` / `upbeat` / `synthwave` / `cyberpunk` / `tech_house` / `glitch_beat` / `energetic` 等关键词）自动匹配对应曲目，**并相对上一期错开同曲连用**；BGM 经 `loudnorm` 标准化（默认目标 `-21.5 LUFS`，人声开口时经 `sidechaincompress` 压低至 `-20 ~ -28 LUFS` 区间），留白平滑回升、片尾淡出；
     - **点睛 Micro-SFX 混音（去掉重复翻页音）与时间码回填**：仅对显式配置的重点/数字 SFX 与 `triggerKeyword` 混音（自动抑制高频重复 `scene_start` 翻页声），把精确音频起止帧、`highlightTimings`、中文字幕块与 **`en.srt`** 自动回填/导出至 `storyboard-{HHMM}.json`、`voice_meta-{HHMM}.json` 与输出目录（同步保留 `subtitles.srt` / `subtitles.vtt`）。
  3. **备好 `asset` 截图素材**：按 `storyboard-{HHMM}.json` 下载或裁切局部文档截图/实录/配图至 `assets-{HHMM}/`（或 `public/` 静态挂载目录），确认无网址/地址栏/水印/伪造图。
  4. **纯组装 `registry.json` 11 大组件 + Zone 3 重点字幕 + `MainVideo`**：
     - 复用 `/Users/caozhaorui/workspace/medias/video-engine/src/remotion/registry.json` 11 大标准组件（`HookImpact`, `ChatDemo`, `DocZoomFocus`, `VisualMetaphor`, `CompareSplit`, `ActionCard` + 5 类高密度组件 `HeroMetric`, `EvidenceCard`, `TerminalLog`, `DiagramFlow`, `DataTrendChart`）与 `src/theme.ts`（背景叠加微弱网格与缓慢呼吸径向光晕，禁纯色死黑）、`Zone1Header`（顶部 `5%~21%` 区大号粗体主标题，**开场 Hook 窗口自动隐藏，且 `ChapterProgressBar` 默认不开启**）、`SceneTransition`（`@remotion/transitions` `slide`/`wipe`，禁纯 `fade` 叠字脏帧）、`BilingualSubtitle`（Zone 3 `76%~85%`、`bottomOffset = 310px` 纯中文 `56px` 大字，配合 `highlightTimings` 提前 `30ms` 触发 `pop_yellow`/`pill_red`/`pill_accent` 且缺失时静默降级）、`StaticBankMedia`（`BrollBackdrop` 动态按 `manifest.json` 实际 `durationSec` 循环防冻帧 / `ImageBankBackdrop`：支持第 1 幕 `HookImpact` 及中段 `.png`/`.jpg`/`.webp` 统一走 Remotion `<Img src={staticFile(path)} />` + Ken Burns `1.0->1.08` 缓动、`scrimOpacity=0.24`）及 `MainVideo`（每幕叠 `SceneCameraMicroPush` 微推防静态，默认 `introMs: 0` 零延迟冷启动）；
     - **严禁 >2.0s 静态卡片**：每 `1.5~2.0` 秒必须有画面状态变化（新元素入场/数字跳变/高亮扫过/镜头微推）；**严禁底部 15% 区域遮挡与右下角来源角标**；**Zone 2 宽度占满 `90%~94%` 屏宽（`992px`）水平居中**。
  5. **禁止直接跑完整 `remotion render`，先抽样静帧送审 Stage 5A**：
     - 组装完毕并确认 TypeScript/Remotion 无编译错误后，**严禁直接全量渲染最终 MP4**！先运行 `preview_keyframes.py` 生成片头 `0.2s`、每幕中点及 Beat 关键帧 PNG 与 `preview/manifest.json`：
       ```bash
       /Users/caozhaorui/workspace/medias/video-engine/.venv/bin/python3 /Users/caozhaorui/workspace/medias/video-engine/preview_keyframes.py \
         <storyboard-{HHMM}.json> \
         --composition MainVideo \
         --remotion-dir /Users/caozhaorui/workspace/medias/video-engine \
         --out-dir <preview_dir>
       ```
       立即将 `preview/manifest.json` 与 `preview/` 下全部 PNG 截图提交 Stage 5A。

### Stage 5A: 渲染前静帧快审 (`visual-qa-reviewer` · `gemini-4-neon-high`)
- **调度与降级路由（硬开关 4）**：通过 `swarm(action="add", name="visual-qa-reviewer", model="gemini-4-neon-high", ...)` 调度静帧快审（合并池水位紧张或 Neon 限流报错时，降级为 `gemini-4-neon-medium` 或 `gemini-4-helium-high`）。
- **硬开关 3（强制单次多图合审）**：严禁循环单张调用！主控必须把 `preview/manifest.json` 与 `preview/` 下全部 PNG 截图**打包放进同一轮请求**里交给 `visual-qa-reviewer`，按 [tech-video-review](file:///Users/caozhaorui/.gemini/config/skills/tech-video-review/SKILL.md) **Stage 5A** 6 条视觉红线一次性全片合审并输出规范 JSON。
- **硬开关 2（局部修复与熔断上限）**：
  - `PASS`：放行 Stage 4B 执行完整 `remotion render` 输出成片 MP4；
  - `FAIL`：按 JSON 中标明的 `sceneId` 局部打回 Stage 4B 定点修复并重抽对应静帧复审，**最多打回 2 次**；超过 2 次仍不通过立即停机报错交人工介入。

### Stage 5B: 完整渲染、`qc_check.sh` 与无状态成片终审 (`video-reviewer` · `gemini-4-helium-high`)
1. **完整渲染与自动化技术质检**：
   - Stage 5A 明确 `PASS` 后，`video-producer` 执行完整 `npx remotion render ...` 导出 `video-{HHMM}.mp4`（9:16 `1080x1920` H.264 + AAC），**将 `audio-{HHMM}/en.srt` 复制为输出目录 `en.srt`（与 `video-{HHMM}.mp4` 同目录，UTF-8 无 BOM + 英文逗号毫秒格式，供 YouTube/X 外挂挂载）**，并同步准备多平台发布清单 `video-{HHMM}.md`；如需为小红书单独输出 `3:4`（`1242×1656`）高点击率封面，可调用 `render_xhs_cards.py --storyboard <storyboard-{HHMM}.json> --video-cover --out <cover_out.png>` 一键渲染。
   - 运行自动化质检脚本（内置 0~0.5s 冷启动无死寂 `mean_volume >= -22 dB`、Zone 2 主舞台区域 `crop=1080:1018:0:422,freezedetect=n=-55dB:d=2.0` **`<= 2.0s` 防静止硬门禁**、`LRA >= 4.0 LU` 与硬切次数 `scene_cuts >= 6` 节奏检测〔`QC_STRICT_PACING=1` 时转硬阻断〕、`-14 LUFS ±1` 响度校验、词间无 `>300ms` 异常停顿、`en.srt` 校验、`360×640`/格高清 `contact_sheet.jpg` 与 15~25 行 `scene_summary.txt`）：
     ```bash
     /Users/caozhaorui/workspace/medias/video-engine/qc_check.sh <video_path> <qc_dir> <storyboard_or_voice_meta.json>
     ```
2. **硬开关 6（强制完全独立无状态终审与防漏审补强）**：
   - 主控必须**新开完全独立、不继承任何 Stage 4B 上下文的干净会话（严禁复用或 `fork` `video-producer`）**，通过 `swarm(action="add", name="video-reviewer", model="gemini-4-helium-high", ...)` 调度 `gemini-4-helium-high` 执行 `tech-video-review` **Stage 5B** 终审（第一道跨家族视觉审美已由 5A `neon-high` 完成；**600s 计时器到点仅记录耗时不中断仍在 `working` 的实例，仅当 `high` 明确报错/确认停滞或合并池水位紧张时才降级独立无状态 `gemini-4-helium-medium`**）；
   - **仅传入**：成片 `video-{HHMM}.mp4`（仅供 `ffprobe`/`ffmpeg` 与 `qc_check.sh` 命令行检测，**严禁对 `.mp4` 调用 `read_file` 防流超时，亦严禁读取 `qc_check.sh` 或 `.tsx` 源码**）、轻量混音轨 `audio-{HHMM}/master_audio.mp3`（供 `read_file` 试听）、**`qc_frames-{HHMM}/scene_summary.txt`**（替代首轮盲读上千行完整 `storyboard-{HHMM}.json`；仅某幕异常时再按行号局部读取）、`qc_check.sh` 报告、`qc_frames/`（必读 `360×640`/格 `contact_sheet.jpg`、`intro_02s.jpg` 与 **2~3 张代表性原尺寸 `frame_*.jpg`** 防漏审小字）与验收清单。
   - **长耗时节点计时与看门狗**：主控派发 Stage 4B（完整渲染/返工）时挂 `schedule(DurationSeconds=300, TimerCondition="any", ...)` 检查是否卡死（巡检进程一律用 `ps -eo pid,etime,comm` / `pgrep -l`，禁无过滤 `ps aux`；若 `video-producer` 上下文已偏重或已注入音频且超 6~8 分钟无新工具调用/无子进程，直接 `kill` 并新开干净 `video-producer-2` 接力）；派发 Stage 5B（成片终审）时挂 `schedule(DurationSeconds=600, TimerCondition="any", ...)` 作为**耗时观测计时器**——若 600s 内正常回传则自动取消（零开销），若 600s 计时器触发，主控唤醒后检查 `swarm(action="status")` 与 Worker 日志，**若其仍在 `working` 则仅记录“已超过 600s 仍在审校”并继续等待其完成，严禁直接 `kill` 中断**（最终交接汇报中记录 Stage 5B 实际总耗时）；仅在确认进程报错或停滞时才 `kill` 并降级独立无状态 `gemini-4-helium-medium`。
   - **终审把关重点**：遵循**事实完整度 > 视频时长**（弹性时长 **30–55 秒**：轻技巧 30–42s、深度机制 42–55s，硬上限 `<= 60s`，有效字数 150–240 字、深度机制弹性余量 `<= 290` 字；严禁为凑短砍核心事实，只砍废话、0.5s 开头静音和拖沓收尾）、含留白参考语速 **`4.2~5.8 字/秒`**、**0~0.5s 冷启动零死寂（`mean_volume >= -22.0 dB`）**、幕间 **`0.25~0.35s`**（默认 `300ms`）气口留白、`-14 LUFS ±1` 与 `15ms afade`、BGM `-20~-28 LUFS` 交替闪避、黑屏/静音/词间 `>300ms` 断层检测、试听 `AI`（禁 `诶爱`）与已标多音字/分词歧义/明显怪读兜底、**任意静态无变化时长 `<= 2.0 秒`（`>2.0s` 必拆多 Beat + ≥2 个高密度非列表组件）**、**首屏 `HookImpact` 全屏底图（开场无 `Zone1Header` 三重重复，默认不开启 `ChapterProgressBar`）**、**长串参数入 HUD 展示、取消结尾固定 6 秒 `ActionCard` 慢收尾**、**底部 15% 净空 + 纯中文硬字幕 `pop_yellow`/`pill_red` 高亮**、**外挂 `en.srt`（UTF-8 无 BOM + 英文逗号毫秒）同步归档**，以及 `video-{HHMM}.md` 发布清单齐全。
3. **熔断与归档交付**：
   - 终审 `REJECT` 打回 `video-producer` 返工（**最多返工 2 轮**；同一问题连续失败 2 次或 2 轮仍不通过立即停机按 `Blocked` 上报）。
   - 终审 `PASS` 后，归档至当日场次目录 `/Users/caozhaorui/workspace/medias/video/YYYY-MM-DD/`（`0945` 为早场，`1900` 为晚场，互不覆盖）：
     - 成片：`video-{HHMM}.mp4`
     - 外挂英文字幕：**`en.srt`**（UTF-8 无 BOM，基于第 3 步最终音轨生成，供 YouTube/X 手动或外部挂载）
     - 多平台发布清单与标题标签：`video-{HHMM}.md`（必须与成片同步输出：包含**主标题 + 备选标题（含小红书 ≤20 字版）**、**分平台精准话题标签**——明确限制**抖音 ≤5 个话题、快手 ≤4 个话题**、小红书/B站标签、简短简介/来源说明、**本期 BGM 曲目记录**、**下期埋钩待填**（结尾为下期埋钩型时记录待填问题与建议赛道，非埋钩型写 `无`）、**勾选平台「AI 生成」声明提醒**，以及**多平台同步分发禁用“独家/首发”提醒**；同步记录 `en.srt` 路径）
     - 中间工作产物暂存同目录供 Stage 6/调试核验，Stage 6 完成后由 Stage 7 清理。

### Stage 6 & Stage 7 合并收尾：多平台并行发布与自动清理 (`video-publisher` · `gemini-4-helium-medium`)
- **前置门禁**：仅在 Stage 5B 视频终审明确 **`PASS`** 后触发；未通过质检严禁进入本阶段。
- **并行调度与顺手清理规则（省主控唤醒轮次）**：由主控通过 `swarm(action="add", name="video-publisher", model="gemini-4-helium-medium", ...)` 调度，针对同一份已归档成片（`video-{HHMM}.mp4`）与发布清单（`video-{HHMM}.md`），**并行**触发各平台独立发布 Skill（互不阻塞；单个平台失败或未授权不影响其他平台继续发布），全部上传完毕后由 `video-publisher` 将发布状态/链接回写进 `video-{HHMM}.md` 并**顺手完成下述 Stage 7 工作目录与临时产物清理**，最后将完整汇总回传 `@coordinator` 呈报用户：
  1. **YouTube**：调用 **`publish-youtube-video`** Skill（[SKILL.md](file:///Users/caozhaorui/.gemini/config/skills/publish-youtube-video/SKILL.md)）自动发布至 YouTube Shorts。
  2. **抖音（Douyin）**：调用 **`publish-douyin-video`** Skill（[SKILL.md](file:///Users/caozhaorui/.gemini/config/skills/publish-douyin-video/SKILL.md)）通过 `social-auto-upload` 全自动发布至抖音（自动附加 `≤5` 话题与「内容由AI生成」自主声明）。
  3. **百家号（Baijiahao）**：调用 **`publish-baijiahao-video`** Skill（[SKILL.md](file:///Users/caozhaorui/.gemini/config/skills/publish-baijiahao-video/SKILL.md)）通过 `social-auto-upload` 全自动发布至百家号（自动生成 16:9 横版模糊衬底封面、附加 `≤5` 标签、合集 `科技观察哨` 与「含AI生成内容」声明）。
  4. **后续扩展平台**：待接入 B站、小红书等独立发布 Skill 后，直接并入本阶段并行清单同步触发（注：快手自动发布已停用，不再纳入 Stage 6 并行清单）。

### Stage 7: 工作目录与临时产物彻底清理（强制收尾与白名单保护）
- **触发时机**：必须在 Stage 5B 审核 **`PASS`** 且 Stage 6 全部平台发布流程执行完毕后再执行（发布脚本需读取 `video-{HHMM}.md`），默认由 `video-publisher` 在 Stage 6 末尾顺手执行完毕后回传结果（主控无需另起轮次二次清理），主控随后向用户呈报完整交接简报（选题依据、场次与时长、净语速与音效/Ducking 确认、5A/5B 审核结果、本地视频直达路径、`video-{HHMM}.md` 路径、各平台发布状态与链接）。
- **清理范围（仅保留成品视频 + 给用户看的 Markdown）**：
  1. **当日输出目录** `/Users/caozhaorui/workspace/medias/video/YYYY-MM-DD/`：删除本场次 `{HHMM}` 的全部工作目录与中间产物（包括 `assets-{HHMM}/`、`qc_frames-{HHMM}/`、`preview-{HHMM}/`、`preview/`、`audio-{HHMM}/`、`audio/`、`topic-{HHMM}.md`、`script-{HHMM}.md`、`storyboard-{HHMM}.json`、`voice_meta-{HHMM}.json`、`*-meta-{HHMM}.json`、`*-uploaded-{HHMM}.json`、`baijiahao-thumb-{HHMM}.jpg` 以及旧命名 `assets/`、`qc_frames/`），**最终只保留 `video-{HHMM}.mp4`、`en.srt`（外挂英文字幕）与 `video-{HHMM}.md`**（可在 `video-{HHMM}.md` 中顺手记录本期 BGM 曲目、外挂 `en.srt` 路径与各平台发布链接/状态，方便用户直接查阅与下期去重；不要在 `video-{HHMM}.md` 中保留指向已删除 `qc_frames` 的失效链接）。注意不要误删同日另一场次的成品。
  2. **渲染引擎与模板目录** `/Users/caozhaorui/workspace/medias/video-engine/` 与 `/Users/caozhaorui/workspace/medias/templates/`：仅删除本场次生成的临时目录与一次性调试脚本（如 `src-{HHMM}/`、`public-{HHMM}/`、`gen_voice_{HHMM}.py` 等），**严禁删除引擎共用工具、持久化工程组件库、素材库与依赖（强制白名单保护）**：
     - **必保目录与配置**：`.venv/`、**`.venv-mlx/`**、`node_modules/`、`lexicons/`、`social-auto-upload/`、**`src/`**（含 **`src/remotion/`** 及 **`src/remotion/registry.json`**）、**`public/`**（**严禁触碰持久化离线素材库 `public/assets/static_bank/` 及其 `manifest.json`、`broll_bank/`、`intro_bg/`、`icons_3d/`、`image_bank/`**）、**`assets/`**（含 **`assets/sfx/`**）、**`tsconfig.json`**、`package.json`、`package-lock.json`、**`.tts_cache/`**；
     - **必保核心脚本**：**`audio_engine.py`**、**`mlx_tts_worker.py`**、**`topic_dedup.py`**、**`script_lint.py`**、**`storyboard_lint.py`**、**`preview_keyframes.py`**、**`qc_check.sh`**、`render_intro.py`、**`render_xhs_cards.py`**、`upload_*.py`、`publish_*.py`、`toutiao_*.py`、`stock_search.py`、`bgm_search.py`、`tts_probe.py`；
     - **必保模板与音频素材**：`/Users/caozhaorui/workspace/medias/templates/sfx/`、`/Users/caozhaorui/workspace/medias/templates/bgm_choices/`、**`/Users/caozhaorui/workspace/medias/templates/voice_ref/`（`ref.wav`、`ref_punchy.wav`、`ref_steady.wav`、`ref.txt`）** 及固定片头模板文件（`video-intro-bg.jpg`、`video-intro-style-ref.jpg`）。
