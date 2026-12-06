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
  COLORS,
  CONTENT_WIDTH,
  EASE_OUT_CUBIC,
  FONT_FAMILY,
  LAYOUT,
  SAFE_MARGIN_X,
  SPRING_CRISP,
  TERMINAL_CARD_SHADOW,
} from "../../theme";
import { MicroSfx } from "../../components/MicroSfx";

export interface ChatDemoProps {
  /** 用户提问气泡文案 */
  userPrompt: string;
  /** AI 流式生成文本 */
  aiResponse: string;
  /** 目标字数阈值，默认 300 */
  counterTarget?: number;
  /** 可选目标结束实际读数（用于短样例文本按比例推演超标过程） */
  counterActual?: number;
  /** 超标警示标签（如 "已超标" / "字数失控"） */
  warningLabel?: string;
  /** 可选计数单位（默认根据语境自动识别 "字" 或 "个"） */
  counterUnit?: string;
  /** 可选目标阈值单位（与 counterUnit 不同时用于分开标注，如 "条" 对应 "500字 / 限3条"） */
  counterTargetUnit?: string;
  /** 可选顶部标题（默认 "AI 对话实测"） */
  headerTitle?: string;
  /** 是否隐藏右上角字数/漏检计数徽章（用于非字数统计的私聊/警示场景） */
  hideCounter?: boolean;
  /** 可选底部状态栏文案（覆盖默认字数偏差或漏检文案，避免与右上角徽章重复） */
  footerText?: string;
  /** 可选卡片高度（默认 860，短对话可设为 560~640 消除底部大面积留空） */
  cardHeight?: number;
  /** 当前幕总帧数 */
  durationInFrames?: number;
  /** 音效时间戳数组 */
  sfxTriggersMs?: readonly { sound?: string; atMs: number }[];
  /** 可选词级字幕元信息 */
  captions?: readonly unknown[];
  /** 可选口播原文 */
  narration?: string;
  /** 是否启用组件内音效，默认 false */
  soundEnabled?: boolean;
}

