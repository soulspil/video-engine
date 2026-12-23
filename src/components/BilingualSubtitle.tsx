import React from "react";
import { interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import {
  COLORS,
  FONT_FAMILY,
  LAYOUT,
  SPRING_CRISP,
  SUBTITLE_BOTTOM_OFFSET,
} from "../theme";

export type SubtitlePlatformPreset = "bilingual" | "zh-only" | "clean";

export type KeywordHighlightStyle = "pop_yellow" | "pill_red" | "pill_accent";

export interface KeywordHighlightItem {
  word: string;
  style?: KeywordHighlightStyle;
}

export type SubtitleHighlightInput = string | KeywordHighlightItem;

export interface HighlightTimingItem {
  word: string;
  style?: KeywordHighlightStyle;
  startMs: number;
  endMs: number;
  triggerAtMs?: number;
}

export interface BilingualSubtitleProps {
  /** 中文主字幕（单行 <= 14 字） */
  zh: string;
  /** 英文副字幕（仅用于外挂 en.srt，v2.1 画面内仅烧录纯中文硬字幕） */
  en?: string;
  /** 重点突出词（每句 0~2 个，支持字符串或 {word, style} 对象） */
  highlights?: readonly SubtitleHighlightInput[];
  /** 由 stable-ts 字级对齐生成的触发时间戳（已含 30ms 提前量） */
  highlightTimings?: readonly HighlightTimingItem[];
  /** 当前字幕条在场景内的起始毫秒（用于把 triggerAtMs 转为本地帧） */
  subStartMs?: number;
  /** 距画面底部的安全距离，默认 LAYOUT.subtitleBottom (310px，处于 76%~85% 安全区) */
  bottomOffset?: number;
  /** 跨平台预设：clean 隐藏字幕；zh-only / bilingual 在 v2.1 画面内统一只渲染纯中文硬字幕 */
  platformPreset?: SubtitlePlatformPreset;
  /** 默认高亮色：荧光黄 #FFD60A */
  highlightColor?: string;
  /** 可选容器补充样式 */
  style?: React.CSSProperties;
}

/** 剥离行内多音字标注与中文句尾多余标点（保留表达语气的 ？ ！ ? !） */
export const cleanZh = (text: string): string => {
  return text
    .replace(/\{([^{}|]+)\|[^}]+\}/g, "$1")
    .trim()
    .replace(/[，。；：、,.:;]+$/g, "")
    .trim();
};

/** 剥离英文句尾多余标点并规范首字母大写（供 en.srt 与兼容调用使用） */
export const cleanEn = (text: string): string => {
  const trimmed = text
    .trim()
    .replace(/[,.:;，。；：、]+$/g, "")
    .trim();
  if (!trimmed) {
    return "";
  }
  return trimmed.replace(
    /^([^A-Za-z]*)([a-z])/,
    (_, prefix: string, ch: string) => `${prefix}${ch.toUpperCase()}`
  );
};

interface ResolvedHighlight {
  word: string;
  style: KeywordHighlightStyle;
  startIdx: number;
  endIdx: number;
  triggerFrame: number;
}

const resolveHighlights = (
  text: string,
  highlights: readonly SubtitleHighlightInput[] | undefined,
  highlightTimings: readonly HighlightTimingItem[] | undefined,
  subStartMs: number,
  fps: number
): ResolvedHighlight[] => {
  if (!text || !highlights || highlights.length === 0) {
    return [];
  }

  const normalized: KeywordHighlightItem[] = [];
  for (const item of highlights) {
    if (typeof item === "string") {
      const w = item.trim();
      if (w) normalized.push({ word: w, style: "pop_yellow" });
    } else if (item && typeof item.word === "string") {
      const w = item.word.trim();
      if (w) {
        normalized.push({
          word: w,
          style:
            item.style === "pill_red" || item.style === "pill_accent"
              ? item.style
              : "pop_yellow",
        });
      }
    }
    if (normalized.length >= 2) break;
  }

  const candidates: ResolvedHighlight[] = [];
  for (const hl of normalized) {
    const startIdx = text.indexOf(hl.word);
    if (startIdx < 0) {
      // 精确匹配失败时静默降级，绝不中断 Remotion 渲染
      continue;
    }
    const endIdx = startIdx + hl.word.length;
    const overlapping = candidates.some(
      (c) => !(endIdx <= c.startIdx || startIdx >= c.endIdx)
    );
    if (overlapping) continue;

    const timing = highlightTimings?.find(
      (t) => t.word.trim() === hl.word
    );
    let triggerFrame = 0;
    if (timing && Number.isFinite(timing.startMs)) {
      const targetMs =
        typeof timing.triggerAtMs === "number"
          ? timing.triggerAtMs
          : Math.max(0, timing.startMs - 30);
      const relMs = Math.max(0, targetMs - subStartMs);
      triggerFrame = Math.max(0, Math.round((relMs / 1000) * fps));
    }

    candidates.push({
      word: hl.word,
      style: timing?.style ?? hl.style ?? "pop_yellow",
      startIdx,
      endIdx,
      triggerFrame,
    });
  }

  return candidates.sort((a, b) => a.startIdx - b.startIdx);
};

