import React from "react";
import {
  AbsoluteFill,
  interpolate,
  spring,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";
import { Trail } from "@remotion/motion-blur";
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

export interface TokenItem {
  /** 词块文本 */
  text: string;
  /** Token ID 编号 */
  id: number | string;
  /** 可选自定义语义徽标（存在时替代 #id 显示） */
  badge?: string;
  /** 是否隐藏底部 #id 徽标 */
  hideId?: boolean;
  /** 是否使用强调高亮边框 */
  highlight?: boolean;
  /** 自定义词块强调色 */
  color?: string;
}

export interface NextTokenPrediction {
  /** 候选下一个词 */
  token: string;
  /** 预测概率 0..1 */
  probability: number;
  /** 是否最终被采样选中 */
  selected?: boolean;
  /** 可选自定义右侧数值文案（未提供时默认渲染百分比） */
  valueText?: string;
}

export interface TokenSplitterProps {
  /** 裂解前的完整中文句子（默认自动拼接 tokens） */
  sentence?: string;
  /** 裂解后的带独立 ID 词块数组 */
  tokens: readonly TokenItem[];
  /** 触发裂解切分的帧号，默认 24 */
  splitFrame?: number;
  /** 下一个词概率预测条（可选） */
  predictions?: readonly NextTokenPrediction[];
  /** 概率条标题（默认 NEXT TOKEN PROBABILITY） */
  predictionTitle?: string;
  /** 概率条相对 splitFrame 的延迟出现帧数，默认 14 */
  predictionsDelayFrames?: number;
  /** 顶部极简说明标签（可选） */
  label?: string;
  /** 起始帧偏移，默认 0 */
  startFrame?: number;
  /** 是否开启 click / pop 微音效，默认 true */
  soundEnabled?: boolean;
  /** 音效音量，默认 0.5 */
  sfxVolume?: number;
}

const TOKEN_ACCENT_CYCLE = [
  COLORS.accentBlue,
  COLORS.accentGreen,
  COLORS.accentYellow,
] as const;

/**
 * 浅色便当盒风 · 寿司切块式词块裂解与概率预测组件
 */
export const TokenSplitter: React.FC<TokenSplitterProps> = ({
  sentence,
  tokens,
  splitFrame = 24,
  predictions,
  predictionTitle = "NEXT TOKEN PROBABILITY",
  predictionsDelayFrames = 14,
  label,
  startFrame = 0,
  soundEnabled = true,
  sfxVolume = 0.5,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const localFrame = frame - startFrame;
  if (localFrame < 0) {
    return null;
  }

  const fullSentence = sentence ?? tokens.map((t) => t.text).join("");
  const isSplit = localFrame >= splitFrame;

  const preEnterSpring = spring({
    frame: localFrame,
    fps,
    config: SPRING_CRISP,
  });

  const isMotionBlurActive =
    localFrame >= splitFrame && localFrame <= splitFrame + 16;

  const predStartFrame = splitFrame + predictionsDelayFrames;
  const showPredictions =
    Boolean(predictions && predictions.length > 0) &&
    localFrame >= predStartFrame;

  const predContainerSpring =
    localFrame < predStartFrame
      ? 0
      : spring({
          frame: localFrame - predStartFrame,
          fps,
          config: SPRING_CRISP,
        });

  const renderTokenStage = () => {
    if (!isSplit) {
      const anticipateScale = interpolate(
        localFrame,
        [Math.max(0, splitFrame - 4), splitFrame],
        [1, 1.03],
        {
          extrapolateLeft: "clamp",
          extrapolateRight: "clamp",
        }
      );

      return (
        <div
          style={{
            width: CONTENT_WIDTH,
            display: "flex",
            flexDirection: "column",
            alignItems: "center",
            justifyContent: "center",
            textAlign: "center",
            opacity: interpolate(localFrame, [0, 5], [0.35, 1], {
              extrapolateLeft: "clamp",
              extrapolateRight: "clamp",
            }),
            transform: `translate3d(0, ${interpolate(preEnterSpring, [0, 1], [16, 0]).toFixed(2)}px, 0) scale(${(interpolate(preEnterSpring, [0, 1], [0.95, 1]) * anticipateScale).toFixed(4)})`,
          }}
        >
          <div
            style={{
              padding: "32px 40px",
              borderRadius: 24,
              backgroundColor: COLORS.bgSurface,
              border: `1px solid ${COLORS.borderSubtle}`,
              boxShadow: BENTO_CARD_SHADOW,
              fontFamily: FONT_FAMILY.zh,
              fontSize: 56,
              fontWeight: 800,
              lineHeight: 1.32,
              letterSpacing: "0.03em",
              color: COLORS.textPrimary,
            }}
          >
            {fullSentence}
          </div>
        </div>
      );
    }

    const framesSinceSplit = localFrame - splitFrame;
    const centerIndex = (tokens.length - 1) / 2;

    return (
      <div
        style={{
          width: CONTENT_WIDTH,
          display: "flex",
          flexWrap: "wrap",
          justifyContent: "center",
          alignItems: "center",
          gap: 16,
        }}
      >
        {tokens.map((tok, idx) => {
          const itemSpring = spring({
            frame: Math.max(0, framesSinceSplit - idx * 1.1),
            fps,
            config: SPRING_HEAVY,
          });

          const accent =
            tok.color ??
            (tok.highlight
              ? COLORS.accentBlue
              : TOKEN_ACCENT_CYCLE[idx % TOKEN_ACCENT_CYCLE.length]);

          const burstOffsetX = (idx - centerIndex) * 26 * (1 - itemSpring);
          const burstOffsetY = (idx % 2 === 0 ? -24 : 24) * (1 - itemSpring);
          const pillScale = interpolate(itemSpring, [0, 1], [1.14, 1]);

          return (
            <div
              key={`${tok.id}-${idx}`}
              style={{
                display: "inline-flex",
                flexDirection: "column",
                alignItems: "center",
                gap: 8,
                padding: "16px 22px",
                borderRadius: 20,
                backgroundColor: tok.highlight
                  ? COLORS.accentBlueBg
                  : COLORS.bgSurface,
                border: `1.5px solid ${tok.highlight ? accent : COLORS.borderSubtle}`,
                boxShadow: BENTO_CARD_SHADOW,
                transform: `translate3d(${burstOffsetX.toFixed(1)}px, ${burstOffsetY.toFixed(1)}px, 0) scale(${pillScale.toFixed(3)})`,
              }}
            >
              <span
                style={{
                  fontFamily: FONT_FAMILY.zh,
                  fontSize: 40,
                  fontWeight: 800,
                  lineHeight: 1.2,
                  color: tok.highlight ? COLORS.accentBlue : COLORS.textPrimary,
                }}
              >
                {tok.text}
              </span>
              {!tok.hideId ? (
                <span
                  style={{
                    padding: "2px 10px",
                    borderRadius: 8,
                    backgroundColor: COLORS.bgMuted,
                    border: `1px solid ${COLORS.borderSubtle}`,
                    fontFamily: tok.badge ? FONT_FAMILY.zh : FONT_FAMILY.mono,
                    fontSize: 17,
                    fontWeight: 700,
                    fontVariantNumeric: "tabular-nums",
                    color: accent,
                  }}
                >
                  {tok.badge ?? `#${tok.id}`}
                </span>
              ) : null}
            </div>
          );
        })}
      </div>
    );
  };

  return (
    <AbsoluteFill style={{ pointerEvents: "none" }}>
      <MicroSfx
        type="click"
        atFrame={startFrame + splitFrame}
        volume={sfxVolume}
        muted={!soundEnabled}
      />
      {predictions && predictions.length > 0 ? (
        <MicroSfx
          type="pop"
          atFrame={startFrame + predStartFrame}
          volume={sfxVolume * 0.75}
          muted={!soundEnabled}
        />
      ) : null}

      {label ? (
        <div
          style={{
            position: "absolute",
            top: LAYOUT.stageTop + 26,
            left: SAFE_MARGIN_X,
            width: CONTENT_WIDTH,
            display: "flex",
            justifyContent: "center",
            zIndex: 15,
          }}
        >
          <span
            style={{
              padding: "8px 22px",
              borderRadius: 999,
              backgroundColor: COLORS.bgSurface,
              border: `1px solid ${COLORS.borderSubtle}`,
              boxShadow: BENTO_CARD_SHADOW,
              fontFamily: FONT_FAMILY.zh,
              fontSize: 24,
              fontWeight: 800,
              color: COLORS.accentBlue,
            }}
          >
            {label}
          </span>
        </div>
      ) : null}

      <div
        style={{
          position: "absolute",
          left: 0,
          right: 0,
          top: LAYOUT.stageTop + 90,
          height: 510,
        }}
      >
        <Trail
          layers={isMotionBlurActive ? 4 : 0}
          lagInFrames={0.55}
          trailOpacity={0.22}
        >
          <AbsoluteFill
            style={{
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
              paddingLeft: SAFE_MARGIN_X,
              paddingRight: SAFE_MARGIN_X,
              boxSizing: "border-box",
            }}
          >
            {renderTokenStage()}
          </AbsoluteFill>
        </Trail>
      </div>

      {showPredictions && predictions ? (
        <div
          style={{
            position: "absolute",
            left: SAFE_MARGIN_X,
            width: CONTENT_WIDTH,
            top: LAYOUT.stageTop + 620,
            padding: "26px 30px",
            borderRadius: 24,
            backgroundColor: COLORS.bgSurface,
            border: `1px solid ${COLORS.borderSubtle}`,
            boxShadow: BENTO_CARD_SHADOW,
            display: "flex",
            flexDirection: "column",
            gap: 16,
            opacity: interpolate(
              localFrame,
              [predStartFrame, predStartFrame + 6],
              [0, 1],
              { extrapolateLeft: "clamp", extrapolateRight: "clamp" }
            ),
            transform: `translate3d(0, ${interpolate(predContainerSpring, [0, 1], [18, 0]).toFixed(2)}px, 0)`,
          }}
        >
          <div
            style={{
              fontFamily: FONT_FAMILY.mono,
              fontSize: 19,
              fontWeight: 700,
              color: COLORS.textSecondary,
              letterSpacing: "0.03em",
            }}
          >
            {predictionTitle}
          </div>

          {predictions.map((pred, idx) => {
            const barProgress = interpolate(
              localFrame,
              [predStartFrame + 3 + idx * 3, predStartFrame + 18 + idx * 3],
              [0, 1],
              {
                extrapolateLeft: "clamp",
                extrapolateRight: "clamp",
                easing: EASE_OUT_CUBIC,
              }
            );
            const pct = Math.max(0, Math.min(1, pred.probability)) * 100;
            const barColor = pred.selected
              ? COLORS.accentBlue
              : COLORS.textSecondary;

            return (
              <div
                key={`${pred.token}-${idx}`}
                style={{
                  display: "flex",
                  alignItems: "center",
                  gap: 16,
                }}
              >
                <div
                  style={{
                    width: 150,
                    fontFamily: FONT_FAMILY.zh,
                    fontSize: 25,
                    fontWeight: pred.selected ? 800 : 600,
                    color: pred.selected
                      ? COLORS.accentBlue
                      : COLORS.textPrimary,
                    whiteSpace: "nowrap",
                    overflow: "hidden",
                    textOverflow: "ellipsis",
                  }}
                >
                  {pred.token}
                </div>

                <div
                  style={{
                    flex: 1,
                    height: 20,
                    borderRadius: 10,
                    backgroundColor: COLORS.bgMuted,
                    overflow: "hidden",
                  }}
                >
                  <div
                    style={{
                      width: `${(pct * barProgress).toFixed(1)}%`,
                      height: "100%",
                      borderRadius: 10,
                      backgroundColor: barColor,
                    }}
                  />
                </div>

                <div
                  style={{
                    width: pred.valueText ? 116 : 86,
                    textAlign: "right",
                    fontFamily: FONT_FAMILY.mono,
                    fontSize: 22,
                    fontWeight: 800,
                    fontVariantNumeric: "tabular-nums",
                    color: pred.selected
                      ? COLORS.accentBlue
                      : COLORS.textSecondary,
                    whiteSpace: "nowrap",
                  }}
                >
                  {pred.valueText ?? `${(pct * barProgress).toFixed(1)}%`}
                </div>
              </div>
            );
          })}
        </div>
      ) : null}
    </AbsoluteFill>
  );
};
