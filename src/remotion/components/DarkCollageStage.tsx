import React, { useId, useMemo } from "react";
import {
  AbsoluteFill,
  Img,
  interpolate,
  spring,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";
import { evolvePath } from "@remotion/paths";
import { Layers, Pin, Scissors } from "lucide-react";
import {
  COLORS,
  CONTENT_WIDTH,
  FONT_FAMILY,
  LAYOUT,
  SAFE_MARGIN_X,
  SPRING_HEAVY,
} from "../../theme";

export interface DarkCollageStageProps {
  /** Headline / central takeaway displayed on the main editorial clipping */
  metricLabel: string;
  /** Optional 2~4 short collage clue/cutout strips */
  collageItems?: readonly string[];
  /** Optional stamp tag in top-right (default: "暗黑剪报 · 拆解") */
  collageTag?: string;
  /** Fallback source for cutout strips (e.g. "A|B|C" or [from, to]) */
  dynamicRange?: [number, number] | string;
  /** Optional 3D transparent PNG cutout centerpiece from static_bank/icons_3d */
  iconSrc?: string | null;
  /** Accent highlight color */
  accentColor?: string;
  /** Optional explicit highlight trigger timestamps (ms from scene start) per item */
  stepTriggersMs?: readonly number[];
  /** Total frames for this scene */
  totalFrames: number;
  /** Optional image error callback */
  onIconError?: () => void;
}

const CARD_ANGLES = [-2.2, 1.8, -1.4, 2.0] as const;

const deriveCutoutItems = (
  collageItems: readonly string[] | undefined,
  dynamicRange: [number, number] | string | undefined,
  metricLabel: string
): string[] => {
  if (Array.isArray(collageItems) && collageItems.length > 0) {
    return collageItems
      .map((s) => String(s).trim())
      .filter(Boolean)
      .slice(0, 4);
  }
  if (typeof dynamicRange === "string" && dynamicRange.trim()) {
    const parts = dynamicRange
      .split(/[|｜→>\/、,;；]/)
      .map((s) => s.trim())
      .filter(Boolean);
    if (parts.length >= 2) {
      return parts.slice(0, 4);
    }
    return [dynamicRange.trim(), metricLabel].slice(0, 2);
  }
  if (Array.isArray(dynamicRange) && dynamicRange.length >= 2) {
    return [`起点 ${dynamicRange[0]}`, `演变 ${dynamicRange[1]}`];
  }
  return ["表象误区", "底层拆解", "关键结论"];
};

/**
 * DarkCollageStage (Remotion-deterministic stop-motion dark editorial paper collage):
 * Reproduces the tactile gbro-collage-broll stop-motion aesthetic in Tech Watchtower's
 * #1C1F26 dark-charcoal palette with zero external video-generation API keys:
 * - 10fps stepped frame quantization for crisp paper-cutout landings & subtle micro-jitter
 * - Dark halftone paper mat, translucent masking-tape strips, hard paper drop shadows
 * - Optional icons_3d cutout sticker centerpiece + 2~4 staggered editorial clue clippings
 * - Hand-drawn @remotion/paths highlighter swoop on active beat (always <2.0s anti-static)
 */
export const DarkCollageStage: React.FC<DarkCollageStageProps> = ({
  metricLabel,
  collageItems,
  collageTag = "实测剪报",
  dynamicRange,
  iconSrc,
  accentColor = COLORS.accentBlue,
  stepTriggersMs,
  totalFrames,
  onIconError,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const rawId = useId();
  const safeId = rawId.replace(/[^a-zA-Z0-9_-]/g, "");

  // 10fps stepped quantization for authentic stop-motion paper-collage cadence
  const stepFrames = Math.max(2, Math.round(fps / 10));
  const steppedFrame = Math.floor(frame / stepFrames) * stepFrames;
  const wiggleTick = Math.floor(frame / 10);
  const wiggleSign = wiggleTick % 2 === 0 ? 1 : -1;

  const items = useMemo(
    () => deriveCutoutItems(collageItems, dynamicRange, metricLabel),
    [collageItems, dynamicRange, metricLabel]
  );

  const boardEnter = spring({
    frame: steppedFrame,
    fps,
    config: { damping: 16, stiffness: 260, mass: 0.6 },
  });

  const iconStart = 6;
  const iconSpring =
    steppedFrame < iconStart
      ? 0
      : spring({
          frame: steppedFrame - iconStart,
          fps,
          config: SPRING_HEAVY,
        });

  const hasExplicitTriggers =
    Array.isArray(stepTriggersMs) && stepTriggersMs.length > 0;
  const triggerFrames = useMemo(() => {
    if (!hasExplicitTriggers || !stepTriggersMs) {
      return [] as number[];
    }
    return stepTriggersMs.map((ms) => Math.max(0, Math.round((ms / 1000) * fps)));
  }, [hasExplicitTriggers, stepTriggersMs, fps]);

  const beatSpan = Math.max(
    16,
    Math.floor((totalFrames - 10) / Math.max(1, items.length))
  );
  const activeItemIdx = useMemo(() => {
    if (triggerFrames.length > 0) {
      let chosen = 0;
      for (let i = 0; i < Math.min(items.length, triggerFrames.length); i++) {
        if (frame >= triggerFrames[i]) {
          chosen = i;
        }
      }
      return chosen;
    }
    return Math.min(
      items.length - 1,
      Math.max(0, Math.floor(Math.max(0, frame - 4) / beatSpan))
    );
  }, [triggerFrames, items.length, frame, beatSpan]);

  // Hand-drawn highlighter swoosh along the bottom masthead clipping
  const markStart = Math.max(18, Math.round(totalFrames * 0.34));
  const markProgress = interpolate(
    steppedFrame,
    [markStart, markStart + 18],
    [0, 1],
    { extrapolateLeft: "clamp", extrapolateRight: "clamp" }
  );
  const underlinePath = "M 12 20 Q 170 6, 330 18 T 640 14";
  const evolvedUnderline = evolvePath(markProgress, underlinePath);

  const hasIcon = Boolean(iconSrc);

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
          opacity: interpolate(frame, [0, 4], [0.4, 1], {
            extrapolateLeft: "clamp",
            extrapolateRight: "clamp",
          }),
          transform: `translate3d(0, ${interpolate(boardEnter, [0, 1], [26, 0]).toFixed(1)}px, 0)`,
        }}
      >
        {/* Editorial dark halftone drafting mat */}
        <div
          style={{
            position: "relative",
            width: "100%",
            minHeight: 840,
            borderRadius: 26,
            backgroundColor: "rgba(28, 31, 38, 0.92)",
            border: "1.5px solid rgba(255, 255, 255, 0.12)",
            boxShadow: "0 24px 54px rgba(0, 0, 0, 0.48)",
            overflow: "hidden",
            padding: "30px 46px 34px",
            display: "flex",
            flexDirection: "column",
            justifyContent: "space-between",
            gap: 22,
          }}
        >
          {/* Halftone dot paper overlay + subtle cut-line guide */}
          <svg
            aria-hidden="true"
            width="100%"
            height="100%"
            style={{ position: "absolute", inset: 0, opacity: 0.24, pointerEvents: "none" }}
          >
            <defs>
              <pattern id={`ht-${safeId}`} width="16" height="16" patternUnits="userSpaceOnUse">
                <circle cx="3" cy="3" r="1.4" fill="rgba(226, 232, 240, 0.35)" />
              </pattern>
            </defs>
            <rect width="100%" height="100%" fill={`url(#ht-${safeId})`} />
            <rect
              x="16"
              y="16"
              width="calc(100% - 32px)"
              height="calc(100% - 32px)"
              rx="18"
              fill="none"
              stroke="rgba(255, 255, 255, 0.16)"
              strokeWidth="1.5"
              strokeDasharray="10 10"
            />
          </svg>

          {/* Top editorial masthead bar */}
          <div
            style={{
              position: "relative",
              zIndex: 2,
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
              borderBottom: "2px dashed rgba(255, 255, 255, 0.16)",
              paddingBottom: 14,
            }}
          >
            <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
              <Scissors size={22} color="#FFD60A" />
              <span
                style={{
                  fontFamily: FONT_FAMILY.zh,
                  fontSize: 21,
                  fontWeight: 800,
                  letterSpacing: "0.04em",
                  color: "#CBD5E1",
                }}
              >
                要点拆解
              </span>
            </div>

            <div
              style={{
                padding: "6px 16px",
                borderRadius: 6,
                backgroundColor: "#FFD60A",
                color: "#13161C",
                fontFamily: FONT_FAMILY.zh,
                fontSize: 20,
                fontWeight: 900,
                boxShadow: "4px 4px 0 rgba(0, 0, 0, 0.45)",
                transform: `rotate(${(wiggleSign * 1.4).toFixed(1)}deg)`,
              }}
            >
              {collageTag}
            </div>
          </div>

          {/* Centerpiece cutout sticker + main takeaway clipping */}
          <div
            style={{
              position: "relative",
              zIndex: 2,
              display: "flex",
              flexDirection: hasIcon ? "row" : "column",
              alignItems: "center",
              justifyContent: "center",
              gap: 26,
              padding: "6px 4px",
            }}
          >
            {hasIcon && iconSrc ? (
              <div
                style={{
                  position: "relative",
                  width: 248,
                  height: 248,
                  flexShrink: 0,
                  borderRadius: 18,
                  backgroundColor: "#262B37",
                  border: "3px solid #E2E8F0",
                  boxShadow: "10px 12px 0 rgba(0, 0, 0, 0.50)",
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "center",
                  opacity: iconSpring > 0.05 ? 1 : 0,
                  transform: `translate3d(0, ${interpolate(iconSpring, [0, 1], [-40, 0]).toFixed(1)}px, 0) rotate(${(-3.2 + wiggleSign * 0.6).toFixed(1)}deg) scale(${interpolate(iconSpring, [0, 1], [0.82, 1]).toFixed(3)})`,
                }}
              >
                {/* Translucent masking tape strip at top edge */}
                <div
                  style={{
                    position: "absolute",
                    top: -14,
                    left: "50%",
                    width: 96,
                    height: 26,
                    transform: "translateX(-50%) rotate(-4deg)",
                    backgroundColor: "rgba(255, 214, 10, 0.82)",
                    boxShadow: "0 2px 6px rgba(0, 0, 0, 0.35)",
                  }}
                />
                <Img
                  src={iconSrc}
                  maxRetries={0}
                  onError={() => onIconError?.()}
                  style={{
                    width: 204,
                    height: 204,
                    objectFit: "contain",
                    filter: "drop-shadow(0 8px 14px rgba(0, 0, 0, 0.55))",
                  }}
                />
              </div>
            ) : null}

            {/* Main newspaper headline clipping */}
            <div
              style={{
                position: "relative",
                flex: 1,
                width: hasIcon ? "auto" : "100%",
                padding: "24px 28px 26px",
                borderRadius: 14,
                backgroundColor: "#262B37",
                border: `2px solid ${accentColor}`,
                boxShadow: "10px 12px 0 rgba(0, 0, 0, 0.48)",
                transform: `rotate(${(1.2 - wiggleSign * 0.4).toFixed(1)}deg)`,
              }}
            >
              {/* Masking tape corner */}
              <div
                style={{
                  position: "absolute",
                  top: -12,
                  right: 26,
                  width: 82,
                  height: 22,
                  transform: "rotate(7deg)",
                  backgroundColor: `${accentColor}CC`,
                }}
              />

              <div style={{ display: "flex", alignItems: "center", gap: 10, marginBottom: 10 }}>
                <Layers size={22} color={accentColor} />
                <span
                  style={{
                    fontFamily: FONT_FAMILY.zh,
                    fontSize: 19,
                    fontWeight: 700,
                    color: COLORS.textSecondary,
                    letterSpacing: "0.04em",
                  }}
                >
                  关键机制
                </span>
              </div>

              <div
                style={{
                  fontFamily: FONT_FAMILY.zh,
                  fontSize: hasIcon ? 38 : 44,
                  fontWeight: 900,
                  color: "#FFFFFF",
                  lineHeight: 1.25,
                }}
              >
                {metricLabel}
              </div>

              {/* Hand-drawn editorial marker underline */}
              <svg
                width="100%"
                height="26"
                viewBox="0 0 660 28"
                preserveAspectRatio="none"
                style={{ display: "block", marginTop: 8 }}
              >
                <path
                  d={underlinePath}
                  fill="none"
                  stroke="#FFD60A"
                  strokeWidth="6"
                  strokeLinecap="round"
                  strokeDasharray={evolvedUnderline.strokeDasharray}
                  strokeDashoffset={evolvedUnderline.strokeDashoffset}
                />
              </svg>
            </div>
          </div>

          {/* Staggered paper-cutout clue strips snapping onto board */}
          <div
            style={{
              position: "relative",
              zIndex: 2,
              display: "flex",
              flexDirection: "column",
              gap: 16,
            }}
          >
            {items.map((text, idx) => {
              const itemStart =
                triggerFrames.length > idx
                  ? idx === 0
                    ? Math.min(6, triggerFrames[0])
                    : triggerFrames[idx]
                  : idx === 0
                    ? 4
                    : idx * beatSpan;
              const landed = frame >= itemStart;
              const itemSpring = landed
                ? spring({
                    frame: Math.max(0, steppedFrame - itemStart),
                    fps,
                    config: { damping: 14, stiffness: 260, mass: 0.55 },
                  })
                : 0;
              const isActive = idx === activeItemIdx && landed;
              const baseAngle = CARD_ANGLES[idx % CARD_ANGLES.length] * 0.45;
              const tilt = baseAngle + (isActive ? wiggleSign * 0.35 : 0);
              const slideFromX = idx % 2 === 0 ? -24 : 24;

              return (
                <div
                  key={idx}
                  style={{
                    position: "relative",
                    padding: "18px 24px",
                    borderRadius: 12,
                    backgroundColor: isActive ? "#1B2436" : "#151922",
                    border: isActive
                      ? "2.5px solid #FFD60A"
                      : "1.5px solid rgba(255, 255, 255, 0.16)",
                    boxShadow: isActive
                      ? "10px 10px 0 rgba(255, 214, 10, 0.25), 0 12px 26px rgba(0,0,0,0.45)"
                      : "7px 8px 0 rgba(0, 0, 0, 0.42)",
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "space-between",
                    gap: 16,
                    opacity: landed ? interpolate(itemSpring, [0, 1], [0.25, 1]) : 0.16,
                    transform: `translate3d(${interpolate(itemSpring, [0, 1], [slideFromX, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp" }).toFixed(1)}px, 0, 0) rotate(${tilt.toFixed(2)}deg) scale(${(isActive ? 1.015 : 1).toFixed(3)})`,
                  }}
                >
                  <div style={{ display: "flex", alignItems: "center", gap: 16 }}>
                    <div
                      style={{
                        width: 42,
                        height: 42,
                        borderRadius: 8,
                        backgroundColor: isActive ? "#FFD60A" : `${accentColor}26`,
                        border: `1.5px solid ${isActive ? "#FFD60A" : accentColor}`,
                        color: isActive ? "#13161C" : accentColor,
                        fontFamily: FONT_FAMILY.mono,
                        fontSize: 22,
                        fontWeight: 900,
                        display: "flex",
                        alignItems: "center",
                        justifyContent: "center",
                        flexShrink: 0,
                      }}
                    >
                      0{idx + 1}
                    </div>
                    <span
                      style={{
                        fontFamily: FONT_FAMILY.zh,
                        fontSize: 30,
                        fontWeight: 800,
                        color: isActive ? "#FFFFFF" : "#CBD5E1",
                        lineHeight: 1.25,
                      }}
                    >
                      {text}
                    </span>
                  </div>

                  <Pin
                    size={24}
                    color={isActive ? "#FFD60A" : "rgba(255,255,255,0.28)"}
                    style={{ flexShrink: 0, transform: "rotate(24deg)" }}
                  />
                </div>
              );
            })}
          </div>
        </div>
      </div>
    </AbsoluteFill>
  );
};