const renderKeywordHighlightedZh = (
  text: string,
  resolved: readonly ResolvedHighlight[],
  frame: number,
  fps: number,
  defaultPopColor: string
): React.ReactNode => {
  // Strip unintended ASCII spaces between adjacent CJK characters so highlights never trigger ghost gaps
  const cleanedText = text.replace(/([\u4e00-\u9fff])\s+([\u4e00-\u9fff])/g, "$1$2");
  if (resolved.length === 0) {
    return cleanedText;
  }

  const reIndexed = resolved
    .map((hl) => {
      const idx = cleanedText.indexOf(hl.word);
      return idx >= 0 ? { ...hl, startIdx: idx, endIdx: idx + hl.word.length } : null;
    })
    .filter((x): x is ResolvedHighlight => x !== null)
    .sort((a, b) => a.startIdx - b.startIdx);
  if (reIndexed.length === 0) {
    return cleanedText;
  }

  const segments: React.ReactNode[] = [];
  let cursor = 0;

  reIndexed.forEach((hl, idx) => {
    if (hl.startIdx > cursor) {
      segments.push(
        <React.Fragment key={`plain-${idx}`}>
          {cleanedText.slice(cursor, hl.startIdx)}
        </React.Fragment>
      );
    }

    const activeFrame = frame - hl.triggerFrame;
    const isActive = activeFrame >= 0;

    if (hl.style === "pill_red" || hl.style === "pill_accent") {
      const pillBg = hl.style === "pill_red" ? "#FF5A36" : "#2563EB";
      const sweep = isActive
        ? spring({
            frame: activeFrame,
            fps,
            config: { damping: 16, stiffness: 240, mass: 0.6 },
          })
        : 0;
      const scaleX = interpolate(sweep, [0, 1], [0, 1], {
        extrapolateLeft: "clamp",
        extrapolateRight: "clamp",
      });
      const popScale = isActive
        ? interpolate(sweep, [0, 0.5, 1], [1.0, 1.08, 1.03])
        : 1.0;

      segments.push(
        <span
          key={`hl-${idx}`}
          style={{
            position: "relative",
            display: "inline-block",
            margin: 0,
            padding: "2px 6px",
            color: "#FFFFFF",
            transform: `scale(${popScale.toFixed(4)})`,
            transformOrigin: "center bottom",
            zIndex: 1,
          }}
        >
          <span
            style={{
              position: "absolute",
              inset: 0,
              borderRadius: 10,
              backgroundColor: pillBg,
              boxShadow:
                hl.style === "pill_red"
                  ? "0 4px 16px rgba(255, 90, 54, 0.42)"
                  : "0 4px 16px rgba(37, 99, 235, 0.42)",
              transform: `scaleX(${scaleX.toFixed(4)})`,
              transformOrigin: "left center",
              zIndex: -1,
            }}
          />
          {hl.word}
        </span>
      );
    } else {
      // pop_yellow: 荧光黄 #FFD60A + 弹性放大 1.0 -> 1.16 -> 1.06 + 外发光
      const popSpring = isActive
        ? spring({
            frame: activeFrame,
            fps,
            config: { damping: 12, stiffness: 220, mass: 0.65 },
          })
        : 0;
      const scale = isActive
        ? interpolate(popSpring, [0, 0.55, 1], [1.0, 1.16, 1.06], {
            extrapolateLeft: "clamp",
            extrapolateRight: "clamp",
          })
        : 1.0;

      segments.push(
        <span
          key={`hl-${idx}`}
          style={{
            display: "inline-block",
            margin: 0,
            padding: 0,
            color: isActive ? defaultPopColor : "#FFFFFF",
            textShadow: isActive
              ? "0 0 18px rgba(255, 214, 10, 0.55), 0 4px 12px rgba(0, 0, 0, 0.88)"
              : "0 4px 12px rgba(0, 0, 0, 0.85)",
            transform: `scale(${scale.toFixed(4)})`,
            transformOrigin: "center bottom",
          }}
        >
          {hl.word}
        </span>
      );
    }

    cursor = hl.endIdx;
  });

  if (cursor < cleanedText.length) {
    segments.push(
      <React.Fragment key="plain-tail">
        {cleanedText.slice(cursor)}
      </React.Fragment>
    );
  }

  return segments;
};

