import React, { useId, useMemo } from "react";
import {
  AbsoluteFill,
  interpolate,
  spring,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";
import { evolvePath, getLength, getPointAtLength } from "@remotion/paths";
import { BarChart3, Sparkles, TrendingUp } from "lucide-react";
import {
  COLORS,
  CONTENT_WIDTH,
  EASE_OUT_CUBIC,
  FONT_FAMILY,
  LAYOUT,
  SAFE_MARGIN_X,
  SPRING_CRISP,
  SPRING_HEAVY,
} from "../../theme";
import { SpotlightCard } from "../../components/SpotlightCard";

export type DataTrendVariant = "line" | "bar" | "histogram" | "step";

export interface DataTrendPoint {
  /** X-axis label (keep short, <= 6 chars) */
  label: string;
  /** Numeric value */
  value: number;
  /** Mark peak/key point with pulsing badge & accent highlight */
  highlight?: boolean;
  /** Optional tone override for this point */
  tone?: "blue" | "red" | "green" | "yellow";
  /** Optional short tag displayed above the highlighted bar/point */
  note?: string;
}

export interface DataTrendChartProps {
  /** Chart card title */
  title: string;
  /** 3~8 ordered data points */
  points: readonly DataTrendPoint[];
  /** Chart style: line (smooth curve), bar (ranked/comparison), histogram (distribution), step (threshold cliff) */
  variant?: DataTrendVariant;
  /** Value unit suffix (e.g. "%", "W", "ms", "倍") */
  unit?: string;
  /** Short subtitle under title */
  subtitle?: string;
  /** Right-aligned status badge */
  badge?: string;
  /** Optional Y-axis label */
  yAxisLabel?: string;
  /** Optional horizontal dashed threshold line value */
  thresholdValue?: number;
  /** Optional threshold annotation label */
  thresholdLabel?: string;
  /** Optional threshold label alignment */
  thresholdLabelAlign?: "left" | "right";
  /** Optional explicit Y-axis minimum */
  yMin?: number;
  /** Optional explicit Y-axis maximum */
  yMax?: number;
  /** Beat 3 bottom insight callout pill */
  calloutText?: string;
  /** Theme tone */
  tone?: "blue" | "red" | "green" | "yellow";
  /** Custom primary color override */
  accentColor?: string;
  /** Scene total frames */
  durationInFrames?: number;
}

const TONE_PALETTE = {
  blue: { main: COLORS.accentBlue, bg: COLORS.accentBlueBg, border: COLORS.accentBlueBorder },
  red: { main: "#FF5A36", bg: COLORS.accentRedBg, border: COLORS.accentRedBorder },
  green: { main: COLORS.accentGreen, bg: COLORS.accentGreenBg, border: COLORS.accentGreenBorder },
  yellow: { main: "#FFD60A", bg: COLORS.accentYellowBg, border: COLORS.accentYellowBorder },
} as const;

const buildSmoothLinePath = (coords: ReadonlyArray<{ x: number; y: number }>): string => {
  if (coords.length === 0) return "";
  if (coords.length === 1) return `M ${coords[0].x.toFixed(1)} ${coords[0].y.toFixed(1)}`;
  let d = `M ${coords[0].x.toFixed(1)} ${coords[0].y.toFixed(1)}`;
  for (let i = 0; i < coords.length - 1; i++) {
    const p0 = coords[i];
    const p1 = coords[i + 1];
    const midX = (p0.x + p1.x) / 2;
    d += ` C ${midX.toFixed(1)} ${p0.y.toFixed(1)}, ${midX.toFixed(1)} ${p1.y.toFixed(1)}, ${p1.x.toFixed(1)} ${p1.y.toFixed(1)}`;
  }
  return d;
};

const buildStepPath = (coords: ReadonlyArray<{ x: number; y: number }>): string => {
  if (coords.length === 0) return "";
  let d = `M ${coords[0].x.toFixed(1)} ${coords[0].y.toFixed(1)}`;
  for (let i = 1; i < coords.length; i++) {
    d += ` H ${coords[i].x.toFixed(1)} V ${coords[i].y.toFixed(1)}`;
  }
  return d;
};

const formatValue = (v: number, forceDecimals?: number): string => {
  if (!Number.isFinite(v)) return "0";
  if (typeof forceDecimals === "number") {
    return v.toFixed(forceDecimals);
  }
  return Number.isInteger(v) ? String(v) : v.toFixed(1);
};

/**
 * DataTrendChart (High-Density Component):
 * Parameterized trend curve, bar chart, distribution histogram, and step-threshold chart
 * built strictly with useCurrentFrame() + spring() + @remotion/paths evolvePath().
 * Replaces recurring bespoke SVG chart code in VisualMetaphor.tsx while keeping Zone 2
 * visually active (<2.0s anti-static) through progressive draw, highlight pulsing, and BorderBeam.
 */
export const DataTrendChart: React.FC<DataTrendChartProps> = ({
  title,
  points,
  variant = "line",
  unit = "",
  subtitle,
  badge,
  yAxisLabel,
  thresholdValue,
  thresholdLabel,
  thresholdLabelAlign = "right",
  yMin,
  yMax,
  calloutText,
  tone = "blue",
  accentColor,
  durationInFrames: propDurationInFrames,
}) => {
  const frame = useCurrentFrame();
  const { fps, durationInFrames: ctxDuration } = useVideoConfig();
  const rawId = useId();
  const safeId = rawId.replace(/[^a-zA-Z0-9_-]/g, "");

  const totalFrames = Math.max(45, propDurationInFrames ?? ctxDuration);
  const palette = TONE_PALETTE[tone] ?? TONE_PALETTE.blue;
  const mainColor = accentColor ?? palette.main;

  const safePoints: DataTrendPoint[] = useMemo(() => {
    const clean = (Array.isArray(points) ? points : [])
      .filter((p) => p && typeof p.label === "string" && Number.isFinite(Number(p.value)))
      .slice(0, 8)
      .map((p) => ({
        ...p,
        value: Number(p.value),
      }));
    if (clean.length >= 2) return clean;
    return [
      { label: "0%", value: 20 },
      { label: "50%", value: 95, highlight: true, note: "峰值" },
      { label: "80%", value: 45 },
      { label: "100%", value: 12 },
    ];
  }, [points]);

  // Chart layout inside SVG (920 x 470)
  const svgW = 920;
  const svgH = 470;
  const padL = 74;
  const padR = 36;
  const padT = 62;
  const padB = 64;
  const plotW = svgW - padL - padR;
  const plotH = svgH - padT - padB;

  const { minVal, maxVal, highlightIdx } = useMemo(() => {
    const vals = safePoints.map((p) => p.value);
    if (typeof thresholdValue === "number" && Number.isFinite(thresholdValue)) {
      vals.push(thresholdValue);
    }
    const rawMin =
      typeof yMin === "number" && Number.isFinite(yMin)
        ? yMin
        : Math.min(0, ...vals);
    const rawMax =
      typeof yMax === "number" && Number.isFinite(yMax)
        ? yMax
        : Math.max(...vals, 1);
    const span = Math.max(0.1, rawMax - rawMin);
    const roughStep = (span * 1.18) / 4;
    const mag = Math.pow(10, Math.floor(Math.log10(roughStep)));
    const norm = roughStep / mag;
    // Avoid 2.5 step factor which produces mixed 12.5 / 37.5 decimals alongside integers
    const niceStep = (norm <= 1 ? 1 : norm <= 2 ? 2 : norm <= 5 ? 5 : 10) * mag;
    const niceMax = Math.ceil((rawMax * 1.12) / niceStep) * niceStep;
    const explicitIdx = safePoints.findIndex((p) => p.highlight);
    let maxIdx = 0;
    for (let i = 1; i < safePoints.length; i++) {
      if (safePoints[i].value > safePoints[maxIdx].value) maxIdx = i;
    }
    return {
      minVal: rawMin,
      maxVal:
        typeof yMax === "number" && Number.isFinite(yMax)
          ? yMax
          : Math.max(niceMax, rawMax + span * 0.16),
      highlightIdx: explicitIdx >= 0 ? explicitIdx : maxIdx,
    };
  }, [safePoints, thresholdValue, yMin, yMax]);

  const mapY = (v: number): number => {
    const ratio = (v - minVal) / Math.max(0.0001, maxVal - minVal);
    return padT + plotH * (1 - Math.max(0, Math.min(1, ratio)));
  };

  const coords = useMemo(() => {
    const n = safePoints.length;
    const lineInset = 42;
    const usableLineW = Math.max(40, plotW - lineInset * 2);
    return safePoints.map((p, i) => {
      const x =
        variant === "line" || variant === "step"
          ? padL + lineInset + (n === 1 ? usableLineW / 2 : (i / (n - 1)) * usableLineW)
          : padL + ((i + 0.5) / n) * plotW;
      return {
        x,
        y: mapY(p.value),
        point: p,
        index: i,
      };
    });
  }, [safePoints, variant, plotW, padL, minVal, maxVal]);

  // Multi-beat timings
  const cardEnter = spring({ frame, fps, config: SPRING_CRISP });
  const drawEndFrame = Math.min(Math.round(totalFrames * 0.55), 54);
  const drawProgress = interpolate(frame, [6, Math.max(18, drawEndFrame)], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
    easing: EASE_OUT_CUBIC,
  });

  const peakStart = Math.max(18, Math.round(drawEndFrame * 0.72));
  const peakSpring =
    frame < peakStart
      ? 0
      : spring({ frame: frame - peakStart, fps, config: SPRING_HEAVY });

  const calloutStart = Math.min(totalFrames - 18, Math.max(peakStart + 12, Math.round(totalFrames * 0.58)));
  const calloutSpring =
    frame < calloutStart
      ? 0
      : spring({ frame: frame - calloutStart, fps, config: SPRING_CRISP });

  // Continuous gentle pulse on highlighted datum (guarantees visual motion <2.0s)
  const pulse = 0.5 + 0.5 * Math.sin(((frame % 36) / 36) * Math.PI * 2);

  const linePath = useMemo(() => {
    if (variant === "step") return buildStepPath(coords);
    return buildSmoothLinePath(coords);
  }, [coords, variant]);

  const areaPath = useMemo(() => {
    if (!linePath || coords.length < 2) return "";
    const baselineY = padT + plotH;
    return `${linePath} L ${coords[coords.length - 1].x.toFixed(1)} ${baselineY.toFixed(1)} L ${coords[0].x.toFixed(1)} ${baselineY.toFixed(1)} Z`;
  }, [linePath, coords, padT, plotH]);

  const evolvedLine = useMemo(
    () => (linePath ? evolvePath(drawProgress, linePath) : { strokeDasharray: "0", strokeDashoffset: 0 }),
    [drawProgress, linePath]
  );

  const cursorPos = useMemo(() => {
    if (!linePath) return { x: padL, y: padT + plotH };
    const totalLen = Math.max(1, getLength(linePath));
    return getPointAtLength(linePath, totalLen * drawProgress) ?? { x: padL, y: padT + plotH };
  }, [linePath, drawProgress, padL, padT, plotH]);

  const isBarMode = variant === "bar" || variant === "histogram";
  const barGap = variant === "histogram" ? 10 : 24;
  const barWidth = Math.max(
    36,
    Math.min(116, Math.floor((plotW - barGap * (safePoints.length - 1)) / safePoints.length))
  );

  const gridLevels = [0, 0.25, 0.5, 0.75, 1];
  const thresholdY =
    typeof thresholdValue === "number" && Number.isFinite(thresholdValue)
      ? mapY(thresholdValue)
      : null;

  const HeaderIcon = isBarMode ? BarChart3 : TrendingUp;
  const peakCoord = coords[highlightIdx] ?? coords[coords.length - 1];
  const peakTone = TONE_PALETTE[peakCoord?.point.tone ?? "yellow"] ?? TONE_PALETTE.yellow;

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
          gap: 20,
          opacity: interpolate(frame, [0, 5], [0.4, 1], {
            extrapolateLeft: "clamp",
            extrapolateRight: "clamp",
          }),
          transform: `translate3d(0, ${interpolate(cardEnter, [0, 1], [18, 0]).toFixed(2)}px, 0)`,
        }}
      >
        <SpotlightCard
          accentColor={mainColor}
          secondaryColor="#FFD60A"
          borderRadius={28}
          style={{ padding: "28px 30px 26px" }}
        >
          {/* Card Header */}
          <div
            style={{
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
              marginBottom: 18,
              gap: 12,
            }}
          >
            <div style={{ display: "flex", alignItems: "center", gap: 14 }}>
              <div
                style={{
                  width: 44,
                  height: 44,
                  borderRadius: 14,
                  backgroundColor: palette.bg,
                  border: `1px solid ${palette.border}`,
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "center",
                  flexShrink: 0,
                }}
              >
                <HeaderIcon size={24} color={mainColor} />
              </div>
              <div style={{ display: "flex", flexDirection: "column", gap: 2 }}>
                <span
                  style={{
                    fontFamily: FONT_FAMILY.zh,
                    fontSize: 30,
                    fontWeight: 800,
                    color: COLORS.textPrimary,
                    lineHeight: 1.2,
                  }}
                >
                  {title}
                </span>
                {subtitle ? (
                  <span
                    style={{
                      fontFamily: FONT_FAMILY.zh,
                      fontSize: 20,
                      fontWeight: 600,
                      color: COLORS.textSecondary,
                    }}
                  >
                    {subtitle}
                  </span>
                ) : null}
              </div>
            </div>

            {badge ? (
              <div
                style={{
                  padding: "7px 16px",
                  borderRadius: 999,
                  backgroundColor: palette.bg,
                  border: `1px solid ${palette.border}`,
                  flexShrink: 0,
                }}
              >
                <span
                  style={{
                    fontFamily: FONT_FAMILY.zh,
                    fontSize: 20,
                    fontWeight: 800,
                    color: mainColor,
                  }}
                >
                  {badge}
                </span>
              </div>
            ) : null}
          </div>

          {/* Chart Canvas */}
          <div
            style={{
              borderRadius: 20,
              backgroundColor: COLORS.terminalBg,
              border: `1px solid ${COLORS.terminalBorder}`,
              padding: "10px 6px 4px",
            }}
          >
            <svg width="100%" viewBox={`0 0 ${svgW} ${svgH}`} style={{ display: "block" }}>
              <defs>
                <linearGradient id={`dtc-area-${safeId}`} x1="0%" y1="0%" x2="0%" y2="100%">
                  <stop offset="0%" stopColor={mainColor} stopOpacity="0.34" />
                  <stop offset="100%" stopColor={mainColor} stopOpacity="0.01" />
                </linearGradient>
                <clipPath id={`dtc-clip-${safeId}`}>
                  <rect
                    x={padL - 8}
                    y={padT - 12}
                    width={(plotW + 16) * drawProgress}
                    height={plotH + 24}
                  />
                </clipPath>
              </defs>

              {/* Horizontal grid lines & Y ticks */}
              {(() => {
                const tickVals = gridLevels.map((lvl) => minVal + (maxVal - minVal) * lvl);
                const hasFrac = tickVals.some((tv) => Math.abs(tv - Math.round(tv)) > 0.01);
                const tickDecimals = hasFrac ? 1 : 0;
                const tickUnit = unit && unit.length <= 3 ? unit : "";
                return gridLevels.map((lvl, idx) => {
                  const y = padT + plotH * (1 - lvl);
                  const tickVal = tickVals[idx];
                  return (
                    <g key={idx}>
                      <line
                        x1={padL}
                        y1={y}
                        x2={svgW - padR}
                        y2={y}
                        stroke={idx === 0 ? "rgba(255,255,255,0.20)" : "rgba(255,255,255,0.08)"}
                        strokeWidth={idx === 0 ? 1.5 : 1}
                        strokeDasharray={idx === 0 ? undefined : "5 8"}
                      />
                      <text
                        x={padL - 12}
                        y={y + 6}
                        textAnchor="end"
                        fill={COLORS.textSecondary}
                        fontFamily={FONT_FAMILY.mono}
                        fontSize={18}
                        fontWeight={600}
                      >
                        {`${formatValue(tickVal, tickDecimals)}${tickUnit}`}
                      </text>
                    </g>
                  );
                });
              })()}

              {yAxisLabel ? (
                <text
                  x={padL}
                  y={28}
                  fill={COLORS.textSecondary}
                  fontFamily={FONT_FAMILY.zh}
                  fontSize={19}
                  fontWeight={700}
                >
                  {yAxisLabel}
                </text>
              ) : null}

              {/* Optional dashed threshold reference line */}
              {thresholdY !== null ? (
                <g
                  opacity={interpolate(frame, [peakStart - 8, peakStart + 6], [0, 1], {
                    extrapolateLeft: "clamp",
                    extrapolateRight: "clamp",
                  })}
                >
                  <line
                    x1={padL}
                    y1={thresholdY}
                    x2={svgW - padR}
                    y2={thresholdY}
                    stroke="#FF5A36"
                    strokeWidth={2.5}
                    strokeDasharray="10 8"
                  />
                  {thresholdLabel ? (
                    <g
                      transform={`translate(${thresholdLabelAlign === "left" ? padL + 12 : svgW - padR - 6}, ${thresholdY - 12})`}
                    >
                      <text
                        textAnchor={thresholdLabelAlign === "left" ? "start" : "end"}
                        fill="#FF5A36"
                        fontFamily={FONT_FAMILY.zh}
                        fontSize={19}
                        fontWeight={800}
                        stroke={COLORS.terminalBg}
                        strokeWidth={5}
                        paintOrder="stroke"
                      >
                        {thresholdLabel}
                      </text>
                    </g>
                  ) : null}
                </g>
              ) : null}

              {/* Bar / Histogram Mode */}
              {isBarMode ? (
                <g>
                  {coords.map((c, idx) => {
                    const barDelay = 6 + idx * 5;
                    const barSpring = spring({
                      frame: Math.max(0, frame - barDelay),
                      fps,
                      config: SPRING_CRISP,
                    });
                    const isPeak = idx === highlightIdx;
                    const barTone = c.point.tone
                      ? TONE_PALETTE[c.point.tone]
                      : isPeak
                        ? peakTone
                        : palette;
                    const baseH = Math.max(8, padT + plotH - c.y);
                    const animatedH = baseH * barSpring;
                    const barY = padT + plotH - animatedH;
                    const liveVal = c.point.value * barSpring;
                    const peakPulseBoost = isPeak ? 1 + 0.025 * pulse : 1;

                    return (
                      <g key={idx}>
                        <rect
                          x={c.x - barWidth / 2}
                          y={barY}
                          width={barWidth}
                          height={animatedH}
                          rx={variant === "histogram" ? 8 : 14}
                          fill={isPeak ? barTone.main : `${barTone.main}BB`}
                          stroke={isPeak ? "#FFFFFF" : barTone.border}
                          strokeWidth={isPeak ? 2 : 1}
                          opacity={isPeak ? 0.92 + 0.08 * pulse : 0.88}
                        />
                        {/* Value label above bar */}
                        <text
                          x={c.x}
                          y={Math.max(30, barY - 12)}
                          textAnchor="middle"
                          fill={isPeak ? "#FFFFFF" : COLORS.textPrimary}
                          fontFamily={FONT_FAMILY.mono}
                          fontSize={isPeak ? 24 * peakPulseBoost : 20}
                          fontWeight={800}
                        >
                          {formatValue(liveVal)}
                          {unit}
                        </text>
                        {isPeak && c.point.note ? (
                          <g opacity={peakSpring}>
                            <rect
                              x={c.x - 56}
                              y={Math.max(4, barY - 58)}
                              width={112}
                              height={28}
                              rx={14}
                              fill={barTone.bg}
                              stroke={barTone.main}
                              strokeWidth={1.5}
                            />
                            <text
                              x={c.x}
                              y={Math.max(23, barY - 39)}
                              textAnchor="middle"
                              fill={barTone.main}
                              fontFamily={FONT_FAMILY.zh}
                              fontSize={17}
                              fontWeight={800}
                            >
                              {c.point.note}
                            </text>
                          </g>
                        ) : null}
                      </g>
                    );
                  })}

                  {/* Optional smooth envelope curve overlay for histogram mode */}
                  {variant === "histogram" && linePath ? (
                    <path
                      d={linePath}
                      fill="none"
                      stroke="#FFD60A"
                      strokeWidth={3.5}
                      strokeLinecap="round"
                      strokeDasharray={evolvedLine.strokeDasharray}
                      strokeDashoffset={evolvedLine.strokeDashoffset}
                      opacity={0.85}
                    />
                  ) : null}
                </g>
              ) : (
                /* Line / Step Mode */
                <g>
                  {areaPath ? (
                    <path
                      d={areaPath}
                      fill={`url(#dtc-area-${safeId})`}
                      clipPath={`url(#dtc-clip-${safeId})`}
                    />
                  ) : null}

                  <path
                    d={linePath}
                    fill="none"
                    stroke={mainColor}
                    strokeWidth={5.5}
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    strokeDasharray={evolvedLine.strokeDasharray}
                    strokeDashoffset={evolvedLine.strokeDashoffset}
                  />

                  {/* Moving drawing cursor head */}
                  {drawProgress < 0.99 ? (
                    <g>
                      <circle cx={cursorPos.x} cy={cursorPos.y} r={14} fill={`${mainColor}44`} />
                      <circle cx={cursorPos.x} cy={cursorPos.y} r={7} fill="#FFFFFF" stroke={mainColor} strokeWidth={3} />
                    </g>
                  ) : null}

                  {/* Data point markers */}
                  {coords.map((c, idx) => {
                    const revealAt = idx / Math.max(1, coords.length - 1);
                    const visible = drawProgress >= revealAt - 0.03;
                    const isPeak = idx === highlightIdx;
                    const ptTone = c.point.tone
                      ? TONE_PALETTE[c.point.tone]
                      : isPeak
                        ? peakTone
                        : palette;
                    return visible ? (
                      <g key={idx}>
                        {isPeak ? (
                          <circle
                            cx={c.x}
                            cy={c.y}
                            r={16 + 7 * pulse}
                            fill={`${ptTone.main}2E`}
                          />
                        ) : null}
                        <circle
                          cx={c.x}
                          cy={c.y}
                          r={isPeak ? 9 : 6}
                          fill={isPeak ? ptTone.main : COLORS.terminalBg}
                          stroke={isPeak ? "#FFFFFF" : mainColor}
                          strokeWidth={3}
                        />
                        <text
                          x={c.x}
                          y={
                            thresholdY !== null && c.y > thresholdY
                              ? Math.min(padT + plotH - 6, c.y + (isPeak ? 34 : 28))
                              : Math.max(30, c.y - (isPeak ? 22 : 16))
                          }
                          textAnchor="middle"
                          fill={isPeak ? ptTone.main : COLORS.textPrimary}
                          fontFamily={FONT_FAMILY.mono}
                          fontSize={isPeak ? 24 : 19}
                          fontWeight={800}
                        >
                          {formatValue(c.point.value)}
                          {unit}
                        </text>
                        {isPeak && c.point.note ? (
                          <text
                            x={c.x}
                            y={Math.max(18, c.y - 48)}
                            textAnchor="middle"
                            fill="#FFFFFF"
                            fontFamily={FONT_FAMILY.zh}
                            fontSize={18}
                            fontWeight={800}
                            opacity={peakSpring}
                          >
                            {c.point.note}
                          </text>
                        ) : null}
                      </g>
                    ) : null;
                  })}
                </g>
              )}

              {/* X-axis labels */}
              {coords.map((c, idx) => (
                <text
                  key={`xl-${idx}`}
                  x={c.x}
                  y={svgH - 20}
                  textAnchor="middle"
                  fill={idx === highlightIdx ? "#FFFFFF" : COLORS.textSecondary}
                  fontFamily={FONT_FAMILY.zh}
                  fontSize={21}
                  fontWeight={idx === highlightIdx ? 800 : 600}
                >
                  {c.point.label}
                </text>
              ))}
            </svg>
          </div>

          {/* Beat 3 Callout Pill */}
          {calloutText ? (
            <div
              style={{
                marginTop: 18,
                padding: "14px 22px",
                borderRadius: 16,
                backgroundColor: palette.bg,
                border: `1px solid ${palette.border}`,
                display: "flex",
                alignItems: "center",
                justifyContent: "center",
                gap: 10,
                opacity: interpolate(calloutSpring, [0, 1], [0, 1]),
                transform: `translate3d(0, ${interpolate(calloutSpring, [0, 1], [12, 0]).toFixed(2)}px, 0)`,
              }}
            >
              <Sparkles size={22} color={mainColor} />
              <span
                style={{
                  fontFamily: FONT_FAMILY.zh,
                  fontSize: 25,
                  fontWeight: 800,
                  color: COLORS.textPrimary,
                }}
              >
                {calloutText}
              </span>
            </div>
          ) : null}
        </SpotlightCard>
      </div>
    </AbsoluteFill>
  );
};
