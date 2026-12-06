/**
 * Tech Watchtower 可复用影视级 Remotion 组件库与唯一视觉规范导出入口
 *
 * ============================================================================
 * 混合工作流：Alpha 透明通道图层导出命令说明（供剪映 / DaVinci / Premiere 混剪）
 * ============================================================================
 * 当仅需把 HUD 卡片、字幕、公式/词块标注层导出为带透明背景（Alpha）素材叠加在实录或 B-roll 上时，
 * 请不要挂载不透明背景（如 AmbientGridBg），并使用以下命令渲染透明视频：
 *
 * 1) ProRes 4444（推荐：无损级 Alpha 通道，DaVinci / Premiere / Final Cut / 剪映专业版首选）
 *    npx remotion render <entry> <CompositionId> out/overlay.mov \
 *      --codec=prores --prores-profile=4444 --pixel-format=yuva444p10le
 *
 * 2) WebM VP8 / VP9（体积更小，适用于跨平台透明叠层与网页预览）
 *    npx remotion render <entry> <CompositionId> out/overlay.webm \
 *      --codec=vp8 --pixel-format=yuva420p
 *    # 或 VP9：
 *    npx remotion render <entry> <CompositionId> out/overlay.webm \
 *      --codec=vp9 --pixel-format=yuva420p
 * ============================================================================
 */

// 唯一视觉规范与节奏校验工具
export {
  AMBIENT_MOOD_PALETTES,
  BENTO_CARD_SHADOW,
  BENTO_CARD_STYLE,
  COLORS,
  CONTENT_WIDTH,
  EASE_OUT_CUBIC,
  FONT_FAMILY,
  FPS,
  GRID_DOT_DEFAULT_OPACITY,
  HERO_TITLE_DURATION_FRAMES,
  HIGHLIGHT_FREEZE_FRAMES,
  LAYOUT,
  MAX_PRIMARY_TEXT_CHARS,
  SAFE_MARGIN_X,
  SPRING_CAMERA,
  SPRING_CRISP,
  SPRING_HEAVY,
  SPRING_HOOK,
  SUBTITLE_BOTTOM_OFFSET,
  SYMMETRIC_STAGE_STYLE,
  TERMINAL_CARD_SHADOW,
  THEME,
  VIDEO_HEIGHT,
  VIDEO_WIDTH,
  assertVisualRhythm,
  checkVisualRhythm,
  countPrimaryTextChars,
} from "./theme";
export type {
  SceneRhythmSpec,
  VisualRhythmCheckResult,
  VisualType,
} from "./theme";

// P0 声音工程与双语字幕组件
export { BilingualSubtitle, cleanEn, cleanZh } from "./components/BilingualSubtitle";
export type {
  BilingualSubtitleProps,
  SubtitlePlatformPreset,
} from "./components/BilingualSubtitle";

export { MicroSfx, getMicroSfxSrc } from "./components/MicroSfx";
export type { MicroSfxProps, MicroSfxType } from "./components/MicroSfx";

export {
  BgmTrack,
  computeBgmVolume,
} from "./components/BgmTrack";
export type {
  BgmTrackProps,
  CaptionRange,
  ComputeBgmVolumeOptions,
} from "./components/BgmTrack";

export { ChapterProgressBar } from "./components/ChapterProgressBar";
export type {
  ChapterProgressBarProps,
  ChapterSegment,
} from "./components/ChapterProgressBar";

export { MacTerminalCard } from "./components/MacTerminalCard";
export type {
  MacTerminalCardProps,
  TerminalLogLine,
} from "./components/MacTerminalCard";

// P1-P3 镜头思维与影视级视觉动效组件
export { AmbientGridBg } from "./components/AmbientGridBg";
export type { AmbientGridBgProps, AmbientMood } from "./components/AmbientGridBg";

export { HeroTitle } from "./components/HeroTitle";
export type { HeroTitleProps } from "./components/HeroTitle";