/**
 * Zone 3 纯中文重点字幕组件（v2.1 · 76%–85% 安全区）：
 * - 画面内仅烧录纯中文硬字幕（56px 无衬线粗体，深色描边+半透明深色胶囊底板），英文走外挂 en.srt；
 * - 重点词由 stable-ts 字级时间戳提前 30ms 触发 pop_yellow / pill_red / pill_accent 动效；
 * - 缺失时间戳或未精确匹配时自动静默降级为普通字幕，绝不中断渲染。
 */
export const BilingualSubtitle: React.FC<BilingualSubtitleProps> = ({
  zh,
  highlights = [],
  highlightTimings,
  subStartMs = 0,
  bottomOffset = SUBTITLE_BOTTOM_OFFSET,
  platformPreset = "zh-only",
  highlightColor = "#FFD60A",
  style,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  if (platformPreset === "clean") {
    return null;
  }

  const cleanedZh = cleanZh(zh);
  if (!cleanedZh) {
    return null;
  }

  const zhEnter = spring({
    frame,
    fps,
    config: SPRING_CRISP,
  });

  const zhOpacity = interpolate(frame, [0, 2], [0.65, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  const zhTranslateY = interpolate(zhEnter, [0, 1], [6, 0]);

  const resolvedHighlights = renderKeywordHighlightedZh(
    cleanedZh,
    resolveHighlights(cleanedZh, highlights, highlightTimings, subStartMs, fps),
    frame,
    fps,
    highlightColor
  );

  return (
    <div
      style={{
        position: "absolute",
        left: LAYOUT.safeMarginX,
        right: LAYOUT.safeMarginX,
        bottom: bottomOffset,
        display: "flex",
        flexDirection: "column",
        alignItems: "center",
        textAlign: "center",
        pointerEvents: "none",
        zIndex: 50,
        ...style,
      }}
    >
      <div
        style={{
          display: "inline-flex",
          alignItems: "center",
          justifyContent: "center",
          maxWidth: LAYOUT.subtitleMaxWidth,
          padding: "12px 28px",
          borderRadius: 18,
          backgroundColor: "rgba(13, 17, 25, 0.78)",
          border: `1px solid ${COLORS.borderSubtle}`,
          boxShadow: "0 12px 32px rgba(0, 0, 0, 0.45)",
          opacity: zhOpacity,
          transform: `translate3d(0, ${zhTranslateY.toFixed(2)}px, 0)`,
        }}
      >
        <div
          style={{
            fontFamily: FONT_FAMILY.zh,
            fontSize: 56,
            fontWeight: 800,
            lineHeight: 1.24,
            letterSpacing: "0.02em",
            fontVariantNumeric: "tabular-nums",
            whiteSpace: "nowrap",
            color: COLORS.subtitleZhColor,
            WebkitTextStroke: "1.2px rgba(10, 14, 22, 0.85)",
            textShadow: "0 4px 14px rgba(0, 0, 0, 0.85)",
          }}
        >
          {resolvedHighlights}
        </div>
      </div>
    </div>
  );
};
