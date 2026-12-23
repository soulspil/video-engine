import React, { useMemo } from "react";
import {
  AbsoluteFill,
  interpolate,
  spring,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";
import { evolvePath } from "@remotion/paths";
import { AlertTriangle, CheckCircle2, Sparkles } from "lucide-react";
import {
  BENTO_CARD_SHADOW,
  COLORS,
  CONTENT_WIDTH,
  EASE_OUT_CUBIC,
  FONT_FAMILY,
  LAYOUT,
  SAFE_MARGIN_X,
  SPRING_CRISP,
  SPRING_HEAVY,
  SPRING_HOOK,
} from "../../theme";
import { MicroSfx } from "../../components/MicroSfx";
import { MacTerminalCard, type TerminalLogLine } from "../../components/MacTerminalCard";
import { BorderBeam } from "../../components/BorderBeam";

export interface HookSfxTrigger {
  sound: string;
  atMs: number;
}

export interface HookImpactProps {
  /** 核心痛点冲击大字（含 "→" 时自动拆分为左侧预期与右侧反转结果） */
  headline: string;
  /** 下方反转/认证徽章（如 "共计298字 ✓"） */
  badge?: string;
  /** 顶部内容分类胶囊（按选题传入：原理科普 / 实操教程 / 合规避坑 / 真机实测；默认 "核心看点" 防虚标实测） */
  categoryBadge?: string;
  /** 强调色，默认苹果蓝 #2563EB（痛点反转右侧/报错默认警示红或高亮蓝） */
  accentColor?: string;
  /** 当前幕总帧数 */
  durationInFrames?: number;
  /** 音效时间戳数组（可用于对齐 Beat 2 划除与 Beat 3 徽章弹出） */
  sfxTriggersMs?: readonly HookSfxTrigger[];
  /** 可选词级字幕元信息 */
  captions?: readonly unknown[];
  /** 可选口播原文 */
  narration?: string;
  /** 是否允许组件内播放独立音效（未挂载 masterAudio 时开启），默认 false */
  soundEnabled?: boolean;
  /** 可选前 3 秒报错终端/痛点日志弹窗内容（传入时以 macOS 深色浮窗展示强视觉钩子） */
  errorLogLines?: readonly (string | TerminalLogLine)[];
  /** 可选开场报错弹窗标题 */
  terminalTitle?: string;
  /** 可选聚光灯强调模式（默认 true，叠加确定性径向扫光与流光边框） */
  spotlight?: boolean;
}

const parseHeadlinePair = (
  headline: string
): { hasArrow: boolean; left: string; right: string } => {
  const trimmed = headline.trim();
  const match = trimmed.match(/^(.*?)\s*(?:→|->|=>|➡)\s*(.+)$/);
  if (match && match[1].trim() && match[2].trim()) {
    return {
      hasArrow: true,
      left: match[1].trim(),
      right: match[2].trim(),
    };
  }
  return {
    hasArrow: false,
    left: trimmed,
    right: "",
  };
};

const pickAdaptiveFontSize = (text: string, maxLenSize: number): number => {
  const len = Array.from(text).length;
  if (len <= 4) return maxLenSize;
  if (len <= 6) return Math.round(maxLenSize * 0.84);
  if (len <= 8) return Math.round(maxLenSize * 0.72);
  if (len <= 13) return Math.round(maxLenSize * 0.62);
  return Math.round(maxLenSize * 0.52);
};

/**
 * 浅色便当盒风 · 前 3 秒“视觉钩子”开场模板：
 * - 取消 frame 0 慢速淡入，改用高弹性 spring (damping: 12, stiffness: 220, mass: 0.6) 撞击入场；
 * - 前 12 帧触发微幅警示 X 轴抖动 Math.sin(frame * 2.5) * 10；
 * - Beat 2：珊瑚红斜线划除旧预期并物理跃变为右侧结果；
 * - Beat 3：下方弹出 Bento 认证徽章并在幕尾干净退场。
 */
export const HookImpact: React.FC<HookImpactProps> = ({
  headline,
  badge,
  categoryBadge = "核心看点",
  accentColor = COLORS.accentBlue,
  durationInFrames: propDurationInFrames,
  sfxTriggersMs,
  soundEnabled = false,
  errorLogLines,
  terminalTitle = "runtime-alert.log",
  spotlight = true,
}) => {
  const frame = useCurrentFrame();
  const { fps, durationInFrames: ctxDuration } = useVideoConfig();

  const totalFrames = Math.max(45, propDurationInFrames ?? ctxDuration);
  const { hasArrow, left, right } = useMemo(
    () => parseHeadlinePair(headline),
    [headline]
  );

  // Beat 2 / Beat 3 触发帧计算（优先对齐非起点的 sfxTriggersMs）
  const { strikeFrame, badgeFrame, exitStart, exitEnd } = useMemo(() => {
    const sortedTriggers = [...(sfxTriggersMs ?? [])]
      .map((t) => Math.round((t.atMs / 1000) * fps))
      .filter((f) => f >= 14 && f <= Math.round(totalFrames * 0.78))
      .sort((a, b) => a - b);

    const defaultStrike = Math.max(
      24,
      Math.min(Math.round(totalFrames * 0.38), totalFrames - 28)
    );
    const beat2 =
      sortedTriggers.find((f) => f >= 16 && f <= Math.round(totalFrames * 0.55)) ??
      defaultStrike;

    const defaultBadge = Math.max(
      beat2 + 14,
      Math.round(totalFrames * 0.65)
    );
    const beat3 =
      sortedTriggers.find((f) => f >= beat2 + 10) ??
      Math.min(defaultBadge, totalFrames - 18);

    const eStart =
      totalFrames <= 105
        ? Math.min(82, Math.max(beat3 + 8, totalFrames - 12))
        : Math.max(beat3 + 8, totalFrames - 12);
    const eEnd =
      totalFrames <= 105 ? Math.min(95, totalFrames) : totalFrames;

    return {
      strikeFrame: beat2,
      badgeFrame: Math.min(beat3, Math.max(beat2 + 8, eStart - 6)),
      exitStart: Math.min(eStart, totalFrames - 2),
      exitEnd: Math.max(Math.min(eStart, totalFrames - 2) + 1, eEnd),
    };
  }, [sfxTriggersMs, fps, totalFrames]);

  // Beat 1: 无慢速淡入，第 0 帧即高弹性撞击入场 + 前 12 帧 X 轴警示抖动
  const enterSpring = spring({
    frame,
    fps,
    config: SPRING_HOOK,
  });
  const hookShakeX = frame < 12 ? Math.sin(frame * 2.5) * 10 : 0;

  // Beat 2: 珊瑚红线横向划除 + 右侧结果物理跃变
  const strikeLineProgress = interpolate(
    frame,
    [strikeFrame, strikeFrame + 10],
    [0, 1],
    {
      extrapolateLeft: "clamp",
      extrapolateRight: "clamp",
      easing: EASE_OUT_CUBIC,
    }
  );
  const flipSpring =
    frame < strikeFrame + 4
      ? 0
      : spring({
          frame: frame - (strikeFrame + 4),
          fps,
          config: SPRING_HEAVY,
        });

  // Beat 3: 反转徽章弹出
  const badgeSpring =
    frame < badgeFrame
      ? 0
      : spring({
          frame: frame - badgeFrame,
          fps,
          config: SPRING_CRISP,
        });
  const badgeOpacity = interpolate(
    frame,
    [badgeFrame, badgeFrame + 5],
    [0, 1],
    { extrapolateLeft: "clamp", extrapolateRight: "clamp" }
  );

  // 退场：干净缩小淡出，不留常驻顶栏
  const exitProgress = interpolate(frame, [exitStart, exitEnd], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
    easing: EASE_OUT_CUBIC,
  });
  const stageOpacity = 1 - exitProgress;
  const stageScale = interpolate(exitProgress, [0, 1], [1, 0.88]);

  const pulsePhase = 0.5 + 0.5 * Math.sin((frame / fps) * Math.PI * 2.2);
  const sweepProgress = interpolate(
    frame,
    [strikeFrame, Math.max(strikeFrame + 1, exitStart)],
    [0, 1],
    { extrapolateLeft: "clamp", extrapolateRight: "clamp" }
  );

  const strikePath = "M 16 40 L 424 40";
  const evolvedStrike = evolvePath(strikeLineProgress, strikePath);

  const leftFontSize = pickAdaptiveFontSize(left, 144);
  const rightFontSize = pickAdaptiveFontSize(right || left, 152);
  const isPositiveBadge = Boolean(
    badge && /[✓✔√达标完成精准]/.test(badge)
  );
  const isWarningRight =
    hasArrow && (/[0-9]+/.test(right) || /[崩翻倍失控错卡降慢]/.test(right));
  const resultTone = isWarningRight ? COLORS.accentRed : accentColor;
  const resultBg = isWarningRight ? COLORS.accentRedBg : COLORS.accentBlueBg;
  const badgeTone = isPositiveBadge ? COLORS.accentGreen : COLORS.accentRed;
  const badgeBg = isPositiveBadge ? COLORS.accentGreenBg : COLORS.accentRedBg;

  const hasTerminalAlert = Boolean(errorLogLines && errorLogLines.length > 0);

  return (
    <AbsoluteFill style={{ pointerEvents: "none" }}>
      <MicroSfx
        type="thud"
        atFrame={0}
        volume={0.45}
        muted={!soundEnabled}
      />
      <MicroSfx
        type="swipe"
        atFrame={strikeFrame}
        volume={0.45}
        muted={!soundEnabled}
      />
      {badge ? (
        <MicroSfx
          type="pop"
          atFrame={badgeFrame}
          volume={0.42}
          muted={!soundEnabled}
        />
      ) : null}

      {/* 主视觉舞台区：top 210px, height 1020px, 居中下沉紧贴字幕上方 */}
      <div
        style={{
          position: "absolute",
          left: SAFE_MARGIN_X,
          top: LAYOUT.stageTop,
          width: CONTENT_WIDTH,
          height: LAYOUT.stageHeight,
          display: "flex",
          flexDirection: "column",
          alignItems: "center",
          justifyContent: "center",
          paddingTop: 48,
          opacity: stageOpacity,
          transform: `translate3d(${hookShakeX.toFixed(2)}px, 0, 0) scale(${stageScale.toFixed(4)})`,
        }}
      >
        {/* 主 Bento 痛点卡片（放大 ~12% 占比更饱满） */}
        <div
          className="flex w-full flex-col items-center justify-center"
          style={{
            position: "relative",
            overflow: "hidden",
            borderRadius: 24,
            backgroundColor: "rgba(18, 21, 28, 0.58)",
            backdropFilter: "blur(10px)",
            WebkitBackdropFilter: "blur(10px)",
            border: `1px solid ${COLORS.borderSubtle}`,
            boxShadow: BENTO_CARD_SHADOW,
            padding: hasTerminalAlert ? "36px 36px" : "56px 40px",
            transform: `translate3d(0, ${interpolate(enterSpring, [0, 1], [36, 0]).toFixed(2)}px, 0) scale(${interpolate(enterSpring, [0, 1], [1.14, 1]).toFixed(4)})`,
          }}
        >
          {spotlight ? (
            <>
              <div
                aria-hidden="true"
                style={{
                  position: "absolute",
                  inset: 0,
                  pointerEvents: "none",
                  background: `radial-gradient(500px circle at ${(50 + 24 * Math.sin((frame / fps) * 1.4)).toFixed(1)}% ${(24 + 12 * Math.cos((frame / fps) * 1.0)).toFixed(1)}%, ${resultTone}24 0%, rgba(38, 42, 52, 0) 68%)`,
                }}
              />
              <BorderBeam
                borderRadius={24}
                colorFrom={resultTone}
                colorTo="#FFD60A"
                durationSec={2.8}
                opacity={0.8}
              />
            </>
          ) : null}
          {/* 顶部警示微标 */}
          <div
            className="mb-6 inline-flex items-center gap-2 rounded-full"
            style={{
              padding: "8px 20px",
              backgroundColor: COLORS.accentRedBg,
              border: `1px solid ${COLORS.accentRedBorder}`,
            }}
          >
            <AlertTriangle size={20} color={COLORS.accentRed} />
            <span
              style={{
                fontFamily: FONT_FAMILY.zh,
                fontSize: 22,
                fontWeight: 700,
                color: COLORS.accentRed,
                letterSpacing: "0.02em",
              }}
            >
              {categoryBadge}
            </span>
          </div>

          {hasArrow ? (
            <div
              style={{
                position: "relative",
                width: "100%",
                height: 410,
                display: "flex",
                flexDirection: "column",
                alignItems: "center",
                justifyContent: "center",
              }}
            >
              {/* Beat 1 预期数字：划除后向上退让并压暗 */}
              <div
                style={{
                  position: "relative",
                  display: "inline-flex",
                  alignItems: "center",
                  justifyContent: "center",
                  padding: "10px 36px",
                  opacity: interpolate(flipSpring, [0, 1], [1, 0.35]),
                  transform: `translate3d(0, ${(interpolate(flipSpring, [0, 1], [0, -108])).toFixed(2)}px, 0) scale(${interpolate(flipSpring, [0, 1], [1, 0.72]).toFixed(4)})`,
                }}
              >
                <span
                  style={{
                    fontFamily: FONT_FAMILY.zh,
                    fontSize: leftFontSize,
                    fontWeight: 900,
                    lineHeight: 1.15,
                    letterSpacing: "-0.02em",
                    fontVariantNumeric: "tabular-nums",
                    color: COLORS.textPrimary,
                    whiteSpace: "nowrap",
                  }}
                >
                  {left}
                </span>

                {/* Beat 2 横向珊瑚红线划除 */}
                {strikeLineProgress > 0.01 ? (
                  <svg
                    width="100%"
                    height={80}
                    viewBox="0 0 440 80"
                    preserveAspectRatio="none"
                    style={{
                      position: "absolute",
                      left: 0,
                      right: 0,
                      top: "50%",
                      transform: "translateY(-50%)",
                      pointerEvents: "none",
                    }}
                  >
                    <path
                      d={strikePath}
                      fill="none"
                      stroke={COLORS.accentRed}
                      strokeWidth={12}
                      strokeLinecap="round"
                      strokeDasharray={evolvedStrike.strokeDasharray}
                      strokeDashoffset={evolvedStrike.strokeDashoffset}
                    />
                  </svg>
                ) : null}
              </div>

              {/* Beat 2 物理跃变后的右侧结果卡片 */}
              {flipSpring > 0.01 ? (
                <div
                  style={{
                    position: "absolute",
                    top: "52%",
                    left: 0,
                    right: 0,
                    display: "flex",
                    flexDirection: "column",
                    alignItems: "center",
                    opacity: interpolate(flipSpring, [0, 0.35], [0, 1], {
                      extrapolateRight: "clamp",
                    }),
                    transform: `translate3d(0, ${interpolate(flipSpring, [0, 1], [-4, -18]).toFixed(2)}px, 0) scale(${interpolate(flipSpring, [0, 1], [0.74, 1.03 + pulsePhase * 0.02]).toFixed(4)})`,
                  }}
                >
                  <div
                    style={{
                      padding: "20px 48px",
                      borderRadius: 24,
                      backgroundColor: resultBg,
                      border: `2px solid ${resultTone}`,
                      boxShadow: BENTO_CARD_SHADOW,
                    }}
                  >
                    <span
                      style={{
                        fontFamily: FONT_FAMILY.zh,
                        fontSize: rightFontSize,
                        fontWeight: 900,
                        lineHeight: 1.15,
                        letterSpacing: "-0.02em",
                        fontVariantNumeric: "tabular-nums",
                        color: resultTone,
                        whiteSpace: "nowrap",
                      }}
                    >
                      {right}
                    </span>
                  </div>
                </div>
              ) : null}
            </div>
          ) : (
            <div
              className="flex w-full flex-col items-center justify-center text-center"
              style={{
                transform: `scale(${interpolate(flipSpring, [0, 1], [1, 1.04]).toFixed(4)})`,
              }}
            >
              <div
                style={{
                  fontFamily: FONT_FAMILY.zh,
                  fontSize: pickAdaptiveFontSize(left, 96),
                  fontWeight: 900,
                  lineHeight: 1.24,
                  letterSpacing: "0.01em",
                  color: COLORS.textPrimary,
                }}
              >
                {left}
              </div>

              <div
                style={{
                  marginTop: 26,
                  width: `${Math.round(35 + sweepProgress * 65)}%`,
                  maxWidth: 340,
                  height: 6,
                  borderRadius: 3,
                  backgroundColor: accentColor,
                  opacity: 0.75 + pulsePhase * 0.25,
                }}
              />
            </div>
          )}

          {/* 可选 macOS 报错日志悬浮弹窗（增强高密度视觉冲击，随口播逐行推进高亮） */}
          {hasTerminalAlert && errorLogLines ? (
            <div className="mt-6 w-full">
              {(() => {
                const count = errorLogLines.length;
                const activeIdx =
                  count > 1
                    ? Math.min(
                        count - 1,
                        Math.floor((frame / Math.max(1, totalFrames)) * count)
                      )
                    : 0;
                const stepStart =
                  count > 1
                    ? Math.round((activeIdx / count) * totalFrames) + 6
                    : 8;
                return (
                  <MacTerminalCard
                    title={terminalTitle}
                    lines={errorLogLines}
                    highlightRow={activeIdx}
                    highlightStartFrame={stepStart}
                    highlightDurationFrames={Math.max(
                      16,
                      Math.round(totalFrames / Math.max(1, count))
                    )}
                    highlightTone="red"
                    fontSize={21}
                  />
                );
              })()}
            </div>
          ) : null}
        </div>

        {/* Beat 3 反转认证徽章（或极简进度条） */}
        {badge ? (
          <div
            style={{
              marginTop: 34,
              opacity: badgeOpacity,
              transform: `translate3d(0, ${interpolate(badgeSpring, [0, 1], [20, 0]).toFixed(2)}px, 0) scale(${interpolate(badgeSpring, [0, 1], [0.88, 1]).toFixed(4)})`,
            }}
          >
            <div
              className="inline-flex items-center gap-3.5 rounded-full"
              style={{
                padding: "16px 36px",
                backgroundColor: "rgba(18, 21, 28, 0.72)",
                backdropFilter: "blur(8px)",
                WebkitBackdropFilter: "blur(8px)",
                border: `2px solid ${badgeTone}`,
                boxShadow: BENTO_CARD_SHADOW,
              }}
            >
              {isPositiveBadge ? (
                <CheckCircle2 size={30} color={COLORS.accentGreen} />
              ) : (
                <Sparkles size={28} color={badgeTone} />
              )}
              <span
                style={{
                  fontFamily: FONT_FAMILY.zh,
                  fontSize: 38,
                  fontWeight: 800,
                  letterSpacing: "0.02em",
                  fontVariantNumeric: "tabular-nums",
                  color: badgeTone,
                  whiteSpace: "nowrap",
                }}
              >
                {badge}
              </span>
            </div>
          </div>
        ) : (
          <div
            style={{
              marginTop: 36,
              width: 240,
              height: 4,
              borderRadius: 2,
              backgroundColor: COLORS.borderSubtle,
              overflow: "hidden",
              opacity: interpolate(
                frame,
                [badgeFrame - 6, badgeFrame + 4],
                [0, 1],
                { extrapolateLeft: "clamp", extrapolateRight: "clamp" }
              ),
            }}
          >
            <div
              style={{
                width: `${Math.round(sweepProgress * 100)}%`,
                height: "100%",
                backgroundColor: accentColor,
              }}
            />
          </div>
        )}
      </div>
    </AbsoluteFill>
  );
};
