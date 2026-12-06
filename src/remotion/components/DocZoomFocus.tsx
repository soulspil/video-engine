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
import { evolvePath } from "@remotion/paths";
import {
  BENTO_CARD_SHADOW,
  COLORS,
  CONTENT_WIDTH,
  EASE_OUT_CUBIC,
  FONT_FAMILY,
  HIGHLIGHT_FREEZE_FRAMES,
  LAYOUT,
  SAFE_MARGIN_X,
  SPRING_CAMERA,
  SPRING_CRISP,
  TERMINAL_CARD_SHADOW,
} from "../../theme";
import { MicroSfx } from "../../components/MicroSfx";
import {
  MacTerminalCard,
  type TerminalLogLine,
} from "../../components/MacTerminalCard";

export interface DocFocusBox {
  /** 焦点 X 坐标（0..1 为比例，>1 为 px），默认 0.54；若传入 w 且未传 width，则视为矩形左上角 X */
  x: number;
  /** 焦点 Y 坐标（0..1 为比例，>1 为 px），默认 0.48；若传入 h 且未传 height，则视为矩形左上角 Y */
  y: number;
  /** 高亮条宽度（0..1 为比例，>1 为 px），默认 0.68 */
  width?: number;
  /** 高亮条高度 (px)，默认 48 */
  height?: number;
  /** 兼容矩形框 [x, y, w, h] 写法 */
  w?: number;
  h?: number;
}

export interface DocAsset {
  required?: boolean;
  type?: string;
  path?: string;
  focusTarget?: string;
}

export interface DocHighlightStep {
  row: number | string;
  startRatio?: number;
  startFrame?: number;
  tone?: "red" | "blue";
}

export interface DocZoomFocusProps {
  /** 推镜放大倍率，默认 2.4 */
  zoomScale?: number;
  /** 荧光笔划重点后弹出的极简焦点胶囊文案 */
  calloutLabel: string;
  /** 荧光笔高亮色，默认荧光黄 #FEF08A（或苹果蓝） */
  highlightColor?: string;
  /** 焦点区域坐标 */
  focusBox?: DocFocusBox;
  /** 可选文档图片或代码焦点素材配置 */
  asset?: DocAsset;
  /** 高密度日志/参数行列表（支持触发局部高光定格） */
  rows?: readonly (string | TerminalLogLine)[];
  /** 兼容字段：终端日志行列表 */
  logLines?: readonly (string | TerminalLogLine)[];
  /** 需要局部高光定格的关键行（0-based 下标或匹配关键词） */
  highlightRow?: number | string;
  /** 多行依次高亮序列（按口播推进逐行切换高亮，避免单行抢跑） */
  highlightSequence?: readonly DocHighlightStep[];
  /** 局部高光定格起始帧（默认自动对齐推镜后约 45% 幕长） */
  highlightStartFrame?: number;
  /** 局部高光定格持续帧数（15~18 帧 ≈ 0.5~0.6s，默认 16 帧） */
  highlightDurationFrames?: number;
  /** 高光边框色调："red" | "blue"，默认 "blue"（code/terminal 默认 "red"） */
  highlightTone?: "red" | "blue";
  /** 可选子样式："optical-lab"（上方原理图解+下方精简要点，区分普通清单）| "checklist" */
  subVariant?: "optical-lab" | "checklist";
  /** 当前幕总帧数 */
  durationInFrames?: number;
  /** 音效时间戳数组 */
  sfxTriggersMs?: readonly { sound?: string; atMs: number }[];
  /** 可选词级字幕元信息 */
  captions?: readonly unknown[];
  /** 可选口播原文 */
  narration?: string;
  /** 是否开启组件内独立音效，默认 false */
  soundEnabled?: boolean;
}

const resolveUnit = (val: number, total: number): number => {
  return val <= 1 ? val * total : val;
};

const resolveAssetImageSrc = (rawPath?: string): string | null => {
  if (!rawPath) {
    return null;
  }
  const trimmed = rawPath.trim();
  if (!trimmed) {
    return null;
  }
  if (/^(https?:|data:|blob:)/i.test(trimmed)) {
    return trimmed;
  }
  const publicMatch = trimmed.match(/\/public\/(.+)$/);
  if (publicMatch && publicMatch[1]) {
    try {
      return staticFile(publicMatch[1]);
    } catch {
      return null;
    }
  }
  if (trimmed.startsWith("public/")) {
    try {
      return staticFile(trimmed.slice("public/".length));
    } catch {
      return null;
    }
  }
  if (/^\/(?:Users|tmp|var|etc|home|opt)\//.test(trimmed)) {
    return null;
  }
  try {
    return staticFile(trimmed.replace(/^\/+/, ""));
  } catch {
    return null;
  }
};

/**
 * 浅色 Bento 高密度参数表视图（用于无外部截图且需要局部高光定格的文档/参数对比场景）
 */
