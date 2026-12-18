import React, { useMemo } from "react";
import {
  AbsoluteFill,
  interpolate,
  interpolateColors,
  random,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";
import { noise2D } from "@remotion/noise";
import {
  COLORS,
  EASE_OUT_CUBIC,
  THEME_PRESETS,
  type ThemePresetId,
} from "../theme";

export type AmbientMood = "normal" | "warning" | "insight";

export interface AmbientGridBgProps {
  /** 当前背景情绪态：正常亮苹果蓝 / 警告亮珊瑚红 / 洞察薄荷绿 */
  mood?: AmbientMood;
  /** 上一情绪态（用于平滑切换过渡） */
  prevMood?: AmbientMood;
  /** 情绪切换起始帧，默认 0 */
  moodTransitionStartFrame?: number;
  /** 情绪切换过渡帧数，默认 18 */
  moodTransitionFrames?: number;
  /** 点阵/网格单元尺寸 (px)，默认 48 */
  gridSize?: number;
  /** 点阵与网格线不透明度，默认跟随 themePreset */
  gridOpacity?: number;
  /** 漂移速度倍率，默认 1 */
  speed?: number;
  /** 确定性随机种子 */
  seed?: string;
  /** 视频视觉主题预设，默认 cyber_real */
  themePreset?: ThemePresetId;
  children?: React.ReactNode;
}

/**
 * 方案柔光深灰 · 现代暗调画布背景（Linear & macOS Dark Mode）：
 * 画布底色 #1C1F26 + 极淡 0.06 点阵纹理 + 帧确定性微柔环境光晕。
 */
export const AmbientGridBg: React.FC<AmbientGridBgProps> = ({
  mood = "normal",
  prevMood,
  moodTransitionStartFrame = 0,
  moodTransitionFrames = 18,
  gridSize = 48,
  gridOpacity,
  speed = 1,
  seed = "tech-watchtower-bento",
  themePreset = "cyber_real",
  children,
}) => {
  const frame = useCurrentFrame();
  const { width, height, fps } = useVideoConfig();

  const t = (frame / fps) * 0.14 * speed;

  const preset =
    themePreset && themePreset in THEME_PRESETS
      ? THEME_PRESETS[themePreset]
      : THEME_PRESETS.cyber_real;
  const palettes = preset.moods;
  const resolvedGridOpacity = gridOpacity ?? preset.dotOpacity;

  const safeMood: AmbientMood = mood in palettes ? mood : "normal";
  const rawFromMood = prevMood ?? safeMood;
  const fromMood: AmbientMood =
    rawFromMood in palettes ? rawFromMood : safeMood;
  const moodProgress =
    fromMood === safeMood
      ? 1
      : interpolate(
          frame,
          [
            moodTransitionStartFrame,
            moodTransitionStartFrame + Math.max(1, moodTransitionFrames),
          ],
          [0, 1],
          {
            extrapolateLeft: "clamp",
            extrapolateRight: "clamp",
            easing: EASE_OUT_CUBIC,
          }
        );

  const primaryColor = interpolateColors(
    moodProgress,
    [0, 1],
    [palettes[fromMood].primaryGlow, palettes[safeMood].primaryGlow]
  );
  const secondaryColor = interpolateColors(
    moodProgress,
    [0, 1],
    [palettes[fromMood].secondaryGlow, palettes[safeMood].secondaryGlow]
  );
  const crosshairColor = interpolateColors(
    moodProgress,
    [0, 1],
    [palettes[fromMood].crosshairColor, palettes[safeMood].crosshairColor]
  );

  // 确定性柔和光晕漂移
  const blob1X = 50 + noise2D(`${seed}-b1x`, t, 0.2) * 16;
  const blob1Y = 26 + noise2D(`${seed}-b1y`, 0.5, t) * 10;
  const blob2X = 52 + noise2D(`${seed}-b2x`, t * 0.8, 1.7) * 18;
  const blob2Y = 66 + noise2D(`${seed}-b2y`, 2.3, t * 0.8) * 10;

  // 极轻微点阵慢速呼吸漂移
  const driftX = (noise2D(`${seed}-gx`, t * 0.4, 0) * 10) % gridSize;
  const driftY = (frame * 0.2 * speed) % gridSize;

  const crosshairs = useMemo(() => {
    const cols = Math.floor(width / gridSize);
    const rows = Math.floor(height / gridSize);
    const points: Array<{ col: number; row: number; phase: number }> = [];
    for (let i = 0; i < 10; i++) {
      const col = Math.floor(random(`${seed}-cx-${i}`) * (cols - 2)) + 1;
      const row = Math.floor(random(`${seed}-cy-${i}`) * (rows - 4)) + 2;
      const phase = random(`${seed}-cp-${i}`) * Math.PI * 2;
      points.push({ col, row, phase });
    }
    return points;
  }, [width, height, gridSize, seed]);

  const patternId = useMemo(
    () => `bento-dots-${seed.replace(/[^a-zA-Z0-9_-]/g, "")}`,
    [seed]
  );

  return (
    <AbsoluteFill
      style={{
        backgroundColor: preset.bgPrimary || COLORS.bgPrimary,
        overflow: "hidden",
      }}
    >
      {/* 极克制浅色情绪柔光 1 */}
      <div
        style={{
          position: "absolute",
          inset: 0,
          background: `radial-gradient(circle 680px at ${blob1X}% ${blob1Y}%, ${primaryColor}, transparent 72%)`,
          opacity: preset.glowOpacityPrimary,
          pointerEvents: "none",
        }}
      />

      {/* 极克制浅色情绪柔光 2 */}
      <div
        style={{
          position: "absolute",
          inset: 0,
          background: `radial-gradient(circle 620px at ${blob2X}% ${blob2Y}%, ${secondaryColor}, transparent 74%)`,
          opacity: preset.glowOpacitySecondary,
          pointerEvents: "none",
        }}
      />

      {/* 极淡点阵质感纹理 */}
      <svg
        width={width}
        height={height}
        viewBox={`0 0 ${width} ${height}`}
        style={{
          position: "absolute",
          inset: 0,
          pointerEvents: "none",
        }}
      >
        <defs>
          <pattern
            id={patternId}
            width={gridSize}
            height={gridSize}
            patternUnits="userSpaceOnUse"
            patternTransform={`translate(${driftX.toFixed(2)}, ${driftY.toFixed(2)})`}
          >
            <circle
              cx={gridSize / 2}
              cy={gridSize / 2}
              r={1.5}
              fill={`rgba(${preset.dotRgb}, ${resolvedGridOpacity})`}
            />
          </pattern>
        </defs>
        <rect width={width} height={height} fill={`url(#${patternId})`} />

        {crosshairs.map((pt, idx) => {
          const x = pt.col * gridSize + driftX;
          const y =
            ((pt.row * gridSize + driftY) % (height + gridSize)) -
            gridSize * 0.5;
          const pulse = 0.08 + 0.08 * (0.5 + 0.5 * Math.sin(t * 6 + pt.phase));
          return (
            <g key={idx} opacity={pulse}>
              <line
                x1={x - 4}
                y1={y}
                x2={x + 4}
                y2={y}
                stroke={crosshairColor}
                strokeWidth={1.2}
              />
              <line
                x1={x}
                y1={y - 4}
                x2={x}
                y2={y + 4}
                stroke={crosshairColor}
                strokeWidth={1.2}
              />
            </g>
          );
        })}
      </svg>

      {children}
    </AbsoluteFill>
  );
};
