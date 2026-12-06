import React from "react";
import { interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { COLORS, FONT_FAMILY, LAYOUT, SPRING_CRISP, SPRING_HOOK } from "../theme";

export interface Zone1HeaderProps {
  /** 主标题正文（64-80px 粗体，高对比白/黄） */
  title: string;
  /** 小号副标题/标签胶囊 */
  subtitle?: string;
  /** 标签徽章（如章节名或痛点标签） */
  tag?: string;
  /** 需要亮黄高亮的关键词 */
  highlights?: readonly string[];
  /** 当前幕相对于幕起点的帧数，用于入场弹性动效 */
  sceneLocalFrame?: number;
  /** 是否为前 3 秒钩子模式（采用 SPRING_HOOK 强弹入场） */
  isHookPhase?: boolean;
  /** 强调色 */
  accentColor?: string;
}

const pickZone1FontSize = (text: string): number => {
  const len = Array.from(text.trim()).length;
  if (len <= 10) return 76;
  if (len <= 13) return 68;
  if (len <= 16) return 64;
  return 58;
};

const renderZone1Title = (
  text: string,
  highlights: readonly string[]
): React.ReactNode => {
  const valid = highlights.map((h) => h.trim()).filter(Boolean);
  if (valid.length === 0) {
    return text;
  }
  const sorted = [...new Set(valid)].sort((a, b) => b.length - a.length);
  const escaped = sorted.map((k) => k.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
  const regex = new RegExp(`(${escaped.join("|")})`, "g");
  const set = new Set(sorted);

  return text.split(regex).map((part, i) => {
    if (!part) return null;
    if (set.has(part)) {
      return (
        <span
          key={i}
          style={{
            color: "#FFD60A",
            display: "inline-block",
            textShadow: "0 0 18px rgba(255, 214, 10, 0.38)",
          }}
        >
          {part}
        </span>
      );
    }
    return <React.Fragment key={i}>{part}</React.Fragment>;
  });
};

/**
 * Zone 1 顶部钩子标题区（5% - 21% = Y: 96px ~ 403px）：
 * - 紧贴顶部 ChapterProgressBar 下方，全片常驻无顶空；
 * - 64-80px 高对比粗体白/黄大标题 + 小号标签胶囊；
 * - 前 3 秒强制使用高弹性钩子撞击入场。
 */
export const Zone1Header: React.FC<Zone1HeaderProps> = ({
  title,
  subtitle,
  tag,
  highlights = [],
  sceneLocalFrame,
  isHookPhase = false,
  accentColor = COLORS.accentBlue,
}) => {
  const globalFrame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const localF = Math.max(0, sceneLocalFrame ?? globalFrame);
  const enter = spring({
    frame: localF,
    fps,
    config: isHookPhase ? SPRING_HOOK : SPRING_CRISP,
  });

  const scale = isHookPhase
    ? interpolate(enter, [0, 1], [1.1, 1])
    : interpolate(enter, [0, 1], [0.96, 1]);
  const translateY = interpolate(enter, [0, 1], [isHookPhase ? -12 : 10, 0]);
  const opacity = interpolate(localF, [0, 4], [0.4, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });

  const cleanTitle = title.trim() || "科技底层拆解";
  const fontSize = pickZone1FontSize(cleanTitle);

  return (
    <div
      style={{
        position: "absolute",
        top: 162,
        left: LAYOUT.safeMarginX,
        width: LAYOUT.contentWidth,
        height: 240,
        display: "flex",
        flexDirection: "column",
        alignItems: "center",
        justifyContent: "center",
        textAlign: "center",
        pointerEvents: "none",
        zIndex: 35,
        opacity,
        transform: `translate3d(0, ${translateY.toFixed(2)}px, 0) scale(${scale.toFixed(4)})`,
        transformOrigin: "center center",
      }}
    >
      {(tag || subtitle) ? (
        <div
          style={{
            display: "inline-flex",
            alignItems: "center",
            gap: 10,
            marginBottom: 12,
            padding: "5px 18px",
            borderRadius: 999,
            backgroundColor: "rgba(38, 42, 52, 0.88)",
            border: `1px solid ${accentColor}55`,
            boxShadow: "0 6px 18px rgba(0, 0, 0, 0.25)",
          }}
        >
          {tag ? (
            <span
              style={{
                fontFamily: FONT_FAMILY.zh,
                fontSize: 20,
                fontWeight: 800,
                color: isHookPhase ? "#FFD60A" : accentColor,
                letterSpacing: "0.04em",
              }}
            >
              {tag}
            </span>
          ) : null}
          {tag && subtitle ? (
            <span style={{ color: "rgba(255,255,255,0.28)", fontSize: 18 }}>|</span>
          ) : null}
          {subtitle ? (
            <span
              style={{
                fontFamily: FONT_FAMILY.zh,
                fontSize: 20,
                fontWeight: 600,
                color: COLORS.textSecondary,
                maxWidth: 680,
                whiteSpace: "nowrap",
                overflow: "hidden",
                textOverflow: "ellipsis",
              }}
            >
              {subtitle}
            </span>
          ) : null}
        </div>
      ) : null}

      <div
        style={{
          fontFamily: FONT_FAMILY.zh,
          fontSize,
          fontWeight: 800,
          lineHeight: 1.18,
          letterSpacing: "0.015em",
          color: "#FFFFFF",
          textShadow: "0 6px 20px rgba(0, 0, 0, 0.55)",
          maxWidth: LAYOUT.contentWidth,
          display: "-webkit-box",
          WebkitLineClamp: 2,
          WebkitBoxOrient: "vertical",
          overflow: "hidden",
        }}
      >
        {renderZone1Title(cleanTitle, highlights)}
      </div>
    </div>
  );
};