const LightBentoTableCard: React.FC<{
  title: string;
  rows: readonly (string | TerminalLogLine)[];
  highlightRow: number | string;
  highlightStartFrame: number;
  highlightDurationFrames: number;
  highlightTone: "red" | "blue";
  width: number;
  height: number;
  assetIconSrc?: string | null;
}> = ({
  title,
  rows,
  highlightRow,
  highlightStartFrame,
  highlightDurationFrames,
  highlightTone,
  width,
  height,
  assetIconSrc,
}) => {
  const frame = useCurrentFrame();
  const normalized = rows.map((r) =>
    typeof r === "string" ? { text: r, tone: "normal" as const } : r
  );
  const targetIdx =
    typeof highlightRow === "number"
      ? highlightRow
      : normalized.findIndex((r) =>
          r.text.toLowerCase().includes(String(highlightRow).trim().toLowerCase())
        );

  const hasHighlight = targetIdx >= 0 && targetIdx < normalized.length;
  const freezeEnd = highlightStartFrame + Math.max(12, highlightDurationFrames);

  let freezeProgress = 0;
  if (hasHighlight && frame >= highlightStartFrame - 4 && frame <= freezeEnd + 6) {
    if (frame < highlightStartFrame) {
      freezeProgress = interpolate(
        frame,
        [highlightStartFrame - 4, highlightStartFrame],
        [0, 1],
        { extrapolateLeft: "clamp", extrapolateRight: "clamp" }
      );
    } else if (frame <= freezeEnd) {
      freezeProgress = 1;
    } else {
      freezeProgress = interpolate(
        frame,
        [freezeEnd, freezeEnd + 6],
        [1, 0],
        { extrapolateLeft: "clamp", extrapolateRight: "clamp" }
      );
    }
  }

  const hlBorder =
    highlightTone === "red" ? COLORS.accentRed : COLORS.accentBlue;
  const hlBg =
    highlightTone === "red" ? COLORS.accentRedBg : COLORS.accentBlueBg;

  return (
    <div
      style={{
        width,
        height,
        borderRadius: 24,
        backgroundColor: COLORS.bgSurface,
        border: `1px solid ${COLORS.borderSubtle}`,
        boxShadow: BENTO_CARD_SHADOW,
        overflow: "hidden",
        display: "flex",
        flexDirection: "column",
      }}
    >
      <div
        style={{
          height: 54,
          padding: "0 26px",
          backgroundColor: COLORS.bgPrimary,
          borderBottom: `1px solid ${COLORS.borderSubtle}`,
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          flexShrink: 0,
        }}
      >
        <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
          <span
            style={{
              width: 10,
              height: 10,
              borderRadius: "50%",
              backgroundColor: hlBorder,
            }}
          />
          <span
            style={{
              fontFamily: FONT_FAMILY.zh,
              fontSize: 22,
              fontWeight: 800,
              color: COLORS.textPrimary,
            }}
          >
            {title}
          </span>
        </div>
        <div className="flex items-center gap-3">
          {assetIconSrc ? (
            <Img
              src={assetIconSrc}
              style={{
                width: 30,
                height: 30,
                objectFit: "contain",
              }}
            />
          ) : null}
          <span
            style={{
              fontFamily: FONT_FAMILY.mono,
              fontSize: 15,
              fontWeight: 700,
              color: COLORS.textSecondary,
            }}
          >
            {assetIconSrc ? "ACTION CHECKLIST" : "SPEC TABLE"}
          </span>
        </div>
      </div>

      <div
        className="flex flex-1 flex-col px-8 py-6"
        style={{
          justifyContent: normalized.length <= 4 ? "space-between" : "center",
          gap: normalized.length <= 4 ? 18 : 14,
        }}
      >
        {normalized.map((row, idx) => {
          const isTarget = idx === targetIdx;
          const rowOpacity =
            hasHighlight && !isTarget
              ? interpolate(freezeProgress, [0, 1], [1, 0.34])
              : 1;
          const rowScale = isTarget
            ? interpolate(freezeProgress, [0, 1], [1, 1.04])
            : 1;
          const isActive = isTarget && freezeProgress > 0.02;

          return (
            <div
              key={`spec-row-${idx}`}
              className="flex items-center justify-between gap-4 rounded-2xl px-6"
              style={{
                flex: normalized.length <= 4 ? 1 : undefined,
                paddingTop: normalized.length <= 4 ? 18 : 16,
                paddingBottom: normalized.length <= 4 ? 18 : 16,
                opacity: rowOpacity,
                transform: `scale(${rowScale.toFixed(4)})`,
                transformOrigin: "center center",
                backgroundColor: isActive ? hlBg : COLORS.bgPrimary,
                border: isActive
                  ? `2px solid ${hlBorder}`
                  : `1px solid ${COLORS.borderSubtle}`,
              }}
            >
              <div className="flex items-center gap-4">
                <span
                  style={{
                    fontFamily: FONT_FAMILY.mono,
                    fontSize: normalized.length <= 4 ? 22 : 18,
                    fontWeight: 800,
                    color: isActive ? hlBorder : COLORS.textSecondary,
                    minWidth: 36,
                  }}
                >
                  {row.prefix ?? String(idx + 1).padStart(2, "0")}
                </span>
                <span
                  style={{
                    fontFamily: FONT_FAMILY.zh,
                    fontSize: normalized.length <= 4 ? 29 : 26,
                    fontWeight: isActive ? 800 : 600,
                    color: COLORS.textPrimary,
                  }}
                >
                  {row.text}
                </span>
              </div>
              {isActive ? (
                <span
                  style={{
                    padding: "4px 14px",
                    borderRadius: 999,
                    backgroundColor: "rgba(59, 130, 246, 0.2)",
                    border: `1px solid ${hlBorder}`,
                    fontFamily: FONT_FAMILY.zh,
                    fontSize: 18,
                    fontWeight: 800,
                    color: "#93C5FD",
                    whiteSpace: "nowrap",
                  }}
                >
                  当前重点
                </span>
              ) : null}
            </div>
          );
        })}
      </div>
    </div>
  );
};

/**
 * 遥控器自测 + 玻璃镜片反光原理双区实验卡片（区分纯文字清单，消除上下大块留白）
 */
