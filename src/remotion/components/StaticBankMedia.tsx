import React from "react";
import {
  AbsoluteFill,
  Img,
  Loop,
  OffthreadVideo,
  getStaticFiles,
  interpolate,
  spring,
  staticFile,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";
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
} from "../../theme";
import staticBankManifest from "../../../public/assets/static_bank/manifest.json";

const BROLL_DURATION_BY_BASENAME: Record<string, number> = (() => {
  const map: Record<string, number> = {};
  const entries = [
    ...((staticBankManifest as { broll_bank?: Array<{ path?: string; durationSec?: number }> }).broll_bank ?? []),
    ...((staticBankManifest as { intro_bg?: Array<{ path?: string; durationSec?: number }> }).intro_bg ?? []),
  ];
  for (const item of entries) {
    if (typeof item.path === "string" && typeof item.durationSec === "number" && item.durationSec > 0) {
      const normalized = item.path.replace(/\\/g, "/");
      const base = normalized.split("/").pop();
      map[normalized] = item.durationSec;
      if (base) {
        map[base] = item.durationSec;
      }
    }
  }
  return map;
})();

/**
 * Resolve exact safe loop frames for a static_bank B-roll clip so shorter clips (e.g. 2.95s)
 * loop cleanly instead of freezing on their last frame and tripping qc_check.sh freezedetect.
 */
