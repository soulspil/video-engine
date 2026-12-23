import "../index.css";
import { registerRoot } from "remotion";
import { RemotionRoot } from "./Root";

registerRoot(RemotionRoot);

export { RemotionRoot, calculateMainVideoMetadata } from "./Root";
export {
  MainVideo,
  DEFAULT_STORYBOARD_PROPS,
  calculateStoryboardDurationFrames,
  getSceneDurationFrames,
} from "./MainVideo";
export type {
  MainVideoProps,
  StoryboardAsset,
  StoryboardCaptionToken,
  StoryboardComponentName,
  StoryboardScene,
  StoryboardSceneAudio,
  StoryboardSfxTrigger,
  StoryboardSubtitleItem,
  StoryboardVideoConfig,
} from "./MainVideo";

export {
  BilingualSubtitle,
  cleanEn,
  cleanZh,
} from "./components/BilingualSubtitle";
export type {
  BilingualSubtitleProps,
  SubtitlePlatformPreset,
} from "./components/BilingualSubtitle";

export { HookImpact } from "./components/HookImpact";
export type { HookImpactProps, HookSfxTrigger } from "./components/HookImpact";

export { ChatDemo } from "./components/ChatDemo";
export type { ChatDemoProps } from "./components/ChatDemo";

export { DocZoomFocus } from "./components/DocZoomFocus";
export type {
  DocAsset,
  DocFocusBox,
  DocZoomFocusProps,
} from "./components/DocZoomFocus";

export { VisualMetaphor } from "./components/VisualMetaphor";
export type { VisualMetaphorProps } from "./components/VisualMetaphor";
export { DarkCollageStage } from "./components/DarkCollageStage";
export type { DarkCollageStageProps } from "./components/DarkCollageStage";

export { CompareSplit } from "./components/CompareSplit";
export type { CompareSplitProps } from "./components/CompareSplit";

export { ActionCard } from "./components/ActionCard";
export type { ActionCardProps } from "./components/ActionCard";

export { DataTrendChart } from "./components/DataTrendChart";
export type {
  DataTrendChartProps,
  DataTrendPoint,
  DataTrendVariant,
} from "./components/DataTrendChart";

export { SettingsSpecCard } from "./components/SettingsSpecCard";
export type {
  SettingsHighlightStep,
  SettingsIconName,
  SettingsRowKind,
  SettingsRowStatus,
  SettingsSpecCardProps,
  SettingsSpecRow,
} from "./components/SettingsSpecCard";

export { BorderBeam } from "../components/BorderBeam";
export { AnimatedBeam } from "../components/AnimatedBeam";
export { SpotlightCard } from "../components/SpotlightCard";

export { default as templateRegistry } from "./registry.json";
