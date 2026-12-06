import React, { useMemo } from "react";
import {
  AbsoluteFill,
  interpolate,
  interpolateColors,
  random,
  spring,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";
import { Circle } from "@remotion/shapes";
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
} from "../theme";
import { MicroSfx } from "./MicroSfx";

export type ParticleAnalogyMode = "rice-grab" | "beer-charge" | "desk-cards";

export interface ParticleAnalogyProps {
  /** 类比视觉模式 */
  mode: ParticleAnalogyMode;
  /** rice-grab 模式米粒总数，默认 300 */
  count?: number;
  /** rice-grab 模式上方跳动估算数字区间，默认 [260, 340] */
  guessRange?: [number, number];
  /** desk-cards 模式聊天记录卡片文本数组（第 0 张为最初要求） */
  cards?: readonly string[];
  /** 起始帧偏移，默认 0 */
  startFrame?: number;
  /** 是否开启微音效，默认 true */
  soundEnabled?: boolean;
  /** 音效音量，默认 0.4 */
  sfxVolume?: number;
}

const DEFAULT_DESK_CARDS = [
  "你的初始要求",
  "第 2 轮：改下排版",
  "第 3 轮：再加案例",
  "第 4 轮：换个口吻",
  "第 5 轮：多写细节",
  "第 6 轮：再精简点",
];

interface RiceGrain {
  id: number;
  startX: number;
  startY: number;
  pileX: number;
  pileY: number;
  grabX: number;
  grabY: number;
  angle: number;
  delay: number;
  opacity: number;
  isGrabbed: boolean;
}

