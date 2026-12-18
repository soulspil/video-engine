import type React from "react";
import { Easing } from "remotion";

/**
 * 唯一视觉规范 (Single Source of Truth Design System)
 * 方案柔光深灰 · 现代暗调风（Linear & macOS Dark Mode）：
 * - 全局画布底色 #1C1F26 + 极淡 0.06 网格点阵，卡片 #262A34 + 24px 圆角 + 1px rgba(255,255,255,0.08) 细边；
 * - macOS 终端/对话窗口 #13161C 拉开层次；
 * - 严格禁止 CSS transition/animation、framer-motion、backdrop-filter: blur()，全部动效由 Remotion 逐帧驱动。
 */

export const COLORS = {
  /** 柔光深灰全局画布底色 */
  bgPrimary: "#1C1F26",
  /** 悬浮 Bento 卡片底色 */
  bgSurface: "#262A34",
  /** 次级胶囊/列表行底色 */
  bgMuted: "#1F2430",
  /** 极细亮边框 */
  borderSubtle: "rgba(255, 255, 255, 0.08)",
  /** 主标题/正文：柔白 */
  textPrimary: "#F8FAFC",
  /** 次要说明文字：浅板岩灰 */
  textSecondary: "#94A3B8",
  /** 实心强调底上的纯白文字 */
  textOnAccent: "#FFFFFF",
  /** 科技主强调色：亮苹果蓝 */
  accentBlue: "#3B82F6",
  /** 亮苹果蓝浅底色 */
  accentBlueBg: "rgba(59, 130, 246, 0.15)",
  /** 亮苹果蓝细边框 */
  accentBlueBorder: "rgba(59, 130, 246, 0.35)",
  /** 科技蓝（兼容旧命名） */
  accentCyan: "#3B82F6",
  /** 暖黄字高亮色（暗调主题高亮关键字） */
  markerYellow: "#FACC15",
  /** 暖黄强调色 */
  accentYellow: "#FACC15",
  /** 暖黄浅底色 */
  accentYellowBg: "rgba(250, 204, 21, 0.15)",
  /** 暖黄细边框 */
  accentYellowBorder: "rgba(250, 204, 21, 0.38)",
  /** 警示/报错/降速色：亮珊瑚红 */
  accentRed: "#F87171",
  /** 亮珊瑚红浅底色 */
  accentRedBg: "rgba(248, 113, 113, 0.15)",
  /** 亮珊瑚红细边框 */
  accentRedBorder: "rgba(248, 113, 113, 0.38)",
  /** 安全/通过/打勾色：薄荷绿 */
  accentGreen: "#34D399",
  /** 薄荷绿浅底色 */
  accentGreenBg: "rgba(52, 211, 153, 0.15)",
  /** 薄荷绿细边框 */
  accentGreenBorder: "rgba(52, 211, 153, 0.38)",
  /** macOS 终端/对话窗口底色（比普通卡片更深一层，拉开层次） */
  terminalBg: "#13161C",
  /** macOS 终端顶栏/底栏底色 */
  terminalHeaderBg: "#1A1E27",
  /** macOS 终端内部行衬底 */
  terminalRowBg: "rgba(255, 255, 255, 0.04)",
  /** macOS 终端细边框 */
  terminalBorder: "rgba(255, 255, 255, 0.09)",
  /** macOS 终端内部文字色 */
  terminalText: "#F8FAFC",
  /** macOS 终端内部次要文字色 */
  terminalMuted: "#94A3B8",
  /** 顶部章节进度条轨道底色 */
  progressTrackBg: "rgba(255, 255, 255, 0.12)",
  /** 顶部章节进度条亮色 */
  progressActiveColor: "#3B82F6",
  /** 顶部章节进度条文字色 */
  progressText: "#E2E8F0",
  /** 顶部章节进度条未激活圆点/分隔符 */
  progressDotInactive: "rgba(255, 255, 255, 0.28)",
  /** 双语字幕：中文主字幕柔白 */
  subtitleZhColor: "#FFFFFF",
  /** 双语字幕：中文主字幕阴影 */
  subtitleZhShadow: "0 4px 12px rgba(0, 0, 0, 0.7)",
  /** 双语字幕：英文副字幕浅灰 */
  subtitleEnColor: "#CBD5E1",
  /** 双语字幕：英文副字幕深灰胶囊底 */
  subtitleEnBg: "rgba(15, 23, 42, 0.75)",
  /** macOS 窗口控制圆点 */
  windowDotRed: "#EF4444",
  windowDotYellow: "#F59E0B",
  windowDotGreen: "#22C55E",
  windowDotMuted: "rgba(255, 255, 255, 0.22)",
} as const;

