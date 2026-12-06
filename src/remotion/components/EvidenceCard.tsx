import React, { useMemo, useState } from "react";
import {
  AbsoluteFill,
  Img,
  interpolate,
  spring,
  staticFile,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";
import { AlertCircle, CheckCircle2, FileSearch, Sparkles } from "lucide-react";
import {
  BENTO_CARD_SHADOW,
  COLORS,
  CONTENT_WIDTH,
  EASE_OUT_CUBIC,
  FONT_FAMILY,
  LAYOUT,
  SAFE_MARGIN_X,
  SPRING_CRISP,
  TERMINAL_CARD_SHADOW,
} from "../../theme";
import { SpotlightCard } from "../../components/SpotlightCard";

export interface EvidenceLineItem {
  speaker?: string;
  text: string;
  highlightPhrase?: string;
  isAlert?: boolean;
}

export interface EvidenceFocusBox {
  /** 0..1 归一化坐标 */
  x: number;
  y: number;
  width: number;
  height: number;
}

export interface EvidenceCardProps {
  /** 卡片标题 */
  title: string;
  /** 来源或证据标签 */
  sourceLabel?: string;
  /** 可选本地实拍/产品截图/网页截图路径（public/ 相对路径） */
  imagePath?: string;
  /** 可选聊天记录/文档实证行（无 imagePath 或图文混排时展示） */
  evidenceLines?: readonly (string | EvidenceLineItem)[];
  /** 需要荧光笔划过的关键短语 */
  highlightPhrase?: string;
  /** 焦点红框脉冲区域（归一化 0..1） */
  focusBox?: EvidenceFocusBox;
  /** 底部核验结论胶囊 */
  calloutText?: string;
  /** 强调色 */
  accentColor?: string;
  /** 当前幕总帧数 */
  durationInFrames?: number;
}

const resolveImageSrc = (raw?: string): string | null => {
  if (!raw) return null;
  const t = raw.trim();
  if (!t) return null;
  if (/^(https?:|data:|blob:)/i.test(t)) return t;
  const pubMatch = t.match(/\/public\/(.+)$/);
  const rel = pubMatch ? pubMatch[1] : t.replace(/^public\//, "").replace(/^\/+/, "");
  if (/^\/(?:Users|tmp|var|etc|home|opt)\//.test(t)) return null;
  try {
    return staticFile(rel);
  } catch {
    return null;
  }
};

/**
 * EvidenceCard：实证卡片组件。
 * 支持真实截图 / 聊天记录框 + 动态荧光笔划过动画（SVG stroke-dashoffset）+ 红框脉冲聚焦。
 */
export const EvidenceCard: React.FC<EvidenceCardProps> = ({
  title,
  sourceLabel = "实证记录",
  imagePath,
  evidenceLines = [],
  highlightPhrase,
  focusBox,
  calloutText,
  accentColor = COLORS.accentBlue,
  durationInFrames: propDurationInFrames,
}) => {
  const frame = useCurrentFrame();
  const { fps, durationInFrames: ctxDuration } = useVideoConfig();
  const [imgFailed, setImgFailed] = useState(false);

  const totalFrames = Math.max(45, propDurationInFrames ?? ctxDuration);
  const imgSrc = useMemo(
    () => (imgFailed ? null : resolveImageSrc(imagePath)),
    [imgFailed, imagePath]
  );

  const normalizedLines: EvidenceLineItem[] = useMemo(() => {
    if (evidenceLines.length > 0) {
      return evidenceLines.slice(0, 4).map((item) =>
        typeof item === "string" ? { text: item } : item
      );
    }
    if (!imgSrc) {
      return [
        { speaker: "实测输入", text: "请严格按 300 字输出总结" },
        {
          speaker: "模型输出",
          text: "实际生成 612 字，结尾自称共计 298 字",
          highlightPhrase: highlightPhrase ?? "共计 298 字",
          isAlert: true,
        },
      ];
    }
    return [];
  }, [evidenceLines, imgSrc, highlightPhrase]);

  const cardEnter = spring({
    frame,
    fps,
    config: SPRING_CRISP,
  });

  // Beat 2 (~0.8s): SVG 荧光笔 stroke-dashoffset 扫过
  const highlightStart = Math.min(26, Math.round(totalFrames * 0.22));
  const highlightProgress = interpolate(
    frame,
    [highlightStart, highlightStart + 24],
    [0, 1],
    {
      extrapolateLeft: "clamp",
      extrapolateRight: "clamp",
      easing: EASE_OUT_CUBIC,
    }
  );

  // Beat 3 (~1.5s): 红框脉冲聚焦
  const focusStart = Math.min(48, Math.round(totalFrames * 0.4));
  const focusEnter = spring({
    frame: Math.max(0, frame - focusStart),
    fps,
    config: { damping: 14, stiffness: 200, mass: 0.6 },
  });
  const pulseOsc = 0.5 + 0.5 * Math.sin(((frame - focusStart) / 24) * Math.PI * 2);
  const redBoxScale =
    frame >= focusStart ? 1 + 0.018 * pulseOsc : 0.96;
  const redBoxGlow =
    frame >= focusStart
      ? `0 0 ${Math.round(12 + 14 * pulseOsc)}px rgba(255, 90, 54, ${(0.35 + 0.35 * pulseOsc).toFixed(2)})`
      : "none";

  // Beat 4 (~2.5s): 结论胶囊弹出
  const calloutFrame = Math.min(75, Math.round(totalFrames * 0.62));
  const calloutSpring = spring({
    frame: Math.max(0, frame - calloutFrame),
    fps,
    config: { damping: 14, stiffness: 220, mass: 0.65 },
  });

  const box = focusBox ?? { x: 0.08, y: 0.52, width: 0.84, height: 0.34 };
  const svgStrokeLen = 420;
  const dashOffset = svgStrokeLen * (1 - highlightProgress);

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
          transform: `translate3d(0, ${interpolate(cardEnter, [0, 1], [18, 0]).toFixed(2)}px, 0)`,
        }}
      >
        <SpotlightCard
          accentColor={accentColor}
          secondaryColor="#FFD60A"
          borderRadius={26}
          style={{
            width: "100%",
            padding: 26,
          }}
        >
          <div
            style={{
              display: "flex",
              flexDirection: "column",
              gap: 20,
            }}
          >
          {/* 顶部卡片头 */}
          <div
            style={{
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
            }}
          >
            <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
              <div
                style={{
                  width: 40,
                  height: 40,
                  borderRadius: 12,
                  backgroundColor: COLORS.accentBlueBg,
                  border: `1px solid ${COLORS.accentBlueBorder}`,
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "center",
                }}
              >
                <FileSearch size={22} color={accentColor} />
              </div>
              <span
                style={{
                  fontFamily: FONT_FAMILY.zh,
                  fontSize: 28,
                  fontWeight: 800,
                  color: COLORS.textPrimary,
                }}
              >
                {title}
              </span>
            </div>

            <div
              style={{
                padding: "6px 16px",
                borderRadius: 999,
                backgroundColor: COLORS.terminalBg,
                border: `1px solid ${COLORS.borderSubtle}`,
              }}
            >
              <span
                style={{
                  fontFamily: FONT_FAMILY.zh,
                  fontSize: 19,
                  fontWeight: 700,
                  color: COLORS.textSecondary,
                }}
              >
                {sourceLabel}
              </span>
            </div>
          </div>

          {/* 图片/截图实证区（带红框脉冲 + SVG 荧光笔划过） */}
          {imgSrc ? (
            <div
              style={{
                position: "relative",
                width: "100%",
                height: normalizedLines.length > 0 ? 440 : 620,
                borderRadius: 18,
                overflow: "hidden",
                backgroundColor: COLORS.terminalBg,
                border: `1px solid ${COLORS.terminalBorder}`,
                boxShadow: TERMINAL_CARD_SHADOW,
              }}
            >
              <Img
                src={imgSrc}
                maxRetries={0}
                onError={() => setImgFailed(true)}
                style={{
                  width: "100%",
                  height: "100%",
                  objectFit: "cover",
                  filter: frame >= focusStart ? "brightness(0.84)" : "brightness(0.95)",
                }}
              />
              {/* 脉冲红框聚焦 */}
              <div
                style={{
                  position: "absolute",
                  left: `${(box.x * 100).toFixed(2)}%`,
                  top: `${(box.y * 100).toFixed(2)}%`,
                  width: `${(box.width * 100).toFixed(2)}%`,
                  height: `${(box.height * 100).toFixed(2)}%`,
                  borderRadius: 14,
                  border: "4px solid #FF5A36",
                  backgroundColor: "rgba(255, 90, 54, 0.10)",
                  boxShadow: redBoxGlow,
                  opacity: frame >= focusStart ? interpolate(focusEnter, [0, 1], [0, 1]) : 0,
                  transform: `scale(${redBoxScale.toFixed(4)})`,
                }}
              />
              {/* SVG 动态荧光笔轨迹 */}
              <svg
                width="100%"
                height="100%"
                viewBox="0 0 900 440"
                style={{ position: "absolute", inset: 0, pointerEvents: "none" }}
              >
                <path
                  d={`M ${Math.round(box.x * 900 + 20)} ${Math.round((box.y + box.height * 0.55) * 440)} L ${Math.round((box.x + box.width) * 900 - 20)} ${Math.round((box.y + box.height * 0.55) * 440)}`}
                  fill="none"
                  stroke="rgba(255, 214, 10, 0.55)"
                  strokeWidth={28}
                  strokeLinecap="round"
                  strokeDasharray={svgStrokeLen}
                  strokeDashoffset={dashOffset}
                />
              </svg>
            </div>
          ) : null}

          {/* 聊天记录 / 文档实证列表（带 SVG stroke-dashoffset 荧光笔划过与红框脉冲） */}
          {normalizedLines.length > 0 ? (
            <div
              style={{
                backgroundColor: COLORS.terminalBg,
                borderRadius: 20,
                border: `1px solid ${COLORS.terminalBorder}`,
                padding: 22,
                display: "flex",
                flexDirection: "column",
                gap: 16,
              }}
            >
              {normalizedLines.map((line, idx) => {
                const lineEnter = spring({
                  frame: Math.max(0, frame - idx * 24),
                  fps,
                  config: SPRING_CRISP,
                });
                const phrase = line.highlightPhrase ?? highlightPhrase;
                const hasHighlight = Boolean(phrase && line.text.includes(phrase));
                const isRedAlert = Boolean(line.isAlert);

                return (
                  <div
                    key={idx}
                    style={{
                      position: "relative",
                      padding: "18px 22px",
                      borderRadius: 16,
                      backgroundColor: isRedAlert
                        ? "rgba(255, 90, 54, 0.10)"
                        : "rgba(255, 255, 255, 0.04)",
                      border: isRedAlert && frame >= focusStart
                        ? "2px solid #FF5A36"
                        : `1px solid ${COLORS.borderSubtle}`,
                      boxShadow: isRedAlert ? redBoxGlow : "none",
                      opacity: frame >= idx * 24 ? 1 : 0.25,
                      transform: `translate3d(0, ${interpolate(lineEnter, [0, 1], [12, 0]).toFixed(2)}px, 0) scale(${(isRedAlert ? redBoxScale : 1).toFixed(4)})`,
                      display: "flex",
                      flexDirection: "column",
                      gap: 8,
                    }}
                  >
                    {line.speaker ? (
                      <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                        {isRedAlert ? (
                          <AlertCircle size={18} color="#FF5A36" />
                        ) : (
                          <CheckCircle2 size={18} color={COLORS.accentGreen} />
                        )}
                        <span
                          style={{
                            fontFamily: FONT_FAMILY.zh,
                            fontSize: 19,
                            fontWeight: 700,
                            color: isRedAlert ? "#FF5A36" : COLORS.textSecondary,
                          }}
                        >
                          {line.speaker}
                        </span>
                      </div>
                    ) : null}

                    <div
                      style={{
                        position: "relative",
                        fontFamily: FONT_FAMILY.zh,
                        fontSize: 30,
                        fontWeight: 700,
                        lineHeight: 1.42,
                        color: COLORS.textPrimary,
                      }}
                    >
                      {hasHighlight && phrase ? (
                        <>
                          {line.text.split(phrase)[0]}
                          <span
                            style={{
                              position: "relative",
                              display: "inline-block",
                              padding: "0 6px",
                              color: "#FFFFFF",
                              zIndex: 1,
                            }}
                          >
                            {/* SVG 荧光笔划过背景 */}
                            <svg
                              width="100%"
                              height="100%"
                              viewBox="0 0 300 44"
                              preserveAspectRatio="none"
                              style={{
                                position: "absolute",
                                inset: 0,
                                zIndex: -1,
                                pointerEvents: "none",
                              }}
                            >
                              <path
                                d="M 4 24 L 296 22"
                                fill="none"
                                stroke={isRedAlert ? "rgba(255, 90, 54, 0.72)" : "rgba(255, 214, 10, 0.42)"}
                                strokeWidth={36}
                                strokeLinecap="round"
                                strokeDasharray={320}
                                strokeDashoffset={320 * (1 - highlightProgress)}
                              />
                            </svg>
                            {phrase}
                          </span>
                          {line.text.split(phrase).slice(1).join(phrase)}
                        </>
                      ) : (
                        line.text
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          ) : null}
          </div>
        </SpotlightCard>

        {/* 底部结论高亮胶囊 */}
        {calloutText ? (
          <div
            style={{
              alignSelf: "center",
              display: "inline-flex",
              alignItems: "center",
              gap: 10,
              padding: "12px 26px",
              borderRadius: 999,
              backgroundColor: "rgba(255, 214, 10, 0.16)",
              border: "1px solid rgba(255, 214, 10, 0.5)",
              boxShadow: BENTO_CARD_SHADOW,
              opacity: frame >= calloutFrame ? 1 : 0,
              transform: `scale(${interpolate(calloutSpring, [0, 1], [0.88, 1]).toFixed(4)})`,
            }}
          >
            <Sparkles size={22} color="#FFD60A" />
            <span
              style={{
                fontFamily: FONT_FAMILY.zh,
                fontSize: 25,
                fontWeight: 800,
                color: "#FFD60A",
              }}
            >
              {calloutText}
            </span>
          </div>
        ) : null}
      </div>
    </AbsoluteFill>
  );
};
