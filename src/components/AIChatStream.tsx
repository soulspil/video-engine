import React, { useMemo } from "react";
import {
  AbsoluteFill,
  interpolate,
  spring,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";
import { AlertTriangle, Bot, CheckCircle2, User } from "lucide-react";
import {
  BENTO_CARD_SHADOW,
  COLORS,
  CONTENT_WIDTH,
  FONT_FAMILY,
  LAYOUT,
  SAFE_MARGIN_X,
  SPRING_CRISP,
  TERMINAL_CARD_SHADOW,
} from "../theme";
import { MicroSfx } from "./MicroSfx";

export interface AIChatStreamProps {
  /** 顶部用户提示词气泡 */
  prompt: string;
  /** AI 流式生成的响应文本 */
  responseText: string;
  /** 字数上限（用于右上角计数器预警，默认 300） */
  limit?: number;
  /** 开始流式打字的帧号，默认 8 */
  startFrame?: number;
  /** 每帧打出字符数，默认 1.4 */
  charsPerFrame?: number;
  /** 接近上限警告阈值比例，默认 0.9 */
  warningRatio?: number;
  /** 聊天窗口标题，默认 "AI 对话输出" */
  title?: string;
  /** 对话视口总高度，默认 940 */
  height?: number;
  /** 距顶部距离，默认 LAYOUT.stageTop + 32 (242px) */
  topOffset?: number;
  /** 是否开启打字与超标警告音效，默认 true */
  soundEnabled?: boolean;
  /** 打字音效音量，默认 0.24 */
  typingVolume?: number;
  /** 超标警告 thud 音效音量，默认 0.5 */
  alertVolume?: number;
}

const countChars = (text: string): number => {
  return text.replace(/\s+/g, "").length;
};

const estimateTextBlockHeight = (
  text: string,
  maxLineUnits: number,
  lineHeightPx: number
): number => {
  if (!text) {
    return lineHeightPx;
  }
  const paragraphs = text.split("\n");
  let totalLines = 0;

  for (const para of paragraphs) {
    if (para.length === 0) {
      totalLines += 1;
      continue;
    }
    let units = 0;
    let linesInPara = 1;
    for (let i = 0; i < para.length; i++) {
      const code = para.charCodeAt(i);
      const charUnits = code > 0x2e80 ? 1.0 : 0.56;
      if (units + charUnits > maxLineUnits) {
        linesInPara += 1;
        units = charUnits;
      } else {
        units += charUnits;
      }
    }
    totalLines += linesInPara;
  }

  return totalLines * lineHeightPx;
};

/**
 * 浅色便当盒风 AI 对话流式打字机组件
 */
export const AIChatStream: React.FC<AIChatStreamProps> = ({
  prompt,
  responseText,
  limit = 300,
  startFrame = 8,
  charsPerFrame = 1.4,
  warningRatio = 0.9,
  title = "AI 对话输出",
  height = 940,
  topOffset = LAYOUT.stageTop + 32,
  soundEnabled = true,
  typingVolume = 0.24,
  alertVolume = 0.5,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const enterSpring = spring({
    frame,
    fps,
    config: SPRING_CRISP,
  });

  const enterOpacity = interpolate(frame, [0, 5], [0.35, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });

  const totalChars = responseText.length;
  const elapsedTyping = Math.max(0, frame - startFrame);
  const visibleLen = Math.min(
    totalChars,
    Math.floor(elapsedTyping * charsPerFrame)
  );
  const visibleText = responseText.slice(0, visibleLen);
  const isTyping = frame >= startFrame && visibleLen < totalChars;
  const isFinished = visibleLen >= totalChars && totalChars > 0;

  const visibleCount = countChars(visibleText);
  const isApproaching = visibleCount >= Math.floor(limit * warningRatio);
  const isOverLimit = visibleCount > limit;

  const exceedFrame = useMemo(() => {
    let nonSpace = 0;
    for (let i = 0; i < responseText.length; i++) {
      if (!/\s/.test(responseText[i])) {
        nonSpace += 1;
        if (nonSpace > limit) {
          return startFrame + Math.ceil((i + 1) / charsPerFrame);
        }
      }
    }
    return null;
  }, [responseText, limit, startFrame, charsPerFrame]);

  const typingTriggers = useMemo(() => {
    if (!soundEnabled || totalChars === 0) {
      return [];
    }
    const typingDuration = Math.ceil(totalChars / charsPerFrame);
    const triggers: number[] = [];
    for (let f = startFrame; f < startFrame + typingDuration; f += 5) {
      triggers.push(f);
    }
    return triggers;
  }, [soundEnabled, totalChars, charsPerFrame, startFrame]);

  const cursorOpacity = isTyping
    ? 1
    : 0.25 + 0.75 * (0.5 + 0.5 * Math.sin((frame / fps) * Math.PI * 3.2));

  const shakeX =
    isOverLimit && exceedFrame !== null && frame >= exceedFrame
      ? Math.sin((frame - exceedFrame) * 1.9) *
        Math.exp(-(frame - exceedFrame) * 0.14) *
        9
      : 0;

  const headerHeight = 82;
  const viewportHeight = height - headerHeight - 32;
  const lineHeightPx = 54;
  const maxUnitsPerLine = 19.5;

  const computeScrollAtFrame = (f: number): number => {
    const len = Math.min(
      totalChars,
      Math.floor(Math.max(0, f - startFrame) * charsPerFrame)
    );
    const slice = responseText.slice(0, len);
    const promptH = estimateTextBlockHeight(prompt, 18.5, 46) + 48;
    const responseH = estimateTextBlockHeight(
      slice,
      maxUnitsPerLine,
      lineHeightPx
    );
    const totalInnerHeight = promptH + 22 + responseH + 24;
    return Math.max(0, totalInnerHeight - viewportHeight);
  };

  let smoothScroll = 0;
  const smoothWindow = 6;
  for (let offset = 0; offset < smoothWindow; offset++) {
    smoothScroll += computeScrollAtFrame(Math.max(0, frame - offset));
  }
  smoothScroll /= smoothWindow;

  const badgeColor = isOverLimit
    ? COLORS.accentRed
    : isApproaching
      ? COLORS.accentYellow
      : COLORS.accentGreen;

  const badgeBg = isOverLimit
    ? COLORS.accentRedBg
    : isApproaching
      ? COLORS.accentYellowBg
      : COLORS.accentGreenBg;

  return (
    <AbsoluteFill style={{ pointerEvents: "none" }}>
      {typingTriggers.map((tf) => (
        <MicroSfx
          key={`type-${tf}`}
          type="typing"
          atFrame={tf}
          durationInFrames={12}
          volume={typingVolume}
          muted={!soundEnabled}
        />
      ))}

      {exceedFrame !== null ? (
        <MicroSfx
          type="thud"
          atFrame={exceedFrame}
          volume={alertVolume}
          muted={!soundEnabled}
        />
      ) : null}

      <div
        style={{
          position: "absolute",
          left: SAFE_MARGIN_X,
          top: topOffset,
          width: CONTENT_WIDTH,
          height,
          borderRadius: 24,
          backgroundColor: COLORS.terminalBg,
          border: `1.5px solid ${isOverLimit ? COLORS.accentRedBorder : COLORS.terminalBorder}`,
          boxShadow: TERMINAL_CARD_SHADOW ?? BENTO_CARD_SHADOW,
          overflow: "hidden",
          display: "flex",
          flexDirection: "column",
          opacity: enterOpacity,
          transform: `translate3d(0, ${interpolate(enterSpring, [0, 1], [18, 0]).toFixed(2)}px, 0) scale(${interpolate(enterSpring, [0, 1], [0.97, 1]).toFixed(4)})`,
        }}
      >
        <div
          style={{
            height: headerHeight,
            padding: "0 28px",
            backgroundColor: COLORS.terminalHeaderBg,
            borderBottom: `1px solid ${COLORS.terminalBorder}`,
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            flexShrink: 0,
          }}
        >
          <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
            <div
              style={{
                width: 38,
                height: 38,
                borderRadius: 10,
                backgroundColor: COLORS.accentBlueBg,
                border: `1px solid ${COLORS.accentBlueBorder}`,
                display: "flex",
                alignItems: "center",
                justifyContent: "center",
              }}
            >
              <Bot size={20} color={COLORS.accentBlue} />
            </div>
            <span
              style={{
                fontFamily: FONT_FAMILY.zh,
                fontSize: 24,
                fontWeight: 800,
                color: COLORS.textPrimary,
                letterSpacing: "0.02em",
              }}
            >
              {title}
            </span>
          </div>

          <div
            style={{
              display: "inline-flex",
              alignItems: "center",
              gap: 8,
              padding: "8px 16px",
              borderRadius: 999,
              backgroundColor: badgeBg,
              border: `1.5px solid ${badgeColor}`,
              transform: `translate3d(${shakeX.toFixed(2)}px, 0, 0)`,
            }}
          >
            {isOverLimit ? (
              <AlertTriangle size={18} color={COLORS.accentRed} />
            ) : isFinished ? (
              <CheckCircle2 size={18} color={COLORS.accentGreen} />
            ) : null}
            <span
              style={{
                fontFamily: FONT_FAMILY.mono,
                fontSize: 22,
                fontWeight: 700,
                fontVariantNumeric: "tabular-nums",
                color: badgeColor,
              }}
            >
              {visibleCount} / {limit} 字
            </span>
          </div>
        </div>

        <div
          style={{
            position: "relative",
            flex: 1,
            padding: "22px 30px",
            overflow: "hidden",
          }}
        >
          <div
            style={{
              transform: `translate3d(0, ${-smoothScroll.toFixed(2)}px, 0)`,
              willChange: "transform",
              display: "flex",
              flexDirection: "column",
              gap: 22,
            }}
          >
            <div
              style={{
                display: "flex",
                alignItems: "flex-start",
                gap: 14,
                padding: "16px 20px",
                borderRadius: 16,
                backgroundColor: COLORS.bgSurface,
                border: `1px solid ${COLORS.borderSubtle}`,
              }}
            >
              <div
                style={{
                  width: 34,
                  height: 34,
                  borderRadius: 10,
                  backgroundColor: COLORS.accentBlueBg,
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "center",
                  flexShrink: 0,
                  marginTop: 2,
                }}
              >
                <User size={18} color={COLORS.accentBlue} />
              </div>
              <div
                style={{
                  fontFamily: FONT_FAMILY.zh,
                  fontSize: 31,
                  fontWeight: 700,
                  lineHeight: 1.48,
                  color: COLORS.textPrimary,
                }}
              >
                {prompt}
              </div>
            </div>

            <div
              style={{
                fontFamily: FONT_FAMILY.zh,
                fontSize: 36,
                fontWeight: 500,
                lineHeight: "54px",
                color: COLORS.textSecondary,
                whiteSpace: "pre-wrap",
                wordBreak: "break-word",
                fontVariantNumeric: "tabular-nums",
              }}
            >
              <span>{visibleText}</span>
              <span
                style={{
                  display: "inline-block",
                  width: 4,
                  height: 34,
                  marginLeft: 4,
                  borderRadius: 2,
                  backgroundColor: isOverLimit
                    ? COLORS.accentRed
                    : COLORS.accentBlue,
                  verticalAlign: "middle",
                  opacity: cursorOpacity,
                }}
              />
            </div>
          </div>

          {smoothScroll > 2 ? (
            <div
              style={{
                position: "absolute",
                top: 0,
                left: 0,
                right: 0,
                height: 32,
                background: `linear-gradient(to bottom, ${COLORS.terminalBg}, transparent)`,
                pointerEvents: "none",
              }}
            />
          ) : null}
        </div>
      </div>
    </AbsoluteFill>
  );
};
