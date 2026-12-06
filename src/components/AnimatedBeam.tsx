import React, { useId } from "react";
import { interpolate, useCurrentFrame, useVideoConfig } from "remotion";
import { evolvePath, getPointAtLength, getLength } from "@remotion/paths";
import { COLORS } from "../theme";

export interface AnimatedBeamProps {
  /** SVG viewport width */
  width?: number;
  /** SVG viewport height */
  height?: number;
  /** Custom SVG path d string (defaults to vertical center line) */
  pathD?: string;
  /** Whether the beam pulse is currently active */
  active?: boolean;
  /** Whether the connection has already completed/passed */
  passed?: boolean;
  /** Base accent color */
  color?: string;
  /** Highlight head color */
  highlightColor?: string;
  /** Seconds per pulse cycle, default 1.2 */
  cycleSec?: number;
  /** Stroke width in px, default 3.5 */
  strokeWidth?: number;
}

/**
 * Remotion-deterministic Magic UI inspired AnimatedBeam connector.
 * Renders a crisp dark track plus a frame-driven luminous energy beam and traveling spark dot
 * via @remotion/paths, replacing static arrows in DiagramFlow and architecture diagrams.
 */
export const AnimatedBeam: React.FC<AnimatedBeamProps> = ({
  width = 80,
  height = 34,
  pathD,
  active = false,
  passed = false,
  color = COLORS.accentBlue,
  highlightColor = "#FFD60A",
  cycleSec = 1.15,
  strokeWidth = 3.5,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const rawId = useId();
  const safeId = rawId.replace(/[^a-zA-Z0-9_-]/g, "");

  const d = pathD ?? `M ${width / 2} 2 L ${width / 2} ${Math.max(8, height - 4)}`;
  const totalLen = Math.max(1, getLength(d));
  const cycleFrames = Math.max(12, Math.round(cycleSec * fps));
  const phase = (frame % cycleFrames) / cycleFrames;

  const evolved = evolvePath(active ? phase : passed ? 1 : 0, d);
  const dotPos = getPointAtLength(d, totalLen * (active ? phase : passed ? 1 : 0));
  const headOpacity = active
    ? interpolate(phase, [0, 0.12, 0.85, 1], [0.2, 1, 1, 0.25], {
        extrapolateLeft: "clamp",
        extrapolateRight: "clamp",
      })
    : 0;

  return (
    <svg
      aria-hidden="true"
      width={width}
      height={height}
      viewBox={`0 0 ${width} ${height}`}
      style={{ overflow: "visible", display: "block" }}
    >
      <defs>
        <linearGradient id={`ab-grad-${safeId}`} x1="0%" y1="0%" x2="0%" y2="100%">
          <stop offset="0%" stopColor={color} stopOpacity="0.25" />
          <stop offset="65%" stopColor={color} stopOpacity="0.95" />
          <stop offset="100%" stopColor={highlightColor} stopOpacity="1" />
        </linearGradient>
      </defs>

      {/* Base subtle track */}
      <path
        d={d}
        fill="none"
        stroke={passed ? `${color}66` : "rgba(255, 255, 255, 0.16)"}
        strokeWidth={strokeWidth}
        strokeLinecap="round"
      />

      {/* Animated luminous beam */}
      {active || passed ? (
        <path
          d={d}
          fill="none"
          stroke={`url(#ab-grad-${safeId})`}
          strokeWidth={strokeWidth + 0.5}
          strokeLinecap="round"
          strokeDasharray={evolved.strokeDasharray}
          strokeDashoffset={evolved.strokeDashoffset}
        />
      ) : null}

      {/* Traveling spark head */}
      {active && dotPos ? (
        <g opacity={headOpacity}>
          <circle cx={dotPos.x} cy={dotPos.y} r={7} fill={`${highlightColor}44`} />
          <circle cx={dotPos.x} cy={dotPos.y} r={3.5} fill={highlightColor} />
        </g>
      ) : null}

      {/* Crisp downward chevron tip for vertical connectors */}
      {!pathD ? (
        <path
          d={`M ${width / 2 - 5} ${height - 9} L ${width / 2} ${height - 3} L ${width / 2 + 5} ${height - 9}`}
          fill="none"
          stroke={active ? highlightColor : passed ? color : "rgba(255, 255, 255, 0.25)"}
          strokeWidth={2.5}
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      ) : null}
    </svg>
  );
};
