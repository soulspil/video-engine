import React, { useMemo, useState } from "react";
import {
  AbsoluteFill,
  Audio,
  Img,
  Sequence,
  interpolate,
  staticFile,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";
import {
  COLORS,
  FPS,
  SUBTITLE_BOTTOM_OFFSET,
  THEME_PRESETS,
  type ThemePresetId,
  VIDEO_HEIGHT,
  VIDEO_WIDTH,
} from "../theme";
import {
  AmbientGridBg,
  type AmbientMood,
} from "../components/AmbientGridBg";
import { BgmTrack, type CaptionRange } from "../components/BgmTrack";
import {
  ChapterProgressBar,
  type ChapterSegment,
} from "../components/ChapterProgressBar";
import { Zone1Header } from "../components/Zone1Header";
import {
  SceneTransition,
  type SceneTransitionItem,
  type SceneTransitionKind,
} from "../components/SceneTransition";
import {
  BilingualSubtitle,
  type HighlightTimingItem,
  type SubtitleHighlightInput,
  type SubtitlePlatformPreset,
} from "./components/BilingualSubtitle";
import { HookImpact, type HookImpactProps } from "./components/HookImpact";
import { ChatDemo, type ChatDemoProps } from "./components/ChatDemo";
import {
  DocZoomFocus,
  type DocZoomFocusProps,
} from "./components/DocZoomFocus";
import {
  VisualMetaphor,
  type VisualMetaphorProps,
} from "./components/VisualMetaphor";
import {
  CompareSplit,
  type CompareSplitProps,
} from "./components/CompareSplit";
import { ActionCard, type ActionCardProps } from "./components/ActionCard";
import { HeroMetric, type HeroMetricProps } from "./components/HeroMetric";
import {
  EvidenceCard,
  type EvidenceCardProps,
} from "./components/EvidenceCard";
import { TerminalLog, type TerminalLogProps } from "./components/TerminalLog";
import { DiagramFlow, type DiagramFlowProps } from "./components/DiagramFlow";
import {
  DataTrendChart,
  type DataTrendChartProps,
} from "./components/DataTrendChart";
import {
  SettingsSpecCard,
  type SettingsSpecCardProps,
} from "./components/SettingsSpecCard";
import {
  BrollBackdrop,
  DynamicIntroLayer,
  ImageBankBackdrop,
  resolveStaticBankSrc,
} from "./components/StaticBankMedia";

export type StoryboardComponentName =
  | "HookImpact"
  | "ChatDemo"
  | "DocZoomFocus"
  | "VisualMetaphor"
  | "CompareSplit"
  | "ActionCard"
  | "HeroMetric"
  | "EvidenceCard"
  | "TerminalLog"
  | "DiagramFlow"
  | "DataTrendChart"
  | "SettingsSpecCard";

export type StoryboardSubtitleItem = {
  zh: string;
  en?: string;
  highlights?: SubtitleHighlightInput[];
  highlightTimings?: HighlightTimingItem[];
  startFrame?: number;
  endFrame?: number;
  startMs?: number;
  endMs?: number;
  /** 转折/警示句前自动插入的静音气口帧数（如 7~8 帧 ≈ 0.25s） */
  pauseBeforeFrames?: number;
};

export type StoryboardCaptionToken = {
  text?: string;
  word?: string;
  startMs?: number;
  endMs?: number;
  offset_ms?: number;
  duration_ms?: number;
  startFrame?: number;
  endFrame?: number;
};

export type StoryboardSfxTrigger = {
  sound?: string;
  type?: string;
  atMs?: number;
  offsetMs?: number;
  atFrame?: number;
  volume?: number;
};

export type StoryboardSceneAudio = {
  audioPath?: string;
  publicPath?: string;
  durationMs?: number;
  durationInFrames?: number;
  speechDurationMs?: number;
  pauseAfterMs?: number;
  pauseBeforeFrames?: number;
  startMs?: number;
  endMs?: number;
  startFrame?: number;
  endFrame?: number;
  captions?: StoryboardCaptionToken[];
  sfxTriggersMs?: StoryboardSfxTrigger[];
};

export type StoryboardAsset = {
  required?: boolean;
  type?: string;
  path?: string;
  focusTarget?: string;
  brollPath?: string;
  iconPath?: string;
  imagePath?: string;
};

export type StoryboardChapterConfig = {
  label: string;
  startSceneIndex?: number;
  endSceneIndex?: number;
  startScene?: number;
  endScene?: number;
  startFrame?: number;
  endFrame?: number;
};

export type StoryboardScene = {
  /** 标准分镜 ID（优先使用 sceneId，向下兼容 id） */
  sceneId?: string;
  id?: string;
  /** 标准模板名（优先使用 visualTemplate，向下兼容 component） */
  visualTemplate?: StoryboardComponentName;
  component?: StoryboardComponentName;
  /** 标准模板参数（优先使用 templateProps，向下兼容 props） */
  templateProps?: Record<string, unknown>;
  props?: Record<string, unknown>;
  /** 所属章节名称（如 "痛点" / "原理" / "避坑"） */
  chapter?: string;
  /** Zone 1 顶部主标题覆盖（缺省则从模板标题/onScreenText 自动提取） */
  zone1Title?: string;
  /** Zone 1 顶部小号副标题/标签说明 */
  zone1Subtitle?: string;
  /** Zone 1 亮黄高亮词 */
  zone1Highlights?: string[];
  narration?: string;
  visualDirection?: string;
  onScreenText?: string[];
  pauseAfterMs?: number;
  /** 转折/警示句开场前插入的静音气口帧数（推荐 7~8 帧，约 0.25 秒） */
  pauseBeforeFrames?: number;
  transitionIn?: SceneTransitionKind;
  transitionDurationInFrames?: number;
  mood?: AmbientMood | string;
  asset?: StoryboardAsset;
  background?: {
    type?: string;
    path?: string;
    scrimOpacity?: number;
  };
  subtitles?: StoryboardSubtitleItem[];
  audio?: StoryboardSceneAudio | null;
  sfxTriggersMs?: StoryboardSfxTrigger[];
};

export type StoryboardVideoConfig = {
  width?: number;
  height?: number;
  fps?: number;
  introMs?: number;
  introImagePath?: string;
  introBgVideo?: string;
  introBgPath?: string;
  introTitleTop?: string;
  introTitleHighlight?: string;
  introSubtitleZh?: string;
  introSubtitleEn?: string;
  transitionFrames?: number;
  subtitleBottomOffset?: number;
  platformPreset?: SubtitlePlatformPreset;
  bgmPath?: string;
  showChapterBar?: boolean;
  themePreset?: ThemePresetId;
  chapters?: readonly StoryboardChapterConfig[];
  heroTitle?: {
    title?: string;
    kicker?: string;
    highlights?: string[];
    durationInFrames?: number;
    exitMode?: "watermark" | "hide";
  };
};

export type MainVideoProps = {
  schemaVersion?: string;
  episodeId?: string;
  sourceScript?: string;
  title?: string;
  meta?: {
    topic?: string;
    date?: string;
    session?: string;
    version?: string;
  };
  videoConfig?: StoryboardVideoConfig;
  audioConfig?: {
    bgmStyle?: string;
    bgmVolume?: number;
    duckingVolume?: number;
    emphasisFrames?: readonly number[];
    sfxSrc?: string;
    subDropSfxPath?: string;
    sfxVolume?: number;
  };
  chapters?: readonly StoryboardChapterConfig[];
  emphasisFrames?: readonly number[];
  scenes: StoryboardScene[];
  masterAudioPath?: string;
  masterAudioPublicPath?: string;
  introImagePublicPath?: string;
  enableAudio?: boolean;
  platformPreset?: SubtitlePlatformPreset;
};

const getSceneId = (scene: StoryboardScene, index = 0): string =>
  scene.sceneId ?? scene.id ?? `scene_${index + 1}`;

const getSceneComponent = (
  scene: StoryboardScene
): StoryboardComponentName | undefined => scene.visualTemplate ?? scene.component;

const getSceneProps = (scene: StoryboardScene): Record<string, unknown> =>
  scene.templateProps ?? scene.props ?? {};

const ALTERNATING_TRANSITIONS: readonly SceneTransitionKind[] = [
  "slide-left",
  "wipe-left",
  "slide-up",
  "wipe-right",
  "slide-left",
  "wipe-up",
];

const stripNarrationMarkup = (text: string): string => {
  return text
    .replace(/\{([^{}|]+)\|[^}]+\}/g, "$1")
    .replace(/\[留白[^\]]*\]/g, "")
    .replace(/[，。！？、；：“”‘’（）()《》【】\[\]—…·,.;:!?\"'\s-]/g, "");
};

const getUnbakedPauseBeforeFrames = (scene: StoryboardScene): number => {
  if (typeof scene.audio?.pauseBeforeFrames === "number") {
    return 0;
  }
  if (
    typeof scene.pauseBeforeFrames === "number" &&
    Number.isFinite(scene.pauseBeforeFrames) &&
    scene.pauseBeforeFrames > 0
  ) {
    return Math.round(scene.pauseBeforeFrames);
  }
  return 0;
};

/**
 * 计算单幕精确帧数：优先使用 audio.durationInFrames / audio.durationMs / props.durationInFrames，
 * 若配置了 pauseBeforeFrames 且尚未在 audio 中预留，则自动叠加气口帧数。
 */
export const getSceneDurationFrames = (
  scene: StoryboardScene,
  fps: number = FPS
): number => {
  const sceneProps = getSceneProps(scene);
  const unbakedPauseBefore = getUnbakedPauseBeforeFrames(scene);
  const subtitlePauses = (scene.subtitles ?? []).reduce(
    (acc, s) =>
      acc +
      (typeof s.pauseBeforeFrames === "number" && s.pauseBeforeFrames > 0
        ? Math.round(s.pauseBeforeFrames)
        : 0),
    0
  );

  if (
    typeof scene.audio?.durationInFrames === "number" &&
    Number.isFinite(scene.audio.durationInFrames) &&
    scene.audio.durationInFrames > 0
  ) {
    return Math.max(
      15,
      Math.round(scene.audio.durationInFrames) + unbakedPauseBefore
    );
  }
  if (
    typeof scene.audio?.durationMs === "number" &&
    Number.isFinite(scene.audio.durationMs) &&
    scene.audio.durationMs > 0
  ) {
    return Math.max(
      15,
      Math.round((scene.audio.durationMs / 1000) * fps) + unbakedPauseBefore
    );
  }
  if (
    typeof sceneProps.durationInFrames === "number" &&
    Number.isFinite(sceneProps.durationInFrames) &&
    sceneProps.durationInFrames > 0
  ) {
    return Math.max(
      15,
      Math.round(sceneProps.durationInFrames) + unbakedPauseBefore
    );
  }

  const spokenChars = stripNarrationMarkup(scene.narration ?? "").length;
  const speechSec = Math.max(1.8, spokenChars / 4.2);
  const pauseSec = Math.max(0, scene.pauseAfterMs ?? 400) / 1000;
  return Math.max(
    30,
    Math.round((speechSec + pauseSec) * fps) +
      unbakedPauseBefore +
      subtitlePauses
  );
};

const getSafeTransitionOverlap = (
  prevFrames: number,
  currFrames: number,
  requestedOverlap: number
): number => {
  return Math.max(
    0,
    Math.min(
      Math.round(requestedOverlap),
      Math.floor(prevFrames / 2),
      Math.floor(currFrames / 2)
    )
  );
};

/**
 * 累加全部幕纯时长（当使用 TransitionSeries 过渡时，i>0 幕 Sequence 会补偿 +overlap 帧作为进场，
 * 确保总视频帧数与顺序拼接的 master_audio.mp3 完全一致，零累计音画漂移）。
 */
export const calculateStoryboardDurationFrames = (
  props: Partial<MainVideoProps> | undefined
): number => {
  const scenes = props?.scenes ?? [];
  if (scenes.length === 0) {
    return 150;
  }

  const fps = props?.videoConfig?.fps ?? FPS;
  const introFrames =
    typeof props?.videoConfig?.introMs === "number" &&
    props.videoConfig.introMs > 0
      ? Math.round((props.videoConfig.introMs / 1000) * fps)
      : 0;
  const durations = scenes.map((sc) => getSceneDurationFrames(sc, fps));
  const total = durations.reduce((acc, d) => acc + d, 0) + introFrames;
  return Math.max(30, total);
};

/**
 * 安全解析位于 public/ 下或远程可访问的静态资源路径；
 * 对不存在于 public/ 的本地绝对路径返回 null，防止预览抽帧因 404 崩溃。
 */
const resolvePublicAssetSrc = (rawPath?: string): string | null => {
  if (!rawPath) {
    return null;
  }
  const trimmed = rawPath.trim();
  if (!trimmed) {
    return null;
  }
  if (/^(https?:|data:|blob:)/i.test(trimmed)) {
    return trimmed;
  }
  const publicMatch = trimmed.match(/\/public\/(.+)$/);
  if (publicMatch && publicMatch[1]) {
    try {
      return staticFile(publicMatch[1]);
    } catch {
      return null;
    }
  }
  if (trimmed.startsWith("public/")) {
    try {
      return staticFile(trimmed.slice("public/".length));
    } catch {
      return null;
    }
  }
  if (/^\/(?:Users|tmp|var|etc|home|opt)\//.test(trimmed)) {
    return null;
  }
  try {
    return staticFile(trimmed.replace(/^\/+/, ""));
  } catch {
    return null;
  }
};

type SubtitleSpan = {
  item: StoryboardSubtitleItem;
  startFrame: number;
  endFrame: number;
};

const normalizeAlignText = (text: string): string => {
  return text
    .replace(/\{([^{}|]+)\|[^}]+\}/g, "$1")
    .replace(/[^\u4e00-\u9fffA-Za-z0-9]/g, "")
    .toLowerCase();
};

