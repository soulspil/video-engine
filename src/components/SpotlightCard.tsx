import React from "react";
import { useCurrentFrame, useVideoConfig } from "remotion";
import { BENTO_CARD_SHADOW, COLORS } from "../theme";
import { BorderBeam } from "./BorderBeam";

export interface SpotlightCardProps {
  children: React.ReactNode;
  /** Primary spotlight & beam accent color */
  accentColor?: string;
  /** Secondary beam highlight color */
  secondaryColor?: string;
  /** Card border radius in px, default 26 */
  borderRadius?: number;
  /** Show deterministic BorderBeam along card perimeter, default true */
  showBorderBeam?: boolean;
  /** Show drifting radial spotlight sheen inside card, default true */
  showSpotlight?: boolean;
  /** Spotlight intensity (0..0.35), default 0.14 */
  spotlightOpacity?: number;
  /** Additional inline styles merged onto card root */
  style?: React.CSSProperties;
}

/**
 * Remotion-deterministic Magic UI + Vibe Motion inspired SpotlightCard.
 * Adds a frame-driven drifting radial spotlight glow and optional BorderBeam
 * to dark-charcoal Bento cards (#262A34) without CSS animations or backdrop-filter.
 */
export const SpotlightCard: React.FC<SpotlightCardProps> = ({
  children,
  accentColor = COLORS.accentBlue,
  secondaryColor = "#FFD60A",
  borderRadius = 26,
  showBorderBeam = true,
  showSpotlight = true,
  spotlightOpacity = 0.14,
  style,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  // Smooth deterministic Lissajous drift across upper card region (keeps card visually alive <2s)
  const t = frame / fps;
  const spotX = 50 + 28 * Math.sin(t * 1.15);
  const spotY = 26 + 14 * Math.cos(t * 0.85);
  const hexAlpha = Math.round(Math.max(0.04, Math.min(0.35, spotlightOpacity)) * 255)
    .toString(16)
    .padStart(2, "0");

  return (
    <div
      style={{
        position: "relative",
        overflow: "hidden",
        backgroundColor: COLORS.bgSurface,
        borderRadius,
        border: `1px solid ${COLORS.borderSubtle}`,
        boxShadow: BENTO_CARD_SHADOW,
        ...style,
      }}
    >
      {showSpotlight ? (
        <div
          aria-hidden="true"
          style={{
            position: "absolute",
            inset: 0,
            pointerEvents: "none",
            background: `radial-gradient(520px circle at ${spotX.toFixed(1)}% ${spotY.toFixed(1)}%, ${accentColor}${hexAlpha} 0%, rgba(38, 42, 52, 0) 68%)`,
          }}
        />
      ) : null}

      <div style={{ position: "relative", zIndex: 1, width: "100%" }}>
        {children}
      </div>

      {showBorderBeam ? (
        <BorderBeam
          borderRadius={borderRadius}
          colorFrom={accentColor}
          colorTo={secondaryColor}
          opacity={0.78}
        />
      ) : null}
    </div>
  );
};