export const resolveBrollLoopFrames = (
  src: string,
  fps: number,
  explicitFrames?: number
): number => {
  if (typeof explicitFrames === "number" && Number.isFinite(explicitFrames) && explicitFrames >= 15) {
    return Math.floor(explicitFrames);
  }
  const cleanSrc = src.split(/[?#]/)[0]?.replace(/\\/g, "/") ?? "";
  const base = cleanSrc.split("/").pop() ?? "";
  let durationSec = BROLL_DURATION_BY_BASENAME[base];
  if (durationSec === undefined) {
    for (const [k, v] of Object.entries(BROLL_DURATION_BY_BASENAME)) {
      if (cleanSrc.endsWith(k)) {
        durationSec = v;
        break;
      }
    }
  }
  const safeSec = durationSec ?? 5.95;
  // Trim 1 frame off the raw duration so OffthreadVideo never holds on an identical tail frame
  return Math.max(15, Math.floor(safeSec * fps) - 1);
};

/**
 * Safely resolve a path inside public/ (e.g. assets/static_bank/...) via staticFile().
 * Verifies existence against Remotion's getStaticFiles() index when available so missing
 * assets gracefully fall back instead of crashing remotion render / still.
 */
export const resolveStaticBankSrc = (rawPath?: string): string | null => {
  if (!rawPath) {
    return null;
  }
  let rel = rawPath.trim().replace(/\\/g, "/");
  if (!rel) {
    return null;
  }
  if (/^(https?:|data:|blob:)/i.test(rel)) {
    return rel;
  }
  if (rel.includes("/public/")) {
    rel = rel.split("/public/")[1] ?? "";
  } else if (rel.startsWith("public/")) {
    rel = rel.slice("public/".length);
  }
  rel = rel.replace(/^\/+/, "");
  if (!rel) {
    return null;
  }

  try {
    const known = getStaticFiles();
    if (known.length > 0) {
      const hit = known.find((f) => f.name === rel);
      if (!hit) {
        return null;
      }
      return staticFile(rel);
    }
    return staticFile(rel);
  } catch {
    return null;
  }
};

/**
 * Vertical image_bank (.png) backdrop rendered via Remotion <Img> with continuous
 * Ken Burns zoom + pan animation so qc_check.sh freezedetect never sees static frames.
 */
export const ImageBankBackdrop: React.FC<{
  src: string;
  totalFrames?: number;
  scrimOpacity?: number;
  panDirection?: 1 | -1;
  onError?: () => void;
}> = ({
  src,
  totalFrames,
  scrimOpacity = 0.38,
  panDirection = 1,
  onError,
}) => {
  const frame = useCurrentFrame();
  const { durationInFrames: ctxDuration } = useVideoConfig();
  const dur = Math.max(1, totalFrames ?? ctxDuration);

  const progress = interpolate(frame, [0, dur], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });

  // Linear Ken Burns scale (1.0 -> 1.08) + proportional safe pan prevents edge gaps and tail stalls
  const kenBurnsScale = 1.0 + 0.08 * progress;
  const translateX = panDirection * 18 * progress;
  const translateY = -26 * progress;
  const fadeIn = interpolate(frame, [0, 6], [0.78, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });

  return (
    <AbsoluteFill
      style={{
        pointerEvents: "none",
        overflow: "hidden",
        opacity: fadeIn,
      }}
    >
      <div
        style={{
          width: "100%",
          height: "100%",
          transform: `translate3d(${translateX.toFixed(2)}px, ${translateY.toFixed(2)}px, 0) scale(${kenBurnsScale.toFixed(4)})`,
          transformOrigin: "50% 50%",
          willChange: "transform",
        }}
      >
        <Img
          src={src}
          maxRetries={0}
          onError={() => onError?.()}
          style={{
            width: "100%",
            height: "100%",
            objectFit: "cover",
          }}
        />
      </div>
      {/* Theme-aligned dark scrim (#1C1F26) keeping Zone 1 & Zone 3 text legible */}
      <AbsoluteFill
        style={{
          backgroundColor: `rgba(28, 31, 38, ${scrimOpacity})`,
          backgroundImage:
            "linear-gradient(180deg, rgba(28, 31, 38, 0.56) 0%, rgba(28, 31, 38, 0.12) 44%, rgba(28, 31, 38, 0.68) 100%)",
        }}
      />
    </AbsoluteFill>
  );
};

/**
 * Compact animated foreground Bento metric badge for image_bank scenes,
 * keeping the center of Zone 2 open so the vertical illustration remains visible.
 */
export const ImageBankStageCard: React.FC<{
  metricLabel: string;
  accentColor?: string;
  dynamicRange?: [number, number] | string;
  totalFrames: number;
}> = ({
  metricLabel,
  accentColor = COLORS.accentBlue,
  dynamicRange,
  totalFrames,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const enterSpring = spring({
    frame,
    fps,
    config: SPRING_CRISP,
  });
  const beat2Start = Math.max(18, Math.round(totalFrames * 0.42));
  const pulseSpring =
    frame < beat2Start
      ? 0
      : spring({
          frame: frame - beat2Start,
          fps,
          config: SPRING_HEAVY,
        });

  const rangeText = Array.isArray(dynamicRange)
    ? `${dynamicRange[0]} → ${dynamicRange[1]}`
    : typeof dynamicRange === "string" && dynamicRange.trim()
      ? dynamicRange.trim()
      : "";

  const activeScale = 1 + 0.03 * pulseSpring;

  return (
    <AbsoluteFill style={{ pointerEvents: "none" }}>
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
          justifyContent: "flex-end",
          paddingBottom: 24,
        }}
      >
        <div
          style={{
            maxWidth: CONTENT_WIDTH - 64,
            padding: "20px 36px",
            borderRadius: 24,
            backgroundColor: "rgba(28, 31, 38, 0.88)",
            border: `1.5px solid ${pulseSpring > 0.2 ? accentColor : COLORS.borderSubtle}`,
            boxShadow: BENTO_CARD_SHADOW,
            display: "flex",
            flexDirection: "column",
            alignItems: "center",
            gap: 10,
            opacity: interpolate(enterSpring, [0, 1], [0, 1]),
            transform: `translate3d(0, ${interpolate(enterSpring, [0, 1], [24, 0]).toFixed(2)}px, 0) scale(${activeScale.toFixed(4)})`,
          }}
        >
          <div
            style={{
              display: "inline-flex",
              alignItems: "center",
              gap: 12,
            }}
          >
            <span
              style={{
                width: 12,
                height: 12,
                borderRadius: "50%",
                backgroundColor: accentColor,
                flexShrink: 0,
              }}
            />
            <span
              style={{
                fontFamily: FONT_FAMILY.zh,
                fontSize: 34,
                fontWeight: 800,
                color: COLORS.textPrimary,
                textAlign: "center",
                lineHeight: 1.3,
              }}
            >
              {metricLabel}
            </span>
          </div>

          {rangeText ? (
            <span
              style={{
                padding: "5px 16px",
                borderRadius: 999,
                backgroundColor: COLORS.accentBlueBg,
                border: `1px solid ${COLORS.accentBlueBorder}`,
                fontFamily: FONT_FAMILY.mono,
                fontSize: 22,
                fontWeight: 700,
                color: accentColor,
              }}
            >
              {rangeText}
            </span>
          ) : null}
        </div>
      </div>
    </AbsoluteFill>
  );
};