const computeSubtitleTimeline = (
  subtitles: readonly StoryboardSubtitleItem[] | undefined,
  sceneFrames: number,
  fps: number,
  audio?: StoryboardSceneAudio,
  pauseAfterMs?: number,
  extraPauseBeforeFrames = 0
): SubtitleSpan[] => {
  if (!subtitles || subtitles.length === 0) {
    return [];
  }

  const allHaveExplicitBounds = subtitles.every(
    (s) =>
      (typeof s.startFrame === "number" && typeof s.endFrame === "number") ||
      (typeof s.startMs === "number" && typeof s.endMs === "number")
  );
  if (allHaveExplicitBounds) {
    return subtitles
      .map((item) => {
        const rawStart =
          typeof item.startFrame === "number"
            ? item.startFrame
            : Math.round(((item.startMs ?? 0) / 1000) * fps);
        const rawEnd =
          typeof item.endFrame === "number"
            ? item.endFrame
            : Math.round(((item.endMs ?? 0) / 1000) * fps);
        const startFrame = Math.max(0, Math.min(sceneFrames - 1, rawStart));
        const endFrame = Math.max(
          startFrame + 1,
          Math.min(sceneFrames, rawEnd)
        );
        return { item, startFrame, endFrame };
      })
      .filter((span) => span.endFrame > span.startFrame);
  }

  const rawCaptions = audio?.captions ?? [];
  const normalizedCaptions = rawCaptions
    .map((tok) => {
      const tokenText = normalizeAlignText(tok.text ?? tok.word ?? "");
      const startMs =
        typeof tok.startMs === "number"
          ? tok.startMs
          : typeof tok.offset_ms === "number"
            ? tok.offset_ms
            : undefined;
      const endMs =
        typeof tok.endMs === "number"
          ? tok.endMs
          : typeof tok.offset_ms === "number" &&
              typeof tok.duration_ms === "number"
            ? tok.offset_ms + tok.duration_ms
            : undefined;
      const startFrame =
        typeof tok.startFrame === "number"
          ? tok.startFrame
          : startMs !== undefined
            ? Math.round((startMs / 1000) * fps)
            : undefined;
      const endFrame =
        typeof tok.endFrame === "number"
          ? tok.endFrame
          : endMs !== undefined
            ? Math.round((endMs / 1000) * fps)
            : undefined;
      return {
        text: tokenText,
        startFrame,
        endFrame,
      };
    })
    .filter(
      (c): c is { text: string; startFrame: number; endFrame: number } =>
        c.startFrame !== undefined && c.endFrame !== undefined
    );

  if (normalizedCaptions.length > 0) {
    const firstCapStart = Math.max(
      0,
      normalizedCaptions[0].startFrame + extraPauseBeforeFrames
    );
    const lastCapEnd = Math.min(
      sceneFrames,
      Math.max(
        firstCapStart + subtitles.length,
        normalizedCaptions[normalizedCaptions.length - 1].endFrame +
          extraPauseBeforeFrames
      )
    );

    let capCursor = 0;
    const capRanges: Array<{
      start: number;
      end: number;
      midStartF: number;
      midEndF: number;
    }> = [];
    for (const c of normalizedCaptions) {
      const len = Math.max(1, c.text.length);
      capRanges.push({
        start: capCursor,
        end: capCursor + len,
        midStartF: c.startFrame + extraPauseBeforeFrames,
        midEndF:
          Math.max(c.startFrame + 1, c.endFrame) + extraPauseBeforeFrames,
      });
      capCursor += len;
    }

    const totalSubNormLen = subtitles.reduce(
      (acc, s) => acc + Math.max(1, normalizeAlignText(s.zh).length),
      0
    );

    if (capCursor > 0 && totalSubNormLen > 0) {
      const spans: SubtitleSpan[] = [];
      let subAcc = 0;
      let prevEnd = firstCapStart;

      for (let i = 0; i < subtitles.length; i++) {
        const subLen = Math.max(1, normalizeAlignText(subtitles[i].zh).length);
        const startRatio = subAcc / totalSubNormLen;
        const endRatio = (subAcc + subLen) / totalSubNormLen;
        subAcc += subLen;

        const targetCharStart = startRatio * capCursor;
        const targetCharEnd = endRatio * capCursor;

        const startCap =
          capRanges.find((r) => r.end >= targetCharStart) ?? capRanges[0];
        const endCap =
          capRanges.find((r) => r.end >= targetCharEnd) ??
          capRanges[capRanges.length - 1];

        const subPause =
          typeof subtitles[i].pauseBeforeFrames === "number" &&
          subtitles[i].pauseBeforeFrames! > 0
            ? Math.round(subtitles[i].pauseBeforeFrames!)
            : 0;

        const startFrame =
          (i === 0 ? Math.max(0, startCap.midStartF) : prevEnd) + subPause;
        const rawEnd =
          i === subtitles.length - 1
            ? lastCapEnd
            : Math.min(
                lastCapEnd - (subtitles.length - 1 - i),
                Math.max(startFrame + 2, endCap.midEndF)
              );
        const endFrame = Math.max(startFrame + 1, rawEnd);
        spans.push({ item: subtitles[i], startFrame, endFrame });
        prevEnd = endFrame;
      }
      return spans;
    }
  }

  const totalSubPauseFrames = subtitles.reduce(
    (acc, s) =>
      acc +
      (typeof s.pauseBeforeFrames === "number" && s.pauseBeforeFrames > 0
        ? Math.round(s.pauseBeforeFrames)
        : 0),
    0
  );
  const availableFrames = Math.max(
    subtitles.length * 4,
    sceneFrames - extraPauseBeforeFrames
  );
  const speechEndFrame =
    typeof audio?.speechDurationMs === "number" && audio.speechDurationMs > 0
      ? Math.min(
          sceneFrames,
          extraPauseBeforeFrames +
            Math.max(12, Math.round((audio.speechDurationMs / 1000) * fps))
        )
      : extraPauseBeforeFrames +
        Math.max(
          Math.min(availableFrames, subtitles.length * 4 + totalSubPauseFrames),
          availableFrames -
            Math.min(
              Math.floor(availableFrames * 0.25),
              Math.round(((pauseAfterMs ?? 0) / 1000) * fps * 0.6)
            )
        );

  const speakBudget = Math.max(
    subtitles.length * 2,
    speechEndFrame - extraPauseBeforeFrames - totalSubPauseFrames
  );

  const weights = subtitles.map((s) =>
    Math.max(1, normalizeAlignText(s.zh).length)
  );
  const totalWeight = weights.reduce((a, b) => a + b, 0);

  const spans: SubtitleSpan[] = [];
  let cursor = extraPauseBeforeFrames;
  for (let i = 0; i < subtitles.length; i++) {
    const subPause =
      typeof subtitles[i].pauseBeforeFrames === "number" &&
      subtitles[i].pauseBeforeFrames! > 0
        ? Math.round(subtitles[i].pauseBeforeFrames!)
        : 0;
    const startFrame = cursor + subPause;
    const isLast = i === subtitles.length - 1;
    const remaining = subtitles.length - 1 - i;
    const rawFrames = Math.round((weights[i] / totalWeight) * speakBudget);
    const endFrame = isLast
      ? Math.max(startFrame + 1, speechEndFrame)
      : Math.min(
          speechEndFrame - remaining,
          Math.max(startFrame + 2, startFrame + rawFrames)
        );
    spans.push({ item: subtitles[i], startFrame, endFrame });
    cursor = endFrame;
  }

  return spans;
};

