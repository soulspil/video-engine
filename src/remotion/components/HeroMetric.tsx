import React, { useMemo } from "react";
import {
  AbsoluteFill,
  interpolate,
  spring,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";
import { Activity, AlertTriangle, CheckCircle2, TrendingUp } from "lucide-react";
import {
  BENTO_CARD_SHADOW,
  COLORS,
  CONTENT_WIDTH,
  FONT_FAMILY,
  LAYOUT,
  SAFE_MARGIN_X,
  SPRING_CRISP,
} from "../../theme";
import { SpotlightCard } from "../../components/SpotlightCard";

export interface HeroMetricStatItem {
  label: string;
  value: string;
  tone?: "blue" | "red" | "green" | "yellow";
}

export interface HeroMetricProps {
  /** 目标数值（由 spring() 从 fromValue 滚轮冲到 value） */
  value: number;
  /** 起始数值，默认 0 */
  fromValue?: number;
  /** 小数位数，默认按 value 自动识别 */
  decimals?: number;
  /** 单位/后缀，如 "%"、"字"、"ms"、"倍" */
  unit?: string;
  /** 仪表盘主标签 */
  label: string;
  /** 次级说明文案 */
  subtitle?: string;
  /** 环形进度最大值（百分比默认 100） */
  maxGaugeValue?: number;
  /** 右上角状态徽章 */
  badge?: string;
  /** 主题色调 */
  tone?: "blue" | "red" | "green" | "yellow";
  /** 自定义强调色 */
  accentColor?: string;
  /** 下方高密度对比指标胶囊（2~3 项，分批入场） */
  metrics?: readonly HeroMetricStatItem[];
  /** 当前幕总帧数 */
  durationInFrames?: number;
}

const TONE_PALETTE = {
  blue: { main: COLORS.accentBlue, bg: COLORS.accentBlueBg, border: COLORS.accentBlueBorder },
  red: { main: "#FF5A36", bg: COLORS.accentRedBg, border: COLORS.accentRedBorder },
  green: { main: COLORS.accentGreen, bg: COLORS.accentGreenBg, border: COLORS.accentGreenBorder },
  yellow: { main: "#FFD60A", bg: COLORS.accentYellowBg, border: COLORS.accentYellowBorder },
} as const;

/**
 * HeroMetric：环形进度表 + spring() 数字滚轮（Number Ticker）+ 高密度指标胶囊。
 * 严格置于 Zone 2 (22%-75%) 安全区，每 1.5s 触发分批卡片与环脉动效。
 */
export const HeroMetric: React.FC<HeroMetricProps> = ({
  value,
  fromValue = 0,
  decimals,
  unit = "",
  label,
  subtitle,
  maxGaugeValue,
  badge,
  tone = "blue",
  accentColor,
  metrics = [],
  durationInFrames: propDurationInFrames,
}) => {
  const frame = useCurrentFrame();
  const { fps, durationInFrames: ctxDuration } = useVideoConfig();
  const totalFrames = Math.max(45, propDurationInFrames ?? ctxDuration);

  const palette = TONE_PALETTE[tone] ?? TONE_PALETTE.blue;
  const mainColor = accentColor ?? palette.main;

  const cardEnter = spring({
    frame,
    fps,
    config: SPRING_CRISP,
  });

  // Number Ticker 弹簧驱动从 fromValue 冲向目标 value
  const tickerProgress = spring({
    frame: Math.max(0, frame - 4),
    fps,
    config: { damping: 18, stiffness: 85, mass: 0.9 },
  });

  const currentVal = interpolate(tickerProgress, [0, 1], [fromValue, value]);
  const inferredDecimals =
    decimals ?? (Number.isInteger(value) ? 0 : String(value).split(".")[1]?.length ?? 1);
  const formattedVal = currentVal.toFixed(Math.min(6, Math.max(0, inferredDecimals)));

  const effectiveMax = useMemo(() => {
    if (typeof maxGaugeValue === "number" && maxGaugeValue > 0) return maxGaugeValue;
    if (unit === "%") return 100;
    return Math.max(Math.abs(value) * 1.25, 1);
  }, [maxGaugeValue, unit, value]);

  const gaugeRatio = Math.max(0.05, Math.min(1, Math.abs(currentVal) / effectiveMax));
  const radius = 172;
  const circumference = 2 * Math.PI * radius;
  const dashOffset = circumference * (1 - gaugeRatio);

  // 每 1.5 秒（45 帧）触发一次轻微脉冲高亮，满足 Anti-Static Rule
  const pulsePhase = (frame % 45) / 45;
  const ringGlowScale = 1 + 0.025 * Math.sin(pulsePhase * Math.PI * 2);

  const badgeFrame = Math.min(48, Math.round(totalFrames * 0.35));
  const badgeSpring = spring({
    frame: Math.max(0, frame - badgeFrame),
    fps,
    config: { damping: 14, stiffness: 220, mass: 0.6 },
  });

  const IconComp =
    tone === "red"
      ? AlertTriangle
      : tone === "green"
        ? CheckCircle2
        : tone === "yellow"
          ? TrendingUp
          : Activity;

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
          alignItems: "center",
          justifyContent: "center",
          gap: 26,
          opacity: interpolate(frame, [0, 5], [0.4, 1], {
            extrapolateLeft: "clamp",
            extrapolateRight: "clamp",
          }),
          transform: `translate3d(0, ${interpolate(cardEnter, [0, 1], [18, 0]).toFixed(2)}px, 0)`,
        }}
      >
        {/* 主仪表盘 Bento 卡片 */}
        <SpotlightCard
          accentColor={mainColor}
          secondaryColor="#FFD60A"
          borderRadius={28}
          style={{
            width: "100%",
            padding: "32px 36px 36px",
          }}
        >
          <div
            style={{
              display: "flex",
              flexDirection: "column",
              alignItems: "center",
              gap: 20,
            }}
          >
          {/* 顶栏状态 */}
          <div
            style={{
              width: "100%",
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
            }}
          >
            <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
              <div
                style={{
                  width: 42,
                  height: 42,
                  borderRadius: 12,
                  backgroundColor: palette.bg,
                  border: `1px solid ${palette.border}`,
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "center",
                }}
              >
                <IconComp size={24} color={mainColor} />
              </div>
              <span
                style={{
                  fontFamily: FONT_FAMILY.zh,
                  fontSize: 28,
                  fontWeight: 700,
                  color: COLORS.textPrimary,
                }}
              >
                {label}
              </span>
            </div>

            {badge ? (
              <div
                style={{
                  padding: "8px 18px",
                  borderRadius: 999,
                  backgroundColor: palette.bg,
                  border: `1px solid ${palette.border}`,
                  transform: `scale(${interpolate(badgeSpring, [0, 1], [0.85, 1]).toFixed(4)})`,
                  opacity: frame >= badgeFrame ? 1 : 0.35,
                }}
              >
                <span
                  style={{
                    fontFamily: FONT_FAMILY.zh,
                    fontSize: 22,
                    fontWeight: 800,
                    color: mainColor,
                  }}
                >
                  {badge}
                </span>
              </div>
            ) : null}
          </div>

          {/* 环形仪表盘 + 中央巨型数字滚轮 */}
          <div
            style={{
              position: "relative",
              width: 420,
              height: 420,
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
              transform: `scale(${ringGlowScale.toFixed(4)})`,
            }}
          >
            <svg width={420} height={420} viewBox="0 0 420 420">
              <defs>
                <filter id="gauge-glow" x="-20%" y="-20%" width="140%" height="140%">
                  <feGaussianBlur stdDeviation="6" result="blur" />
                  <feMerge>
                    <feMergeNode in="blur" />
                    <feMergeNode in="SourceGraphic" />
                  </feMerge>
                </filter>
              </defs>
              {/* 背景轨道 */}
              <circle
                cx={210}
                cy={210}
                r={radius}
                fill="none"
                stroke="rgba(255, 255, 255, 0.08)"
                strokeWidth={24}
              />
              {/* 刻度虚线环 */}
              <circle
                cx={210}
                cy={210}
                r={radius - 26}
                fill="none"
                stroke="rgba(255, 255, 255, 0.12)"
                strokeWidth={2}
                strokeDasharray="4 14"
              />
              {/* 动态进度弧 */}
              <circle
                cx={210}
                cy={210}
                r={radius}
                fill="none"
                stroke={mainColor}
                strokeWidth={24}
                strokeLinecap="round"
                strokeDasharray={circumference}
                strokeDashoffset={dashOffset}
                transform="rotate(-90 210 210)"
                filter="url(#gauge-glow)"
              />
            </svg>

            <div
              style={{
                position: "absolute",
                display: "flex",
                flexDirection: "column",
                alignItems: "center",
                justifyContent: "center",
                textAlign: "center",
              }}
            >
              <div
                style={{
                  display: "flex",
                  alignItems: "baseline",
                  gap: 6,
                }}
              >
                <span
                  style={{
                    fontFamily: FONT_FAMILY.mono,
                    fontSize: formattedVal.length >= 5 ? 86 : 108,
                    fontWeight: 800,
                    lineHeight: 1,
                    fontVariantNumeric: "tabular-nums",
                    color: "#FFFFFF",
                    textShadow: `0 0 28px ${mainColor}55`,
                  }}
                >
                  {formattedVal}
                </span>
                {unit ? (
                  <span
                    style={{
                      fontFamily: FONT_FAMILY.zh,
                      fontSize: 38,
                      fontWeight: 800,
                      color: mainColor,
                    }}
                  >
                    {unit}
                  </span>
                ) : null}
              </div>
              {subtitle ? (
                <div
                  style={{
                    marginTop: 10,
                    fontFamily: FONT_FAMILY.zh,
                    fontSize: 22,
                    fontWeight: 600,
                    color: COLORS.textSecondary,
                    maxWidth: 260,
                  }}
                >
                  {subtitle}
                </div>
              ) : null}
            </div>
          </div>
          </div>
        </SpotlightCard>

        {/* 下方分批入场高密度指标胶囊 (每 ~45 帧 / 1.5s 触发新元素响应) */}
        {metrics.length > 0 ? (
          <div
            style={{
              width: "100%",
              display: "grid",
              gridTemplateColumns: `repeat(${Math.min(3, metrics.length)}, 1fr)`,
              gap: 18,
            }}
          >
            {metrics.slice(0, 3).map((item, idx) => {
              const itemDelay = 18 + idx * 36;
              const itemSpring = spring({
                frame: Math.max(0, frame - itemDelay),
                fps,
                config: SPRING_CRISP,
              });
              const itemTone = TONE_PALETTE[item.tone ?? "blue"] ?? TONE_PALETTE.blue;
              const activeBeat =
                frame >= itemDelay && frame < itemDelay + 40;
              return (
                <div
                  key={idx}
                  style={{
                    backgroundColor: activeBeat ? itemTone.bg : COLORS.bgSurface,
                    border: `1px solid ${activeBeat ? itemTone.border : COLORS.borderSubtle}`,
                    borderRadius: 20,
                    padding: "20px 22px",
                    boxShadow: BENTO_CARD_SHADOW,
                    display: "flex",
                    flexDirection: "column",
                    gap: 8,
                    opacity: frame >= itemDelay ? 1 : 0.25,
                    transform: `translate3d(0, ${interpolate(itemSpring, [0, 1], [16, 0]).toFixed(2)}px, 0) scale(${(activeBeat ? 1.025 : 1).toFixed(4)})`,
                  }}
                >
                  <span
                    style={{
                      fontFamily: FONT_FAMILY.zh,
                      fontSize: 20,
                      fontWeight: 600,
                      color: COLORS.textSecondary,
                    }}
                  >
                    {item.label}
                  </span>
                  <span
                    style={{
                      fontFamily: FONT_FAMILY.mono,
                      fontSize: 34,
                      fontWeight: 800,
                      fontVariantNumeric: "tabular-nums",
                      color: itemTone.main,
                    }}
                  >
                    {item.value}
                  </span>
                </div>
              );
            })}
          </div>
        ) : null}
      </div>
    </AbsoluteFill>
  );
};
