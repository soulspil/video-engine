import React from "react";
import {
  AbsoluteFill,
  interpolate,
  spring,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";
import { CheckCircle2, Zap } from "lucide-react";
import {
  BENTO_CARD_SHADOW,
  COLORS,
  CONTENT_WIDTH,
  EASE_OUT_CUBIC,
  FONT_FAMILY,
  LAYOUT,
  SAFE_MARGIN_X,
  SPRING_CRISP,
} from "../../theme";
import { MicroSfx } from "../../components/MicroSfx";

export type CompareVariant = "split-cards" | "horizontal-bars";

export interface CompareSplitProps {
  /** 左侧对比项短标题 */
  leftTitle: string;
  /** 左侧大号核心指标 */
  leftMetric: string;
  /** 右侧对比项短标题 */
  rightTitle: string;
  /** 右侧大号核心指标 */
  rightMetric: string;
  /** 胜出侧："left" | "right" | "none" */
  winnerSide?: "left" | "right" | "none";
  /** 胜出/高亮侧底部微标文案（默认 "更优方案"，传空字符串 "" 可隐藏） */
  winnerLabel?: string;
  /** 胜出/高亮侧边框与微标色调（默认 "green"，触发警示场景可传 "amber"、"red" 或 "danger"） */
  winnerTone?: "green" | "amber" | "red" | "danger";
  /** 视觉变体：split-cards（左右双卡 VS 模板）| horizontal-bars（横向条形图对比模板） */
  variant?: CompareVariant;
  /** 可选自定义左侧条形图百分比 (0..100)，horizontal-bars 变体使用 */
  leftBarPercent?: number;
  /** 可选自定义右侧条形图百分比 (0..100)，horizontal-bars 变体使用 */
  rightBarPercent?: number;
  /** 可选横向对比卡片顶栏标题（默认 "实测指标横向对比"） */
  headerTitle?: string;
  /** 可选横向对比卡片右上角标签（默认 "BENCHMARK"） */
  headerBadge?: string;
  /** 可选左侧卡分段要点（用于多 Beat 逐条点亮，消除 >4s 静态） */
  leftSteps?: readonly string[];
  /** 可选右侧卡分段要点（用于多 Beat 逐条点亮，消除 >4s 静态） */
  rightSteps?: readonly string[];
  /** 无胜负互补模式（winnerSide="none"）下，左卡切到右卡高亮的进度比例（默认 0.68） */
  switchAtRatio?: number;
  /** 当前幕总帧数 */
  durationInFrames?: number;
  /** 音效时间戳数组 */
  sfxTriggersMs?: readonly { sound?: string; atMs: number }[];
  /** 可选词级字幕元信息 */
  captions?: readonly unknown[];
  /** 可选口播原文 */
  narration?: string;
  /** 是否开启组件内独立音效，默认 false */
  soundEnabled?: boolean;
}

const pickMetricFontSize = (metric: string): number => {
  const chars = Array.from(metric.trim());
  if (chars.length === 0) return 74;
  // split-cards 有效宽度 402px，留出中央 VS 徽章安全余量按 376px 计算单行上限
  const emUnits = chars.reduce(
    (sum, ch) => sum + (/[\u3000-\u303f\uff00-\uffef\u4e00-\u9fff]/.test(ch) ? 1 : 0.62),
    0
  );
  if (emUnits <= 4) return 74;
  return Math.max(30, Math.min(74, Math.floor(376 / Math.max(1, emUnits))));
};

const inferBarPercentages = (
  leftMetric: string,
  rightMetric: string,
  winnerSide: "left" | "right" | "none",
  leftOverride?: number,
  rightOverride?: number
): [number, number] => {
  if (
    typeof leftOverride === "number" &&
    typeof rightOverride === "number" &&
    Number.isFinite(leftOverride) &&
    Number.isFinite(rightOverride)
  ) {
    return [
      Math.max(12, Math.min(100, leftOverride)),
      Math.max(12, Math.min(100, rightOverride)),
    ];
  }

  const mL = leftMetric.match(/-?\d+(?:\.\d+)?/);
  const mR = rightMetric.match(/-?\d+(?:\.\d+)?/);
  if (mL && mR) {
    const a = Math.abs(Number(mL[0]));
    const b = Math.abs(Number(mR[0]));
    const maxVal = Math.max(a, b, 1);
    if (a > 0 && b > 0 && a !== b) {
      return [
        Math.max(18, Math.round((a / maxVal) * 96)),
        Math.max(18, Math.round((b / maxVal) * 96)),
      ];
    }
  }

  if (winnerSide === "right") return [38, 92];
  if (winnerSide === "left") return [92, 38];
  return [64, 64];
};

/**
 * 浅色便当盒风 · 多变体对比模板（避免同一视频内模板重复）：
 * - variant="split-cards"：左右双 Bento 白卡 + VS 徽标（卡片放大 ~14%，紧贴字幕上方）；
 * - variant="horizontal-bars"：Bento 横向条形图对比卡片（动画推进条 + 胜出侧高亮 + 劣势侧压暗）。
 */
export const CompareSplit: React.FC<CompareSplitProps> = ({
  leftTitle,
  leftMetric,
  rightTitle,
  rightMetric,
  winnerSide = "none",
  winnerLabel = "更优方案",
  winnerTone = "green",
  variant = "split-cards",
  leftBarPercent,
  rightBarPercent,
  headerTitle = "实测指标横向对比",
  headerBadge = "BENCHMARK",
  leftSteps,
  rightSteps,
  switchAtRatio,
  durationInFrames: propDurationInFrames,
  soundEnabled = false,
}) => {
  const frame = useCurrentFrame();
  const { fps, durationInFrames: ctxDuration } = useVideoConfig();

  const totalFrames = Math.max(60, propDurationInFrames ?? ctxDuration);
  const hasSteps = Boolean((leftSteps && leftSteps.length > 0) || (rightSteps && rightSteps.length > 0));
  // 压缩左右对比卡片入场间隔至 12–15 帧（约 0.4–0.5 秒），避免右侧长时间留空
  const rightEnterFrame = Math.min(
    15,
    Math.max(12, Math.round(totalFrames * 0.12))
  );
  const verdictFrame = Math.max(
    rightEnterFrame + 14,
    Math.round(totalFrames * (hasSteps ? 0.64 : 0.55))
  );

  // 无胜负双方法互补模式（winnerSide === "none"）3 节拍时间轴：
  // Beat 1 (0~34%)：左卡首尾重点；Beat 2 (34%~68%)：左卡中层背景夹心插入；Beat 3 (68%~100%)：右卡聚焦单段复核
  const beat2Frame = Math.max(24, Math.round(totalFrames * 0.34));
  const beat2MidFrame = Math.max(beat2Frame + 18, Math.round(totalFrames * 0.51));
  const resolvedSwitchRatio =
    typeof switchAtRatio === "number" && Number.isFinite(switchAtRatio)
      ? Math.max(0.15, Math.min(0.85, switchAtRatio))
      : 0.68;
  const beat3Frame =
    typeof switchAtRatio === "number" && Number.isFinite(switchAtRatio)
      ? Math.max(18, Math.round(totalFrames * resolvedSwitchRatio))
      : Math.max(beat2MidFrame + 18, Math.round(totalFrames * 0.68));
  const beat3MidFrame = Math.max(beat3Frame + 18, Math.round(totalFrames * Math.min(0.92, resolvedSwitchRatio + 0.16)));

  const leftSpring = spring({
    frame,
    fps,
    config: SPRING_CRISP,
  });

  const rightSpring =
    frame < rightEnterFrame
      ? 0
      : spring({
          frame: frame - rightEnterFrame,
          fps,
          config: SPRING_CRISP,
        });

  const verdictSpring =
    frame < verdictFrame
      ? 0
      : spring({
          frame: frame - verdictFrame,
          fps,
          config: SPRING_CRISP,
        });

  const beat2Spring =
    frame < beat2Frame
      ? 0
      : spring({
          frame: frame - beat2Frame,
          fps,
          config: SPRING_CRISP,
        });

  const beat2MidSpring =
    frame < beat2MidFrame
      ? 0
      : spring({
          frame: frame - beat2MidFrame,
          fps,
          config: SPRING_CRISP,
        });

  const beat3Spring =
    frame < beat3Frame
      ? 0
      : spring({
          frame: frame - beat3Frame,
          fps,
          config: SPRING_CRISP,
        });

  const beat3MidSpring =
    frame < beat3MidFrame
      ? 0
      : spring({
          frame: frame - beat3MidFrame,
          fps,
          config: SPRING_CRISP,
        });

  const sweepProgress = interpolate(
    frame,
    [verdictFrame, totalFrames],
    [0, 1],
    {
      extrapolateLeft: "clamp",
      extrapolateRight: "clamp",
      easing: EASE_OUT_CUBIC,
    }
  );

  const hasWinner = winnerSide === "left" || winnerSide === "right";
  const isLeftPhase = !hasWinner && frame < beat3Frame;
  const isMidLayerPhase = !hasWinner && frame >= beat2Frame && frame < beat3Frame;
  const isRightPhase = !hasWinner && frame >= beat3Frame;
  const continuousProgress = Math.min(1, Math.max(0, frame / totalFrames));
  const pulseGlow = 0.5 + 0.5 * Math.sin((frame / fps) * Math.PI * 2.2);
  // 1.5s 周期扫光，确保主舞台无 >=2.8s 静态帧
  const shimmerCycle = ((frame % Math.round(fps * 1.5)) / Math.round(fps * 1.5));
  const shimmerLeftPct = Math.round(interpolate(shimmerCycle, [0, 1], [-35, 135]));
  const isDangerTone = winnerTone === "red" || winnerTone === "danger";
  const resolvedWinnerColor = isDangerTone
    ? COLORS.accentRed
    : winnerTone === "amber"
      ? COLORS.accentYellow
      : COLORS.accentGreen;
  const resolvedWinnerBg = isDangerTone
    ? COLORS.accentRedBg
    : winnerTone === "amber"
      ? COLORS.accentYellowBg
      : COLORS.accentGreenBg;
  const resolvedWinnerLabel = winnerLabel.trim();

  const [leftPct, rightPct] = inferBarPercentages(
    leftMetric,
    rightMetric,
    winnerSide,
    leftBarPercent,
    rightBarPercent
  );

  const renderSplitCard = (side: "left" | "right") => {
    const isLeft = side === "left";
    const title = isLeft ? leftTitle : rightTitle;
    const metric = isLeft ? leftMetric : rightMetric;
    const enterProg = isLeft ? leftSpring : rightSpring;

    const isWinner = hasWinner && winnerSide === side;
    const isLoser = hasWinner && winnerSide !== side;
    const isWinnerPhase = hasWinner && frame >= beat2Frame;
    const isCardStepFocus =
      hasWinner &&
      hasSteps &&
      ((isLeft && !isWinnerPhase) || (!isLeft && isWinnerPhase));

    const baseOpacity = interpolate(enterProg, [0, 0.35], [0, 1], {
      extrapolateRight: "clamp",
    });
    const verdictOpacity = isLoser
      ? isDangerTone
        ? hasSteps && !isWinnerPhase
          ? 1
          : interpolate(
              hasSteps ? beat2Spring : verdictSpring,
              [0, 1],
              [1, 0.86]
            )
        : hasSteps && !isWinnerPhase
          ? 1
          : interpolate(
              hasSteps ? beat2Spring : verdictSpring,
              [0, 1],
              [1, 0.56]
            )
      : hasWinner && hasSteps && !isWinnerPhase && !isLeft
        ? 0.55
        : !hasWinner
          ? isLeft
            ? isRightPhase
              ? interpolate(beat3Spring, [0, 1], [1, 0.72])
              : 1
            : isRightPhase
              ? 1
              : 0.72
          : 1;

    const enterScale = interpolate(enterProg, [0, 1], [0.94, 1]);
    const verdictScale = isWinner
      ? hasSteps && !isWinnerPhase
        ? 0.98
        : interpolate(hasSteps ? beat2Spring : verdictSpring, [0, 1], [1, 1.04])
      : isLoser
        ? hasSteps && !isWinnerPhase
          ? 1.02
          : interpolate(hasSteps ? beat2Spring : verdictSpring, [0, 1], [1, 0.97])
        : !hasWinner
          ? isLeft
            ? isLeftPhase
              ? 1.02
              : interpolate(beat3Spring, [0, 1], [1.02, 0.98])
            : isRightPhase
              ? interpolate(beat3Spring, [0, 1], [0.98, 1.03])
              : 0.98
          : interpolate(verdictSpring, [0, 1], [1, 1.02]);

    const borderColor = isWinner
      ? hasSteps && !isWinnerPhase
        ? COLORS.borderSubtle
        : resolvedWinnerColor
      : isLoser && isDangerTone
        ? "rgba(16, 185, 129, 0.55)"
        : isCardStepFocus
          ? COLORS.accentBlue
          : !hasWinner
            ? isLeft
              ? isLeftPhase
                ? COLORS.accentYellow
                : COLORS.borderSubtle
              : isRightPhase
                ? COLORS.accentGreen
                : COLORS.borderSubtle
            : COLORS.borderSubtle;

    const metricColor = isWinner
      ? resolvedWinnerColor
      : isLoser && isDangerTone
        ? COLORS.accentGreen
        : isLoser && verdictSpring > 0.2
          ? COLORS.textSecondary
          : isLeft
            ? !hasWinner
              ? COLORS.accentYellow
              : COLORS.accentRed
            : !hasWinner && isRightPhase
              ? COLORS.accentGreen
              : "#60A5FA";

    const isWinnerGlowing = hasWinner && isWinner && verdictSpring > 0.2;
    const winnerGlowRgba = isDangerTone
      ? `rgba(239, 68, 68, ${(0.22 + pulseGlow * 0.14).toFixed(2)})`
      : winnerTone === "amber"
        ? `rgba(250, 204, 21, ${(0.18 + pulseGlow * 0.10).toFixed(2)})`
        : "rgba(16, 185, 129, 0.20)";
    const cardBoxShadow =
      !hasWinner && ((isLeft && isLeftPhase) || (!isLeft && isRightPhase))
        ? `${BENTO_CARD_SHADOW}, 0 0 ${(22 + pulseGlow * 14).toFixed(1)}px ${isLeft ? "rgba(250, 204, 21, 0.16)" : "rgba(16, 185, 129, 0.22)"}`
        : isWinnerGlowing
          ? `${BENTO_CARD_SHADOW}, 0 0 ${(20 + pulseGlow * 12).toFixed(1)}px ${winnerGlowRgba}`
          : isLoser && isDangerTone
            ? `${BENTO_CARD_SHADOW}, 0 0 14px rgba(16, 185, 129, 0.12)`
            : BENTO_CARD_SHADOW;

    // 无胜负双方法互补模式卡片内部多节拍演进微件（消除 >3s 静止）
    const leftTopAppear = interpolate(
      frame,
      [Math.round(totalFrames * 0.04), Math.round(totalFrames * 0.16)],
      [0, 1],
      { extrapolateLeft: "clamp", extrapolateRight: "clamp", easing: EASE_OUT_CUBIC }
    );
    const leftBotAppear = interpolate(
      frame,
      [Math.round(totalFrames * 0.16), Math.round(totalFrames * 0.30)],
      [0, 1],
      { extrapolateLeft: "clamp", extrapolateRight: "clamp", easing: EASE_OUT_CUBIC }
    );
    const rightScanX = isRightPhase
      ? interpolate(
          (frame - beat3Frame) % Math.max(36, Math.round(totalFrames * 0.14)),
          [0, Math.max(36, Math.round(totalFrames * 0.14))],
          [0, 100]
        )
      : 0;
    const isCardFocused = !hasWinner && ((isLeft && isLeftPhase) || (!isLeft && isRightPhase));
    const hasCardShimmer =
      isCardFocused || (hasWinner && (frame < verdictFrame ? isLeft : isWinner));

    return (
      <div
        style={{
          position: "relative",
          width: 454,
          height: 610,
          borderRadius: 24,
          backgroundColor: COLORS.bgSurface,
          border: `${isWinner || isCardFocused ? 2.5 : 1.5}px solid ${borderColor}`,
          boxShadow: cardBoxShadow,
          padding: "40px 26px",
          boxSizing: "border-box",
          overflow: "hidden",
          display: "flex",
          flexDirection: "column",
          alignItems: "center",
          justifyContent: "space-between",
          textAlign: "center",
          opacity: baseOpacity * verdictOpacity,
          transform: `translate3d(0, ${interpolate(enterProg, [0, 1], [24, 0]).toFixed(2)}px, 0) scale(${(enterScale * verdictScale).toFixed(4)})`,
        }}
      >
        {hasCardShimmer ? (
          <div
            style={{
              position: "absolute",
              top: 0,
              bottom: 0,
              left: `${shimmerLeftPct}%`,
              width: "45%",
              background: isWinner && isDangerTone
                ? "linear-gradient(105deg, transparent 20%, rgba(239, 68, 68, 0.12) 50%, transparent 80%)"
                : isLoser && isDangerTone
                  ? "linear-gradient(105deg, transparent 20%, rgba(16, 185, 129, 0.10) 50%, transparent 80%)"
                  : isLeft
                    ? hasWinner
                      ? "linear-gradient(105deg, transparent 20%, rgba(239, 68, 68, 0.10) 50%, transparent 80%)"
                      : "linear-gradient(105deg, transparent 20%, rgba(250, 204, 21, 0.09) 50%, transparent 80%)"
                    : "linear-gradient(105deg, transparent 20%, rgba(16, 185, 129, 0.11) 50%, transparent 80%)",
              pointerEvents: "none",
            }}
          />
        ) : null}
        <div
          style={{
            display: "flex",
            flexDirection: "column",
            alignItems: "center",
            gap: 14,
          }}
        >
          <span
            style={{
              width: 14,
              height: 14,
              borderRadius: "50%",
              backgroundColor: metricColor,
            }}
          />
          <div
            style={{
              fontFamily: FONT_FAMILY.zh,
              fontSize: 32,
              fontWeight: 800,
              lineHeight: 1.3,
              color: COLORS.textPrimary,
            }}
          >
            {title}
          </div>
        </div>

        <div
          style={{
            width: 80,
            height: 2,
            backgroundColor: COLORS.borderSubtle,
          }}
        />

        <div
          style={{
            fontFamily: /[\u4e00-\u9fff]/.test(metric)
              ? FONT_FAMILY.zh
              : FONT_FAMILY.mono,
            fontSize: !hasWinner ? Math.min(31, pickMetricFontSize(metric)) : pickMetricFontSize(metric),
            fontWeight: 900,
            lineHeight: 1.3,
            fontVariantNumeric: "tabular-nums",
            color: metricColor,
            wordBreak: "break-word",
          }}
        >
          {metric}
        </div>

        {!hasWinner && !hasSteps ? (
          isLeft ? (
            <div
              style={{
                width: "100%",
                display: "flex",
                flexDirection: "column",
                gap: 9,
              }}
            >
              <div
                style={{
                  position: "relative",
                  overflow: "hidden",
                  padding: "9px 14px",
                  borderRadius: 12,
                  backgroundColor: "rgba(250, 204, 21, 0.14)",
                  border: `1.5px solid ${COLORS.accentYellow}`,
                  fontFamily: FONT_FAMILY.zh,
                  fontSize: 19,
                  fontWeight: 800,
                  color: COLORS.accentYellow,
                  opacity: interpolate(leftTopAppear, [0, 0.5], [0, 1], { extrapolateRight: "clamp" }),
                  transform: `translateY(${interpolate(leftTopAppear, [0, 1], [10, 0]).toFixed(1)}px)`,
                }}
              >
                {isLeftPhase ? (
                  <div
                    style={{
                      position: "absolute",
                      top: 0,
                      bottom: 0,
                      left: `${shimmerLeftPct}%`,
                      width: "35%",
                      background: "linear-gradient(90deg, transparent, rgba(250, 204, 21, 0.25), transparent)",
                      pointerEvents: "none",
                    }}
                  />
                ) : null}
                1. 最核心放最前
              </div>
              <div
                style={{
                  position: "relative",
                  overflow: "hidden",
                  padding: "9px 14px",
                  borderRadius: 12,
                  backgroundColor: isMidLayerPhase
                    ? "rgba(148, 163, 184, 0.16)"
                    : "rgba(148, 163, 184, 0.06)",
                  border: `1.5px dashed ${isMidLayerPhase ? COLORS.textSecondary : COLORS.borderSubtle}`,
                  fontFamily: FONT_FAMILY.zh,
                  fontSize: 18,
                  fontWeight: 700,
                  color: isMidLayerPhase ? COLORS.textPrimary : COLORS.textSecondary,
                  opacity:
                    beat2Spring > 0.02
                      ? interpolate(beat2Spring, [0, 1], [0.25, beat2MidSpring > 0.2 ? 0.68 : 0.92])
                      : 0.25,
                  transform: `scale(${beat2Spring > 0.02 ? interpolate(beat2Spring, [0, 1], [0.92, 1]).toFixed(3) : 0.92})`,
                }}
              >
                {isMidLayerPhase ? (
                  <div
                    style={{
                      position: "absolute",
                      top: 0,
                      bottom: 0,
                      left: `${shimmerLeftPct}%`,
                      width: "38%",
                      background: "linear-gradient(90deg, transparent, rgba(255, 255, 255, 0.18), transparent)",
                      pointerEvents: "none",
                    }}
                  />
                ) : null}
                {beat2MidSpring > 0.3 ? "2. 普通背景塞中间（已弱化夹心）" : "2. 普通背景塞中间（夹心）"}
              </div>
              <div
                style={{
                  position: "relative",
                  overflow: "hidden",
                  padding: "9px 14px",
                  borderRadius: 12,
                  backgroundColor: "rgba(56, 189, 248, 0.14)",
                  border: `1.5px solid #38BDF8`,
                  fontFamily: FONT_FAMILY.zh,
                  fontSize: 19,
                  fontWeight: 800,
                  color: "#38BDF8",
                  opacity: interpolate(leftBotAppear, [0, 0.5], [0, 1], { extrapolateRight: "clamp" }),
                  transform: `translateY(${interpolate(leftBotAppear, [0, 1], [10, 0]).toFixed(1)}px)`,
                }}
              >
                3. 第二重要放最后
              </div>
            </div>
          ) : (
            <div
              style={{
                width: "100%",
                padding: "16px 14px",
                borderRadius: 14,
                backgroundColor: isRightPhase
                  ? "rgba(16, 185, 129, 0.14)"
                  : COLORS.terminalBg,
                border: `1.5px solid ${isRightPhase ? COLORS.accentGreen : COLORS.borderSubtle}`,
                display: "flex",
                flexDirection: "column",
                gap: 10,
                position: "relative",
                overflow: "hidden",
              }}
            >
              {isRightPhase ? (
                <div
                  style={{
                    position: "absolute",
                    top: 0,
                    bottom: 0,
                    left: `${shimmerLeftPct}%`,
                    width: "40%",
                    background: "linear-gradient(90deg, transparent, rgba(16, 185, 129, 0.28), transparent)",
                    pointerEvents: "none",
                  }}
                />
              ) : null}
              <div
                style={{
                  fontFamily: FONT_FAMILY.zh,
                  fontSize: 20,
                  fontWeight: 800,
                  color: isRightPhase ? COLORS.accentGreen : COLORS.textSecondary,
                }}
              >
                {beat3MidSpring > 0.3
                  ? "单段复核 PASS ✓"
                  : isRightPhase
                    ? "关键条款单独截段再问"
                    : "等待兜底复核"}
              </div>
              <div
                style={{
                  height: 8,
                  borderRadius: 999,
                  backgroundColor: "rgba(255,255,255,0.08)",
                  overflow: "hidden",
                }}
              >
                <div
                  style={{
                    width: isRightPhase
                      ? `${Math.max(25, Math.min(100, Math.round(rightScanX)))}%`
                      : `${Math.round(14 + 12 * pulseGlow)}%`,
                    height: "100%",
                    borderRadius: 999,
                    backgroundColor: isRightPhase ? COLORS.accentGreen : COLORS.accentBlue,
                  }}
                />
              </div>
              <div
                style={{
                  fontFamily: FONT_FAMILY.zh,
                  fontSize: 17,
                  fontWeight: 700,
                  color: isRightPhase ? COLORS.textPrimary : COLORS.textSecondary,
                }}
              >
                合同签字 / 报销金额必复核
              </div>
            </div>
          )
        ) : hasSteps ? (
          (() => {
            const stepsList = isLeft ? leftSteps : rightSteps;
            if (!stepsList || stepsList.length === 0) return null;
            const baseRatio = !hasWinner
              ? isLeft
                ? 0.04
                : Math.min(0.5, resolvedSwitchRatio - 0.04)
              : isLeft
                ? 0.05
                : 0.36;
            const stepSpan = !hasWinner && !isLeft ? 0.12 : 0.14;
            return (
              <div
                style={{
                  width: "100%",
                  display: "flex",
                  flexDirection: "column",
                  gap: 10,
                }}
              >
                {stepsList.map((st, idx) => {
                  const stFrame = Math.round(totalFrames * (baseRatio + idx * stepSpan));
                  const stProg =
                    frame < stFrame
                      ? 0
                      : spring({
                          frame: frame - stFrame,
                          fps,
                          config: SPRING_CRISP,
                        });
                  const stepTone = isWinner
                    ? resolvedWinnerColor
                    : isLoser && isDangerTone
                      ? COLORS.accentGreen
                      : !hasWinner && isLeft && isLeftPhase
                        ? COLORS.accentYellow
                        : !hasWinner && !isLeft && isRightPhase
                          ? COLORS.accentGreen
                          : "#60A5FA";
                  const stepBg = isWinner
                    ? resolvedWinnerBg
                    : isLoser && isDangerTone
                      ? COLORS.accentGreenBg
                      : !hasWinner && isLeft && isLeftPhase
                        ? COLORS.accentYellowBg
                        : !hasWinner && !isLeft && isRightPhase
                          ? COLORS.accentGreenBg
                          : COLORS.accentBlueBg;
                  return (
                    <div
                      key={idx}
                      style={{
                        padding: "10px 14px",
                        borderRadius: 12,
                        backgroundColor:
                          stProg > 0.1 ? stepBg : COLORS.terminalBg,
                        border: `1.5px solid ${stProg > 0.1 ? stepTone : COLORS.borderSubtle}`,
                        fontFamily: FONT_FAMILY.zh,
                        fontSize: 20,
                        fontWeight: 700,
                        color:
                          stProg > 0.1
                            ? COLORS.textPrimary
                            : COLORS.textSecondary,
                        opacity: interpolate(stProg, [0, 0.5], [0.25, 1], {
                          extrapolateRight: "clamp",
                        }),
                        transform: `translateY(${interpolate(stProg, [0, 1], [10, 0]).toFixed(1)}px)`,
                      }}
                    >
                      {st}
                    </div>
                  );
                })}
              </div>
            );
          })()
        ) : null}

        <div style={{ height: 42, display: "flex", alignItems: "center" }}>
          {isWinner && resolvedWinnerLabel && verdictSpring > 0.05 ? (
            <div
              style={{
                display: "inline-flex",
                alignItems: "center",
                gap: 8,
                padding: "9px 22px",
                borderRadius: 999,
                backgroundColor: resolvedWinnerBg,
                border: `1.5px solid ${resolvedWinnerColor}`,
                opacity: verdictSpring,
                transform: `scale(${interpolate(verdictSpring, [0, 1], [0.85, 1]).toFixed(4)})`,
              }}
            >
              {winnerTone === "green" ? (
                <CheckCircle2 size={20} color={resolvedWinnerColor} />
              ) : (
                <Zap size={20} color={resolvedWinnerColor} />
              )}
              <span
                style={{
                  fontFamily: FONT_FAMILY.zh,
                  fontSize: 22,
                  fontWeight: 800,
                  color: resolvedWinnerColor,
                }}
              >
                {resolvedWinnerLabel}
              </span>
            </div>
          ) : !hasWinner ? (
            <div
              style={{
                width: 240,
                height: 6,
                borderRadius: 3,
                backgroundColor: COLORS.borderSubtle,
                overflow: "hidden",
              }}
            >
              <div
                style={{
                  width: `${Math.max(8, Math.round(continuousProgress * 100))}%`,
                  height: "100%",
                  backgroundColor: metricColor,
                }}
              />
            </div>
          ) : null}
        </div>
      </div>
    );
  };

  const renderHorizontalBars = () => {
    const leftBarStart = Math.max(6, Math.round(totalFrames * 0.06));
    const leftBarEnd = Math.max(leftBarStart + 18, Math.round(totalFrames * 0.28));
    const rightBarStart = Math.max(leftBarEnd + 4, Math.round(totalFrames * 0.30));
    const rightBarEnd = Math.max(rightBarStart + 18, Math.round(totalFrames * 0.54));

    const leftBarProg = interpolate(frame, [leftBarStart, leftBarEnd], [0, 1], {
      extrapolateLeft: "clamp",
      extrapolateRight: "clamp",
      easing: EASE_OUT_CUBIC,
    });
    const rightBarProg = interpolate(frame, [rightBarStart, rightBarEnd], [0, 1], {
      extrapolateLeft: "clamp",
      extrapolateRight: "clamp",
      easing: EASE_OUT_CUBIC,
    });

    const items = [
      {
        side: "left" as const,
        title: leftTitle,
        metric: leftMetric,
        pct: leftPct,
        enterProg: leftSpring,
        barProg: leftBarProg,
      },
      {
        side: "right" as const,
        title: rightTitle,
        metric: rightMetric,
        pct: rightPct,
        enterProg: rightSpring,
        barProg: rightBarProg,
      },
    ];

    const outerCardShadow =
      hasWinner && verdictSpring > 0.2
        ? `${BENTO_CARD_SHADOW}, 0 0 ${(20 + pulseGlow * 14).toFixed(1)}px ${isDangerTone ? "rgba(239, 68, 68, 0.16)" : winnerTone === "amber" ? "rgba(250, 204, 21, 0.16)" : "rgba(16, 185, 129, 0.20)"}`
        : `${BENTO_CARD_SHADOW}, 0 0 ${(14 + pulseGlow * 10).toFixed(1)}px rgba(56, 189, 248, 0.12)`;

    return (
      <div
        className="flex flex-col justify-between"
        style={{
          position: "absolute",
          left: SAFE_MARGIN_X,
          top: LAYOUT.stageTop + 140,
          width: CONTENT_WIDTH,
          height: 680,
          borderRadius: 24,
          backgroundColor: COLORS.bgSurface,
          border: `1px solid ${COLORS.borderSubtle}`,
          boxShadow: outerCardShadow,
          padding: "44px 42px 32px",
          overflow: "hidden",
          opacity: interpolate(leftSpring, [0, 0.35], [0, 1], {
            extrapolateRight: "clamp",
          }),
          transform: `translate3d(0, ${interpolate(leftSpring, [0, 1], [22, 0]).toFixed(2)}px, 0)`,
        }}
      >
        <div
          style={{
            position: "absolute",
            top: 0,
            bottom: 0,
            left: `${shimmerLeftPct}%`,
            width: "45%",
            background:
              "linear-gradient(105deg, transparent 20%, rgba(56, 189, 248, 0.14) 50%, transparent 80%)",
            pointerEvents: "none",
          }}
        />
        <div className="flex items-center justify-between border-b pb-5" style={{ borderColor: COLORS.borderSubtle }}>
          <div className="flex items-center gap-3">
            <span
              style={{
                width: 12,
                height: 12,
                borderRadius: "50%",
                backgroundColor: COLORS.accentBlue,
                boxShadow: `0 0 ${Math.round(6 + 8 * pulseGlow)}px rgba(56, 189, 248, ${(0.35 + 0.35 * pulseGlow).toFixed(2)})`,
                transform: `scale(${(0.92 + 0.16 * pulseGlow).toFixed(3)})`,
              }}
            />
            <span
              style={{
                fontFamily: FONT_FAMILY.zh,
                fontSize: 28,
                fontWeight: 800,
                color: COLORS.textPrimary,
              }}
            >
              {headerTitle}
            </span>
          </div>
          <span
            style={{
              fontFamily: FONT_FAMILY.mono,
              fontSize: 18,
              fontWeight: 700,
              color: COLORS.textSecondary,
              padding: "4px 12px",
              borderRadius: 999,
              backgroundColor: COLORS.bgMuted,
            }}
          >
            {headerBadge}
          </span>
        </div>

        <div className="flex flex-1 flex-col justify-center gap-10">
          {items.map((item) => {
            const isWinner = hasWinner && winnerSide === item.side;
            const isLoser = hasWinner && winnerSide !== item.side;
            const barColor = isWinner
              ? resolvedWinnerColor
              : isLoser && isDangerTone
                ? COLORS.accentGreen
                : item.side === "left"
                  ? COLORS.accentRed
                  : COLORS.accentBlue;
            const rowOpacity =
              interpolate(item.enterProg, [0, 0.35], [0, 1], {
                extrapolateRight: "clamp",
              }) * (isLoser ? interpolate(verdictSpring, [0, 1], [1, 0.42]) : 1);
            const barFill = interpolate(item.barProg, [0, 1], [0, item.pct]);

            return (
              <div
                key={item.side}
                className="flex flex-col gap-3.5 rounded-2xl p-6"
                style={{
                  backgroundColor: isWinner ? resolvedWinnerBg : COLORS.bgPrimary,
                  border: `1.5px solid ${isWinner && verdictSpring > 0.1 ? resolvedWinnerColor : COLORS.borderSubtle}`,
                  opacity: rowOpacity,
                  transform: `scale(${(isWinner ? interpolate(verdictSpring, [0, 1], [1, 1.02]) : 1).toFixed(4)})`,
                }}
              >
                <div className="flex items-center justify-between gap-4">
                  <div className="flex items-center gap-3">
                    <span
                      style={{
                        fontFamily: FONT_FAMILY.zh,
                        fontSize: 32,
                        fontWeight: 800,
                        color: COLORS.textPrimary,
                      }}
                    >
                      {item.title}
                    </span>
                    {isWinner && resolvedWinnerLabel && verdictSpring > 0.05 ? (
                      <span
                        className="inline-flex items-center gap-1.5 rounded-full"
                        style={{
                          padding: "4px 14px",
                          backgroundColor: COLORS.bgSurface,
                          border: `1.5px solid ${resolvedWinnerColor}`,
                          fontFamily: FONT_FAMILY.zh,
                          fontSize: 19,
                          fontWeight: 800,
                          color: resolvedWinnerColor,
                        }}
                      >
                        <CheckCircle2 size={17} color={resolvedWinnerColor} />
                        {resolvedWinnerLabel}
                      </span>
                    ) : null}
                  </div>
                  <span
                    style={{
                      fontFamily: /[\u4e00-\u9fff]/.test(item.metric)
                        ? FONT_FAMILY.zh
                        : FONT_FAMILY.mono,
                      fontSize: 36,
                      fontWeight: 900,
                      fontVariantNumeric: "tabular-nums",
                      color: barColor,
                    }}
                  >
                    {item.metric}
                  </span>
                </div>

                {/* 横向条形图轨道 */}
                <div
                  className="w-full overflow-hidden rounded-full"
                  style={{
                    height: 28,
                    backgroundColor: COLORS.borderSubtle,
                  }}
                >
                  <div
                    style={{
                      position: "relative",
                      overflow: "hidden",
                      width: `${barFill.toFixed(1)}%`,
                      height: "100%",
                      borderRadius: 999,
                      backgroundColor: barColor,
                      boxShadow: isWinner && verdictSpring > 0.1
                        ? `0 0 ${Math.round(10 + 10 * pulseGlow)}px ${resolvedWinnerColor}66`
                        : undefined,
                    }}
                  >
                    <div
                      style={{
                        position: "absolute",
                        top: 0,
                        bottom: 0,
                        left: `${shimmerLeftPct}%`,
                        width: "34%",
                        background:
                          "linear-gradient(90deg, transparent 0%, rgba(255,255,255,0.28) 50%, transparent 100%)",
                      }}
                    />
                  </div>
                </div>
              </div>
            );
          })}
        </div>

        <div
          style={{
            height: 4,
            borderRadius: 999,
            backgroundColor: "rgba(255,255,255,0.06)",
            overflow: "hidden",
            marginTop: 12,
          }}
        >
          <div
            style={{
              width: `${Math.max(4, Math.round(continuousProgress * 100))}%`,
              height: "100%",
              borderRadius: 999,
              backgroundColor: verdictSpring > 0.1 && hasWinner ? resolvedWinnerColor : COLORS.accentBlue,
            }}
          />
        </div>
      </div>
    );
  };

  return (
    <AbsoluteFill style={{ pointerEvents: "none" }}>
      <MicroSfx
        type="pop"
        atFrame={0}
        volume={0.42}
        muted={!soundEnabled}
      />
      <MicroSfx
        type="pop"
        atFrame={rightEnterFrame}
        volume={0.42}
        muted={!soundEnabled}
      />
      {hasWinner ? (
        <MicroSfx
          type="ding"
          atFrame={verdictFrame}
          volume={0.45}
          muted={!soundEnabled}
        />
      ) : null}

      {variant === "horizontal-bars" ? (
        renderHorizontalBars()
      ) : (
        <div
          style={{
            position: "absolute",
            left: SAFE_MARGIN_X,
            top: LAYOUT.stageTop + 170,
            width: CONTENT_WIDTH,
            height: 620,
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            gap: 32,
          }}
        >
          {renderSplitCard("left")}
          {renderSplitCard("right")}

          {/* 中央 VS 浅色圆形徽标（仅胜负对比模式显示，winnerSide="none" 时隐藏） */}
          {hasWinner && rightSpring > 0.02 ? (
            <div
              style={{
                position: "absolute",
                left: "50%",
                top: "50%",
                transform: `translate(-50%, -50%) scale(${interpolate(rightSpring, [0, 1], [0.6, 1]).toFixed(4)})`,
                width: 76,
                height: 76,
                borderRadius: "50%",
                backgroundColor: COLORS.bgSurface,
                border: `2px solid ${COLORS.borderSubtle}`,
                boxShadow: BENTO_CARD_SHADOW,
                display: "flex",
                alignItems: "center",
                justifyContent: "center",
                zIndex: 20,
                opacity: interpolate(rightSpring, [0, 0.4], [0, 1], {
                  extrapolateRight: "clamp",
                }),
              }}
            >
              <span
                style={{
                  fontFamily: FONT_FAMILY.en,
                  fontSize: 25,
                  fontWeight: 900,
                  color: COLORS.textPrimary,
                  letterSpacing: "0.04em",
                }}
              >
                VS
              </span>
            </div>
          ) : null}
        </div>
      )}
    </AbsoluteFill>
  );
};