export {
  SceneTransition,
  TransitionSeries,
  calculateTransitionSeriesDuration,
  getSceneTransitionPresentation,
  linearTiming,
  slide,
  wipe,
} from "./components/SceneTransition";
export type {
  SceneTransitionItem,
  SceneTransitionKind,
  SceneTransitionProps,
} from "./components/SceneTransition";

export { DocSpotlight } from "./components/DocSpotlight";
export type { DocFocusRect, DocSpotlightProps } from "./components/DocSpotlight";

export { AIChatStream } from "./components/AIChatStream";
export type { AIChatStreamProps } from "./components/AIChatStream";

export { TokenSplitter } from "./components/TokenSplitter";
export type {
  NextTokenPrediction,
  TokenItem,
  TokenSplitterProps,
} from "./components/TokenSplitter";

export { ParticleAnalogy } from "./components/ParticleAnalogy";
export type {
  ParticleAnalogyMode,
  ParticleAnalogyProps,
} from "./components/ParticleAnalogy";

export { CameraCanvas } from "./components/CameraCanvas";
export type {
  CameraCanvasProps,
  CameraKeyframe,
  CameraNode,
} from "./components/CameraCanvas";

// 标准化多节拍分镜模板与 MainVideo 宿主编排（纯库导出，不调用 registerRoot）
export { HookImpact } from "./remotion/components/HookImpact";
export type {
  HookImpactProps,
  HookSfxTrigger,
} from "./remotion/components/HookImpact";

export { ChatDemo } from "./remotion/components/ChatDemo";
export type { ChatDemoProps } from "./remotion/components/ChatDemo";

export { DocZoomFocus } from "./remotion/components/DocZoomFocus";
export type {
  DocAsset,
  DocFocusBox,
  DocZoomFocusProps,
} from "./remotion/components/DocZoomFocus";

export { VisualMetaphor } from "./remotion/components/VisualMetaphor";
export type { VisualMetaphorProps } from "./remotion/components/VisualMetaphor";

export { CompareSplit } from "./remotion/components/CompareSplit";
export type {
  CompareSplitProps,
  CompareVariant,
} from "./remotion/components/CompareSplit";

export { ActionCard } from "./remotion/components/ActionCard";
export type { ActionCardProps } from "./remotion/components/ActionCard";

export { HeroMetric } from "./remotion/components/HeroMetric";
export type { HeroMetricProps, HeroMetricStatItem } from "./remotion/components/HeroMetric";

export { EvidenceCard } from "./remotion/components/EvidenceCard";
export type { EvidenceCardProps, EvidenceLineItem, EvidenceFocusBox } from "./remotion/components/EvidenceCard";

export { TerminalLog } from "./remotion/components/TerminalLog";
export type { TerminalLogProps, TerminalLogEntry, TerminalStatus } from "./remotion/components/TerminalLog";

export { DiagramFlow } from "./remotion/components/DiagramFlow";
export type { DiagramFlowProps, DiagramNodeItem, DiagramIconName } from "./remotion/components/DiagramFlow";

export { Zone1Header } from "./components/Zone1Header";
export type { Zone1HeaderProps } from "./components/Zone1Header";

export {
  MainVideo,
  DEFAULT_STORYBOARD_PROPS,
  calculateStoryboardDurationFrames,
  getSceneDurationFrames,
} from "./remotion/MainVideo";
export type {
  MainVideoProps,
  StoryboardAsset,
  StoryboardCaptionToken,
  StoryboardChapterConfig,
  StoryboardComponentName,
  StoryboardScene,
  StoryboardSceneAudio,
  StoryboardSfxTrigger,
  StoryboardSubtitleItem,
  StoryboardVideoConfig,
} from "./remotion/MainVideo";

export { RemotionRoot, calculateMainVideoMetadata } from "./remotion/Root";
export { default as templateRegistry } from "./remotion/registry.json";