const inferSceneMood = (scene: StoryboardScene): AmbientMood => {
  const rawMood =
    typeof scene.mood === "string" ? scene.mood.trim().toLowerCase() : "";
  if (rawMood === "normal" || rawMood === "warning" || rawMood === "insight") {
    return rawMood;
  }
  if (
    rawMood === "alert" ||
    rawMood === "tense" ||
    rawMood === "urgent" ||
    rawMood === "danger"
  ) {
    return "warning";
  }
  if (rawMood === "focus" || rawMood === "highlight" || rawMood === "bright") {
    return "insight";
  }
  if (rawMood === "calm" || rawMood === "neutral") {
    return "normal";
  }
  switch (getSceneComponent(scene)) {
    case "HookImpact":
    case "ChatDemo":
      return "warning";
    case "DocZoomFocus":
    case "ActionCard":
      return "insight";
    case "VisualMetaphor":
    case "CompareSplit":
    default:
      return "normal";
  }
};

const normalizeSfxTriggers = (
  scene: StoryboardScene,
  leadInMs = 0
): Array<{ sound: string; atMs: number }> | undefined => {
  const sceneProps = getSceneProps(scene);
  const rawList =
    (sceneProps.sfxTriggersMs as StoryboardSfxTrigger[] | undefined) ??
    scene.sfxTriggersMs ??
    scene.audio?.sfxTriggersMs;
  if (!rawList || !Array.isArray(rawList)) {
    return undefined;
  }
  return rawList
    .map((item) => ({
      sound: String(item.sound ?? item.type ?? "pop"),
      atMs: Math.max(0, Number(item.atMs ?? item.offsetMs ?? 0) + leadInMs),
    }))
    .filter((item) => Number.isFinite(item.atMs));
};

const offsetStepTriggersMs = (
  raw: unknown,
  leadInMs: number
): readonly number[] | undefined => {
  if (!Array.isArray(raw) || raw.length === 0) {
    return undefined;
  }
  return raw
    .map((ms) => Math.max(0, Number(ms) + leadInMs))
    .filter((ms) => Number.isFinite(ms));
};