const RiceGrabScene: React.FC<{
  localFrame: number;
  fps: number;
  count: number;
  guessRange: [number, number];
  startFrame: number;
  soundEnabled: boolean;
  sfxVolume: number;
}> = ({
  localFrame,
  fps,
  count,
  guessRange,
  startFrame,
  soundEnabled,
  sfxVolume,
}) => {
  const stageW = CONTENT_WIDTH;
  const stageH = 880;
  const cx = stageW / 2;
  const pileCy = 540;
  const grabCy = 450;

  const blindfoldStart = 32;
  const grabStart = 46;

  const grains = useMemo<RiceGrain[]>(() => {
    const items: RiceGrain[] = [];
    for (let i = 0; i < count; i++) {
      const a1 = random(`rice-a1-${i}`) * Math.PI * 2;
      const r1 = Math.sqrt(random(`rice-r1-${i}`)) * 260;
      const pileX = cx + Math.cos(a1) * r1 * 1.15;
      const pileY = pileCy + Math.sin(a1) * r1 * 0.65;

      const startX = cx + (random(`rice-sx-${i}`) - 0.5) * 420;
      const startY = -60 - random(`rice-sy-${i}`) * 180;

      const distToCenter = Math.hypot(
        (pileX - cx) / 1.1,
        (pileY - (pileCy - 20)) / 0.85
      );
      const isGrabbed = distToCenter < 118;

      const ga = random(`rice-ga-${i}`) * Math.PI * 2;
      const gr = Math.sqrt(random(`rice-gr-${i}`)) * 96;
      const grabX = cx + Math.cos(ga) * gr;
      const grabY = grabCy + Math.sin(ga) * gr * 0.72;

      items.push({
        id: i,
        startX,
        startY,
        pileX,
        pileY,
        grabX,
        grabY,
        angle: random(`rice-ang-${i}`) * 180,
        delay: Math.floor(random(`rice-del-${i}`) * 18),
        opacity: 0.5 + random(`rice-op-${i}`) * 0.45,
        isGrabbed,
      });
    }
    return items;
  }, [count, cx]);

  const blindfoldProgress = interpolate(
    localFrame,
    [blindfoldStart, blindfoldStart + 14],
    [0, 1],
    {
      extrapolateLeft: "clamp",
      extrapolateRight: "clamp",
      easing: EASE_OUT_CUBIC,
    }
  );

  const grabSpring =
    localFrame < grabStart
      ? 0
      : spring({
          frame: localFrame - grabStart,
          fps,
          config: SPRING_HEAVY,
        });

  const [minVal, maxVal] = guessRange;
  const tickBucket = Math.floor(Math.max(0, localFrame - grabStart) / 3);
  const guessValue = Math.round(
    minVal + random(`rice-guess-${tickBucket}`) * Math.max(1, maxVal - minVal)
  );
  const numberOpacity = interpolate(
    localFrame,
    [grabStart + 2, grabStart + 10],
    [0, 1],
    { extrapolateLeft: "clamp", extrapolateRight: "clamp" }
  );

  return (
    <>
      <MicroSfx
        type="whoosh"
        atFrame={startFrame + blindfoldStart}
        volume={sfxVolume}
        muted={!soundEnabled}
      />
      <MicroSfx
        type="pop"
        atFrame={startFrame + grabStart}
        volume={sfxVolume}
        muted={!soundEnabled}
      />

      <div
        style={{
          position: "absolute",
          left: SAFE_MARGIN_X,
          top: LAYOUT.stageTop + 110,
          width: stageW,
          height: stageH,
          borderRadius: 24,
          backgroundColor: COLORS.bgSurface,
          border: `1px solid ${COLORS.borderSubtle}`,
          boxShadow: BENTO_CARD_SHADOW,
          overflow: "hidden",
        }}
      >
        {numberOpacity > 0.01 ? (
          <div
            style={{
              position: "absolute",
              top: 54,
              left: 0,
              right: 0,
              textAlign: "center",
              opacity: numberOpacity,
              transform: `scale(${interpolate(grabSpring, [0, 1], [0.9, 1]).toFixed(4)})`,
            }}
          >
            <span
              style={{
                fontFamily: FONT_FAMILY.mono,
                fontSize: 108,
                fontWeight: 900,
                fontVariantNumeric: "tabular-nums",
                color: COLORS.accentRed,
                letterSpacing: "-0.02em",
              }}
            >
              {guessValue}?
            </span>
          </div>
        ) : null}

        <svg width={stageW} height={stageH} viewBox={`0 0 ${stageW} ${stageH}`}>
          <ellipse
            cx={cx}
            cy={pileCy}
            rx={290}
            ry={165}
            fill={COLORS.bgMuted}
            stroke={COLORS.borderSubtle}
            strokeWidth={1.5}
            opacity={1 - blindfoldProgress * 0.65}
          />

          {grains.map((g) => {
            const dropProgress = spring({
              frame: Math.max(0, localFrame - g.delay),
              fps,
              config: SPRING_CRISP,
            });
            const baseX = interpolate(dropProgress, [0, 1], [g.startX, g.pileX]);
            const baseY = interpolate(dropProgress, [0, 1], [g.startY, g.pileY]);

            const x = g.isGrabbed
              ? interpolate(grabSpring, [0, 1], [baseX, g.grabX])
              : baseX;
            const y = g.isGrabbed
              ? interpolate(grabSpring, [0, 1], [baseY, g.grabY])
              : baseY;

            const grainOpacity = g.isGrabbed
              ? g.opacity
              : g.opacity * (1 - blindfoldProgress * 0.72);

            const fill =
              g.isGrabbed && grabSpring > 0.05
                ? interpolateColors(
                    grabSpring,
                    [0, 1],
                    [COLORS.textSecondary, COLORS.accentBlue]
                  )
                : COLORS.textSecondary;

            return (
              <ellipse
                key={g.id}
                cx={x}
                cy={y}
                rx={4.5}
                ry={9.5}
                fill={fill}
                opacity={grainOpacity}
                transform={`rotate(${g.angle.toFixed(1)} ${x.toFixed(1)} ${y.toFixed(1)})`}
              />
            );
          })}

          {grabSpring > 0.05 ? (
            <g opacity={grabSpring * 0.9}>
              <circle
                cx={cx}
                cy={grabCy}
                r={126}
                fill="none"
                stroke={COLORS.accentBlue}
                strokeWidth={2.5}
                strokeDasharray="10 8"
              />
            </g>
          ) : null}
        </svg>
      </div>
    </>
  );
};