/**
 * Looping muted B-roll video backdrop aligned with theme.ts dark-charcoal palette (#1C1F26).
 * Dynamically matches each clip's actual durationSec from static_bank/manifest.json (e.g. 2.95s -> 87f,
 * 5.95s -> 177f @ 30fps) so short clips never freeze on the final frame.
 */
export const BrollBackdrop: React.FC<{
  src: string;
  scrimOpacity?: number;
  loopDurationInFrames?: number;
  onError?: () => void;
}> = ({ src, scrimOpacity = 0.45, loopDurationInFrames, onError }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const resolvedLoopFrames = resolveBrollLoopFrames(src, fps, loopDurationInFrames);
  const fadeIn = interpolate(frame, [0, 4], [0.75, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });

  return (
    <AbsoluteFill style={{ pointerEvents: "none", opacity: fadeIn }}>
      <Loop durationInFrames={resolvedLoopFrames}>
        <OffthreadVideo
          src={src}
          muted
          onError={() => onError?.()}
          style={{
            width: "100%",
            height: "100%",
            objectFit: "cover",
          }}
        />
      </Loop>
      {/* Theme-aligned dark scrim (#1C1F26) keeping foreground Bento cards & subtitles readable */}
      <AbsoluteFill
        style={{
          backgroundColor: `rgba(28, 31, 38, ${scrimOpacity})`,
          backgroundImage:
            "linear-gradient(180deg, rgba(28, 31, 38, 0.55) 0%, rgba(28, 31, 38, 0.14) 44%, rgba(28, 31, 38, 0.68) 100%)",
        }}
      />
    </AbsoluteFill>
  );
};

/**
 * Floating 3D transparent-PNG concept stage with breathing motion + foreground Bento metric card.
 * Strictly centered on 540px axis and contained within LAYOUT.stageTop..stageHeight.
 */
