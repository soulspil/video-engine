import React from "react";
import { interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import {
  BENTO_CARD_SHADOW,
  COLORS,
  CONTENT_WIDTH,
  EASE_OUT_CUBIC,
  FONT_FAMILY,
  HERO_TITLE_DURATION_FRAMES,
  SAFE_MARGIN_X,
  SPRING_HOOK,
} from "../theme";
import { MicroSfx } from "./MicroSfx";

export interface HeroTitleProps {
  /** 顶部大标题正文（建议不超过 15 字） */
  title: string;
  /** 可选顶部极简角标（如 "AI 机制拆解"） */
  kicker?: string;
  /** 需要荧光黄高亮的关键词 */
  highlights?: string[];
  /** 大标题保持展开的帧数，默认 90 帧（3 秒） */
  durationInFrames?: number;
  /** 退场模式："watermark" 缩小淡出为左上角极小半透明水印 | "hide" 完全隐去 */
  exitMode?: "watermark" | "hide";
  /** 开始帧偏移，默认 0 */
  atFrame?: number;
  /** 是否触发第 0 帧 thud 音效，默认 true */
  soundEnabled?: boolean;
  /** thud 音效音量，默认 0.45 */
  sfxVolume?: number;
}

const renderHighlightedTitle = (
  text: string,
  highlights: string[]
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
            color: COLORS.markerYellow,
            display: "inline-block",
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
 * 顶部开场大标题组件（浅色便当盒风）：
 * 第 0 帧即刻高弹性撞击出现（无慢速淡入），
 * 第 80-95 帧平滑退场为极简左上角小水印或完全隐去，避让 top: 110px 章节进度条。
 */
export const HeroTitle: React.FC<HeroTitleProps> = ({
  title,
  kicker,
  highlights = [],
  durationInFrames = HERO_TITLE_DURATION_FRAMES,
  exitMode = "watermark",
  atFrame = 0,
  soundEnabled = true,
  sfxVolume = 0.45,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const localFrame = frame - atFrame;
  if (localFrame < 0) {
    return null;
  }

  const exitStart = Math.max(15, durationInFrames - 10);
  const exitEnd = Math.max(exitStart + 1, durationInFrames + 5);

  const enterSpring = spring({
    frame: localFrame,
    fps,
    config: SPRING_HOOK,
  });

  const enterScale = interpolate(enterSpring, [0, 1], [1.14, 1]);
  const enterY = interpolate(enterSpring, [0, 1], [-12, 0]);

  const exitProgress = interpolate(localFrame, [exitStart, exitEnd], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
    easing: EASE_OUT_CUBIC,
  });

  const heroOpacity = interpolate(exitProgress, [0, 0.72, 1], [1, 0.15, 0], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  const heroScale =
    enterScale *
    interpolate(exitProgress, [0, 1], [1, 0.52], {
      extrapolateLeft: "clamp",
      extrapolateRight: "clamp",
    });
  const heroTranslateX =
    exitMode === "watermark"
      ? interpolate(exitProgress, [0, 1], [0, -240])
      : 0;
  const heroTranslateY =
    enterY +
    interpolate(exitProgress, [0, 1], [0, exitMode === "watermark" ? -84 : -24]);

  const watermarkOpacity =
    exitMode === "watermark"
      ? interpolate(exitProgress, [0.35, 1], [0, 0.78], {
          extrapolateLeft: "clamp",
          extrapolateRight: "clamp",
        })
      : 0;
  const watermarkScale = interpolate(exitProgress, [0.35, 1], [1.08, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });

  return (
    <>
      <MicroSfx
        type="thud"
        atFrame={atFrame}
        volume={sfxVolume}
        muted={!soundEnabled}
      />

      {/* 前 3 秒顶部居中大标题 */}
      {heroOpacity > 0.01 ? (
        <div
          style={{
            position: "absolute",
            top: 175,
            left: SAFE_MARGIN_X,
            width: CONTENT_WIDTH,
            display: "flex",
            flexDirection: "column",
            alignItems: "center",
            textAlign: "center",
            opacity: heroOpacity,
            transform: `translate3d(${heroTranslateX}px, ${heroTranslateY}px, 0) scale(${heroScale})`,
            transformOrigin: "center top",
            pointerEvents: "none",
            zIndex: 30,
          }}
        >
          {kicker ? (
            <div
              style={{
                marginBottom: 14,
                padding: "6px 16px",
                borderRadius: 999,
                backgroundColor: COLORS.accentBlueBg,
                border: `1px solid ${COLORS.accentBlueBorder}`,
                fontFamily: FONT_FAMILY.en,
                fontSize: 20,
                fontWeight: 700,
                letterSpacing: "0.08em",
                color: COLORS.accentBlue,
                textTransform: "uppercase",
              }}
            >
              {kicker}
            </div>
          ) : null}

          <div
            style={{
              fontFamily: FONT_FAMILY.zh,
              fontSize: 58,
              fontWeight: 800,
              lineHeight: 1.24,
              letterSpacing: "0.02em",
              color: COLORS.textPrimary,
            }}
          >
            {renderHighlightedTitle(title, highlights)}
          </div>

          <div
            style={{
              marginTop: 18,
              width: 72,
              height: 4,
              borderRadius: 2,
              backgroundColor: COLORS.accentBlue,
            }}
          />
        </div>
      ) : null}

      {/* 退场后的左上角极简白底胶囊水印（位于 top: 110px 进度条上方，绝不重叠） */}
      {exitMode === "watermark" && watermarkOpacity > 0.01 ? (
        <div
          style={{
            position: "absolute",
            top: 46,
            left: SAFE_MARGIN_X,
            maxWidth: 460,
            padding: "6px 14px",
            borderRadius: 999,
            backgroundColor: COLORS.bgSurface,
            border: `1px solid ${COLORS.borderSubtle}`,
            boxShadow: BENTO_CARD_SHADOW,
            opacity: watermarkOpacity,
            transform: `scale(${watermarkScale})`,
            transformOrigin: "left top",
            pointerEvents: "none",
            zIndex: 25,
          }}
        >
          <div
            style={{
              fontFamily: FONT_FAMILY.zh,
              fontSize: 20,
              fontWeight: 700,
              lineHeight: 1.3,
              color: COLORS.textSecondary,
              whiteSpace: "nowrap",
              overflow: "hidden",
              textOverflow: "ellipsis",
            }}
          >
            {title}
          </div>
        </div>
      ) : null}
    </>
  );
};