const BeerChargeScene: React.FC<{
  localFrame: number;
  fps: number;
  startFrame: number;
  soundEnabled: boolean;
  sfxVolume: number;
}> = ({ localFrame, fps, startFrame, soundEnabled, sfxVolume }) => {
  const switchFrame = 55;
  const endFrame = 115;

  const enterSpring = spring({
    frame: localFrame,
    fps,
    config: SPRING_CRISP,
  });

  const pct =
    localFrame < switchFrame
      ? interpolate(localFrame, [0, switchFrame], [0, 80], {
          extrapolateLeft: "clamp",
          extrapolateRight: "clamp",
          easing: EASE_OUT_CUBIC,
        })
      : interpolate(localFrame, [switchFrame, endFrame], [80, 100], {
          extrapolateLeft: "clamp",
          extrapolateRight: "clamp",
        });

  const isTricklePhase = localFrame >= switchFrame;
  const fillRatio = pct / 100;

  const containerW = 440;
  const containerH = 620;
  const fillHeight = containerH * fillRatio;

  const liquidColor = interpolateColors(
    pct,
    [0, 80, 100],
    [COLORS.accentBlue, COLORS.accentBlue, COLORS.accentGreen]
  );

  const fastParticles = useMemo(() => {
    const arr: Array<{ xNorm: number; speed: number; offset: number; r: number }> = [];
    for (let i = 0; i < 48; i++) {
      arr.push({
        xNorm: random(`beer-fx-${i}`) - 0.5,
        speed: 18 + random(`beer-fspd-${i}`) * 14,
        offset: random(`beer-foff-${i}`) * 40,
        r: 4 + random(`beer-fr-${i}`) * 4,
      });
    }
    return arr;
  }, []);

  const dropletFrames = [62, 74, 86, 98, 110];

  const nozzleWidth = isTricklePhase
    ? interpolate(localFrame, [switchFrame, switchFrame + 8], [220, 18], {
        extrapolateLeft: "clamp",
        extrapolateRight: "clamp",
        easing: EASE_OUT_CUBIC,
      })
    : 220;

  return (
    <>
      <MicroSfx
        type="click"
        atFrame={startFrame + switchFrame}
        volume={sfxVolume}
        muted={!soundEnabled}
      />
      {dropletFrames.map((df) => (
        <MicroSfx
          key={`drop-${df}`}
          type="ding"
          atFrame={startFrame + df}
          volume={sfxVolume * 0.55}
          muted={!soundEnabled}
        />
      ))}

      <div
        style={{
          position: "absolute",
          left: SAFE_MARGIN_X,
          top: LAYOUT.stageTop + 120,
          width: CONTENT_WIDTH,
          height: 860,
          borderRadius: 24,
          backgroundColor: COLORS.bgSurface,
          border: `1px solid ${COLORS.borderSubtle}`,
          boxShadow: BENTO_CARD_SHADOW,
          display: "flex",
          flexDirection: "column",
          alignItems: "center",
          justifyContent: "center",
          opacity: enterSpring,
          transform: `scale(${interpolate(enterSpring, [0, 1], [0.95, 1]).toFixed(4)})`,
        }}
      >
        <div
          style={{
            width: nozzleWidth,
            height: 76,
            borderRadius: 12,
            backgroundColor: isTricklePhase
              ? COLORS.accentYellowBg
              : COLORS.accentBlueBg,
            border: `1.5px solid ${isTricklePhase ? COLORS.accentYellow : COLORS.accentBlue}`,
            position: "relative",
            overflow: "hidden",
            marginBottom: -4,
          }}
        />

        <div
          style={{
            width: 132,
            height: 22,
            borderTopLeftRadius: 10,
            borderTopRightRadius: 10,
            backgroundColor: COLORS.bgPrimary,
            border: `2px solid ${COLORS.borderSubtle}`,
            borderBottom: "none",
          }}
        />

        <div
          style={{
            position: "relative",
            width: containerW,
            height: containerH,
            borderRadius: 36,
            backgroundColor: COLORS.bgPrimary,
            border: `2px solid ${COLORS.borderSubtle}`,
            overflow: "hidden",
            boxShadow: BENTO_CARD_SHADOW,
          }}
        >
          <div
            style={{
              position: "absolute",
              left: 0,
              right: 0,
              bottom: 0,
              height: fillHeight,
              backgroundColor: liquidColor,
              opacity: 0.22,
            }}
          />
          <div
            style={{
              position: "absolute",
              left: 0,
              right: 0,
              bottom: fillHeight,
              height: 4,
              backgroundColor: liquidColor,
            }}
          />

          <div
            style={{
              position: "absolute",
              left: 24,
              right: 24,
              bottom: containerH * 0.8,
              borderTop: `1.5px dashed ${isTricklePhase ? COLORS.accentYellow : COLORS.textSecondary}`,
            }}
          />

          <svg
            width={containerW}
            height={containerH}
            viewBox={`0 0 ${containerW} ${containerH}`}
            style={{ position: "absolute", inset: 0 }}
          >
            {!isTricklePhase
              ? fastParticles.map((p, i) => {
                  const travelH = Math.max(40, containerH - fillHeight);
                  const y = (localFrame * p.speed + p.offset * 12) % travelH;
                  const x = containerW / 2 + p.xNorm * 190;
                  return (
                    <circle
                      key={`fp-${i}`}
                      cx={x}
                      cy={y}
                      r={p.r}
                      fill={COLORS.accentBlue}
                      opacity={0.75}
                    />
                  );
                })
              : dropletFrames.map((df, i) => {
                  const dropAge = localFrame - (df - 10);
                  if (dropAge < 0 || dropAge > 16) return null;
                  const targetY = containerH - fillHeight;
                  const y = interpolate(dropAge, [0, 12], [0, targetY], {
                    extrapolateLeft: "clamp",
                    extrapolateRight: "clamp",
                  });
                  const hit = dropAge > 12;
                  return hit ? (
                    <circle
                      key={`dr-${i}`}
                      cx={containerW / 2}
                      cy={targetY}
                      r={interpolate(dropAge, [12, 16], [8, 34])}
                      fill="none"
                      stroke={COLORS.accentYellow}
                      strokeWidth={2}
                      opacity={interpolate(dropAge, [12, 16], [0.85, 0])}
                    />
                  ) : (
                    <g
                      key={`dr-${i}`}
                      transform={`translate(${containerW / 2 - 9}, ${y})`}
                    >
                      <Circle radius={9} fill={COLORS.accentYellow} />
                    </g>
                  );
                })}
          </svg>

          <div
            style={{
              position: "absolute",
              inset: 0,
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
            }}
          >
            <span
              style={{
                fontFamily: FONT_FAMILY.mono,
                fontSize: 84,
                fontWeight: 900,
                fontVariantNumeric: "tabular-nums",
                color: COLORS.textPrimary,
              }}
            >
              {Math.round(pct)}%
            </span>
          </div>
        </div>
      </div>
    </>
  );
};