const renderSceneTemplate = (
  scene: StoryboardScene,
  sceneFrames: number,
  soundEnabled: boolean,
  leadInMs = 0,
  compareOccurrenceIndex = 0
): React.ReactNode => {
  const propsObj = getSceneProps(scene);
  const sharedRuntime = {
    durationInFrames: sceneFrames,
    captions: scene.audio?.captions,
    sfxTriggersMs: normalizeSfxTriggers(scene, leadInMs),
    narration: scene.narration,
    soundEnabled,
  };

  switch (getSceneComponent(scene)) {
    case "HookImpact": {
      const p = {
        headline: String(propsObj.headline ?? scene.narration ?? "核心痛点"),
        ...(propsObj as Partial<HookImpactProps>),
        ...sharedRuntime,
      };
      return <HookImpact {...p} />;
    }
    case "ChatDemo": {
      const p = {
        userPrompt: String(propsObj.userPrompt ?? "请按要求生成内容"),
        aiResponse: String(propsObj.aiResponse ?? scene.narration ?? ""),
        ...(propsObj as Partial<ChatDemoProps>),
        ...sharedRuntime,
      };
      return <ChatDemo {...p} />;
    }
    case "DocZoomFocus": {
      const mergedAsset =
        (propsObj.asset as DocZoomFocusProps["asset"] | undefined) ??
        scene.asset;
      const p = {
        zoomScale:
          typeof propsObj.zoomScale === "number" ? propsObj.zoomScale : 2.4,
        calloutLabel: String(
          propsObj.calloutLabel ?? mergedAsset?.focusTarget ?? "核心机制"
        ),
        ...(propsObj as Partial<DocZoomFocusProps>),
        asset: mergedAsset,
        ...sharedRuntime,
      };
      return <DocZoomFocus {...p} />;
    }
    case "VisualMetaphor": {
      const mergedAsset =
        (propsObj.asset as VisualMetaphorProps["asset"] | undefined) ??
        scene.asset;
      const offsetSteps = offsetStepTriggersMs(propsObj.stepTriggersMs, leadInMs);
      const p = {
        metaphorType: String(propsObj.metaphorType ?? "token_split"),
        metricLabel: String(propsObj.metricLabel ?? "底层机制拆解"),
        ...(propsObj as Partial<VisualMetaphorProps>),
        ...(offsetSteps ? { stepTriggersMs: offsetSteps } : {}),
        asset: mergedAsset,
        ...sharedRuntime,
      };
      return <VisualMetaphor {...p} />;
    }
    case "CompareSplit": {
      // 同一视频内自动交替两种对比 Bento 变体，防止模板视觉重复
      const autoVariant =
        compareOccurrenceIndex % 2 === 1 ? "horizontal-bars" : "split-cards";
      const p = {
        leftTitle: String(propsObj.leftTitle ?? "常见做法"),
        leftMetric: String(propsObj.leftMetric ?? "低效"),
        rightTitle: String(propsObj.rightTitle ?? "推荐方案"),
        rightMetric: String(propsObj.rightMetric ?? "精准"),
        variant:
          (propsObj.variant as CompareSplitProps["variant"]) ?? autoVariant,
        ...(propsObj as Partial<CompareSplitProps>),
        ...sharedRuntime,
      };
      return <CompareSplit {...p} />;
    }
    case "ActionCard": {
      const rawSteps = Array.isArray(propsObj.steps)
        ? propsObj.steps.map((s) => String(s))
        : ["先定约束", "再做校验"];
      const p = {
        steps: rawSteps,
        ...(propsObj as Partial<ActionCardProps>),
        ...sharedRuntime,
      };
      return <ActionCard {...p} />;
    }
    case "HeroMetric": {
      const p: HeroMetricProps = {
        value: typeof propsObj.value === "number" ? propsObj.value : 36,
        label: String(propsObj.label ?? "核心实测指标"),
        ...(propsObj as Partial<HeroMetricProps>),
        durationInFrames: sceneFrames,
      };
      return <HeroMetric {...p} />;
    }
    case "EvidenceCard": {
      const p: EvidenceCardProps = {
        title: String(propsObj.title ?? "实测证据对比"),
        ...(propsObj as Partial<EvidenceCardProps>),
        durationInFrames: sceneFrames,
      };
      return <EvidenceCard {...p} />;
    }
    case "TerminalLog": {
      const rawLines = Array.isArray(propsObj.lines)
        ? (propsObj.lines as TerminalLogProps["lines"])
        : ["初始化实时检测环境", "输出校验结果"];
      const p: TerminalLogProps = {
        lines: rawLines,
        ...(propsObj as Partial<TerminalLogProps>),
        durationInFrames: sceneFrames,
      };
      return <TerminalLog {...p} />;
    }
    case "DiagramFlow": {
      const rawNodes: DiagramFlowProps["nodes"] = Array.isArray(propsObj.nodes)
        ? (propsObj.nodes as DiagramFlowProps["nodes"])
        : [
            { label: "输入指令", sublabel: "提示文本", icon: "sparkles" },
            { label: "模型推理", sublabel: "按词块接龙", icon: "cpu" },
            { label: "工具校验", sublabel: "精确执行", icon: "check" },
          ];
      const offsetSteps = offsetStepTriggersMs(propsObj.stepTriggersMs, leadInMs);
      const p: DiagramFlowProps = {
        nodes: rawNodes,
        ...(propsObj as Partial<DiagramFlowProps>),
        ...(offsetSteps ? { stepTriggersMs: offsetSteps } : {}),
        captions: scene.audio?.captions,
        durationInFrames: sceneFrames,
      };
      return <DiagramFlow {...p} />;
    }
    case "DataTrendChart": {
      const rawPoints: DataTrendChartProps["points"] = Array.isArray(propsObj.points)
        ? (propsObj.points as DataTrendChartProps["points"])
        : [
            { label: "0%", value: 25 },
            { label: "50%", value: 95, highlight: true, note: "峰值" },
            { label: "80%", value: 42 },
            { label: "100%", value: 12 },
          ];
      const p: DataTrendChartProps = {
        title: String(propsObj.title ?? "核心数据趋势实测"),
        points: rawPoints,
        ...(propsObj as Partial<DataTrendChartProps>),
        durationInFrames: sceneFrames,
      };
      return <DataTrendChart {...p} />;
    }
    case "SettingsSpecCard": {
      const rawRows: SettingsSpecCardProps["rows"] = Array.isArray(propsObj.rows)
        ? (propsObj.rows as SettingsSpecCardProps["rows"])
        : [
            { label: "功能开关", kind: "toggle", enabled: true },
            { label: "参数规格", kind: "param", value: "以官方参数为准" },
          ];
      const p: SettingsSpecCardProps = {
        title: String(propsObj.title ?? "设置与参数对照"),
        rows: rawRows,
        ...(propsObj as Partial<SettingsSpecCardProps>),
        durationInFrames: sceneFrames,
      };
      return <SettingsSpecCard {...p} />;
    }
    default:
      return null;
  }
};

/** Anti-Static 微镜头推进：每幕持续温和推进 scale 1.0 -> 1.03 + 微幅呼吸感 */
const SceneCameraMicroPush: React.FC<{
  durationInFrames: number;
  children: React.ReactNode;
}> = ({ durationInFrames, children }) => {
  const frame = useCurrentFrame();
  const baseScale = interpolate(
    frame,
    [0, Math.max(1, durationInFrames)],
    [1.0, 1.026],
    { extrapolateLeft: "clamp", extrapolateRight: "clamp" }
  );
  const breath = 0.003 * Math.sin((frame / 45) * Math.PI * 2);
  return (
    <AbsoluteFill
      style={{
        transform: `scale(${(baseScale + breath).toFixed(4)})`,
        transformOrigin: "50% 48%",
      }}
    >
      {children}
    </AbsoluteFill>
  );
};

