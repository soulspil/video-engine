import React from "react";
import { interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import {
  COLORS,
  FONT_FAMILY,
  HIGHLIGHT_FREEZE_FRAMES,
  SPRING_CRISP,
  TERMINAL_CARD_SHADOW,
} from "../theme";

export interface TerminalLogLine {
  /** 行文本 */
  text: string;
  /** 可选行前缀/标签（如 INFO / ERR / WARN / $） */
  prefix?: string;
  /** 语义色调 */
  tone?: "normal" | "error" | "warn" | "success" | "info";
}

export interface MacTerminalCardProps {
  /** 窗口标题（如 "terminal · zsh" / "error.log"） */
  title?: string;
  /** 日志或代码行列表 */
  lines: readonly (string | TerminalLogLine)[];
  /** 需要触发局部高光定格的目标行下标（0-based）或匹配文本 */
  highlightRow?: number | string;
  /** 高光定格起始帧（相对于当前序列，默认 24） */
  highlightStartFrame?: number;
  /** 高光定格持续帧数（建议 15~18 帧，默认 16 帧 ≈ 0.53s） */
  highlightDurationFrames?: number;
  /** 高光边框色调："red" | "blue"，默认 "red" */
  highlightTone?: "red" | "blue";
  /** 卡片宽度（默认 "100%"） */
  width?: number | string;
  /** 卡片高度（可选） */
  height?: number | string;
  /** 字号，默认 24 */
  fontSize?: number;
  /** 可选底部附加说明或自定义内容 */
  footer?: React.ReactNode;
  /** 外层补充样式 */
  style?: React.CSSProperties;
}

const normalizeLine = (item: string | TerminalLogLine): TerminalLogLine => {
  if (typeof item === "string") {
    return { text: item, tone: "normal" };
  }
  return item;
};

/**
 * macOS 风格深色悬浮终端/代码/高密度日志卡片：
 * - 固定 COLORS.terminalBg (#13161C) 深色底色 + 红/黄/绿三色窗口按钮，在柔光深灰 #1C1F26 画布上拉开层次；
 * - 支持“局部高光定格”机制：到达 highlightStartFrame 时触发 15~18 帧（0.5~0.6s）定格，
 *   非重点行 opacity 降至 0.25，目标行 scale(1.08) + 珊瑚红/苹果蓝高亮边框，定格结束后恢复正常节奏。
 */
export const MacTerminalCard: React.FC<MacTerminalCardProps> = ({
  title = "terminal · zsh",
  lines,
  highlightRow,
  highlightStartFrame = 24,
  highlightDurationFrames = HIGHLIGHT_FREEZE_FRAMES,
  highlightTone = "red",
  width = "100%",
  height,
  fontSize = 23,
  footer,
  style,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const normalized = lines.map(normalizeLine);
  const targetIndex =
    typeof highlightRow === "number"
      ? highlightRow
      : typeof highlightRow === "string" && highlightRow.trim()
        ? normalized.findIndex((l) =>
            l.text.toLowerCase().includes(highlightRow.trim().toLowerCase())
          )
        : -1;

  const hasHighlight = targetIndex >= 0 && targetIndex < normalized.length;
  const freezeEndFrame = highlightStartFrame + Math.max(12, highlightDurationFrames);

  // 定格激活度 (0 -> 1 -> 0)：进出各有 4 帧顺滑过渡，中间保持稳定定格
  let freezeProgress = 0;
  if (hasHighlight && frame >= highlightStartFrame - 4 && frame <= freezeEndFrame + 6) {
    if (frame < highlightStartFrame) {
      freezeProgress = interpolate(
        frame,
        [highlightStartFrame - 4, highlightStartFrame],
        [0, 1],
        { extrapolateLeft: "clamp", extrapolateRight: "clamp" }
      );
    } else if (frame <= freezeEndFrame) {
      freezeProgress = 1;
    } else {
      freezeProgress = interpolate(
        frame,
        [freezeEndFrame, freezeEndFrame + 6],
        [1, 0],
        { extrapolateLeft: "clamp", extrapolateRight: "clamp" }
      );
    }
  }

  const hlBorderColor =
    highlightTone === "blue" ? COLORS.accentBlue : COLORS.accentRed;
  const hlBgColor =
    highlightTone === "blue" ? COLORS.accentBlueBg : COLORS.accentRedBg;

  const enterSpring = spring({
    frame,
    fps,
    config: SPRING_CRISP,
  });

  return (
    <div
      className="flex flex-col overflow-hidden"
      style={{
        width,
        height,
        borderRadius: 24,
        backgroundColor: COLORS.terminalBg,
        border: `1px solid ${COLORS.terminalBorder}`,
        boxShadow: TERMINAL_CARD_SHADOW,
        transform: `scale(${interpolate(enterSpring, [0, 1], [0.97, 1]).toFixed(4)})`,
        ...style,
      }}
    >
      {/* macOS 三色圆点顶栏 */}
      <div
        className="flex shrink-0 items-center justify-between px-6"
        style={{
          height: 52,
          backgroundColor: COLORS.terminalHeaderBg,
          borderBottom: `1px solid ${COLORS.terminalBorder}`,
        }}
      >
        <div className="flex items-center gap-2.5">
          <span
            style={{
              width: 13,
              height: 13,
              borderRadius: "50%",
              backgroundColor: COLORS.windowDotRed,
            }}
          />
          <span
            style={{
              width: 13,
              height: 13,
              borderRadius: "50%",
              backgroundColor: COLORS.windowDotYellow,
            }}
          />
          <span
            style={{
              width: 13,
              height: 13,
              borderRadius: "50%",
              backgroundColor: COLORS.windowDotGreen,
            }}
          />
        </div>
        <span
          style={{
            fontFamily: FONT_FAMILY.mono,
            fontSize: 16,
            fontWeight: 600,
            color: COLORS.terminalMuted,
            letterSpacing: "0.02em",
          }}
        >
          {title}
        </span>
        <div style={{ width: 54 }} />
      </div>

      {/* 日志 / 代码行列表 */}
      <div className="flex flex-1 flex-col justify-center gap-2.5 px-7 py-6">
        {normalized.map((line, idx) => {
          const isTarget = idx === targetIndex;
          const rowOpacity =
            hasHighlight && !isTarget
              ? interpolate(freezeProgress, [0, 1], [1, 0.25])
              : 1;
          const rowScale = isTarget
            ? interpolate(freezeProgress, [0, 1], [1, 1.08])
            : 1;

          const toneColor =
            line.tone === "error"
              ? COLORS.accentRed
              : line.tone === "warn"
                ? COLORS.accentYellow
                : line.tone === "success"
                  ? COLORS.accentGreen
                  : line.tone === "info"
                    ? COLORS.accentBlue
                    : COLORS.terminalText;

          return (
            <div
              key={`term-row-${idx}`}
              className="flex items-center gap-3 rounded-xl px-4 py-2.5"
              style={{
                opacity: rowOpacity,
                transform: `scale(${rowScale.toFixed(4)})`,
                transformOrigin: "center center",
                backgroundColor:
                  isTarget && freezeProgress > 0.02
                    ? hlBgColor
                    : COLORS.terminalRowBg,
                border:
                  isTarget && freezeProgress > 0.02
                    ? `2px solid ${hlBorderColor}`
                    : `1px solid ${COLORS.borderSubtle}`,
              }}
            >
              <span
                style={{
                  fontFamily: FONT_FAMILY.mono,
                  fontSize: Math.max(15, fontSize - 6),
                  fontWeight: 600,
                  color:
                    isTarget && freezeProgress > 0.02
                      ? COLORS.textOnAccent
                      : COLORS.terminalMuted,
                  minWidth: 28,
                  userSelect: "none",
                }}
              >
                {line.prefix ?? String(idx + 1).padStart(2, "0")}
              </span>
              <span
                style={{
                  fontFamily: FONT_FAMILY.mono,
                  fontSize,
                  fontWeight: isTarget && freezeProgress > 0.02 ? 700 : 500,
                  lineHeight: 1.4,
                  color:
                    isTarget && freezeProgress > 0.02
                      ? COLORS.textOnAccent
                      : toneColor,
                  whiteSpace: "pre-wrap",
                  wordBreak: "break-word",
                }}
              >
                {line.text}
              </span>
            </div>
          );
        })}
      </div>

      {footer ? (
        <div
          className="shrink-0 px-7 py-4"
          style={{
            backgroundColor: COLORS.terminalHeaderBg,
            borderTop: `1px solid ${COLORS.terminalBorder}`,
          }}
        >
          {footer}
        </div>
      ) : null}
    </div>
  );
};