const DeskCardsScene: React.FC<{
  localFrame: number;
  fps: number;
  cards: readonly string[];
  startFrame: number;
  soundEnabled: boolean;
  sfxVolume: number;
}> = ({ localFrame, fps, cards, startFrame, soundEnabled, sfxVolume }) => {
  const interval = 24;
  const maxVisibleSlots = 4;
  const dropFrame = maxVisibleSlots * interval;

  const activeCount = Math.min(
    cards.length,
    Math.floor(localFrame / interval) + 1
  );

  // 1.5s 周期桌面微扫光 + 轻呼吸，防止长驻段落触发主舞台 >=3.0s 静态检测
  const shimmerPeriod = Math.max(24, Math.round(fps * 1.5));
  const shimmerCycle = (localFrame % shimmerPeriod) / shimmerPeriod;
  const shimmerLeftPct = Math.round(interpolate(shimmerCycle, [0, 1], [-35, 135]));
  const deskBreathY = Math.sin((localFrame / fps) * Math.PI * 1.4) * 3.5;

  return (
    <>
      {cards.map((_, idx) => (
        <MicroSfx
          key={`card-sfx-${idx}`}
          type="swipe"
          atFrame={startFrame + idx * interval}
          volume={sfxVolume * 0.8}
          muted={!soundEnabled}
        />
      ))}
      {cards.length > maxVisibleSlots ? (
        <MicroSfx
          type="thud"
          atFrame={startFrame + dropFrame}
          volume={sfxVolume}
          muted={!soundEnabled}
        />
      ) : null}

      <div
        style={{
          position: "absolute",
          left: SAFE_MARGIN_X,
          top: LAYOUT.stageTop + 70,
          width: CONTENT_WIDTH,
          height: 940,
          overflow: "hidden",
          WebkitMaskImage:
            "linear-gradient(to bottom, rgba(0,0,0,1) 0%, rgba(0,0,0,1) 82%, rgba(0,0,0,0) 100%)",
          maskImage:
            "linear-gradient(to bottom, rgba(0,0,0,1) 0%, rgba(0,0,0,1) 82%, rgba(0,0,0,0) 100%)",
          perspective: "1100px",
          display: "flex",
          alignItems: "flex-start",
          justifyContent: "center",
          paddingTop: 28,
        }}
      >
        <div
          style={{
            position: "relative",
            width: 820,
            height: 690,
            borderRadius: 24,
            backgroundColor: COLORS.bgSurface,
            border: `2px dashed ${COLORS.borderSubtle}`,
            boxShadow: BENTO_CARD_SHADOW,
            transform: `translate3d(0, ${deskBreathY.toFixed(2)}px, 0) rotateX(14deg)`,
            transformStyle: "preserve-3d",
          }}
        >
          <div
            style={{
              position: "absolute",
              inset: 0,
              borderRadius: 24,
              overflow: "hidden",
              pointerEvents: "none",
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
                  "linear-gradient(105deg, transparent 15%, rgba(56, 189, 248, 0.08) 50%, transparent 85%)",
              }}
            />
          </div>
          {cards.map((text, idx) => {
            const enterAt = idx * interval;
            if (localFrame < enterAt) {
              return null;
            }

            const enterSpring = spring({
              frame: localFrame - enterAt,
              fps,
              config: SPRING_CRISP,
            });

            const pushedSteps = activeCount - 1 - idx;
            const slotY = 42 + pushedSteps * 144;

            const isOverflowing = pushedSteps >= maxVisibleSlots;
            const isDeepOverflow = pushedSteps >= maxVisibleSlots + 1;
            const overflowProgress = isOverflowing
              ? spring({
                  frame: Math.max(
                    0,
                    localFrame - (idx + maxVisibleSlots) * interval
                  ),
                  fps,
                  config: SPRING_HEAVY,
                })
              : 0;

            const cardY =
              interpolate(enterSpring, [0, 1], [-110, slotY]) +
              interpolate(overflowProgress, [0, 1], [0, isDeepOverflow ? 150 : 108]);
            const cardRotateZ = interpolate(
              overflowProgress,
              [0, 1],
              [0, idx === 0 ? -12 : 9]
            );
            const cardRotateX = interpolate(
              overflowProgress,
              [0, 1],
              [0, -24]
            );
            const targetEndOpacity = isDeepOverflow ? 0 : 0.36;
            const cardOpacity =
              interpolate(enterSpring, [0, 0.4], [0, 1], {
                extrapolateRight: "clamp",
              }) * interpolate(overflowProgress, [0, 1], [1, targetEndOpacity]);

            const isInitialCard = idx === 0;
            const isDroppedInitial = isInitialCard && overflowProgress > 0.1;
            const accent = isInitialCard
              ? isDroppedInitial
                ? COLORS.accentRed
                : COLORS.accentBlue
              : COLORS.accentBlue;

            return (
              <div
                key={`desk-card-${idx}`}
                style={{
                  position: "absolute",
                  left: 52,
                  right: 52,
                  top: 0,
                  height: 118,
                  padding: "0 28px",
                  borderRadius: 20,
                  backgroundColor: isInitialCard
                    ? isDroppedInitial
                      ? COLORS.accentRedBg
                      : COLORS.accentBlueBg
                    : COLORS.bgPrimary,
                  border: `1.5px solid ${isInitialCard ? accent : COLORS.borderSubtle}`,
                  boxShadow: BENTO_CARD_SHADOW,
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "space-between",
                  opacity: cardOpacity,
                  transform: `translate3d(0, ${cardY.toFixed(1)}px, 0) rotateZ(${cardRotateZ.toFixed(1)}deg) rotateX(${cardRotateX.toFixed(1)}deg)`,
                  zIndex: idx + 1,
                }}
              >
                <div style={{ display: "flex", alignItems: "center", gap: 16 }}>
                  <span
                    style={{
                      width: 12,
                      height: 12,
                      borderRadius: "50%",
                      backgroundColor: accent,
                      flexShrink: 0,
                    }}
                  />
                  <span
                    style={{
                      fontFamily: FONT_FAMILY.zh,
                      fontSize: 32,
                      fontWeight: isInitialCard ? 800 : 700,
                      color: isInitialCard ? accent : COLORS.textPrimary,
                    }}
                  >
                    {text}
                  </span>
                </div>

                <span
                  style={{
                    fontFamily: FONT_FAMILY.mono,
                    fontSize: 20,
                    fontWeight: 700,
                    color: COLORS.textSecondary,
                  }}
                >
                  #{idx + 1}
                </span>
              </div>
            );
          })}
        </div>
      </div>
    </>
  );
};