export const AMBIENT_MOOD_PALETTES = {
  normal: {
    primaryGlow: "rgba(59, 130, 246, 0.16)",
    secondaryGlow: "rgba(37, 99, 235, 0.10)",
    crosshairColor: COLORS.accentBlue,
  },
  warning: {
    primaryGlow: "rgba(248, 113, 113, 0.16)",
    secondaryGlow: "rgba(239, 68, 68, 0.10)",
    crosshairColor: COLORS.accentRed,
  },
  insight: {
    primaryGlow: "rgba(52, 211, 153, 0.15)",
    secondaryGlow: "rgba(16, 185, 129, 0.09)",
    crosshairColor: COLORS.accentGreen,
  },
} as const;

export const GRID_DOT_DEFAULT_OPACITY = 0.06;

export type ThemePresetId =
  | "cyber_real"
  | "geek_screen"
  | "contrast_split"
  | "editorial_light";

export interface ThemePresetConfig {
  id: ThemePresetId;
  label: string;
  bgPrimary: string;
  dotRgb: string;
  dotOpacity: number;
  glowOpacityPrimary: number;
  glowOpacitySecondary: number;
  accentPrimary: string;
  accentWarning: string;
  accentInsight: string;
  moods: {
    normal: { primaryGlow: string; secondaryGlow: string; crosshairColor: string };
    warning: { primaryGlow: string; secondaryGlow: string; crosshairColor: string };
    insight: { primaryGlow: string; secondaryGlow: string; crosshairColor: string };
  };
}

export const THEME_PRESETS: Record<ThemePresetId, ThemePresetConfig> = {
  cyber_real: {
    id: "cyber_real",
    label: "赛博纪实风（默认深炭）",
    bgPrimary: COLORS.bgPrimary,
    dotRgb: "255, 255, 255",
    dotOpacity: GRID_DOT_DEFAULT_OPACITY,
    glowOpacityPrimary: 0.55,
    glowOpacitySecondary: 0.48,
    accentPrimary: COLORS.accentBlue,
    accentWarning: COLORS.accentRed,
    accentInsight: COLORS.accentGreen,
    moods: AMBIENT_MOOD_PALETTES,
  },
  geek_screen: {
    id: "geek_screen",
    label: "极客屏录风（午夜终端蓝）",
    bgPrimary: "#0B1120",
    dotRgb: "56, 189, 248",
    dotOpacity: 0.09,
    glowOpacityPrimary: 0.62,
    glowOpacitySecondary: 0.52,
    accentPrimary: "#38BDF8",
    accentWarning: "#FB7185",
    accentInsight: "#34D399",
    moods: {
      normal: {
        primaryGlow: "rgba(56, 189, 248, 0.16)",
        secondaryGlow: "rgba(37, 99, 235, 0.11)",
        crosshairColor: "#38BDF8",
      },
      warning: {
        primaryGlow: "rgba(251, 113, 133, 0.17)",
        secondaryGlow: "rgba(245, 158, 11, 0.10)",
        crosshairColor: "#FB7185",
      },
      insight: {
        primaryGlow: "rgba(52, 211, 153, 0.16)",
        secondaryGlow: "rgba(6, 182, 212, 0.10)",
        crosshairColor: "#34D399",
      },
    },
  },
  contrast_split: {
    id: "contrast_split",
    label: "强对比吐槽风（高饱和暗紫红）",
    bgPrimary: "#141218",
    dotRgb: "244, 114, 182",
    dotOpacity: 0.07,
    glowOpacityPrimary: 0.65,
    glowOpacitySecondary: 0.54,
    accentPrimary: "#F59E0B",
    accentWarning: "#FF4D4F",
    accentInsight: "#A78BFA",
    moods: {
      normal: {
        primaryGlow: "rgba(245, 158, 11, 0.16)",
        secondaryGlow: "rgba(167, 139, 250, 0.11)",
        crosshairColor: "#F59E0B",
      },
      warning: {
        primaryGlow: "rgba(255, 77, 79, 0.20)",
        secondaryGlow: "rgba(249, 115, 22, 0.12)",
        crosshairColor: "#FF4D4F",
      },
      insight: {
        primaryGlow: "rgba(167, 139, 250, 0.17)",
        secondaryGlow: "rgba(52, 211, 153, 0.10)",
        crosshairColor: "#A78BFA",
      },
    },
  },
  editorial_light: {
    id: "editorial_light",
    label: "浅杂志暖灰风（暖炭高对比）",
    bgPrimary: "#23272F",
    dotRgb: "253, 230, 138",
    dotOpacity: 0.08,
    glowOpacityPrimary: 0.50,
    glowOpacitySecondary: 0.44,
    accentPrimary: "#FBBF24",
    accentWarning: "#F87171",
    accentInsight: "#4ADE80",
    moods: {
      normal: {
        primaryGlow: "rgba(251, 191, 36, 0.14)",
        secondaryGlow: "rgba(148, 163, 184, 0.10)",
        crosshairColor: "#FBBF24",
      },
      warning: {
        primaryGlow: "rgba(248, 113, 113, 0.17)",
        secondaryGlow: "rgba(251, 146, 60, 0.10)",
        crosshairColor: "#F87171",
      },
      insight: {
        primaryGlow: "rgba(74, 222, 128, 0.15)",
        secondaryGlow: "rgba(251, 191, 36, 0.09)",
        crosshairColor: "#4ADE80",
      },
    },
  },
};