const countNonSpaceChars = (text: string): number => {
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
 * 柔光深灰暗调风 · AI 对话流式打字机与字数失控警示模板：
 * - 对话窗口底色 #13161C + 24px 圆角 + 1px 细亮边，提示词气泡 #262A34 拉开层次；
 * - 提示词示例字号放大约 15%（32px / 37px），精简卡片底部多余留白，竖屏易读；
 * - 超标时切换亮珊瑚红警示胶囊与抖动计数器。
 */
export const ChatDemo: React.FC<ChatDemoProps> = ({
  userPrompt,
  aiResponse,
  counterTarget = 300,
  counterActual,
  warningLabel,
  counterUnit,
  counterTargetUnit,
  headerTitle = "AI 对话实测",
  hideCounter = false,
  footerText,
  cardHeight: propCardHeight = 860,
  durationInFrames: propDurationInFrames,
  soundEnabled = false,
}) => {
  const resolvedUnit =
    counterUnit ??
    (/个/.test(userPrompt) && !/字/.test(userPrompt) ? "个" : "字");
  const resolvedMetricNoun =
    resolvedUnit === "项" ? "清单" : resolvedUnit === "个" ? "数量" : "字数";
  const frame = useCurrentFrame();
  const { fps, durationInFrames: ctxDuration } = useVideoConfig();

  const totalFrames = Math.max(60, propDurationInFrames ?? ctxDuration);
  const startFrame = Math.min(10, Math.max(4, Math.round(totalFrames * 0.06)));
  const finishTargetFrame = Math.max(
    startFrame + 24,
    Math.round(totalFrames * 0.74)
  );
  const totalChars = aiResponse.length;
  const charsPerFrame = Math.max(
    0.25,
    totalChars / Math.max(1, finishTargetFrame - startFrame)
  );

  const enterSpring = spring({
    frame,
    fps,
    config: SPRING_CRISP,
  });
  const enterOpacity = interpolate(frame, [0, 5], [0.35, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });

  const elapsedTyping = Math.max(0, frame - startFrame);
  const visibleLen = Math.min(
    totalChars,
    Math.floor(elapsedTyping * charsPerFrame)
  );
  const visibleText = aiResponse.slice(0, visibleLen);
  const isTyping = frame >= startFrame && visibleLen < totalChars;
  const isFinished = visibleLen >= totalChars && totalChars > 0;

  const literalNonSpace = countNonSpaceChars(aiResponse);
  const visibleNonSpace = countNonSpaceChars(visibleText);
  const isZeroMissAlert = counterActual === 0 && Boolean(warningLabel);
  const effectiveFinalCount =
    isZeroMissAlert
      ? 0
      : counterActual !== undefined && counterActual > 0
        ? counterActual
        : literalNonSpace;

  const displayedCount =
    totalChars > 0
      ? isZeroMissAlert
        ? 0
        : counterActual !== undefined && counterActual > 0
          ? Math.round((visibleLen / totalChars) * counterActual)
          : visibleNonSpace
      : 0;

  const target = Math.max(1, counterTarget);
  const isApproaching = !isZeroMissAlert && displayedCount >= Math.floor(target * 0.85);
  const isOverLimit = !isZeroMissAlert && displayedCount > target;

  const exceedFrame = useMemo(() => {
    if (isZeroMissAlert || effectiveFinalCount <= target || totalChars === 0) {
      return null;
    }
    if (counterActual !== undefined && counterActual > 0) {
      const ratio = (target + 0.5) / counterActual;
      const charIdx = Math.ceil(ratio * totalChars);
      return startFrame + Math.ceil(charIdx / charsPerFrame);
    }
    let nonSpace = 0;
    for (let i = 0; i < aiResponse.length; i++) {
      if (!/\s/.test(aiResponse[i])) {
        nonSpace += 1;
        if (nonSpace > target) {
          return startFrame + Math.ceil((i + 1) / charsPerFrame);
        }
      }
    }
    return null;
  }, [
    aiResponse,
    counterActual,
    effectiveFinalCount,
    isZeroMissAlert,
    target,
    totalChars,
    startFrame,
    charsPerFrame,
  ]);

  const typingTriggers = useMemo(() => {
    if (!soundEnabled || totalChars === 0) {
      return [];
    }
    const typingDuration = Math.ceil(totalChars / charsPerFrame);
    const triggers: number[] = [];
    for (let f = startFrame; f < startFrame + typingDuration; f += 6) {
      triggers.push(f);
    }
    return triggers;
  }, [soundEnabled, totalChars, charsPerFrame, startFrame]);

  const cursorOpacity = isTyping
    ? 1
    : 0.25 + 0.75 * (0.5 + 0.5 * Math.sin((frame / fps) * Math.PI * 3.2));

  const warningStart =
    exceedFrame ??
    Math.round(totalFrames * (isZeroMissAlert ? 0.45 : 0.68));
  const isZeroMissTriggered = isZeroMissAlert && frame >= warningStart;
  const isAlertActive = isOverLimit || isZeroMissTriggered;
  const alertEventFrame = isZeroMissAlert ? warningStart : exceedFrame;

  const shakeX =
    isAlertActive && alertEventFrame !== null && frame >= alertEventFrame
      ? Math.sin((frame - alertEventFrame) * 1.9) *
        Math.exp(-(frame - alertEventFrame) * 0.14) *
        9
      : 0;

  const showWarningBadge = Boolean(
    (isAlertActive && (warningLabel || true)) ||
      (warningLabel && frame >= warningStart)
  );
  const warningSpring =
    frame < warningStart
      ? 0
      : spring({
          frame: frame - warningStart,
          fps,
          config: SPRING_CRISP,
        });

  const summaryStart = isZeroMissAlert
    ? Math.max(warningStart + 2, Math.min(totalFrames - 18, Math.round(totalFrames * 0.48)))
    : Math.max(
        warningStart + 8,
        Math.min(totalFrames - 18, finishTargetFrame)
      );
  const summaryProgress = interpolate(
    frame,
    [summaryStart, summaryStart + 10],
    [0, 1],
    {
      extrapolateLeft: "clamp",
      extrapolateRight: "clamp",
      easing: EASE_OUT_CUBIC,
    }
  );

  // 精简卡片底部多余留白（默认 860px，短对话支持自定义紧凑高度）
  const cardHeight = Math.max(460, Math.min(900, propCardHeight));
  const cardTop = LAYOUT.stageTop + 72 + Math.round((860 - cardHeight) * 0.42);
  const headerHeight = 82;
  const footerHeight = summaryProgress > 0.02 ? 76 : 0;
  const viewportHeight = cardHeight - headerHeight - footerHeight - 28;
  const lineHeightPx = 54;
  const maxUnitsPerLine = 19.5;

  const computeScrollAtFrame = (f: number): number => {
    const len = Math.min(
      totalChars,
      Math.floor(Math.max(0, f - startFrame) * charsPerFrame)
    );
    const slice = aiResponse.slice(0, len);
    const promptH = estimateTextBlockHeight(userPrompt, 18.5, 46) + 46;
    const responseH = estimateTextBlockHeight(
      slice,
      maxUnitsPerLine,
      lineHeightPx
    );
    const totalInnerHeight = promptH + 20 + responseH + 14;
    return Math.max(0, totalInnerHeight - viewportHeight);
  };

  let smoothScroll = 0;
  const smoothWindow = 6;
  for (let offset = 0; offset < smoothWindow; offset++) {
    smoothScroll += computeScrollAtFrame(Math.max(0, frame - offset));
  }
  smoothScroll /= smoothWindow;

  const badgeColor = isAlertActive
    ? COLORS.accentRed
    : isZeroMissAlert
      ? COLORS.accentYellow
      : isApproaching
        ? COLORS.accentYellow
        : COLORS.accentGreen;

  const badgeBg = isAlertActive
    ? COLORS.accentRedBg
    : isZeroMissAlert
      ? COLORS.accentYellowBg
      : isApproaching
        ? COLORS.accentYellowBg
        : COLORS.accentGreenBg;

  const resolvedWarningText =
    warningLabel ?? (isOverLimit ? "字数失控" : "已生成");

  return (
    <AbsoluteFill style={{ pointerEvents: "none" }}>
      {typingTriggers.map((tf) => (
        <MicroSfx
          key={`type-${tf}`}
          type="typing"
          atFrame={tf}
          durationInFrames={10}
          volume={0.22}
          muted={!soundEnabled}
        />
      ))}

      {alertEventFrame !== null ? (
        <MicroSfx
          type="thud"
          atFrame={alertEventFrame}
          volume={0.48}
          muted={!soundEnabled}
        />
      ) : null}

      <div
        style={{
          position: "absolute",
          left: SAFE_MARGIN_X,
          top: cardTop,
          width: CONTENT_WIDTH,
          height: cardHeight,
          borderRadius: 24,
          backgroundColor: COLORS.terminalBg,
          border: `1.5px solid ${
            isAlertActive ? COLORS.accentRedBorder : COLORS.terminalBorder
          }`,
          boxShadow: TERMINAL_CARD_SHADOW,
          overflow: "hidden",
          display: "flex",
          flexDirection: "column",
          opacity: enterOpacity,
          transform: `translate3d(0, ${interpolate(enterSpring, [0, 1], [20, 0]).toFixed(2)}px, 0) scale(${interpolate(enterSpring, [0, 1], [0.97, 1]).toFixed(4)})`,
        }}
      >
        {/* 顶部栏：分层暗调底 + 亮苹果蓝图标 + 右上角实时字数计数器 */}
        <div
          style={{
            height: headerHeight,
            padding: "0 30px",
            backgroundColor: COLORS.terminalHeaderBg,
            borderBottom: `1px solid ${COLORS.terminalBorder}`,
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            flexShrink: 0,
            gap: 12,
          }}
        >
          <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
            <div
              style={{
                width: 40,
                height: 40,
                borderRadius: 12,
                backgroundColor: COLORS.accentBlueBg,
                border: `1px solid ${COLORS.accentBlueBorder}`,
                display: "flex",
                alignItems: "center",
                justifyContent: "center",
              }}
            >
              <Bot size={22} color={COLORS.accentBlue} />
            </div>
            <span
              style={{
                fontFamily: FONT_FAMILY.zh,
                fontSize: 25,
                fontWeight: 800,
                color: COLORS.textPrimary,
                letterSpacing: "0.01em",
              }}
            >
              {headerTitle}
            </span>
          </div>

          <div
            style={{
              display: "flex",
              alignItems: "center",
              gap: 10,
            }}
          >
            {showWarningBadge && warningSpring > 0.02 ? (
              <div
                style={{
                  display: "inline-flex",
                  alignItems: "center",
                  gap: 6,
                  padding: "7px 15px",
                  borderRadius: 999,
                  backgroundColor: isAlertActive
                    ? COLORS.accentRed
                    : COLORS.accentGreen,
                  opacity: interpolate(warningSpring, [0, 0.4], [0, 1], {
                    extrapolateRight: "clamp",
                  }),
                  transform: `scale(${interpolate(warningSpring, [0, 1], [0.82, 1]).toFixed(4)})`,
                }}
              >
                <span
                  style={{
                    fontFamily: FONT_FAMILY.zh,
                    fontSize: 20,
                    fontWeight: 800,
                    color: COLORS.textOnAccent,
                    whiteSpace: "nowrap",
                  }}
                >
                  {resolvedWarningText}
                </span>
              </div>
            ) : null}

            {!hideCounter ? (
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
                {isAlertActive ? (
                  <AlertTriangle size={18} color={COLORS.accentRed} />
                ) : isFinished && !isZeroMissAlert ? (
                  <CheckCircle2 size={18} color={COLORS.accentGreen} />
                ) : null}
                <span
                  style={{
                    fontFamily: FONT_FAMILY.mono,
                    fontSize: 22,
                    fontWeight: 700,
                    fontVariantNumeric: "tabular-nums",
                    color: badgeColor,
                    whiteSpace: "nowrap",
                  }}
                >
                  {isZeroMissTriggered
                    ? "漏检 1 项"
                    : counterTargetUnit
                      ? `${displayedCount}${resolvedUnit} / 限${target}${counterTargetUnit}`
                      : `${displayedCount} / ${target} ${resolvedUnit}`}
                </span>
              </div>
            ) : null}
          </div>
        </div>

        {/* 对话内容滚屏视口 */}
        <div
          style={{
            position: "relative",
            flex: 1,
            padding: "22px 30px 14px",
            overflow: "hidden",
          }}
        >
          <div
            style={{
              transform: `translate3d(0, ${-smoothScroll.toFixed(2)}px, 0)`,
              willChange: "transform",
              display: "flex",
              flexDirection: "column",
              gap: 20,
            }}
          >
            {/* 用户提问气泡（字号放大 ~15% 至 32px） */}
            <div
              style={{
                display: "flex",
                alignItems: "flex-start",
                gap: 14,
                padding: "18px 22px",
                borderRadius: 18,
                backgroundColor: COLORS.bgSurface,
                border: `1px solid ${COLORS.borderSubtle}`,
              }}
            >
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
                  flexShrink: 0,
                  marginTop: 2,
                }}
              >
                <User size={20} color={COLORS.accentBlue} />
              </div>
              <div
                style={{
                  fontFamily: FONT_FAMILY.zh,
                  fontSize: 32,
                  fontWeight: 700,
                  lineHeight: 1.45,
                  color: COLORS.textPrimary,
                }}
              >
                {userPrompt}
              </div>
            </div>

            {/* AI 流式回复区（字号放大 ~15% 至 37px） */}
            <div
              style={{
                fontFamily: FONT_FAMILY.zh,
                fontSize: 37,
                fontWeight: 500,
                lineHeight: "54px",
                color: COLORS.progressText,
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
                  height: 36,
                  marginLeft: 4,
                  borderRadius: 2,
                  backgroundColor: isAlertActive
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
                height: 36,
                background: `linear-gradient(to bottom, ${COLORS.terminalBg}, transparent)`,
                pointerEvents: "none",
              }}
            />
          ) : null}
        </div>

        {/* Beat 3 底部实时偏差进度条 */}
        {summaryProgress > 0.01 ? (
          <div
            style={{
              height: 76,
              padding: "0 30px",
              backgroundColor: isAlertActive ? COLORS.accentRedBg : COLORS.terminalHeaderBg,
              borderTop: `1px solid ${
                isAlertActive ? COLORS.accentRedBorder : COLORS.terminalBorder
              }`,
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
              opacity: summaryProgress,
              transform: `translate3d(0, ${interpolate(summaryProgress, [0, 1], [16, 0]).toFixed(2)}px, 0)`,
              flexShrink: 0,
            }}
          >
            <span
              style={{
                fontFamily: FONT_FAMILY.zh,
                fontSize: 23,
                fontWeight: 800,
                color: isAlertActive ? COLORS.accentRed : COLORS.accentGreen,
              }}
            >
              {footerText?.trim()
                ? footerText.trim()
                : isZeroMissAlert
                  ? `${warningLabel ?? "漏检核心条款"}（漏检 1 项）`
                  : isOverLimit
                    ? `超出设定上限 ${Math.max(1, displayedCount - target)} ${resolvedUnit}`
                    : `符合设定${resolvedMetricNoun} (${displayedCount} / ${target})`}
            </span>

            <div
              style={{
                width: 280,
                height: 12,
                borderRadius: 999,
                backgroundColor: COLORS.progressTrackBg,
                overflow: "hidden",
              }}
            >
              <div
                style={{
                  width: isZeroMissAlert
                    ? "100%"
                    : `${Math.min(100, Math.round((displayedCount / target) * 50))}%`,
                  height: "100%",
                  borderRadius: 999,
                  backgroundColor: isAlertActive
                    ? COLORS.accentRed
                    : COLORS.accentGreen,
                }}
              />
            </div>
          </div>
        ) : null}
      </div>
    </AbsoluteFill>
  );
};
