import React from "react";
import {
  AbsoluteFill,
  Img,
  interpolate,
  spring,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";
import { evolvePath } from "@remotion/paths";
import {
  BENTO_CARD_SHADOW,
  COLORS,
  CONTENT_WIDTH,
  EASE_OUT_CUBIC,
  FONT_FAMILY,
  LAYOUT,
  SAFE_MARGIN_X,
  SPRING_CAMERA,
  SPRING_CRISP,
} from "../theme";
import { MicroSfx } from "./MicroSfx";

export interface DocFocusRect {
  /** 焦点核心行在文档中的 X 位置（0..1 为比例，>1 为 px），默认 0.5 */
  x: number;
  /** 焦点核心行在文档中的 Y 位置（0..1 为比例，>1 为 px），默认 0.48 */
  y: number;
  /** 荧光笔高亮宽度（0..1 为文档宽度比例，>1 为 px），默认 0.62 */
  width?: number;
  /** 荧光笔高亮条高度 (px)，默认 44 */
  height?: number;
}

export interface DocSpotlightProps {
  /** 文档高清截图路径（staticFile 或 URL） */
  src?: string;
  /** 可选自定义文档结构/代码块 JSX（不传 src 时也可独立使用） */
  children?: React.ReactNode;
  /** 文档顶部浏览器栏显示来源名（如 "DeepSeek 官方文档"） */
  sourceLabel?: string;
  /** 焦点核心行坐标配置 */
  focus: DocFocusRect;
  /** 侧上方/下方弹出的极简焦点胶囊文案（不超过 10 字） */
  callout: string;
  /** 焦点胶囊放置方向："top" | "bottom"，默认 "top" */
  calloutPlacement?: "top" | "bottom";
  /** 全景 3D 微倾斜展示时长（秒），默认 0.35 */
  overviewSeconds?: number;
  /** 虚拟摄像机推镜放大倍率，默认 2.4 */
  zoomScale?: number;
  /** 荧光笔高亮色，默认苹果蓝 #2563EB */
  highlightColor?: string;
  /** 文档容器宽度 (px)，默认 CONTENT_WIDTH (940) */
  docWidth?: number;
  /** 文档容器高度 (px)，默认 740 */
  docHeight?: number;
  /** 起始帧偏移，默认 0 */
  startFrame?: number;
  /** 是否开启音效，默认 true */
  soundEnabled?: boolean;
  /** 音效音量，默认 0.45 */
  sfxVolume?: number;
  /** 严格限制胶囊文案不超过 10 字，默认 true */
  enforceMaxCalloutChars?: boolean;
}

const resolveUnit = (val: number, total: number): number => {
  return val <= 1 ? val * total : val;
};

/**
 * 浅色便当盒风 · 文档 3D 特写推镜组件
 */
export const DocSpotlight: React.FC<DocSpotlightProps> = ({
  src,
  children,
  sourceLabel,
  focus,
  callout,
  calloutPlacement = "top",
  overviewSeconds = 0.35,
  zoomScale = 2.4,
  highlightColor = COLORS.accentBlue,
  docWidth = CONTENT_WIDTH,
  docHeight = 740,
  startFrame = 0,
  soundEnabled = true,
  sfxVolume = 0.45,
  enforceMaxCalloutChars = true,
}) => {
  const frame = useCurrentFrame();
  const { fps, width } = useVideoConfig();

  const localFrame = frame - startFrame;
  if (localFrame < 0) {
    return null;
  }

  const overviewFrames = Math.max(1, Math.round(overviewSeconds * fps));
  const swipeStartFrame = overviewFrames + 8;
  const swipeDuration = 16;
  const calloutStartFrame = swipeStartFrame + 9;

  const enterProgress = spring({
    frame: localFrame,
    fps,
    config: SPRING_CRISP,
  });

  const zoomSpring =
    localFrame < overviewFrames
      ? 0
      : spring({
          frame: localFrame - overviewFrames,
          fps,
          config: SPRING_CAMERA,
        });

  const fx = resolveUnit(focus.x, docWidth);
  const fy = resolveUnit(focus.y, docHeight);
  const hlWidth = resolveUnit(focus.width ?? 0.62, docWidth);
  const hlHeight = focus.height ?? 44;

  const currentScale = interpolate(zoomSpring, [0, 1], [0.94, zoomScale]);
  const rotateX = interpolate(zoomSpring, [0, 1], [6, 0]);
  const rotateY = interpolate(zoomSpring, [0, 1], [-5, 0]);

  const docCenterX = docWidth / 2;
  const docCenterY = docHeight / 2;
  const translateX = interpolate(zoomSpring, [0, 1], [0, docCenterX - fx]);
  const translateY = interpolate(zoomSpring, [0, 1], [0, docCenterY - fy]);

  const surroundOpacity = interpolate(zoomSpring, [0, 1], [1, 0.28]);

  const swipeProgress = interpolate(
    localFrame,
    [swipeStartFrame, swipeStartFrame + swipeDuration],
    [0, 1],
    {
      extrapolateLeft: "clamp",
      extrapolateRight: "clamp",
      easing: EASE_OUT_CUBIC,
    }
  );

  const hlStartX = fx - hlWidth / 2;
  const hlEndX = fx + hlWidth / 2;
  const highlightPath = `M ${hlStartX.toFixed(1)} ${fy.toFixed(1)} L ${hlEndX.toFixed(1)} ${fy.toFixed(1)}`;
  const underlinePath = `M ${hlStartX.toFixed(1)} ${(fy + hlHeight * 0.42).toFixed(1)} L ${hlEndX.toFixed(1)} ${(fy + hlHeight * 0.42).toFixed(1)}`;

  const evolvedMain = evolvePath(swipeProgress, highlightPath);
  const evolvedUnderline = evolvePath(swipeProgress, underlinePath);

  const calloutSpring =
    localFrame < calloutStartFrame
      ? 0
      : spring({
          frame: localFrame - calloutStartFrame,
          fps,
          config: SPRING_CRISP,
        });
  const calloutOpacity = interpolate(
    localFrame,
    [calloutStartFrame, calloutStartFrame + 5],
    [0, 1],
    {
      extrapolateLeft: "clamp",
      extrapolateRight: "clamp",
    }
  );
  const calloutYOffset = interpolate(
    calloutSpring,
    [0, 1],
    [calloutPlacement === "top" ? 14 : -14, 0]
  );

  const displayCallout = enforceMaxCalloutChars
    ? Array.from(callout.trim()).slice(0, 10).join("")
    : callout.trim();

  const spotlightRx = Math.max(hlWidth * 0.58, 160);
  const spotlightRy = Math.max(hlHeight * 1.45, 70);
  const maskGradient = `radial-gradient(ellipse ${spotlightRx}px ${spotlightRy}px at ${fx}px ${fy}px, rgba(0,0,0,1) 52%, rgba(0,0,0,0) 100%)`;

  const renderDocumentCard = (extraStyle?: React.CSSProperties) => (
    <div
      style={{
        width: docWidth,
        height: docHeight,
        borderRadius: 24,
        overflow: "hidden",
        backgroundColor: COLORS.bgSurface,
        border: `1px solid ${COLORS.borderSubtle}`,
        boxShadow: BENTO_CARD_SHADOW,
        display: "flex",
        flexDirection: "column",
        ...extraStyle,
      }}
    >
      <div
        style={{
          height: 46,
          padding: "0 18px",
          backgroundColor: COLORS.bgMuted,
          borderBottom: `1px solid ${COLORS.borderSubtle}`,
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          flexShrink: 0,
        }}
      >
        <div style={{ display: "flex", gap: 8 }}>
          <span style={{ width: 10, height: 10, borderRadius: "50%", backgroundColor: COLORS.windowDotMuted }} />
          <span style={{ width: 10, height: 10, borderRadius: "50%", backgroundColor: COLORS.windowDotMuted }} />
          <span style={{ width: 10, height: 10, borderRadius: "50%", backgroundColor: COLORS.windowDotMuted }} />
        </div>
        {sourceLabel ? (
          <div
            style={{
              fontFamily: FONT_FAMILY.zh,
              fontSize: 16,
              fontWeight: 700,
              color: COLORS.textSecondary,
              letterSpacing: "0.02em",
            }}
          >
            {sourceLabel}
          </div>
        ) : null}
        <div style={{ width: 42 }} />
      </div>

      <div
        style={{
          position: "relative",
          flex: 1,
          width: "100%",
          overflow: "hidden",
          backgroundColor: COLORS.bgSurface,
        }}
      >
        {src ? (
          <Img
            src={src}
            style={{
              width: "100%",
              height: "100%",
              objectFit: "cover",
              objectPosition: "center top",
            }}
          />
        ) : (
          <div
            style={{
              width: "100%",
              height: "100%",
              padding: 32,
              boxSizing: "border-box",
            }}
          >
            {children}
          </div>
        )}
      </div>
    </div>
  );

  const stageTopCenterY = LAYOUT.stageTop + Math.round(LAYOUT.stageHeight * 0.48);
  const calloutTop =
    calloutPlacement === "top"
      ? Math.max(LAYOUT.stageTop + 14, stageTopCenterY - Math.round(docHeight / 2) - 42)
      : stageTopCenterY + Math.round(docHeight / 2) + 28;

  return (
    <AbsoluteFill style={{ pointerEvents: "none" }}>
      <MicroSfx
        type="swipe"
        atFrame={startFrame + swipeStartFrame}
        volume={sfxVolume}
        muted={!soundEnabled}
      />
      <MicroSfx
        type="pop"
        atFrame={startFrame + calloutStartFrame}
        volume={sfxVolume * 0.8}
        muted={!soundEnabled}
      />

      <div
        style={{
          position: "absolute",
          left: (width - docWidth) / 2,
          top: stageTopCenterY - docHeight / 2,
          width: docWidth,
          height: docHeight,
          borderRadius: 24,
          overflow: "hidden",
          backgroundColor: COLORS.bgSurface,
          border: `1px solid ${COLORS.borderSubtle}`,
          boxShadow: BENTO_CARD_SHADOW,
          perspective: "1200px",
          opacity: enterProgress,
        }}
      >
        <div
          style={{
            position: "relative",
            width: docWidth,
            height: docHeight,
            transformStyle: "preserve-3d",
            transformOrigin: "center center",
            transform: `rotateX(${rotateX}deg) rotateY(${rotateY}deg) scale(${currentScale}) translate3d(${translateX}px, ${translateY}px, 0)`,
          }}
        >
          {renderDocumentCard({
            opacity: surroundOpacity,
          })}

          <div
            style={{
              position: "absolute",
              inset: 0,
              WebkitMaskImage: maskGradient,
              maskImage: maskGradient,
              opacity: zoomSpring > 0.02 ? 1 : 0,
            }}
          >
            {renderDocumentCard()}
          </div>

          {swipeProgress > 0.001 ? (
            <svg
              width={docWidth}
              height={docHeight}
              viewBox={`0 0 ${docWidth} ${docHeight}`}
              style={{
                position: "absolute",
                inset: 0,
                pointerEvents: "none",
              }}
            >
              <path
                d={highlightPath}
                fill="none"
                stroke={COLORS.markerYellow}
                strokeWidth={hlHeight}
                strokeLinecap="round"
                strokeDasharray={evolvedMain.strokeDasharray}
                strokeDashoffset={evolvedMain.strokeDashoffset}
                opacity={0.32}
              />
              <path
                d={underlinePath}
                fill="none"
                stroke={highlightColor}
                strokeWidth={3.5}
                strokeLinecap="round"
                strokeDasharray={evolvedUnderline.strokeDasharray}
                strokeDashoffset={evolvedUnderline.strokeDashoffset}
                opacity={0.95}
              />
            </svg>
          ) : null}
        </div>
      </div>

      {calloutOpacity > 0.01 && displayCallout ? (
        <div
          style={{
            position: "absolute",
            left: SAFE_MARGIN_X,
            width: CONTENT_WIDTH,
            top: calloutTop,
            display: "flex",
            justifyContent: "center",
            opacity: calloutOpacity,
            transform: `translate3d(0, ${calloutYOffset.toFixed(2)}px, 0) scale(${interpolate(calloutSpring, [0, 1], [0.92, 1]).toFixed(4)})`,
            zIndex: 20,
          }}
        >
          <div
            style={{
              display: "inline-flex",
              alignItems: "center",
              gap: 10,
              padding: "12px 24px",
              borderRadius: 999,
              backgroundColor: COLORS.bgSurface,
              border: `2px solid ${highlightColor}`,
              boxShadow: BENTO_CARD_SHADOW,
            }}
          >
            <span
              style={{
                width: 10,
                height: 10,
                borderRadius: "50%",
                backgroundColor: highlightColor,
                flexShrink: 0,
              }}
            />
            <span
              style={{
                fontFamily: FONT_FAMILY.zh,
                fontSize: 30,
                fontWeight: 800,
                letterSpacing: "0.02em",
                color: COLORS.textPrimary,
                whiteSpace: "nowrap",
              }}
            >
              {displayCallout}
            </span>
          </div>
        </div>
      ) : null}
    </AbsoluteFill>
  );
};