const RemoteOpticalLabCard: React.FC<{
  title: string;
  rows: readonly (string | TerminalLogLine)[];
  activeRowIdx: number;
  width: number;
  height: number;
  totalFrames: number;
  assetIconSrc?: string | null;
}> = ({
  title,
  rows,
  activeRowIdx,
  width,
  height,
  totalFrames,
  assetIconSrc,
}) => {
  const frame = useCurrentFrame();
  const normalized = rows.map((r) =>
    typeof r === "string" ? { text: r } : r
  );
  const isGlintPhase = activeRowIdx >= 2;
  const waveCycle = (frame % 36) / 36;
  const irDotX = interpolate(waveCycle, [0, 1], [150, 248]);
  const glintPulse = 1 + Math.sin(frame * 0.35) * 0.14;
  const scanProg = interpolate(
    frame,
    [Math.round(totalFrames * 0.45), Math.round(totalFrames * 0.85)],
    [0, 1],
    { extrapolateLeft: "clamp", extrapolateRight: "clamp" }
  );

  return (
    <div
      style={{
        width,
        height,
        borderRadius: 24,
        backgroundColor: COLORS.bgSurface,
        border: `1px solid ${COLORS.borderSubtle}`,
        boxShadow: BENTO_CARD_SHADOW,
        overflow: "hidden",
        display: "flex",
        flexDirection: "column",
      }}
    >
      {/* 顶栏 */}
      <div
        style={{
          height: 52,
          padding: "0 26px",
          backgroundColor: COLORS.bgPrimary,
          borderBottom: `1px solid ${COLORS.borderSubtle}`,
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          flexShrink: 0,
        }}
      >
        <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
          <span
            style={{
              width: 10,
              height: 10,
              borderRadius: "50%",
              backgroundColor: COLORS.accentBlue,
            }}
          />
          <span
            style={{
              fontFamily: FONT_FAMILY.zh,
              fontSize: 22,
              fontWeight: 800,
              color: COLORS.textPrimary,
            }}
          >
            {title}
          </span>
        </div>
        <div className="flex items-center gap-2.5">
          {assetIconSrc ? (
            <Img
              src={assetIconSrc}
              style={{ width: 28, height: 28, objectFit: "contain" }}
            />
          ) : null}
          <span
            style={{
              fontFamily: FONT_FAMILY.mono,
              fontSize: 15,
              fontWeight: 700,
              color: "#38BDF8",
            }}
          >
            OPTICAL LAB
          </span>
        </div>
      </div>

      {/* 上半区：双实验对比图解 */}
      <div
        style={{
          display: "flex",
          gap: 18,
          padding: "20px 26px 14px",
          height: 318,
          boxSizing: "border-box",
          flexShrink: 0,
        }}
      >
        {/* 左图：遥控器对主摄自测 */}
        <div
          style={{
            flex: 1,
            borderRadius: 18,
            backgroundColor: COLORS.terminalBg,
            border: `2px solid ${!isGlintPhase ? "#38BDF8" : COLORS.borderSubtle}`,
            opacity: !isGlintPhase ? 1 : 0.55,
            padding: "14px 16px",
            display: "flex",
            flexDirection: "column",
            justifyContent: "space-between",
          }}
        >
          <div
            style={{
              display: "flex",
              justifyContent: "space-between",
              alignItems: "center",
            }}
          >
            <span
              style={{
                fontFamily: FONT_FAMILY.zh,
                fontSize: 19,
                fontWeight: 800,
                color: !isGlintPhase ? "#38BDF8" : COLORS.textSecondary,
              }}
            >
              实验 1 · 遥控器测主摄
            </span>
            <span
              style={{
                padding: "2px 10px",
                borderRadius: 999,
                backgroundColor: "rgba(248, 113, 113, 0.16)",
                fontFamily: FONT_FAMILY.zh,
                fontSize: 15,
                fontWeight: 800,
                color: COLORS.accentRed,
              }}
            >
              多拍不出光
            </span>
          </div>
          <svg viewBox="0 0 380 175" width="100%" height="175">
            {/* 遥控器主体 */}
            <rect
              x="24"
              y="52"
              width="108"
              height="68"
              rx="14"
              fill="#1E293B"
              stroke="#64748B"
              strokeWidth="2"
            />
            <circle cx="54" cy="86" r="10" fill="#EF4444" />
            <rect x="76" y="72" width="38" height="10" rx="5" fill="#475569" />
            <rect x="76" y="90" width="38" height="10" rx="5" fill="#475569" />
            <circle cx="136" cy="86" r="7" fill="#F87171" />
            <text
              x="78"
              y="146"
              textAnchor="middle"
              fill="#CBD5E1"
              fontSize="16"
              fontWeight="700"
              fontFamily={FONT_FAMILY.zh}
            >
              电视遥控器
            </text>

            {/* 红外线发射点 */}
            <line
              x1="146"
              y1="86"
              x2="246"
              y2="86"
              stroke="#F87171"
              strokeWidth="3.5"
              strokeDasharray="8 6"
            />
            <circle cx={irDotX} cy="86" r="6" fill="#FCA5A5" />

            {/* 手机主摄与黑屏 */}
            <rect
              x="256"
              y="38"
              width="102"
              height="96"
              rx="14"
              fill="#090D14"
              stroke="#38BDF8"
              strokeWidth="2"
            />
            <line
              x1="252"
              y1="44"
              x2="252"
              y2="128"
              stroke="#F59E0B"
              strokeWidth="4"
            />
            <text
              x="307"
              y="82"
              textAnchor="middle"
              fill="#94A3B8"
              fontSize="16"
              fontWeight="800"
              fontFamily={FONT_FAMILY.zh}
            >
              屏显一片黑
            </text>
            <text
              x="307"
              y="108"
              textAnchor="middle"
              fill="#F87171"
              fontSize="14"
              fontWeight="700"
              fontFamily={FONT_FAMILY.zh}
            >
              红外被滤除
            </text>
          </svg>
        </div>

        {/* 右图：不管通没通电，玻璃镜片必反光 */}
        <div
          style={{
            flex: 1,
            borderRadius: 18,
            backgroundColor: COLORS.terminalBg,
            border: `2px solid ${isGlintPhase ? COLORS.accentYellow : COLORS.borderSubtle}`,
            opacity: isGlintPhase ? 1 : 0.62,
            padding: "14px 16px",
            display: "flex",
            flexDirection: "column",
            justifyContent: "space-between",
          }}
        >
          <div
            style={{
              display: "flex",
              justifyContent: "space-between",
              alignItems: "center",
            }}
          >
            <span
              style={{
                fontFamily: FONT_FAMILY.zh,
                fontSize: 19,
                fontWeight: 800,
                color: isGlintPhase ? COLORS.accentYellow : COLORS.textSecondary,
              }}
            >
              实验 2 · 玻璃镜片反光
            </span>
            <span
              style={{
                padding: "2px 10px",
                borderRadius: 999,
                backgroundColor: "rgba(52, 211, 153, 0.16)",
                fontFamily: FONT_FAMILY.zh,
                fontSize: 15,
                fontWeight: 800,
                color: COLORS.accentGreen,
              }}
            >
              通断电都有效
            </span>
          </div>
          <svg viewBox="0 0 380 175" width="100%" height="175">
            {/* 断电黑盒镜头 */}
            <rect
              x="248"
              y="40"
              width="104"
              height="92"
              rx="14"
              fill="#1E293B"
              stroke="#64748B"
              strokeWidth="2"
            />
            <circle
              cx="296"
              cy="86"
              r="24"
              fill="#090D16"
              stroke="#38BDF8"
              strokeWidth="2.5"
            />
            <path
              d="M 284 74 Q 302 86 284 98"
              fill="none"
              stroke="#BAE6FD"
              strokeWidth="3"
            />
            <text
              x="300"
              y="152"
              textAnchor="middle"
              fill="#CBD5E1"
              fontSize="16"
              fontWeight="700"
              fontFamily={FONT_FAMILY.zh}
            >
              曲面玻璃镜片
            </text>

            {/* 照射光束与反光亮点 */}
            <line
              x1="44"
              y1="86"
              x2="288"
              y2="86"
              stroke="#38BDF8"
              strokeWidth="3.5"
              strokeDasharray="10 6"
            />
            <line
              x1="288"
              y1="86"
              x2={interpolate(scanProg, [0, 1], [288, 60])}
              y2={interpolate(scanProg, [0, 1], [86, 62])}
              stroke="#FACC15"
              strokeWidth="4"
            />
            <g
              transform={`translate(288, 86) scale(${(isGlintPhase ? glintPulse : 0.8).toFixed(3)})`}
            >
              <path
                d="M -22 0 L -4 -4 L 0 -22 L 4 -4 L 22 0 L 4 4 L 0 22 L -4 4 Z"
                fill="#FEF08A"
              />
              <circle cx="0" cy="0" r="6" fill="#FFFFFF" />
            </g>
            <rect
              x="34"
              y="112"
              width="164"
              height="30"
              rx="15"
              fill="rgba(250, 204, 21, 0.16)"
              stroke="#FACC15"
              strokeWidth="1.2"
            />
            <text
              x="116"
              y="133"
              textAnchor="middle"
              fill="#FEF08A"
              fontSize="15"
              fontWeight="800"
              fontFamily={FONT_FAMILY.zh}
            >
              必闪出反光亮点
            </text>
          </svg>
        </div>
      </div>

      {/* 下半区：4条随口播同步高亮的精简结论 */}
      <div
        style={{
          flex: 1,
          padding: "6px 26px 22px",
          display: "flex",
          flexDirection: "column",
          justifyContent: "space-between",
          gap: 10,
        }}
      >
        {normalized.map((row, idx) => {
          const isActive = idx === activeRowIdx;
          return (
            <div
              key={idx}
              style={{
                flex: 1,
                borderRadius: 14,
                padding: "0 20px",
                display: "flex",
                alignItems: "center",
                justifyContent: "space-between",
                backgroundColor: isActive
                  ? "rgba(59, 130, 246, 0.18)"
                  : COLORS.bgPrimary,
                border: isActive
                  ? `2px solid ${COLORS.accentBlue}`
                  : `1px solid ${COLORS.borderSubtle}`,
                opacity: isActive ? 1 : 0.52,
              }}
            >
              <div className="flex items-center gap-3.5">
                <span
                  style={{
                    fontFamily: FONT_FAMILY.mono,
                    fontSize: 19,
                    fontWeight: 800,
                    color: isActive ? "#60A5FA" : COLORS.textSecondary,
                  }}
                >
                  {String(idx + 1).padStart(2, "0")}
                </span>
                <span
                  style={{
                    fontFamily: FONT_FAMILY.zh,
                    fontSize: 25,
                    fontWeight: isActive ? 800 : 600,
                    color: COLORS.textPrimary,
                  }}
                >
                  {row.text}
                </span>
              </div>
              {isActive ? (
                <span
                  style={{
                    fontFamily: FONT_FAMILY.mono,
                    fontSize: 15,
                    fontWeight: 800,
                    color: "#93C5FD",
                  }}
                >
                  ACTIVE
                </span>
              ) : null}
            </div>
          );
        })}
      </div>
    </div>
  );
};