export const FONT_FAMILY = {
  zh: '"HarmonyOS Sans SC", "PingFang SC", "Noto Sans SC", -apple-system, sans-serif',
  en: '"Inter", "Plus Jakarta Sans", -apple-system, sans-serif',
  mono: '"JetBrains Mono", "SF Mono", "Fira Code", monospace',
} as const;

/** 高阻尼利落入场 */
export const SPRING_CRISP = {
  damping: 20,
  stiffness: 220,
  mass: 0.6,
} as const;

/** 开场 Hook 高弹性撞击入场 */
export const SPRING_HOOK = {
  damping: 12,
  stiffness: 220,
  mass: 0.6,
} as const;

/** 沉稳重物：标题砸落 / 词块裂解 / 粒子聚集 */
export const SPRING_HEAVY = {
  damping: 18,
  stiffness: 180,
  mass: 0.8,
} as const;

/** 虚拟镜头推拉平移曲线 */
export const SPRING_CAMERA = {
  damping: 24,
  stiffness: 140,
  mass: 0.9,
} as const;

/** 三次贝塞尔快出慢停曲线 */
export const EASE_OUT_CUBIC = Easing.bezier(0.22, 1, 0.36, 1);

/**
 * 9:16 竖屏「三段式满屏布局」画布与平台安全区常量（1080x1920）
 * - Zone 1 (5% - 21%): Y = 96px ~ 403px (顶部进度条 + 大号粗体主标题 64-80px + 标签胶囊)
 * - Zone 2 (22% - 75%): Y = 422px ~ 1440px (屏宽 91.85% = 992px，高密度可视化主舞台)
 * - Zone 3 (76% - 85%): Y = 1459px ~ 1632px (bottom >= 300px，避开底部 15%=288px 遮挡区，纯中文重点字幕)
 */
export const LAYOUT = {
  width: 1080,
  height: 1920,
  fps: 30,
  safeMarginX: 44,
  contentWidth: 992,
  zone1Top: 96,
  zone1Height: 308,
  progressBarTop: 96,
  stageTop: 422,
  stageHeight: 1018,
  subtitleBottom: 310,
  subtitleMaxWidth: 992,
} as const;

export const VIDEO_WIDTH = LAYOUT.width;
export const VIDEO_HEIGHT = LAYOUT.height;
export const FPS = LAYOUT.fps;
export const SAFE_MARGIN_X = LAYOUT.safeMarginX;
export const CONTENT_WIDTH = LAYOUT.contentWidth;
export const SUBTITLE_BOTTOM_OFFSET = LAYOUT.subtitleBottom;
export const HERO_TITLE_DURATION_FRAMES = 90;
export const MAX_PRIMARY_TEXT_CHARS = 15;
export const HIGHLIGHT_FREEZE_FRAMES = 16;

export const BENTO_CARD_SHADOW = "0 16px 40px rgba(0, 0, 0, 0.28)";
export const TERMINAL_CARD_SHADOW = "0 20px 48px rgba(0, 0, 0, 0.40)";

export const BENTO_CARD_STYLE: React.CSSProperties = {
  backgroundColor: COLORS.bgSurface,
  borderRadius: 24,
  border: `1px solid ${COLORS.borderSubtle}`,
  boxShadow: BENTO_CARD_SHADOW,
};