export const Icon3DFloatingStage: React.FC<{
  iconSrc: string;
  metricLabel: string;
  accentColor?: string;
  dynamicRange?: [number, number] | string;
  totalFrames: number;
  onError?: () => void;
}> = ({
  iconSrc,
  metricLabel,
  accentColor = COLORS.accentBlue,
  dynamicRange,
  totalFrames,
  onError,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const enterSpring = spring({
    frame,
    fps,
    config: SPRING_CRISP,
  });

  const beat2Start = Math.max(18, Math.round(totalFrames * 0.36));
  const cardSpring =
    frame < beat2Start
      ? spring({ frame: Math.max(0, frame - 6), fps, config: SPRING_CRISP })
      : spring({
          frame: frame - beat2Start,
          fps,
          config: SPRING_HEAVY,
        });

  const floatY = Math.sin((frame / fps) * 2.4) * 14;
  const breathScale = 1 + 0.035 * Math.sin((frame / fps) * 1.8);
  const haloScale = 1 + 0.08 * Math.sin((frame / fps) * 2.1);

  const rangeText = Array.isArray(dynamicRange)
    ? `${dynamicRange[0]} → ${dynamicRange[1]}`
    : typeof dynamicRange === "string" && dynamicRange.trim()
      ? dynamicRange.trim()
      : "";

  return (
    <AbsoluteFill style={{ pointerEvents: "none" }}>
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
          gap: 36,
        }}
      >
        {/* 3D concept icon with breathing halo */}
        <div
          style={{
            position: "relative",
            width: 440,
            height: 440,
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            opacity: interpolate(enterSpring, [0, 1], [0, 1]),
            transform: `translate3d(0, ${(interpolate(enterSpring, [0, 1], [28, 0]) + floatY).toFixed(2)}px, 0) scale(${(interpolate(enterSpring, [0, 1], [0.86, 1]) * breathScale).toFixed(4)})`,
          }}
        >
          <div
            style={{
              position: "absolute",
              width: 340,
              height: 340,
              borderRadius: "50%",
              background: `radial-gradient(circle, ${accentColor}38 0%, rgba(28, 31, 38, 0) 70%)`,
              transform: `scale(${haloScale.toFixed(4)})`,
            }}
          />
          <Img
            src={iconSrc}
            maxRetries={0}
            onError={() => onError?.()}
            style={{
              width: 380,
              height: 380,
              objectFit: "contain",
              filter: "drop-shadow(0 24px 36px rgba(0, 0, 0, 0.52))",
            }}
          />
        </div>

        {/* Foreground Bento metric card */}
        <div
          style={{
            maxWidth: CONTENT_WIDTH - 80,
            padding: "22px 38px",
            borderRadius: 24,
            backgroundColor: "rgba(38, 42, 52, 0.90)",
            border: `1.5px solid ${accentColor}`,
            boxShadow: BENTO_CARD_SHADOW,
            display: "flex",
            flexDirection: "column",
            alignItems: "center",
            gap: 10,
            opacity: interpolate(frame, [4, 14], [0, 1], {
              extrapolateLeft: "clamp",
              extrapolateRight: "clamp",
            }),
            transform: `translate3d(0, ${interpolate(cardSpring, [0, 1], [18, 0]).toFixed(2)}px, 0)`,
          }}
        >
          <div
            style={{
              display: "inline-flex",
              alignItems: "center",
              gap: 12,
            }}
          >
            <span
              style={{
                width: 12,
                height: 12,
                borderRadius: "50%",
                backgroundColor: accentColor,
                flexShrink: 0,
              }}
            />
            <span
              style={{
                fontFamily: FONT_FAMILY.zh,
                fontSize: 34,
                fontWeight: 800,
                color: COLORS.textPrimary,
                textAlign: "center",
                lineHeight: 1.3,
              }}
            >
              {metricLabel}
            </span>
          </div>

          {rangeText ? (
            <span
              style={{
                padding: "5px 16px",
                borderRadius: 999,
                backgroundColor: COLORS.accentBlueBg,
                border: `1px solid ${COLORS.accentBlueBorder}`,
                fontFamily: FONT_FAMILY.mono,
                fontSize: 22,
                fontWeight: 700,
                color: accentColor,
              }}
            >
              {rangeText}
            </span>
          ) : null}
        </div>
      </div>
    </AbsoluteFill>
  );
};

const fitIntroFontSize = (
  text: string,
  baseSize: number,
  maxWidth: number
): number => {
  const units = Array.from(text).reduce(
    (acc, ch) => acc + (/[\u4e00-\u9fff]/.test(ch) ? 1.0 : 0.58),
    0
  );
  if (units <= 0) {
    return baseSize;
  }
  const estimated = Math.floor(maxWidth / units);
  return Math.max(44, Math.min(baseSize, estimated));
};

/**
 * Dynamic 0.5s intro backed by static_bank/intro_bg/*.mp4 + stroked two-line React title
 * aligned visually with render_intro.py (white top line @ y≈955, yellow bottom line @ y≈1095).
 */
