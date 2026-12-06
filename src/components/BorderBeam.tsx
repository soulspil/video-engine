import React, { useId } from "react";
import { useCurrentFrame, useVideoConfig } from "remotion";
import { COLORS } from "../theme";

export interface BorderBeamProps {
  /** Container border radius in px, default 24 */
  borderRadius?: number;
  /** Stroke width of the luminous beam in px, default 2.5 */
  strokeWidth?: number;
  /** Primary glow color */
  colorFrom?: string;
  /** Secondary trail color */
  colorTo?: string;
  /** Seconds per full perimeter revolution, default 3.2 */
  durationSec?: number;
  /** Fraction of perimeter occupied by the beam (0.08..0.45), default 0.22 */
  beamRatio?: number;
  /** Optional starting phase offset (0..1), default 0 */
  phaseOffset?: number;
  /** Overall opacity (0..1), default 0.85 */
  opacity?: number;
}

/**
 * Remotion-deterministic Magic UI inspired BorderBeam.
 * Uses pure SVG pathLength + strokeDashoffset driven strictly by useCurrentFrame(),
 * avoiding CSS @keyframes or framer-motion so headless multi-tab renders stay 100% frame-accurate.
 */
export const BorderBeam: React.FC<BorderBeamProps> = ({
  borderRadius = 24,
  strokeWidth = 2.5,
  colorFrom = COLORS.accentBlue,
  colorTo = "#FFD60A",
  durationSec = 3.2,
  beamRatio = 0.22,
  phaseOffset = 0,
  opacity = 0.85,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const rawId = useId();
  const safeId = rawId.replace(/[^a-zA-Z0-9_-]/g, "");

  const cycleFrames = Math.max(15, Math.round(durationSec * fps));
  const progress = (((frame / cycleFrames) + phaseOffset) % 1 + 1) % 1;

  // Normalized pathLength=100 lets the beam adapt cleanly to any card aspect ratio
  const segLen = Math.max(8, Math.min(45, beamRatio * 100));
  const dashOffset = 100 - progress * 100;

  return (
    <svg
      aria-hidden="true"
      width="100%"
      height="100%"
      style={{
        position: "absolute",
        inset: 0,
        pointerEvents: "none",
        overflow: "visible",
        opacity,
      }}
    >
      <defs>
        <linearGradient id={`bb-grad-${safeId}`} x1="0%" y1="0%" x2="100%" y2="100%">
          <stop offset="0%" stopColor={colorFrom} stopOpacity="0.15" />
          <stop offset="55%" stopColor={colorFrom} stopOpacity="1" />
          <stop offset="100%" stopColor={colorTo} stopOpacity="0.95" />
        </linearGradient>
      </defs>
      <rect
        x={strokeWidth / 2}
        y={strokeWidth / 2}
        width={`calc(100% - ${strokeWidth}px)`}
        height={`calc(100% - ${strokeWidth}px)`}
        rx={borderRadius}
        ry={borderRadius}
        fill="none"
        stroke={`url(#bb-grad-${safeId})`}
        strokeWidth={strokeWidth}
        strokeLinecap="round"
        pathLength={100}
        strokeDasharray={`${segLen} ${100 - segLen}`}
        strokeDashoffset={dashOffset}
      />
    </svg>
  );
};