export const THEME = {
  colors: COLORS,
  ambientMoods: AMBIENT_MOOD_PALETTES,
  gridOpacity: GRID_DOT_DEFAULT_OPACITY,
  shadows: {
    bentoCard: BENTO_CARD_SHADOW,
    terminalCard: TERMINAL_CARD_SHADOW,
  },
  progressBar: {
    trackBg: COLORS.progressTrackBg,
    activeColor: COLORS.progressActiveColor,
    textColor: COLORS.progressText,
  },
  subtitle: {
    zhColor: COLORS.subtitleZhColor,
    zhShadow: COLORS.subtitleZhShadow,
    zhHighlightColor: COLORS.markerYellow,
    enColor: COLORS.subtitleEnColor,
    enBg: COLORS.subtitleEnBg,
    enBorder: COLORS.borderSubtle,
  },
  fonts: FONT_FAMILY,
  motion: {
    springCrisp: SPRING_CRISP,
    springHook: SPRING_HOOK,
    springHeavy: SPRING_HEAVY,
    springCamera: SPRING_CAMERA,
    easeOutCubic: EASE_OUT_CUBIC,
  },
  layout: {
    ...LAYOUT,
    subtitleBottomOffset: SUBTITLE_BOTTOM_OFFSET,
    heroTitleDurationFrames: HERO_TITLE_DURATION_FRAMES,
  },
} as const;

/**
 * 严格水平居中安全区容器样式辅助（左右各留 70px，总宽 940px）
 */
export const SYMMETRIC_STAGE_STYLE: React.CSSProperties = {
  width: CONTENT_WIDTH,
  marginLeft: SAFE_MARGIN_X,
  marginRight: SAFE_MARGIN_X,
};

/**
 * 分镜视觉形态联合类型：用于防止连续两幕画面形态雷同
 */
export type VisualType =
  | "hero-title"
  | "doc-spotlight"
  | "ai-chat"
  | "token-split"
  | "particle-analogy"
  | "camera-canvas"
  | "formula-derivation"
  | "bar-comparison"
  | "screen-recording"
  | "b-roll"
  | "verdict-card";

export interface SceneRhythmSpec {
  /** 可选分镜 ID，用于报错定位 */
  id?: string;
  /** 分镜视觉形态 */
  visualType: VisualType;
  /** 单屏主视觉文本（不含双语字幕，默认上限 15 字） */
  primaryText?: string;
  /** 可选覆盖字数上限（默认 MAX_PRIMARY_TEXT_CHARS = 15） */
  maxPrimaryChars?: number;
}

const VISUAL_PUNCT_RE = /[，。；：、,.!?！？「」『』“”"'（）()【】\[\]《》—\-·…\s]/g;

/**
 * 统计单屏主视觉文本有效字数（去除标点与空白）
 */
export const countPrimaryTextChars = (text: string): number => {
  return text.replace(VISUAL_PUNCT_RE, "").length;
};

export interface VisualRhythmCheckResult {
  valid: boolean;
  errors: string[];
}

/**
 * 非抛出式校验分镜视觉节奏与单屏信息密度
 */
export const checkVisualRhythm = (
  scenes: readonly SceneRhythmSpec[]
): VisualRhythmCheckResult => {
  const errors: string[] = [];

  for (let i = 0; i < scenes.length; i++) {
    const scene = scenes[i];
    const label = scene.id ? `分镜 #${i + 1} (${scene.id})` : `分镜 #${i + 1}`;

    if (i > 0 && scene.visualType === scenes[i - 1].visualType) {
      const prevLabel = scenes[i - 1].id
        ? `分镜 #${i} (${scenes[i - 1].id})`
        : `分镜 #${i}`;
      errors.push(
        `视觉节奏违规：${prevLabel} 与 ${label} 连续使用相同 visualType "${scene.visualType}"`
      );
    }

    if (scene.primaryText !== undefined) {
      const maxChars = scene.maxPrimaryChars ?? MAX_PRIMARY_TEXT_CHARS;
      const charCount = countPrimaryTextChars(scene.primaryText);
      if (charCount > maxChars) {
        errors.push(
          `单屏文本超载：${label} 主文本 "${scene.primaryText}" 有效字数 ${charCount} > 上限 ${maxChars} 字`
        );
      }
    }
  }

  return {
    valid: errors.length === 0,
    errors,
  };
};

/**
 * 断言视觉节奏规范：
 * 1. 禁止连续两幕使用相同 visualType
 * 2. 单屏主文本不超过 15 字（可通过 maxPrimaryChars 显式放宽）
 */
export const assertVisualRhythm = (scenes: readonly SceneRhythmSpec[]): void => {
  const result = checkVisualRhythm(scenes);
  if (!result.valid) {
    throw new Error(
      `[VisualRhythm] 视觉节奏校验失败：\n- ${result.errors.join("\n- ")}`
    );
  }
};