const SyntheticLightDoc: React.FC<{
  docWidth: number;
  docHeight: number;
  fx: number;
  fy: number;
  hlWidth: number;
  focusTarget: string;
  assetType?: string;
  highlightColor: string;
  freezeProgress?: number;
}> = ({
  docWidth,
  docHeight,
  fx,
  fy,
  hlWidth,
  focusTarget,
  assetType,
  highlightColor,
  freezeProgress = 0,
}) => {
  const isCode = assetType === "code" || assetType === "terminal";
  const bgRowOpacity = interpolate(freezeProgress, [0, 1], [0.85, 0.25]);
  const targetScale = interpolate(freezeProgress, [0, 1], [1, 1.08]);

  return (
    <div
      style={{
        position: "relative",
        width: docWidth,
        height: docHeight,
        backgroundColor: isCode ? COLORS.terminalBg : COLORS.bgSurface,
        padding: "30px 36px",
        boxSizing: "border-box",
        overflow: "hidden",
      }}
    >
      {/* 左侧辅助目录骨架 */}
      <div
        style={{
          position: "absolute",
          left: 28,
          top: 28,
          bottom: 28,
          width: 148,
          borderRight: `1px solid ${isCode ? COLORS.terminalBorder : COLORS.borderSubtle}`,
          paddingRight: 20,
          display: "flex",
          flexDirection: "column",
          gap: 14,
          opacity: bgRowOpacity * 0.65,
        }}
      >
        <div
          style={{
            height: 14,
            width: "72%",
            borderRadius: 4,
            backgroundColor: COLORS.accentBlueBorder,
          }}
        />
        {[88, 64, 92, 76, 58, 82].map((w, idx) => (
          <div
            key={idx}
            style={{
              height: 10,
              width: `${w}%`,
              borderRadius: 4,
              backgroundColor: isCode
                ? COLORS.terminalRowBg
                : COLORS.progressTrackBg,
            }}
          />
        ))}
      </div>

      {/* 主文档区背景占位行 */}
      <div
        style={{
          marginLeft: 178,
          display: "flex",
          flexDirection: "column",
          gap: 20,
          opacity: bgRowOpacity,
        }}
      >
        <div
          style={{
            display: "inline-flex",
            alignItems: "center",
            gap: 10,
            marginBottom: 8,
          }}
        >
          <span
            style={{
              padding: "4px 10px",
              borderRadius: 6,
              backgroundColor: COLORS.accentBlueBg,
              fontFamily: FONT_FAMILY.mono,
              fontSize: 13,
              fontWeight: 700,
              color: COLORS.accentBlue,
            }}
          >
            {isCode ? "RUNTIME SPEC" : "CORE DOCUMENTATION"}
          </span>
          <div
            style={{
              height: 10,
              width: 180,
              borderRadius: 4,
              backgroundColor: isCode
                ? COLORS.terminalRowBg
                : COLORS.progressTrackBg,
            }}
          />
        </div>

        {[0.72, 0.88, 0.62, 0.9, 0.78, 0.66, 0.84, 0.7, 0.82].map((w, i) => (
          <div
            key={i}
            style={{
              height: 16,
              width: `${Math.round(w * 100)}%`,
              borderRadius: 6,
              backgroundColor: isCode
                ? i % 3 === 0
                  ? COLORS.progressTrackBg
                  : COLORS.terminalRowBg
                : i % 3 === 0
                  ? COLORS.progressDotInactive
                  : COLORS.bgMuted,
              marginTop: i === 3 ? 96 : 0,
            }}
          />
        ))}
      </div>

      {/* 焦点核心行：支持局部高光定格放大 1.08x + 边框高亮 */}
      <div
        style={{
          position: "absolute",
          left: Math.max(24, fx - hlWidth / 2 - 20),
          top: fy - 34,
          width: Math.min(docWidth - 48, hlWidth + 40),
          height: 68,
          borderRadius: 14,
          backgroundColor: isCode
            ? COLORS.terminalHeaderBg
            : COLORS.accentBlueBg,
          border: `2px solid ${freezeProgress > 0.1 ? COLORS.accentBlue : highlightColor}`,
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          padding: "0 20px",
          boxSizing: "border-box",
          boxShadow: BENTO_CARD_SHADOW,
          transform: `scale(${targetScale.toFixed(4)})`,
          transformOrigin: "center center",
        }}
      >
        <span
          style={{
            fontFamily: isCode ? FONT_FAMILY.mono : FONT_FAMILY.zh,
            fontSize: focusTarget.length > 18 ? 22 : 26,
            fontWeight: 800,
            letterSpacing: "0.01em",
            color: isCode ? COLORS.terminalText : COLORS.textPrimary,
            whiteSpace: "nowrap",
            overflow: "hidden",
            textOverflow: "ellipsis",
          }}
        >
          {focusTarget}
        </span>
      </div>
    </div>
  );
};