export const DynamicIntroLayer: React.FC<{
  videoSrc: string;
  titleTop: string;
  titleHighlight: string;
  subtitleZh?: string;
  subtitleEn?: string;
  onError?: () => void;
}> = ({
  videoSrc,
  titleTop,
  titleHighlight,
  subtitleZh,
  subtitleEn,
  onError,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const enter = spring({
    frame,
    fps,
    config: { damping: 18, stiffness: 240, mass: 0.55 },
  });

  const topFontSize = fitIntroFontSize(titleTop, 102, 920);
  const botFontSize = fitIntroFontSize(titleHighlight, 102, 920);
  const titleScale = interpolate(enter, [0, 1], [1.05, 1], {
    easing: EASE_OUT_CUBIC,
  });

  const strokeShadow =
    "0 6px 18px rgba(0, 0, 0, 0.85), -3px -3px 0 #000, 3px -3px 0 #000, -3px 3px 0 #000, 3px 3px 0 #000";

  return (
    <AbsoluteFill style={{ backgroundColor: "#010A1C" }}>
      <OffthreadVideo
        src={videoSrc}
        muted
        onError={() => onError?.()}
        style={{
          width: "100%",
          height: "100%",
          objectFit: "cover",
        }}
      />
      <AbsoluteFill
        style={{
          backgroundImage:
            "linear-gradient(180deg, rgba(1, 10, 28, 0.35) 0%, rgba(1, 10, 28, 0.25) 45%, rgba(1, 10, 28, 0.72) 100%)",
        }}
      />

      {/* Bold brand header matching video-intro-style-ref.jpg ("科技观察哨" + "TECH WATCHTOWER") */}
      <div
        style={{
          position: "absolute",
          top: 230,
          left: SAFE_MARGIN_X,
          width: CONTENT_WIDTH,
          display: "flex",
          flexDirection: "column",
          alignItems: "center",
          gap: 14,
          transform: `scale(${titleScale.toFixed(4)})`,
        }}
      >
        <div
          style={{
            fontFamily: FONT_FAMILY.zh,
            fontSize: 132,
            fontWeight: 900,
            lineHeight: 1.08,
            letterSpacing: "0.06em",
            color: "#FFFFFF",
            textAlign: "center",
            WebkitTextStroke: "3px #04122B",
            textShadow:
              "0 0 30px rgba(56, 189, 248, 0.55), 0 8px 24px rgba(0, 0, 0, 0.9)",
            whiteSpace: "nowrap",
          }}
        >
          科技观察哨
        </div>
        <div
          style={{
            fontFamily: FONT_FAMILY.en,
            fontSize: 38,
            fontWeight: 800,
            letterSpacing: "0.16em",
            color: "#7DD3FC",
            textAlign: "center",
            textShadow:
              "0 0 18px rgba(56, 189, 248, 0.5), 0 4px 12px rgba(0, 0, 0, 0.85)",
            whiteSpace: "nowrap",
          }}
        >
          TECH WATCHTOWER
        </div>
        <div
          style={{
            marginTop: 6,
            width: 340,
            height: 6,
            borderRadius: 999,
            backgroundColor: "#F59E0B",
            boxShadow: "0 0 16px rgba(245, 158, 11, 0.55)",
          }}
        />
      </div>

      {/* Centered two-line stroked headline matching render_intro.py vertical anchor (y≈955 / y≈1095) */}
      <div
        style={{
          position: "absolute",
          left: SAFE_MARGIN_X,
          width: CONTENT_WIDTH,
          top: 860,
          display: "flex",
          flexDirection: "column",
          alignItems: "center",
          gap: 24,
          transform: `scale(${titleScale.toFixed(4)})`,
        }}
      >
        {titleTop ? (
          <div
            style={{
              fontFamily: FONT_FAMILY.zh,
              fontSize: topFontSize,
              fontWeight: 900,
              lineHeight: 1.15,
              color: "#FFFFFF",
              textAlign: "center",
              WebkitTextStroke: "3px #000000",
              textShadow: strokeShadow,
              whiteSpace: "nowrap",
            }}
          >
            {titleTop}
          </div>
        ) : null}

        {titleHighlight ? (
          <div
            style={{
              fontFamily: FONT_FAMILY.zh,
              fontSize: botFontSize,
              fontWeight: 900,
              lineHeight: 1.15,
              color: "#FFD400",
              textAlign: "center",
              WebkitTextStroke: "3px #000000",
              textShadow: strokeShadow,
              whiteSpace: "nowrap",
            }}
          >
            {titleHighlight}
          </div>
        ) : null}

        {subtitleZh ? (
          <div
            style={{
              marginTop: 10,
              fontFamily: FONT_FAMILY.zh,
              fontSize: 40,
              fontWeight: 700,
              color: "#F5F8FF",
              textAlign: "center",
              textShadow: "0 4px 12px rgba(0,0,0,0.85)",
            }}
          >
            {subtitleZh}
          </div>
        ) : null}

        {subtitleEn ? (
          <div
            style={{
              fontFamily: FONT_FAMILY.en,
              fontSize: 30,
              fontWeight: 600,
              color: "#DCE8FA",
              textAlign: "center",
              textShadow: "0 4px 12px rgba(0,0,0,0.85)",
            }}
          >
            {subtitleEn}
          </div>
        ) : null}
      </div>
    </AbsoluteFill>
  );
};