/**
 * 浅色便当盒风 · 确定性粒子类比组件
 */
export const ParticleAnalogy: React.FC<ParticleAnalogyProps> = ({
  mode,
  count = 300,
  guessRange = [260, 340],
  cards = DEFAULT_DESK_CARDS,
  startFrame = 0,
  soundEnabled = true,
  sfxVolume = 0.45,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const localFrame = frame - startFrame;
  if (localFrame < 0) {
    return null;
  }

  return (
    <AbsoluteFill style={{ pointerEvents: "none" }}>
      {mode === "rice-grab" ? (
        <RiceGrabScene
          localFrame={localFrame}
          fps={fps}
          count={count}
          guessRange={guessRange}
          startFrame={startFrame}
          soundEnabled={soundEnabled}
          sfxVolume={sfxVolume}
        />
      ) : null}

      {mode === "beer-charge" ? (
        <BeerChargeScene
          localFrame={localFrame}
          fps={fps}
          startFrame={startFrame}
          soundEnabled={soundEnabled}
          sfxVolume={sfxVolume}
        />
      ) : null}

      {mode === "desk-cards" ? (
        <DeskCardsScene
          localFrame={localFrame}
          fps={fps}
          cards={cards}
          startFrame={startFrame}
          soundEnabled={soundEnabled}
          sfxVolume={sfxVolume}
        />
      ) : null}
    </AbsoluteFill>
  );
};
