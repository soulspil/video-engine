import React, { useMemo } from "react";
import {
  AbsoluteFill,
  interpolate,
  spring,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";
import { Terminal } from "lucide-react";
import {
  COLORS,
  CONTENT_WIDTH,
  FONT_FAMILY,
  LAYOUT,
  SAFE_MARGIN_X,
  SPRING_CRISP,
  TERMINAL_CARD_SHADOW,
} from "../../theme";

export type TerminalStatus = "PASS" | "ALERT" | "WARN" | "INFO";

export interface TerminalLogEntry {
  text: string;
  status?: TerminalStatus;
  badge?: string;
}

export interface TerminalLogProps {
  /** 终端窗口标题 */
  title?: string;
  /** 顶部输入命令或提示词 */
  command?: string;
  /** 流式日志行列表（依次打字机输出并带状态徽章） */
  lines: readonly (string | TerminalLogEntry)[];
  /** 底部状态栏总结 */
  summaryBadge?: string;
  /** 可选顶栏状态角标（默认不显示，避免硬编码无关 LIVE STREAM） */
  statusBadge?: string;
  /** 强调色 */
  accentColor?: string;
  /** 当前幕总帧数 */
  durationInFrames?: number;
}

const STATUS_STYLE: Record<
  TerminalStatus,
  { color: string; bg: string; border: string; label: string }
> = {
  PASS: {
    color: COLORS.accentGreen,
    bg: COLORS.accentGreenBg,
    border: COLORS.accentGreenBorder,
    label: "PASS",
  },
  ALERT: {
    color: "#FF5A36",
    bg: COLORS.accentRedBg,
    border: COLORS.accentRedBorder,
    label: "ALERT",
  },
  WARN: {
    color: "#FFD60A",
    bg: COLORS.accentYellowBg,
    border: COLORS.accentYellowBorder,
    label: "WARN",
  },
  INFO: {
    color: COLORS.accentBlue,
    bg: COLORS.accentBlueBg,
    border: COLORS.accentBlueBorder,
    label: "INFO",
  },
};

/**
 * TerminalLog：命令行/AI 对话打字机实时流式输出组件。
 * 带光标闪烁、逐行流式打字与 PASS / ALERT 状态徽章，严格置于 Zone 2 (22%-75%)。
 */
const parseTerminalLine = (item: string | TerminalLogEntry): TerminalLogEntry => {
  if (typeof item !== "string") {
    if (item.status && item.status !== "INFO") return item;
    const m = item.text.trim().match(/^\[(ALERT|ERROR|FAIL|WARN|WARNING|PASS|OK|INFO)\]\s*(.*)$/i);
    if (m) {
      const rawTag = m[1].toUpperCase();
      const mapped: TerminalStatus =
        rawTag === "ALERT" || rawTag === "ERROR" || rawTag === "FAIL"
          ? "ALERT"
          : rawTag === "WARN" || rawTag === "WARNING"
            ? "WARN"
            : rawTag === "PASS" || rawTag === "OK"
              ? "PASS"
              : "INFO";
      return { ...item, text: m[2] || item.text, status: mapped };
    }
    return item;
  }
  const m = item.trim().match(/^\[(ALERT|ERROR|FAIL|WARN|WARNING|PASS|OK|INFO)\]\s*(.*)$/i);
  if (m) {
    const rawTag = m[1].toUpperCase();
    const mapped: TerminalStatus =
      rawTag === "ALERT" || rawTag === "ERROR" || rawTag === "FAIL"
        ? "ALERT"
        : rawTag === "WARN" || rawTag === "WARNING"
          ? "WARN"
          : rawTag === "PASS" || rawTag === "OK"
            ? "PASS"
            : "INFO";
    return { text: m[2] || item, status: mapped };
  }
  return { text: item, status: "INFO" };
};

export const TerminalLog: React.FC<TerminalLogProps> = ({
  title = "terminal · cli",
  command = "run --verify-output",
  lines,
  summaryBadge,
  statusBadge,
  accentColor = COLORS.accentBlue,
  durationInFrames: propDurationInFrames,
}) => {
  const frame = useCurrentFrame();
  const { fps, durationInFrames: ctxDuration } = useVideoConfig();
  const totalFrames = Math.max(45, propDurationInFrames ?? ctxDuration);

  const normalizedLines: TerminalLogEntry[] = useMemo(
    () =>
      (lines.length > 0 ? lines : [{ text: "等待任务输入", status: "INFO" as const }])
        .slice(0, 6)
        .map(parseTerminalLine),
    [lines]
  );

  const cardEnter = spring({
    frame,
    fps,
    config: SPRING_CRISP,
  });

  const cmdChars = Array.from(command);
  const cmdVisible = Math.min(cmdChars.length, Math.floor(frame * 1.6) + 2);
  const cmdDoneFrame = Math.min(22, Math.ceil(cmdChars.length / 1.6));

  const streamSpan = Math.max(24, totalFrames - cmdDoneFrame - 16);
  const perLineFrames = Math.max(14, Math.floor(streamSpan / normalizedLines.length));
  const cursorVisible = Math.floor(frame / 9) % 2 === 0;

  return (
    <AbsoluteFill style={{ pointerEvents: "none" }}>
      <div
        style={{
          position: "absolute",
          top: LAYOUT.stageTop,
          left: SAFE_MARGIN_X,
          width: CONTENT_WIDTH,
          height: LAYOUT.stageHeight,
          display: "flex",
          flexDirection: "column",
          justifyContent: "center",
          transform: `translate3d(0, ${interpolate(cardEnter, [0, 1], [16, 0]).toFixed(2)}px, 0)`,
        }}
      >
        <div
          style={{
            width: "100%",
            backgroundColor: COLORS.terminalBg,
            borderRadius: 26,
            border: `1px solid ${COLORS.terminalBorder}`,
            boxShadow: TERMINAL_CARD_SHADOW,
            overflow: "hidden",
            display: "flex",
            flexDirection: "column",
          }}
        >
          {/* macOS 顶栏 */}
          <div
            style={{
              height: 62,
              padding: "0 24px",
              backgroundColor: COLORS.terminalHeaderBg,
              borderBottom: `1px solid ${COLORS.terminalBorder}`,
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
            }}
          >
            <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
              <span style={{ width: 14, height: 14, borderRadius: "50%", backgroundColor: COLORS.windowDotRed }} />
              <span style={{ width: 14, height: 14, borderRadius: "50%", backgroundColor: COLORS.windowDotYellow }} />
              <span style={{ width: 14, height: 14, borderRadius: "50%", backgroundColor: COLORS.windowDotGreen }} />
              <Terminal size={18} color={COLORS.textSecondary} style={{ marginLeft: 10 }} />
              <span
                style={{
                  fontFamily: FONT_FAMILY.mono,
                  fontSize: 20,
                  fontWeight: 600,
                  color: COLORS.textSecondary,
                }}
              >
                {title}
              </span>
            </div>

            {statusBadge ? (
              <div
                style={{
                  padding: "5px 14px",
                  borderRadius: 999,
                  backgroundColor: COLORS.accentBlueBg,
                  border: `1px solid ${COLORS.accentBlueBorder}`,
                }}
              >
                <span
                  style={{
                    fontFamily: FONT_FAMILY.zh,
                    fontSize: 17,
                    fontWeight: 700,
                    color: accentColor,
                  }}
                >
                  {statusBadge}
                </span>
              </div>
            ) : null}
          </div>

          {/* 命令行输入区 */}
          <div
            style={{
              padding: "22px 26px 14px",
              borderBottom: `1px solid ${COLORS.borderSubtle}`,
              display: "flex",
              alignItems: "center",
              gap: 12,
            }}
          >
            <span
              style={{
                fontFamily: FONT_FAMILY.mono,
                fontSize: 26,
                fontWeight: 800,
                color: COLORS.accentGreen,
              }}
            >
              $
            </span>
            <span
              style={{
                fontFamily: FONT_FAMILY.mono,
                fontSize: 25,
                fontWeight: 600,
                color: "#E2E8F0",
              }}
            >
              {cmdChars.slice(0, cmdVisible).join("")}
              {frame < cmdDoneFrame && cursorVisible ? (
                <span
                  style={{
                    display: "inline-block",
                    width: 12,
                    height: 26,
                    marginLeft: 4,
                    verticalAlign: "middle",
                    backgroundColor: accentColor,
                  }}
                />
              ) : null}
            </span>
          </div>

          {/* 实时流式输出行 */}
          <div
            style={{
              padding: "22px 26px 26px",
              display: "flex",
              flexDirection: "column",
              gap: 14,
            }}
          >
            {normalizedLines.map((entry, idx) => {
              const rowStart = cmdDoneFrame + idx * perLineFrames;
              const localF = frame - rowStart;
              const started = localF >= 0;
              const chars = Array.from(entry.text);
              const visibleCount = started
                ? Math.min(chars.length, Math.max(1, Math.floor(localF * 1.9)))
                : 0;
              const isTyping = started && visibleCount < chars.length;
              const rowFinished = started && visibleCount >= chars.length;
              const statusKey: TerminalStatus = entry.status ?? "INFO";
              const st = STATUS_STYLE[statusKey] ?? STATUS_STYLE.INFO;
              const isActiveRow =
                started &&
                (idx === normalizedLines.length - 1 ||
                  frame < cmdDoneFrame + (idx + 1) * perLineFrames);

              const badgeScale = rowFinished
                ? spring({
                    frame: Math.max(0, localF - Math.ceil(chars.length / 1.9)),
                    fps,
                    config: { damping: 14, stiffness: 220, mass: 0.6 },
                  })
                : 0;

              if (!started) {
                return null;
              }
              return (
                <div
                  key={idx}
                  style={{
                    padding: "16px 20px",
                    borderRadius: 16,
                    backgroundColor: isActiveRow
                      ? "rgba(255, 255, 255, 0.06)"
                      : COLORS.terminalRowBg,
                    border: isActiveRow
                      ? `1px solid ${st.border}`
                      : `1px solid ${COLORS.borderSubtle}`,
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "space-between",
                    gap: 16,
                    opacity: 1,
                  }}
                >
                  <div
                    style={{
                      fontFamily: FONT_FAMILY.zh,
                      fontSize: 27,
                      fontWeight: 700,
                      lineHeight: 1.38,
                      color: COLORS.textPrimary,
                      flex: 1,
                    }}
                  >
                    {chars.slice(0, visibleCount).join("")}
                    {(isTyping || (isActiveRow && idx === normalizedLines.length - 1)) &&
                    cursorVisible ? (
                      <span
                        style={{
                          display: "inline-block",
                          width: 11,
                          height: 26,
                          marginLeft: 5,
                          verticalAlign: "middle",
                          backgroundColor: st.color,
                        }}
                      />
                    ) : null}
                  </div>

                  <div
                    style={{
                      padding: "6px 14px",
                      borderRadius: 999,
                      backgroundColor: st.bg,
                      border: `1px solid ${st.border}`,
                      opacity: rowFinished ? 1 : 0.25,
                      transform: `scale(${(rowFinished ? interpolate(badgeScale, [0, 1], [0.85, 1]) : 0.9).toFixed(4)})`,
                      flexShrink: 0,
                    }}
                  >
                    <span
                      style={{
                        fontFamily: FONT_FAMILY.mono,
                        fontSize: 18,
                        fontWeight: 800,
                        color: st.color,
                      }}
                    >
                      {entry.badge ?? st.label}
                    </span>
                  </div>
                </div>
              );
            })}
          </div>

          {summaryBadge ? (
            <div
              style={{
                padding: "14px 26px",
                borderTop: `1px solid ${COLORS.borderSubtle}`,
                backgroundColor: COLORS.terminalHeaderBg,
                display: "flex",
                alignItems: "center",
                justifyContent: "space-between",
              }}
            >
              <span
                style={{
                  fontFamily: FONT_FAMILY.zh,
                  fontSize: 21,
                  fontWeight: 700,
                  color: COLORS.textSecondary,
                }}
              >
                校验状态
              </span>
              <span
                style={{
                  fontFamily: FONT_FAMILY.zh,
                  fontSize: 22,
                  fontWeight: 800,
                  color: accentColor,
                }}
              >
                {summaryBadge}
              </span>
            </div>
          ) : null}
        </div>
      </div>
    </AbsoluteFill>
  );
};