export const DEFAULT_STORYBOARD_PROPS: MainVideoProps = {
  meta: {
    topic: "为什么让AI写300字它总写出600字？",
    date: "2026-11-20",
    session: "1900",
    version: "2.0",
  },
  videoConfig: {
    width: VIDEO_WIDTH,
    height: VIDEO_HEIGHT,
    fps: FPS,
    transitionFrames: 12,
    subtitleBottomOffset: SUBTITLE_BOTTOM_OFFSET,
    platformPreset: "bilingual",
  },
  audioConfig: {
    bgmVolume: 0.14,
    duckingVolume: 0.06,
  },
  enableAudio: true,
  scenes: [
    {
      id: "scene_01_hook",
      chapter: "痛点",
      component: "HookImpact",
      props: {
        headline: "300字 → 600字",
        badge: "共计298字 ✓",
      },
      narration: "让AI写300字，它硬憋出600字，末尾还敢标共计298字。",
      pauseAfterMs: 400,
      subtitles: [
        {
          zh: "让AI写300字，它硬憋出600字",
          en: "Ask AI for 300 words, get 600 instead",
          highlights: ["600字"],
        },
        {
          zh: "末尾还敢标共计298字",
          en: "Yet it boldly claims 298 words total",
          highlights: ["298字"],
        },
      ],
    },
    {
      id: "scene_02_chat",
      chapter: "痛点",
      component: "ChatDemo",
      props: {
        userPrompt: "请严格用300字总结这段产品复盘",
        aiResponse:
          "本次项目复盘主要围绕三个维度展开：首先在用户增长侧，我们通过优化新手指引流程提升了首日留存率；其次在研发效能方面，自动化流水线缩短了回归周期，同时降低了人工排查成本；最后在后续规划上，我们将持续完善指标监控与异常告警机制，确保每个版本上线前都能完成全链路核验与灰度放量。",
        counterTarget: 300,
        counterActual: 600,
        warningLabel: "字数失控",
      },
      narration: "真不是它故意不听话，而是大模型压根看不见字。",
      pauseAfterMs: 400,
      subtitles: [
        {
          zh: "真不是它故意不听话",
          en: "It isn't disobeying you on purpose",
          highlights: ["不听话"],
        },
        {
          zh: "而是大模型压根看不见字",
          en: "Large models simply cannot see words",
          highlights: ["看不见字"],
        },
      ],
    },
    {
      id: "scene_03_doc",
      chapter: "原理",
      component: "DocZoomFocus",
      pauseBeforeFrames: 8,
      props: {
        zoomScale: 2.4,
        calloutLabel: "按词块而非按字生成",
        focusBox: { x: 0.54, y: 0.48, width: 0.62, height: 48 },
        asset: {
          required: false,
          type: "code",
          focusTarget: "1 Token ≈ 1.5 ~ 2.0 汉字（词块切片）",
        },
      },
      narration: "翻开底层机制就知道，输入全被切成了词块编号。",
      pauseAfterMs: 400,
      subtitles: [
        {
          zh: "翻开底层机制就知道",
          en: "Look under the hood to see why",
          highlights: ["底层机制"],
        },
        {
          zh: "输入全被切成了词块编号",
          en: "Every input is split into token IDs",
          highlights: ["词块编号"],
        },
      ],
    },
    {
      id: "scene_04_metaphor",
      chapter: "原理",
      component: "VisualMetaphor",
      props: {
        metaphorType: "token_split",
        metricLabel: "按词块顺着概率往下接",
        dynamicRange: "按|词块|顺着|概率|往下|接",
      },
      narration: "写到第几百字它只能靠感觉盲抓，自然越写越刹不住。",
      pauseAfterMs: 400,
      subtitles: [
        {
          zh: "写到多少字它全靠蒙着抓",
          en: "It only guesses the length blindly",
          highlights: ["蒙着抓"],
        },
        {
          zh: "顺着概率往下接根本刹不住",
          en: "Next-token prediction easily overshoots",
          highlights: ["刹不住"],
        },
      ],
    },
    {
      id: "scene_05_compare",
      chapter: "避坑",
      component: "CompareSplit",
      pauseBeforeFrames: 8,
      props: {
        leftTitle: "口头喊字数",
        leftMetric: "±40% 误差",
        rightTitle: "先分段再计数",
        rightMetric: "精准 300 字",
        winnerSide: "right",
        variant: "horizontal-bars",
      },
      narration: "只靠嘴上限制一定飘，先限定段落结构再调用计数工具才稳。",
      pauseAfterMs: 400,
      subtitles: [
        {
          zh: "光靠嘴上限制一定飘",
          en: "Verbal word limits always drift",
          highlights: ["一定飘"],
        },
        {
          zh: "限定结构再计数才精准",
          en: "Structured chunks plus counting stay exact",
          highlights: ["精准"],
        },
      ],
    },
    {
      id: "scene_06_action",
      chapter: "避坑",
      component: "ActionCard",
      props: {
        steps: [
          "把总字数拆成具体段落配额",
          "要求交稿前开代码工具自数一遍",
        ],
        ctaText: "你被 AI 忽悠字数最惨的是写啥？",
      },
      narration: "记住这两步，你被AI字数坑过最惨的一次是写啥？",
      pauseAfterMs: 400,
      subtitles: [
        {
          zh: "把字数拆成段落再让它自数",
          en: "Split into sections and let code count",
          highlights: ["段落"],
        },
        {
          zh: "你被AI忽悠字数最惨的是写啥？",
          en: "What's the worst AI word-count fail you've hit?",
          highlights: ["最惨"],
        },
      ],
    },
  ],
};

/**
 * MainVideo 统一编排宿主组件（柔光深灰 · Linear & macOS Dark Mode 科普版）：
 * - 统一挂载柔光深灰点阵画布 AmbientGridBg (#1C1F26)；
 * - 顶部常驻章节进度条 ChapterProgressBar（top: 110px，痛点 · 原理 · 避坑）；
 * - 主视觉舞台区（top: 210px, height: 1020px）与双语字幕区（bottom: 420px, maxWidth: 940px）；
 * - 支持转折气口 pauseBeforeFrames（自动插入静音间隔）与 BGM emphasisFrames 动态闪避 + 可选重音槽位。
 */
