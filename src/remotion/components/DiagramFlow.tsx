import React from "react";
import {
  AbsoluteFill,
  interpolate,
  spring,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";
import { Lottie } from "@remotion/lottie";
import {
  AlertTriangle,
  CheckCircle2,
  Cpu,
  Database,
  FileCode2,
  Lock,
  ShieldAlert,
  Sparkles,
  Zap,
  type LucideIcon,
} from "lucide-react";
import pulseSparkData from "../assets/pulse-spark.json";
import {
  COLORS,
  CONTENT_WIDTH,
  FONT_FAMILY,
  LAYOUT,
  SAFE_MARGIN_X,
  SPRING_CRISP,
} from "../../theme";
import { AnimatedBeam } from "../../components/AnimatedBeam";
import { SpotlightCard } from "../../components/SpotlightCard";

export type DiagramIconName =
  | "cpu"
  | "shield"
  | "check"
  | "alert"
  | "zap"
  | "code"
  | "database"
  | "sparkles"
  | "lock";

export interface DiagramNodeItem {
  label: string;
  sublabel?: string;
  icon?: DiagramIconName;
  status?: "normal" | "active" | "alert" | "success";
}

export interface DiagramFlowProps {
  /** 流程图标题 */
  title?: string;
  /** 2~4 个关键执行节点 */
  nodes: readonly DiagramNodeItem[];
  /** 是否在当前激活节点渲染 @remotion/lottie 微动效，默认 true */
  showLottie?: boolean;
  /** 底部总结提示 */
  footerNote?: string;
  /** 可选节点激活时间戳（毫秒，优先绑定 tts_alignment 句级时间戳防抢跑） */
  stepTriggersMs?: readonly number[];
  /** 可选词级/句级对齐字幕（未传 stepTriggersMs 时用于自动推导节点切换时机） */
  captions?: readonly unknown[];
  /** 强调色 */
  accentColor?: string;
  /** 当前幕总帧数 */
  durationInFrames?: number;
}

const ICON_MAP: Record<DiagramIconName, LucideIcon> = {
  cpu: Cpu,
  shield: ShieldAlert,
  check: CheckCircle2,
  alert: AlertTriangle,
  zap: Zap,
  code: FileCode2,
  database: Database,
  sparkles: Sparkles,
  lock: Lock,
};

const NODE_STATUS_COLOR = {
  normal: { main: COLORS.accentBlue, bg: COLORS.accentBlueBg, border: COLORS.accentBlueBorder },
  active: { main: "#FFD60A", bg: COLORS.accentYellowBg, border: COLORS.accentYellowBorder },
  alert: { main: "#FF5A36", bg: COLORS.accentRedBg, border: COLORS.accentRedBorder },
  success: { main: COLORS.accentGreen, bg: COLORS.accentGreenBg, border: COLORS.accentGreenBorder },
} as const;

/**
 * DiagramFlow：流程图 + lucide-react 矢量图标 + @remotion/lottie 微动效。
 * 每 1.5s 自动推进激活节点并伴随连线脉冲，严格置于 Zone 2 (22%-75%)。
 */
export const DiagramFlow: React.FC<DiagramFlowProps> = ({
  title = "机制流转链路",
  nodes,
  showLottie = true,
  footerNote,
  stepTriggersMs,
  captions,
  accentColor = COLORS.accentBlue,
  durationInFrames: propDurationInFrames,
}) => {
  const frame = useCurrentFrame();
  const { fps, durationInFrames: ctxDuration } = useVideoConfig();
  const totalFrames = Math.max(45, propDurationInFrames ?? ctxDuration);

  const visibleNodes = (nodes.length > 0
    ? nodes
    : [
        { label: "输入需求", sublabel: "原始提示文本", icon: "sparkles" as const },
        { label: "底层分词", sublabel: "切分为 Token 块", icon: "cpu" as const, status: "active" as const },
        { label: "执行校验", sublabel: "精确计数再输出", icon: "check" as const, status: "success" as const },
      ]
  ).slice(0, 4);

  const cardEnter = spring({
    frame,
    fps,
    config: SPRING_CRISP,
  });

  // 优先绑定 tts_alignment / stepTriggersMs 实际句级时间戳，避免机械均分导致步骤高亮抢跑剧透
  const nodeTriggerFrames: number[] = (() => {
    const n = visibleNodes.length;
    if (Array.isArray(stepTriggersMs) && stepTriggersMs.length >= n) {
      return stepTriggersMs.slice(0, n).map((ms) => Math.max(0, Math.round((Number(ms) / 1000) * fps)));
    }
    if (Array.isArray(captions) && captions.length >= n) {
      const capStarts = captions
        .map((c) => {
          if (!c || typeof c !== "object") return null;
          const obj = c as Record<string, unknown>;
          const ms = obj.startMs ?? obj.start_ms;
          return typeof ms === "number" && Number.isFinite(ms) ? ms : null;
        })
        .filter((v): v is number => v !== null)
        .sort((a, b) => a - b);
      if (capStarts.length >= n) {
        return Array.from({ length: n }, (_, i) => {
          const capIdx = Math.min(
            capStarts.length - 1,
            Math.floor((i * capStarts.length) / n)
          );
          return Math.max(0, Math.round((capStarts[capIdx] / 1000) * fps));
        });
      }
    }
    const fallbackStep = Math.max(24, Math.floor((totalFrames - 10) / n));
    return Array.from({ length: n }, (_, i) => i * fallbackStep);
  })();

  let activeIdx = 0;
  for (let i = 0; i < nodeTriggerFrames.length; i++) {
    if (frame >= nodeTriggerFrames[i]) activeIdx = i;
  }
  const stepFrames = Math.max(24, Math.floor((totalFrames - 10) / visibleNodes.length));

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
          transform: `translate3d(0, ${interpolate(cardEnter, [0, 1], [16, 0]).toFixed(2)}px, 0)`,
        }}
      >
        <SpotlightCard
          accentColor={accentColor}
          secondaryColor="#FFD60A"
          borderRadius={28}
          style={{
            width: "100%",
            padding: "28px 32px",
          }}
        >
          <div
            style={{
              display: "flex",
              flexDirection: "column",
              gap: 18,
            }}
          >
          {/* 顶栏 */}
          <div
            style={{
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
            }}
          >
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
            <span
              style={{
                fontFamily: FONT_FAMILY.mono,
                fontSize: 19,
                fontWeight: 700,
                color: accentColor,
                padding: "5px 14px",
                borderRadius: 999,
                backgroundColor: COLORS.accentBlueBg,
                border: `1px solid ${COLORS.accentBlueBorder}`,
              }}
            >
              STEP {activeIdx + 1} / {visibleNodes.length}
            </span>
          </div>

          {/* 垂直节点流转 */}
          <div
            style={{
              display: "flex",
              flexDirection: "column",
              alignItems: "center",
              gap: 10,
            }}
          >
            {visibleNodes.map((node, idx) => {
              const isCurrent = idx === activeIdx;
              const isPassed = idx < activeIdx;
              const nodeStart = nodeTriggerFrames[idx] ?? idx * stepFrames;
              const nodeSpring = spring({
                frame: Math.max(0, frame - nodeStart),
                fps,
                config: SPRING_CRISP,
              });
              const palette =
                NODE_STATUS_COLOR[node.status ?? (isCurrent ? "active" : isPassed ? "success" : "normal")];
              const IconComp = ICON_MAP[node.icon ?? "cpu"] ?? Cpu;
              const pulseScale = isCurrent
                ? 1 + 0.02 * Math.sin(((frame % 36) / 36) * Math.PI * 2)
                : 1;

              return (
                <React.Fragment key={idx}>
                  <div
                    style={{
                      width: "100%",
                      padding: "20px 24px",
                      borderRadius: 20,
                      backgroundColor: isCurrent
                        ? palette.bg
                        : COLORS.terminalBg,
                      border: isCurrent
                        ? `2px solid ${palette.main}`
                        : `1px solid ${COLORS.borderSubtle}`,
                      boxShadow: isCurrent
                        ? `0 0 24px ${palette.main}33`
                        : "none",
                      display: "flex",
                      alignItems: "center",
                      justifyContent: "space-between",
                      gap: 18,
                      opacity: frame >= nodeStart * 0.5 ? 1 : 0.35,
                      transform: `translate3d(0, ${interpolate(nodeSpring, [0, 1], [10, 0]).toFixed(2)}px, 0) scale(${pulseScale.toFixed(4)})`,
                    }}
                  >
                    <div style={{ display: "flex", alignItems: "center", gap: 18 }}>
                      <div
                        style={{
                          width: 56,
                          height: 56,
                          borderRadius: 16,
                          backgroundColor: palette.bg,
                          border: `1px solid ${palette.border}`,
                          display: "flex",
                          alignItems: "center",
                          justifyContent: "center",
                          flexShrink: 0,
                        }}
                      >
                        <IconComp size={28} color={palette.main} />
                      </div>

                      <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
                        <span
                          style={{
                            fontFamily: FONT_FAMILY.zh,
                            fontSize: 30,
                            fontWeight: 800,
                            color: COLORS.textPrimary,
                          }}
                        >
                          {node.label}
                        </span>
                        {node.sublabel ? (
                          <span
                            style={{
                              fontFamily: FONT_FAMILY.zh,
                              fontSize: 21,
                              fontWeight: 600,
                              color: COLORS.textSecondary,
                            }}
                          >
                            {node.sublabel}
                          </span>
                        ) : null}
                      </div>
                    </div>

                    {/* @remotion/lottie 微动效指示器 */}
                    {showLottie && isCurrent ? (
                      <div style={{ width: 64, height: 64, flexShrink: 0 }}>
                        <Lottie
                          animationData={pulseSparkData}
                          loop
                          style={{ width: 64, height: 64 }}
                        />
                      </div>
                    ) : (
                      <div
                        style={{
                          width: 36,
                          height: 36,
                          borderRadius: "50%",
                          backgroundColor: isPassed ? COLORS.accentGreenBg : "rgba(255,255,255,0.06)",
                          border: `1px solid ${isPassed ? COLORS.accentGreenBorder : COLORS.borderSubtle}`,
                          display: "flex",
                          alignItems: "center",
                          justifyContent: "center",
                        }}
                      >
                        <span
                          style={{
                            fontFamily: FONT_FAMILY.mono,
                            fontSize: 18,
                            fontWeight: 800,
                            color: isPassed ? COLORS.accentGreen : COLORS.textSecondary,
                          }}
                        >
                          {idx + 1}
                        </span>
                      </div>
                    )}
                  </div>

                  {idx < visibleNodes.length - 1 ? (
                    <div
                      style={{
                        display: "flex",
                        alignItems: "center",
                        justifyContent: "center",
                        height: 30,
                      }}
                    >
                      <AnimatedBeam
                        width={64}
                        height={30}
                        active={isCurrent}
                        passed={isPassed}
                        color={accentColor}
                        highlightColor="#FFD60A"
                      />
                    </div>
                  ) : null}
                </React.Fragment>
              );
            })}
          </div>

          {footerNote ? (
            <div
              style={{
                marginTop: 4,
                padding: "12px 18px",
                borderRadius: 14,
                backgroundColor: COLORS.terminalBg,
                border: `1px solid ${COLORS.borderSubtle}`,
                textAlign: "center",
              }}
            >
              <span
                style={{
                  fontFamily: FONT_FAMILY.zh,
                  fontSize: 22,
                  fontWeight: 700,
                  color: COLORS.textSecondary,
                }}
              >
                {footerNote}
              </span>
            </div>
          ) : null}
          </div>
        </SpotlightCard>
      </div>
    </AbsoluteFill>
  );
};