/**
 * 柔光深灰暗调风 · 文档推镜与高密度局部定格模板：
 * - 普通文档/网页采用柔光深灰 Bento Card (#262A34)；code/terminal 类型采用 macOS 深色悬浮窗（#13161C + 红黄绿三色圆点）；
 * - 支持 rows/logLines + highlightRow 触发 15~18 帧（0.5~0.6s）局部高光定格：
 *   非重点区域 opacity 压低至 0.25，目标行 scale(1.08) + 红/蓝高亮边框，定格结束后恢复。
 */
export const DocZoomFocus: React.FC<DocZoomFocusProps> = ({
  zoomScale = 2.4,
  calloutLabel,
  highlightColor = COLORS.accentBlue,
  focusBox,
  asset,
  rows,
  logLines,
  highlightRow,
  highlightSequence,
  highlightStartFrame,
  highlightDurationFrames = HIGHLIGHT_FREEZE_FRAMES,
  highlightTone,
  subVariant,
  durationInFrames: propDurationInFrames,
  soundEnabled = false,
}) => {
  const frame = useCurrentFrame();
  const { fps, durationInFrames: ctxDuration } = useVideoConfig();
  const [imgFailed, setImgFailed] = useState(false);

  const totalFrames = Math.max(60, propDurationInFrames ?? ctxDuration);
  const docWidth = CONTENT_WIDTH;
  const docHeight = 760;

  const isCodeOrTerminal =
    asset?.type === "code" || asset?.type === "terminal";
  const structuredRows = logLines ?? rows;
  const hasStructuredRows = Boolean(structuredRows && structuredRows.length > 0);
  const defaultFreezeStart =
    highlightStartFrame ?? Math.max(18, Math.round(totalFrames * 0.44));
  const defaultTone: "red" | "blue" =
    highlightTone ?? (isCodeOrTerminal ? "red" : "blue");

  let activeHighlightRow = highlightRow;
  let resolvedFreezeStart = defaultFreezeStart;
  let resolvedTone: "red" | "blue" = defaultTone;
  if (highlightSequence && highlightSequence.length > 0) {
    let chosenIdx = 0;
    let chosenStart = 0;
    for (let i = 0; i < highlightSequence.length; i++) {
      const step = highlightSequence[i];
      const stepStart =
        step.startFrame ??
        Math.round(
          (step.startRatio ?? (i === 0 ? 0.06 : i / highlightSequence.length)) *
            totalFrames
        );
      if (frame >= stepStart) {
        chosenIdx = i;
        chosenStart = stepStart;
      }
    }
    const chosen = highlightSequence[chosenIdx];
    activeHighlightRow = chosen.row;
    resolvedFreezeStart = chosenStart;
    resolvedTone = chosen.tone ?? defaultTone;
  }

  const focus = useMemo(() => {
    const hasRectW =
      focusBox?.width === undefined && typeof focusBox?.w === "number";
    const hasRectH =
      focusBox?.height === undefined && typeof focusBox?.h === "number";
    const rawW = focusBox?.width ?? focusBox?.w ?? 0.62;
    const rawH = focusBox?.height ?? focusBox?.h;
    const centerX =
      focusBox?.x !== undefined
        ? hasRectW
          ? focusBox.x + rawW / 2
          : focusBox.x
        : 0.54;
    const centerY =
      focusBox?.y !== undefined
        ? hasRectH && typeof rawH === "number"
          ? focusBox.y + rawH / 2
          : focusBox.y
        : 0.48;
    const resolvedH =
      typeof rawH === "number"
        ? rawH <= 1
          ? Math.min(72, Math.max(44, Math.round(rawH * docHeight)))
          : rawH
        : 52;
    return {
      x: centerX,
      y: centerY,
      width: rawW,
      height: resolvedH,
    };
  }, [focusBox, docHeight]);

  const overviewFrames = Math.max(8, Math.round(0.4 * fps));
  const swipeStartFrame = Math.max(
    overviewFrames + 10,
    Math.round(totalFrames * 0.48)
  );
  const swipeDuration = Math.min(18, Math.max(10, Math.round(totalFrames * 0.14)));
  const calloutStartFrame = Math.min(
    totalFrames - 12,
    swipeStartFrame + Math.round(swipeDuration * 0.55)
  );

  const enterProgress = spring({
    frame,
    fps,
    config: SPRING_CRISP,
  });

  const zoomSpring =
    frame < overviewFrames
      ? 0
      : spring({
          frame: frame - overviewFrames,
          fps,
          config: SPRING_CAMERA,
        });

  const resolvedSrc = useMemo(
    () => resolveAssetImageSrc(asset?.path),
    [asset?.path]
  );
  const showImage = Boolean(resolvedSrc && !imgFailed);
  const focusTargetText = asset?.focusTarget?.trim() || calloutLabel;

  const fx = resolveUnit(focus.x, docWidth);
  const fy = resolveUnit(focus.y, docHeight);
  const hlWidth = resolveUnit(focus.width, docWidth);
  const hlHeight = focus.height;

  const effectiveZoomScale = showImage
    ? zoomScale
    : Math.min(zoomScale, 1.48);

  const currentScale = interpolate(zoomSpring, [0, 1], [0.96, effectiveZoomScale]);
  const rotateX = interpolate(zoomSpring, [0, 1], [5, 0]);
  const rotateY = interpolate(zoomSpring, [0, 1], [-4, 0]);

  const docCenterX = docWidth / 2;
  const docCenterY = docHeight / 2;
  const translateX = interpolate(zoomSpring, [0, 1], [0, docCenterX - fx]);
  const translateY = interpolate(zoomSpring, [0, 1], [0, docCenterY - fy]);

  // 无截图兜底且开启局部高光定格时的 15~18 帧定格窗口
  const freezeEnd =
    resolvedFreezeStart + Math.max(12, highlightDurationFrames);
  let syntheticFreezeProgress = 0;
  if (
    highlightRow !== undefined ||
    (!hasStructuredRows && frame >= resolvedFreezeStart - 4 && frame <= freezeEnd + 6)
  ) {
    if (frame >= resolvedFreezeStart - 4 && frame <= freezeEnd + 6) {
      if (frame < resolvedFreezeStart) {
        syntheticFreezeProgress = interpolate(
          frame,
          [resolvedFreezeStart - 4, resolvedFreezeStart],
          [0, 1],
          { extrapolateLeft: "clamp", extrapolateRight: "clamp" }
        );
      } else if (frame <= freezeEnd) {
        syntheticFreezeProgress = 1;
      } else {
        syntheticFreezeProgress = interpolate(
          frame,
          [freezeEnd, freezeEnd + 6],
          [1, 0],
          { extrapolateLeft: "clamp", extrapolateRight: "clamp" }
        );
      }
    }
  }

  const swipeProgress = interpolate(
    frame,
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
    frame < calloutStartFrame
      ? 0
      : spring({
          frame: frame - calloutStartFrame,
          fps,
          config: SPRING_CRISP,
        });
  const calloutOpacity = interpolate(
    frame,
    [calloutStartFrame, calloutStartFrame + 6],
    [0, 1],
    { extrapolateLeft: "clamp", extrapolateRight: "clamp" }
  );
  const floatOffsetY =
    frame >= calloutStartFrame
      ? Math.sin(((frame - calloutStartFrame) / fps) * Math.PI * 1.8) * 3.5
      : 0;
  const calloutYOffset =
    interpolate(calloutSpring, [0, 1], [16, 0]) + floatOffsetY;

  const spotlightRx = Math.max(hlWidth * 0.66, 220);
  const spotlightRy = Math.max(hlHeight * 2.1, 108);
  const maskGradient = `radial-gradient(ellipse ${spotlightRx}px ${spotlightRy}px at ${fx}px ${fy}px, rgba(0,0,0,1) 52%, rgba(0,0,0,0) 100%)`;

  const stageCenterY = LAYOUT.stageTop + Math.round(LAYOUT.stageHeight * 0.52);
  const calloutTop = Math.max(
    LAYOUT.stageTop + 16,
    stageCenterY - Math.round(docHeight / 2) - 34
  );

  // 结构化日志或参数行模式：直接呈现 macOS 深色终端或浅色 Bento 参数表并执行 15~18 帧局部高光定格
  if (hasStructuredRows && structuredRows) {
    return (
      <AbsoluteFill style={{ pointerEvents: "none" }}>
        <MicroSfx
          type="pop"
          atFrame={resolvedFreezeStart}
          volume={0.44}
          muted={!soundEnabled}
        />

        <div
          style={{
            position: "absolute",
            left: SAFE_MARGIN_X,
            top: LAYOUT.stageTop + 100,
            width: docWidth,
            height: 760,
            opacity: enterProgress,
          }}
        >
          {isCodeOrTerminal ? (
            <MacTerminalCard
              title={asset?.focusTarget ?? "terminal · log"}
              lines={structuredRows}
              highlightRow={activeHighlightRow ?? 0}
              highlightStartFrame={resolvedFreezeStart}
              highlightDurationFrames={
                highlightSequence && highlightSequence.length > 0
                  ? totalFrames
                  : highlightDurationFrames
              }
              highlightTone={resolvedTone}
              height={740}
            />
          ) : subVariant === "optical-lab" ? (
            <RemoteOpticalLabCard
              title={asset?.focusTarget ?? "自测与反光原理"}
              rows={structuredRows}
              activeRowIdx={
                typeof activeHighlightRow === "number" ? activeHighlightRow : 0
              }
              width={docWidth}
              height={740}
              totalFrames={totalFrames}
              assetIconSrc={showImage ? resolvedSrc : null}
            />
          ) : (
            <LightBentoTableCard
              title={asset?.focusTarget ?? "参数配置实测"}
              rows={structuredRows}
              highlightRow={activeHighlightRow ?? 0}
              highlightStartFrame={resolvedFreezeStart}
              highlightDurationFrames={
                highlightSequence && highlightSequence.length > 0
                  ? totalFrames
                  : highlightDurationFrames
              }
              highlightTone={resolvedTone}
              width={docWidth}
              height={740}
              assetIconSrc={showImage ? resolvedSrc : null}
            />
          )}
        </div>

        {calloutOpacity > 0.01 && calloutLabel ? (
          <div
            style={{
              position: "absolute",
              left: SAFE_MARGIN_X,
              width: CONTENT_WIDTH,
              top: LAYOUT.stageTop + 16,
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
                padding: "12px 26px",
                borderRadius: 999,
                backgroundColor: COLORS.bgSurface,
                border: `2px solid ${resolvedTone === "red" ? COLORS.accentRed : COLORS.accentBlue}`,
                boxShadow: BENTO_CARD_SHADOW,
              }}
            >
              <span
                style={{
                  width: 10,
                  height: 10,
                  borderRadius: "50%",
                  backgroundColor:
                    resolvedTone === "red" ? COLORS.accentRed : COLORS.accentBlue,
                }}
              />
              <span
                style={{
                  fontFamily: FONT_FAMILY.zh,
                  fontSize: 30,
                  fontWeight: 800,
                  color: COLORS.textPrimary,
                  whiteSpace: "nowrap",
                }}
              >
                {calloutLabel}
              </span>
            </div>
          </div>
        ) : null}
      </AbsoluteFill>
    );
  }

  const renderCard = (extraStyle?: React.CSSProperties) => (
    <div
      style={{
        width: docWidth,
        height: docHeight,
        borderRadius: 24,
        overflow: "hidden",
        backgroundColor: isCodeOrTerminal ? COLORS.terminalBg : COLORS.bgSurface,
        border: `1px solid ${isCodeOrTerminal ? COLORS.terminalBorder : COLORS.borderSubtle}`,
        boxShadow: isCodeOrTerminal ? TERMINAL_CARD_SHADOW : BENTO_CARD_SHADOW,
        display: "flex",
        flexDirection: "column",
        ...extraStyle,
      }}
    >
      {/* 极简窗口顶栏：code/terminal 用红黄绿三色圆点，普通文档用柔和圆点 */}
      <div
        style={{
          height: 48,
          padding: "0 20px",
          backgroundColor: isCodeOrTerminal ? COLORS.terminalHeaderBg : COLORS.bgMuted,
          borderBottom: `1px solid ${isCodeOrTerminal ? COLORS.terminalBorder : COLORS.borderSubtle}`,
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          flexShrink: 0,
        }}
      >
        <div style={{ display: "flex", gap: 8 }}>
          <span
            style={{
              width: 11,
              height: 11,
              borderRadius: "50%",
              backgroundColor: isCodeOrTerminal ? COLORS.windowDotRed : COLORS.windowDotMuted,
            }}
          />
          <span
            style={{
              width: 11,
              height: 11,
              borderRadius: "50%",
              backgroundColor: isCodeOrTerminal ? COLORS.windowDotYellow : COLORS.windowDotMuted,
            }}
          />
          <span
            style={{
              width: 11,
              height: 11,
              borderRadius: "50%",
              backgroundColor: isCodeOrTerminal ? COLORS.windowDotGreen : COLORS.windowDotMuted,
            }}
          />
        </div>
        <div
          style={{
            fontFamily: FONT_FAMILY.mono,
            fontSize: 15,
            fontWeight: 600,
            color: isCodeOrTerminal ? COLORS.terminalMuted : COLORS.textSecondary,
          }}
        >
          {isCodeOrTerminal ? "SPEC / TERMINAL" : "DOCUMENT FOCUS"}
        </div>
        <div style={{ width: 42 }} />
      </div>

      {/* 文档主体 */}
      <div
        style={{
          position: "relative",
          flex: 1,
          width: "100%",
          overflow: "hidden",
          backgroundColor: isCodeOrTerminal ? COLORS.terminalBg : COLORS.bgSurface,
        }}
      >
        {showImage && resolvedSrc ? (
          <Img
            src={resolvedSrc}
            maxRetries={0}
            onError={() => setImgFailed(true)}
            style={{
              width: "100%",
              height: "100%",
              objectFit: "cover",
              objectPosition: "center top",
            }}
          />
        ) : (
          <SyntheticLightDoc
            docWidth={docWidth}
            docHeight={docHeight - 48}
            fx={fx}
            fy={Math.max(52, fy - 48)}
            hlWidth={hlWidth}
            focusTarget={focusTargetText}
            assetType={asset?.type}
            highlightColor={highlightColor}
            freezeProgress={syntheticFreezeProgress}
          />
        )}
      </div>
    </div>
  );

  // 背景非聚焦区域的轻微压低（在浅色风中采用 opacity 0.25 柔和聚焦，避免黑色滤镜糊屏）
  const surroundOpacity = interpolate(zoomSpring, [0, 1], [1, 0.28]);

  return (
    <AbsoluteFill style={{ pointerEvents: "none" }}>
      <MicroSfx
        type="swipe"
        atFrame={swipeStartFrame}
        volume={0.45}
        muted={!soundEnabled}
      />
      <MicroSfx
        type="pop"
        atFrame={calloutStartFrame}
        volume={0.38}
        muted={!soundEnabled}
      />

      {/* 3D 摄像机舞台（严格裁剪在 Bento 卡片视口内，绝不溢出遮挡顶栏与字幕） */}
      <div
        style={{
          position: "absolute",
          left: SAFE_MARGIN_X,
          top: stageCenterY - docHeight / 2,
          width: docWidth,
          height: docHeight,
          borderRadius: 24,
          overflow: "hidden",
          backgroundColor: isCodeOrTerminal ? COLORS.terminalBg : COLORS.bgSurface,
          border: `1px solid ${isCodeOrTerminal ? COLORS.terminalBorder : COLORS.borderSubtle}`,
          boxShadow: isCodeOrTerminal ? TERMINAL_CARD_SHADOW : BENTO_CARD_SHADOW,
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
          {/* 底层：非重点区域透明度柔和压低至 ~0.28 */}
          {renderCard({
            opacity: surroundOpacity,
          })}

          {/* 焦点锐利层 */}
          <div
            style={{
              position: "absolute",
              inset: 0,
              WebkitMaskImage: maskGradient,
              maskImage: maskGradient,
              opacity: zoomSpring > 0.02 ? 1 : 0,
            }}
          >
            {renderCard()}
          </div>

          {/* @remotion/paths 荧光笔划重点 */}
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
                strokeWidth={4}
                strokeLinecap="round"
                strokeDasharray={evolvedUnderline.strokeDasharray}
                strokeDashoffset={evolvedUnderline.strokeDashoffset}
                opacity={0.95}
              />
            </svg>
          ) : null}
        </div>
      </div>

      {/* 极简浅色 Bento 焦点胶囊 */}
      {calloutOpacity > 0.01 && calloutLabel ? (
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
              padding: "12px 26px",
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
              {calloutLabel}
            </span>
          </div>
        </div>
      ) : null}
    </AbsoluteFill>
  );
};