export const MainVideo: React.FC<MainVideoProps> = (props) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const scenes =
    props.scenes && props.scenes.length > 0
      ? props.scenes
      : DEFAULT_STORYBOARD_PROPS.scenes;
  const videoConfig = props.videoConfig ?? DEFAULT_STORYBOARD_PROPS.videoConfig;
  const defaultTransitionFrames = videoConfig?.transitionFrames ?? 12;
  const introFrames =
    typeof videoConfig?.introMs === "number" && videoConfig.introMs > 0
      ? Math.round((videoConfig.introMs / 1000) * fps)
      : 0;
  const subtitleBottomOffset =
    videoConfig?.subtitleBottomOffset ?? SUBTITLE_BOTTOM_OFFSET;
  const platformPreset =
    props.platformPreset ?? videoConfig?.platformPreset ?? "bilingual";
  const allowAudio = props.enableAudio !== false;

  const [introImgFailed, setIntroImgFailed] = useState(false);
  const [introVideoFailed, setIntroVideoFailed] = useState(false);

  const introVideoSrc = useMemo(() => {
    if (introFrames <= 0 || introVideoFailed) {
      return null;
    }
    return resolveStaticBankSrc(
      videoConfig?.introBgVideo ?? videoConfig?.introBgPath
    );
  }, [
    introFrames,
    introVideoFailed,
    videoConfig?.introBgVideo,
    videoConfig?.introBgPath,
  ]);

  const introImageSrc = useMemo(() => {
    if (introFrames <= 0 || introImgFailed) {
      return null;
    }
    const cfgIntro = videoConfig?.introImagePath?.trim();
    const episodeIntro = props.episodeId
      ? `episodes/${props.episodeId}/intro.png`
      : undefined;
    const raw =
      props.introImagePublicPath ??
      (cfgIntro && cfgIntro !== "video-intro-bg.jpg"
        ? cfgIntro
        : episodeIntro ?? cfgIntro);
    return resolvePublicAssetSrc(raw);
  }, [
    introFrames,
    introImgFailed,
    props.introImagePublicPath,
    videoConfig?.introImagePath,
    props.episodeId,
  ]);

  const masterAudioSrc = useMemo(
    () =>
      allowAudio
        ? resolvePublicAssetSrc(
            props.masterAudioPublicPath ?? props.masterAudioPath
          )
        : null,
    [allowAudio, props.masterAudioPublicPath, props.masterAudioPath]
  );
  const bgmAudioSrc = useMemo(
    () =>
      allowAudio && !masterAudioSrc
        ? resolvePublicAssetSrc(videoConfig?.bgmPath)
        : null,
    [allowAudio, masterAudioSrc, videoConfig?.bgmPath]
  );

  const subDropSfxSrc = useMemo(
    () =>
      allowAudio
        ? resolvePublicAssetSrc(
            props.audioConfig?.sfxSrc ?? props.audioConfig?.subDropSfxPath
          )
        : null,
    [allowAudio, props.audioConfig?.sfxSrc, props.audioConfig?.subDropSfxPath]
  );

  const shouldPlayComponentSfx = allowAudio && !masterAudioSrc;

  // 计算每幕帧数与全局时间轴窗口（含转折气口 pauseBeforeFrames 偏移）
  const sceneTimeline = useMemo(() => {
    const rawDurations = scenes.map((sc) => getSceneDurationFrames(sc, fps));
    const list: Array<{
      scene: StoryboardScene;
      rawDurationInFrames: number;
      seqDurationInFrames: number;
      transitionOverlap: number;
      leadInFrames: number;
      unbakedPauseBeforeFrames: number;
      globalStartFrame: number;
      globalSpeakStartFrame: number;
      globalEndFrame: number;
      mood: AmbientMood;
    }> = [];

    let cursor = introFrames;
    for (let i = 0; i < scenes.length; i++) {
      const rawDur = rawDurations[i];
      const unbakedPauseBeforeFrames = getUnbakedPauseBeforeFrames(scenes[i]);
      const overlap =
        i > 0
          ? getSafeTransitionOverlap(
              rawDurations[i - 1],
              rawDur,
              scenes[i].transitionDurationInFrames ?? defaultTransitionFrames
            )
          : 0;
      const seqDur = rawDur + overlap;
      const globalSpeakStart = cursor;
      const globalStart =
        i > 0 ? Math.max(introFrames, cursor - overlap) : introFrames;
      const globalEnd = globalSpeakStart + rawDur;
      list.push({
        scene: scenes[i],
        rawDurationInFrames: rawDur,
        seqDurationInFrames: seqDur,
        transitionOverlap: overlap,
        leadInFrames: overlap,
        unbakedPauseBeforeFrames,
        globalStartFrame: globalStart,
        globalSpeakStartFrame: globalSpeakStart,
        globalEndFrame: globalEnd,
        mood: inferSceneMood(scenes[i]),
      });
      cursor = globalEnd;
    }
    return list;
  }, [scenes, fps, defaultTransitionFrames, introFrames]);

  // 构造顶部常驻章节分段（优先读取 props.chapters / videoConfig.chapters / scene.chapter，否则自动切分 痛点 · 原理 · 避坑）
  const resolvedChapters: ChapterSegment[] = useMemo(() => {
    if (sceneTimeline.length === 0) {
      return [];
    }
    const explicitChapters = props.chapters ?? videoConfig?.chapters;
    if (explicitChapters && explicitChapters.length > 0) {
      const n = sceneTimeline.length;
      const chLen = explicitChapters.length;
      const mapped = explicitChapters.map((ch, idx) => {
        const rawStart = ch.startSceneIndex ?? ch.startScene;
        const rawEnd = ch.endSceneIndex ?? ch.endScene;
        const autoStart = Math.min(n - 1, Math.floor((idx * n) / chLen));
        const autoEnd = Math.max(
          autoStart,
          Math.min(n - 1, Math.floor(((idx + 1) * n) / chLen) - 1)
        );
        const sIdx = Math.max(0, Math.min(n - 1, rawStart ?? autoStart));
        const eIdx = Math.max(
          sIdx,
          Math.min(n - 1, rawEnd ?? (rawStart !== undefined ? sIdx : autoEnd))
        );
        return {
          label: ch.label,
          startFrame:
            ch.startFrame ?? sceneTimeline[sIdx].globalStartFrame,
          endFrame: ch.endFrame ?? sceneTimeline[eIdx].globalEndFrame,
          order: idx,
        };
      });
      const sortedMapped = mapped
        .sort((a, b) =>
          a.startFrame !== b.startFrame
            ? a.startFrame - b.startFrame
            : a.order - b.order
        )
        .map(({ label, startFrame, endFrame }) => ({
          label,
          startFrame,
          endFrame,
        }));
      for (let i = 0; i < sortedMapped.length - 1; i++) {
        if (sortedMapped[i].endFrame > sortedMapped[i + 1].startFrame) {
          sortedMapped[i].endFrame = sortedMapped[i + 1].startFrame;
        }
      }
      return sortedMapped;
    }

    const hasSceneChapters = sceneTimeline.some(
      (entry) => typeof entry.scene.chapter === "string" && entry.scene.chapter.trim().length > 0
    );
    if (hasSceneChapters) {
      const firstLabeled =
        sceneTimeline.find(
          (entry) => typeof entry.scene.chapter === "string" && entry.scene.chapter.trim().length > 0
        )?.scene.chapter?.trim() || "痛点";
      const groups: ChapterSegment[] = [];
      let prevLabel = firstLabeled;
      for (let eIdx = 0; eIdx < sceneTimeline.length; eIdx++) {
        const entry = sceneTimeline[eIdx];
        const raw = entry.scene.chapter?.trim();
        const label = raw && raw.length > 0 ? raw : prevLabel;
        prevLabel = label;
        const entryStart = entry.globalStartFrame;
        const last = groups[groups.length - 1];
        if (last && last.label === label) {
          last.endFrame = entry.globalEndFrame;
        } else {
          const existingIdx = groups.findIndex((g) => g.label === label);
          if (existingIdx >= 0) {
            groups[existingIdx].endFrame = entry.globalEndFrame;
          } else {
            if (last && last.endFrame > entryStart) {
              last.endFrame = entryStart;
            }
            groups.push({
              label,
              startFrame: entryStart,
              endFrame: entry.globalEndFrame,
            });
          }
        }
      }
      return groups;
    }

    // 默认按 3 段式科普结构切分：痛点 · 原理 · 避坑
    const n = sceneTimeline.length;
    if (n <= 2) {
      return sceneTimeline.map((entry, idx) => ({
        label: idx === 0 ? "痛点" : "避坑",
        startFrame: entry.globalStartFrame,
        endFrame: entry.globalEndFrame,
      }));
    }
    const split1 = Math.max(1, Math.round(n * 0.34));
    const split2 = Math.max(split1 + 1, Math.min(n - 1, Math.round(n * 0.72)));
    return [
      {
        label: "痛点",
        startFrame: sceneTimeline[0].globalStartFrame,
        endFrame: sceneTimeline[split1 - 1].globalEndFrame,
      },
      {
        label: "原理",
        startFrame: sceneTimeline[split1].globalStartFrame,
        endFrame: sceneTimeline[split2 - 1].globalEndFrame,
      },
      {
        label: "避坑",
        startFrame: sceneTimeline[split2].globalStartFrame,
        endFrame: sceneTimeline[n - 1].globalEndFrame,
      },
    ];
  }, [sceneTimeline, props.chapters, videoConfig?.chapters]);

  let activeTimelineIdx = 0;
  for (let i = 0; i < sceneTimeline.length; i++) {
    if (frame >= sceneTimeline[i].globalStartFrame) {
      activeTimelineIdx = i;
    } else {
      break;
    }
  }
  const activeMood = sceneTimeline[activeTimelineIdx]?.mood ?? "normal";
  const prevMood =
    activeTimelineIdx > 0
      ? sceneTimeline[activeTimelineIdx - 1].mood
      : activeMood;
  const moodTransitionStartFrame =
    sceneTimeline[activeTimelineIdx]?.globalStartFrame ?? 0;

  const activeThemePreset =
    (videoConfig?.themePreset && THEME_PRESETS[videoConfig.themePreset]) ||
    THEME_PRESETS.cyber_real;
  const progressAccentColor =
    activeMood === "warning"
      ? activeThemePreset.accentWarning
      : activeMood === "insight"
        ? activeThemePreset.accentInsight
        : activeThemePreset.accentPrimary;

  // 构造 BGM 闪避区间（含转折气口前后留白）与关键重点帧数组
  const bgmCaptions: CaptionRange[] = useMemo(() => {
    return sceneTimeline.map((entry) => {
      const pauseAfterFrames = Math.round(
        ((entry.scene.pauseAfterMs ?? 400) / 1000) * fps
      );
      const speakStart =
        entry.globalSpeakStartFrame +
        (entry.scene.audio?.pauseBeforeFrames ??
          entry.unbakedPauseBeforeFrames);
      return {
        startFrame: speakStart,
        endFrame: Math.max(
          speakStart + 1,
          entry.globalEndFrame - pauseAfterFrames
        ),
      };
    });
  }, [sceneTimeline, fps]);

  const resolvedEmphasisFrames: number[] = useMemo(() => {
    const explicit =
      props.emphasisFrames ?? props.audioConfig?.emphasisFrames;
    if (explicit && explicit.length > 0) {
      return explicit.filter((n) => Number.isFinite(n));
    }
    const auto: number[] = [];
    for (const entry of sceneTimeline) {
      const pauseBefore =
        entry.scene.audio?.pauseBeforeFrames ?? entry.unbakedPauseBeforeFrames;
      if (pauseBefore > 0) {
        auto.push(entry.globalSpeakStartFrame + pauseBefore);
      }
      const trigs =
        entry.scene.sfxTriggersMs ?? entry.scene.audio?.sfxTriggersMs ?? [];
      for (const trig of trigs) {
        const s = String(trig.sound ?? trig.type ?? "").toLowerCase();
        if (s === "thud" || s === "low_thud" || s === "boom" || s === "sub_drop") {
          const offsetF =
            typeof trig.atFrame === "number"
              ? trig.atFrame
              : Math.round(((trig.atMs ?? trig.offsetMs ?? 0) / 1000) * fps);
          auto.push(entry.globalSpeakStartFrame + Math.max(0, offsetF));
        }
      }
    }
    return [...new Set(auto)].sort((a, b) => a - b);
  }, [
    props.emphasisFrames,
    props.audioConfig?.emphasisFrames,
    sceneTimeline,
    fps,
  ]);

  let compareCounter = 0;

  const globalSubtitleItems = useMemo(() => {
    const items: Array<{
      key: string;
      name: string;
      from: number;
      durationInFrames: number;
      item: StoryboardSubtitleItem;
    }> = [];
    for (let index = 0; index < sceneTimeline.length; index++) {
      const entry = sceneTimeline[index];
      const sceneId = getSceneId(entry.scene, index);
      const subtitleSpans = computeSubtitleTimeline(
        entry.scene.subtitles,
        entry.rawDurationInFrames,
        fps,
        entry.scene.audio ?? undefined,
        entry.scene.pauseAfterMs,
        entry.unbakedPauseBeforeFrames
      );
      for (let sIdx = 0; sIdx < subtitleSpans.length; sIdx++) {
        const span = subtitleSpans[sIdx];
        items.push({
          key: `${sceneId}-sub-${sIdx}`,
          name: `sub-${sceneId}-${sIdx}`,
          from: entry.globalSpeakStartFrame + span.startFrame,
          durationInFrames: Math.max(1, span.endFrame - span.startFrame),
          item: span.item,
        });
      }
    }
    return items;
  }, [sceneTimeline, fps]);

  const transitionItems: SceneTransitionItem[] = sceneTimeline.map(
    (entry, index) => {
      const {
        scene,
        seqDurationInFrames,
        transitionOverlap,
        leadInFrames,
        unbakedPauseBeforeFrames,
      } = entry;
      const sceneId = getSceneId(scene, index);
      const transitionKind =
        scene.transitionIn ??
        ALTERNATING_TRANSITIONS[
          Math.max(0, index - 1) % ALTERNATING_TRANSITIONS.length
        ];
      const sceneAudioSrc =
        allowAudio && !masterAudioSrc
          ? resolvePublicAssetSrc(
              scene.audio?.publicPath ?? scene.audio?.audioPath
            )
          : null;
      const leadInMs = Math.round((leadInFrames / fps) * 1000);
      const cmpIdx =
        getSceneComponent(scene) === "CompareSplit" ? compareCounter++ : 0;
      const tplName = getSceneComponent(scene);
      const scenePropsObj = getSceneProps(scene);
      const allowSceneBackdrop =
        tplName !== "VisualMetaphor" &&
        tplName !== "DocZoomFocus" &&
        (tplName !== "EvidenceCard" || !scenePropsObj.imagePath);
      const rawSceneBgBroll = allowSceneBackdrop
        ? scene.asset?.type === "broll_video" ||
          scene.asset?.type === "broll_bank"
          ? scene.asset.path ?? scene.asset.brollPath
          : typeof scene.asset?.brollPath === "string"
            ? scene.asset.brollPath
            : scene.background?.type === "video" &&
                typeof scene.background.path === "string"
              ? scene.background.path
              : undefined
        : undefined;
      const sceneBgBrollSrc =
        rawSceneBgBroll && /\.(?:mp4|webm|mov)$/i.test(rawSceneBgBroll.trim())
          ? resolveStaticBankSrc(rawSceneBgBroll)
          : null;
      const rawSceneBgImage = allowSceneBackdrop
        ? scene.asset?.type === "image_bank"
          ? scene.asset.path ?? scene.asset.imagePath
          : typeof scene.asset?.imagePath === "string"
            ? scene.asset.imagePath
            : typeof scenePropsObj.imageBankPath === "string"
              ? scenePropsObj.imageBankPath
              : typeof scenePropsObj.bgImagePath === "string"
                ? scenePropsObj.bgImagePath
                : scene.background?.type === "image" &&
                    typeof scene.background.path === "string"
                  ? scene.background.path
                  : undefined
        : undefined;
      const sceneBgImageSrc =
        rawSceneBgImage && /\.(?:png|jpe?g|webp)$/i.test(rawSceneBgImage.trim())
          ? resolveStaticBankSrc(rawSceneBgImage)
          : null;
      const rawBgScrim = scene.background?.scrimOpacity;
      const customBgScrim =
        typeof rawBgScrim === "number" &&
        Number.isFinite(rawBgScrim) &&
        rawBgScrim >= 0 &&
        rawBgScrim <= 1
          ? rawBgScrim
          : undefined;

      return {
        id: sceneId,
        durationInFrames: seqDurationInFrames,
        transitionIn: transitionKind,
        transitionDurationInFrames: transitionOverlap,
        sfx: shouldPlayComponentSfx,
        content: (
          <AbsoluteFill>
            {sceneAudioSrc ? (
              <Sequence
                from={leadInFrames + unbakedPauseBeforeFrames}
                layout="none"
              >
                <Audio src={sceneAudioSrc} />
              </Sequence>
            ) : null}

            <SceneCameraMicroPush durationInFrames={seqDurationInFrames}>
              {sceneBgBrollSrc ? (
                <BrollBackdrop
                  src={sceneBgBrollSrc}
                  scrimOpacity={customBgScrim ?? 0.55}
                />
              ) : sceneBgImageSrc ? (
                <ImageBankBackdrop
                  src={sceneBgImageSrc}
                  totalFrames={seqDurationInFrames}
                  scrimOpacity={customBgScrim ?? 0.24}
                  panDirection={index % 2 === 0 ? 1 : -1}
                />
              ) : null}
              {renderSceneTemplate(
                scene,
                seqDurationInFrames,
                shouldPlayComponentSfx,
                leadInMs,
                cmpIdx
              )}
            </SceneCameraMicroPush>
          </AbsoluteFill>
        ),
      };
    }
  );

  const heroTitleCfg = videoConfig?.heroTitle;
  const hasIntroVisual =
    introFrames > 0 && Boolean(introVideoSrc || introImageSrc);
  const heroTitleStartFrame = hasIntroVisual ? introFrames : 0;
  const heroTitleDurationInFrames = Math.max(
    45,
    (heroTitleCfg?.durationInFrames ?? 90) - heroTitleStartFrame
  );

  const resolvedIntroTitles = useMemo(() => {
    const explicitTop = videoConfig?.introTitleTop?.trim();
    const explicitHighlight = videoConfig?.introTitleHighlight?.trim();
    if (explicitTop || explicitHighlight) {
      return {
        top: explicitTop ?? "",
        highlight: explicitHighlight ?? "",
      };
    }
    const rawTitle = (heroTitleCfg?.title ?? props.title ?? "").trim();
    if (!rawTitle) {
      return { top: "科技观察哨", highlight: "硬核拆解" };
    }
    const qMatch = rawTitle.match(/^(.+?[？?])\s*(.+)$/);
    if (qMatch && qMatch[1] && qMatch[2]) {
      return { top: qMatch[1], highlight: qMatch[2] };
    }
    if (rawTitle.length <= 8) {
      return { top: rawTitle, highlight: "" };
    }
    const mid = Math.ceil(rawTitle.length / 2);
    return {
      top: rawTitle.slice(0, mid),
      highlight: rawTitle.slice(mid),
    };
  }, [
    videoConfig?.introTitleTop,
    videoConfig?.introTitleHighlight,
    heroTitleCfg?.title,
    props.title,
  ]);

  const activeEntry = sceneTimeline[activeTimelineIdx];
  const activeScene = activeEntry?.scene;
  const activeSceneProps = activeScene ? getSceneProps(activeScene) : {};
  const isHookWindow = activeTimelineIdx === 0;
  const resolvedZone1Title = isHookWindow
    ? String(
        activeScene?.zone1Title ??
          heroTitleCfg?.title ??
          props.title ??
          activeSceneProps.headline ??
          "核心痛点拆解"
      )
    : String(
        activeScene?.zone1Title ??
          activeSceneProps.headline ??
          activeSceneProps.headerLabel ??
          activeSceneProps.headerTitle ??
          activeSceneProps.title ??
          activeSceneProps.calloutLabel ??
          activeScene?.onScreenText?.[0] ??
          props.title ??
          "深度拆解"
      );
  const resolvedZone1Subtitle = isHookWindow
    ? String(heroTitleCfg?.kicker ?? activeScene?.zone1Subtitle ?? "")
    : String(activeScene?.zone1Subtitle ?? props.title ?? "");
  const resolvedZone1Tag = String(
    activeScene?.chapter ?? (isHookWindow ? "核心痛点" : "机制拆解")
  );
  const resolvedZone1Highlights = isHookWindow
    ? (activeScene?.zone1Highlights ?? heroTitleCfg?.highlights ?? [])
    : (activeScene?.zone1Highlights ?? []);

  return (
    <AbsoluteFill>
      <AmbientGridBg
        mood={activeMood}
        prevMood={prevMood}
        moodTransitionStartFrame={moodTransitionStartFrame}
        moodTransitionFrames={18}
        themePreset={videoConfig?.themePreset}
      />

      {masterAudioSrc ? <Audio src={masterAudioSrc} /> : null}
      {bgmAudioSrc ? (
        <BgmTrack
          src={bgmAudioSrc}
          captions={bgmCaptions}
          idleVolume={props.audioConfig?.bgmVolume ?? 0.14}
          duckedVolume={props.audioConfig?.duckingVolume ?? 0.06}
          emphasisFrames={resolvedEmphasisFrames}
          sfxSrc={subDropSfxSrc ?? undefined}
          sfxVolume={props.audioConfig?.sfxVolume ?? 0.65}
        />
      ) : null}

      {introFrames > 0 && introVideoSrc ? (
        <Sequence
          from={0}
          durationInFrames={introFrames}
          layout="none"
          name="intro"
        >
          <DynamicIntroLayer
            videoSrc={introVideoSrc}
            titleTop={resolvedIntroTitles.top}
            titleHighlight={resolvedIntroTitles.highlight}
            subtitleZh={videoConfig?.introSubtitleZh}
            subtitleEn={videoConfig?.introSubtitleEn}
            onError={() => setIntroVideoFailed(true)}
          />
        </Sequence>
      ) : introFrames > 0 && introImageSrc ? (
        <Sequence
          from={0}
          durationInFrames={introFrames}
          layout="none"
          name="intro"
        >
          <AbsoluteFill>
            <Img
              src={introImageSrc}
              maxRetries={0}
              onError={() => setIntroImgFailed(true)}
              style={{
                width: "100%",
                height: "100%",
                objectFit: "cover",
              }}
            />
          </AbsoluteFill>
        </Sequence>
      ) : null}

      {introFrames > 0 ? (
        <Sequence from={introFrames} layout="none">
          <SceneTransition
            scenes={transitionItems}
            defaultTransition="fade"
            defaultDurationInFrames={defaultTransitionFrames}
            soundEnabled={shouldPlayComponentSfx}
          />
        </Sequence>
      ) : (
        <SceneTransition
          scenes={transitionItems}
          defaultTransition="fade"
          defaultDurationInFrames={defaultTransitionFrames}
          soundEnabled={shouldPlayComponentSfx}
        />
      )}

      {/* Zone 3 纯中文重点字幕层（76%-85% 安全区，独立于转场容器，英文走外挂 en.srt） */}
      <AbsoluteFill style={{ pointerEvents: "none", zIndex: 50 }}>
        {globalSubtitleItems.map((sub) => (
          <Sequence
            key={sub.key}
            from={sub.from}
            durationInFrames={sub.durationInFrames}
            layout="none"
            name={sub.name}
          >
            <BilingualSubtitle
              zh={sub.item.zh}
              en={sub.item.en}
              highlights={sub.item.highlights}
              highlightTimings={sub.item.highlightTimings}
              subStartMs={sub.item.startMs ?? 0}
              bottomOffset={subtitleBottomOffset}
              platformPreset={platformPreset === "clean" ? "clean" : "zh-only"}
            />
          </Sequence>
        ))}
      </AbsoluteFill>

      {/* Zone 1：章节进度条默认隐藏以消除 PPT 课件感，需显式 videoConfig.showChapterBar=true 才启用 */}
      {videoConfig?.showChapterBar === true &&
      resolvedChapters.length > 0 &&
      (!hasIntroVisual || frame >= introFrames) ? (
        <ChapterProgressBar
          chapters={resolvedChapters}
          accentColor={progressAccentColor}
        />
      ) : null}

      {/* 开场 Hook 阶段隐藏顶部 Zone1Header，彻底消除首屏三重文字叠罗汉 */}
      {!isHookWindow && (!hasIntroVisual || frame >= introFrames) ? (
        <Zone1Header
          title={resolvedZone1Title}
          subtitle={resolvedZone1Subtitle || undefined}
          tag={resolvedZone1Tag}
          highlights={resolvedZone1Highlights}
          sceneLocalFrame={
            activeEntry
              ? Math.max(0, frame - activeEntry.globalStartFrame)
              : frame
          }
          isHookPhase={isHookWindow}
          accentColor={progressAccentColor}
        />
      ) : null}
    </AbsoluteFill>
  );
};
