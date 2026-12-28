import React, { useMemo, useState } from "react";
import {
  AbsoluteFill,
  Img,
  interpolate,
  random,
  spring,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";
import { evolvePath } from "@remotion/paths";
import {
  AlertTriangle,
  Archive,
  Ban,
  CalendarClock,
  CheckCircle2,
  FileText,
  Folder,
  HardDrive,
  HelpCircle,
  Lock,
  RotateCcw,
  Ruler,
  Scissors,
  ShieldCheck,
  Sparkles,
  Trash2,
} from "lucide-react";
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
import { ParticleAnalogy } from "../../components/ParticleAnalogy";
import {
  TokenSplitter,
  type NextTokenPrediction,
  type TokenItem,
} from "../../components/TokenSplitter";
import { MicroSfx } from "../../components/MicroSfx";
import {
  BrollBackdrop,
  Icon3DFloatingStage,
  ImageBankBackdrop,
  ImageBankStageCard,
  resolveStaticBankSrc,
} from "./StaticBankMedia";
import { DarkCollageStage } from "./DarkCollageStage";

export interface VisualMetaphorAsset {
  required?: boolean;
  type?: string;
  path?: string;
  focusTarget?: string;
  brollPath?: string;
  iconPath?: string;
  imagePath?: string;
}

export interface VisualMetaphorProps {
  /** 隐喻类型：rice_grab / blind_rice / token_split / word_chunk / beer_charge / fast_charge / desk_cards / context_window / rubber_band 等 */
  metaphorType: string;
  /** 核心度量或极简结论标签 */
  metricLabel: string;
  /** 可选主题强调色 */
  accentColor?: string;
  /** 可选动态范围（如 [260, 340] 或 "20% -> 95%" / "词块1|词块2"） */
  dynamicRange?: [number, number] | string;
  /** 可选 static_bank 视觉素材（broll_video / icon_3d / image_bank） */
  asset?: VisualMetaphorAsset;
  /** 可选叠加 B-roll 视频路径（与 icon_3d 组合使用时传入） */
  brollVideoPath?: string;
  /** 可选叠加 3D 透明底 PNG 图标路径（与 broll_video 组合使用时传入） */
  icon3dPath?: string;
  /** 可选竖屏静图背景路径（assets/static_bank/image_bank/*.png，自动叠加 Ken Burns 缓动防静帧） */
  imageBankPath?: string;
  /** 兼容别名：竖屏静图背景路径 */
  bgImagePath?: string;
  /** 可选暗黑定格剪报（metaphorType="dark_collage"）的 2~4 条剪报线索短句 */
  collageItems?: readonly string[];
  /** 可选暗黑定格剪报右上角印章标签（默认 "实测剪报"） */
  collageTag?: string;
  /** 可选暗黑定格剪报条目高亮切换时间点（相对本幕起始 ms） */
  stepTriggersMs?: readonly number[];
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

const normalizeMetaphorKey = (raw: string): string => {
  return raw.trim().toLowerCase().replace(/[\s-]+/g, "_");
};

const parseGuessRange = (
  dynamicRange?: [number, number] | string
): [number, number] => {
  if (Array.isArray(dynamicRange) && dynamicRange.length >= 2) {
    const a = Number(dynamicRange[0]);
    const b = Number(dynamicRange[1]);
    if (Number.isFinite(a) && Number.isFinite(b)) {
      return [Math.min(a, b), Math.max(a, b)];
    }
  }
  if (typeof dynamicRange === "string") {
    const nums = dynamicRange.match(/-?\d+(?:\.\d+)?/g);
    if (nums && nums.length >= 2) {
      const a = Number(nums[0]);
      const b = Number(nums[1]);
      if (Number.isFinite(a) && Number.isFinite(b)) {
        return [Math.min(a, b), Math.max(a, b)];
      }
    }
  }
  return [260, 340];
};

const buildTokensFromProps = (
  metricLabel: string,
  dynamicRange?: [number, number] | string
): {
  sentence: string;
  tokens: TokenItem[];
  predictions: NextTokenPrediction[];
  predictionTitle?: string;
} => {
  if (typeof dynamicRange === "string" && /[|·,/]/.test(dynamicRange)) {
    const parts = dynamicRange
      .split(/[|·,/]+/)
      .map((s) => s.trim())
      .filter(Boolean)
      .slice(0, 7);
    if (parts.length >= 2) {
      const isPowerConversion = /(额定|标称|转化率)/.test(dynamicRange);
      if (isPowerConversion) {
        return {
          sentence: parts.join(" "),
          tokens: parts.map((text, idx) => {
            const isOperator = /^[÷×＝=+\-]$/.test(text);
            const badge = text.includes("额定")
              ? "5V 输出"
              : text.includes("标称")
                ? "3.7V 电芯"
                : text.includes("转化率")
                  ? "实测比值"
                  : undefined;
            return {
              text,
              id: idx + 1,
              badge,
              hideId: isOperator || !badge,
              highlight: idx === 0 || idx === parts.length - 1,
            };
          }),
          predictionTitle: "CONVERSION RATE CHECK · 转化率评估",
          predictions: [
            { token: "≥80% 扎实", probability: 0.85, selected: true },
            { token: "70% 常规", probability: 0.7 },
            { token: "<65% 虚标", probability: 0.52 },
          ],
        };
      }
      const isFormula = /[÷×＝=+%公式]/.test(dynamicRange);
      if (isFormula) {
        const isHourlyWage = /(时薪|元|小时)/.test(dynamicRange);
        return {
          sentence: parts.join(" "),
          tokens: parts.map((text, idx) => {
            const isOperator = /^[÷×＝=+\-]$/.test(text);
            return {
              text,
              id: idx + 1,
              hideId: isOperator,
              highlight: idx === 0 || idx === parts.length - 1,
            };
          }),
          predictionTitle: isHourlyWage
            ? "HOURLY PAY GAP · 真实时薪对比"
            : "FORMULA BREAKDOWN · 算式拆解",
          predictions: isHourlyWage
            ? [
                {
                  token: "实测时薪",
                  probability: 0.1,
                  selected: true,
                  valueText: "2.1元/h",
                },
                {
                  token: "线下零工",
                  probability: 0.82,
                  valueText: "20+元/h",
                },
                {
                  token: "单价错觉",
                  probability: 0.94,
                  valueText: "6.6元/单",
                },
              ]
            : [
                { token: parts[parts.length - 1], probability: 0.82, selected: true },
                { token: parts[0], probability: 0.6 },
              ],
        };
      }
      return {
        sentence: parts.join(""),
        tokens: parts.map((text, idx) => ({
          text,
          id: 1000 + Math.floor(random(`tok-${text}-${idx}`) * 8800),
          highlight: idx % 2 === 1,
        })),
        predictions: [
          { token: parts[parts.length - 1], probability: 0.72, selected: true },
          { token: "内容", probability: 0.19 },
          { token: "总结", probability: 0.09 },
        ],
      };
    }
  }

  const cleanLabel = metricLabel.trim();
  if (cleanLabel.length >= 2 && cleanLabel.length <= 6 && !/\d+=/.test(cleanLabel)) {
    const chars = Array.from(cleanLabel);
    const chunks: string[] = [];
    for (let i = 0; i < chars.length; i += 2) {
      chunks.push(chars.slice(i, i + 2).join(""));
    }
    if (chunks.length >= 2) {
      return {
        sentence: cleanLabel,
        tokens: chunks.map((text, idx) => ({
          text,
          id: 1200 + Math.floor(random(`lbl-tok-${text}-${idx}`) * 8500),
          highlight: idx === chunks.length - 1 || idx === 1,
        })),
        predictions: [
          { token: chunks[chunks.length - 1], probability: 0.74, selected: true },
          { token: "词块", probability: 0.17 },
          { token: "字符", probability: 0.09 },
        ],
      };
    }
  }

  return {
    sentence: "用300字总结全文",
    tokens: [
      { text: "用", id: 1042 },
      { text: "300", id: 5821, highlight: true },
      { text: "字", id: 2198 },
      { text: "总结", id: 8340, highlight: true },
      { text: "全文", id: 4419 },
    ],
    predictions: [
      { token: "约300", probability: 0.34 },
      { token: "展开讲", probability: 0.56, selected: true },
      { token: "结束", probability: 0.1 },
    ],
  };
};

const TopMetricHeader: React.FC<{
  label: string;
  accentColor: string;
  subBadge?: string;
}> = ({ label, accentColor, subBadge }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const enter = spring({
    frame,
    fps,
    config: SPRING_CRISP,
  });

  return (
    <div
      style={{
        position: "absolute",
        left: SAFE_MARGIN_X,
        top: LAYOUT.stageTop + 12,
        width: CONTENT_WIDTH,
        display: "flex",
        justifyContent: "center",
        zIndex: 25,
        opacity: interpolate(frame, [0, 6], [0, 1], {
          extrapolateLeft: "clamp",
          extrapolateRight: "clamp",
        }),
        transform: `translate3d(0, ${interpolate(enter, [0, 1], [-14, 0])}px, 0)`,
      }}
    >
      <div
        style={{
          display: "inline-flex",
          alignItems: "center",
          gap: 12,
          padding: "11px 26px",
          borderRadius: 999,
          backgroundColor: COLORS.bgSurface,
          border: `1.5px solid ${accentColor}`,
          boxShadow: BENTO_CARD_SHADOW,
        }}
      >
        <span
          style={{
            width: 10,
            height: 10,
            borderRadius: "50%",
            backgroundColor: accentColor,
            flexShrink: 0,
          }}
        />
        <span
          style={{
            fontFamily: FONT_FAMILY.zh,
            fontSize: 28,
            fontWeight: 700,
            color: COLORS.textPrimary,
            whiteSpace: "nowrap",
          }}
        >
          {label}
        </span>
        {subBadge ? (
          <span
            style={{
              padding: "3px 10px",
              borderRadius: 999,
              backgroundColor: COLORS.accentBlueBg,
              fontFamily: FONT_FAMILY.mono,
              fontSize: 20,
              fontWeight: 700,
              fontVariantNumeric: "tabular-nums",
              color: accentColor,
            }}
          >
            {subBadge}
          </span>
        ) : null}
      </div>
    </div>
  );
};

/**
 * 通用几何/粒子多节拍隐喻舞台（支持 rubber_band 与任意创意 metaphorType）：
 * Beat 1（0~35%）：建立隐喻基态（确定性粒子簇 + 几何张力锚点）；
 * Beat 2（35%~72%）：动态演化（橡皮筋拉升形变 / 粒子沿能量路径汇聚 + 数值读数推进）；
 * Beat 3（72%~100%）：核心洞见锁定，亮出 metricLabel 高亮结论并保持平滑轨道微呼吸。
 */
const GenericMetaphorStage: React.FC<{
  metaphorKey: string;
  metricLabel: string;
  accentColor: string;
  dynamicRange?: [number, number] | string;
  totalFrames: number;
  soundEnabled: boolean;
}> = ({
  metaphorKey,
  metricLabel,
  accentColor,
  dynamicRange,
  totalFrames,
  soundEnabled,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const isElastic = /rubber|band|elastic|stretch|spring/.test(metaphorKey);
  const hasExplicitNumericRange = useMemo(() => {
    if (Array.isArray(dynamicRange) && dynamicRange.length >= 2) {
      return (
        Number.isFinite(Number(dynamicRange[0])) &&
        Number.isFinite(Number(dynamicRange[1]))
      );
    }
    if (typeof dynamicRange === "string") {
      const nums = dynamicRange.match(/-?\d+(?:\.\d+)?/g);
      const hasRangeCue =
        /(?:->|→|~|%|倍|x)/i.test(dynamicRange) &&
        Boolean(nums && nums.length >= 1);
      return Boolean(nums && nums.length >= 2) || hasRangeCue;
    }
    return false;
  }, [dynamicRange]);
  const [rangeStart, rangeEnd] = useMemo(
    () =>
      hasExplicitNumericRange && dynamicRange !== undefined
        ? parseGuessRange(dynamicRange)
        : [20, 100],
    [dynamicRange, hasExplicitNumericRange]
  );

  const beat2Start = Math.max(18, Math.round(totalFrames * 0.34));
  const beat3Start = Math.max(beat2Start + 16, Math.round(totalFrames * 0.72));

  const enterSpring = spring({
    frame,
    fps,
    config: SPRING_CRISP,
  });

  const stretchProgress = interpolate(
    frame,
    [beat2Start, beat3Start],
    [0, 1],
    {
      extrapolateLeft: "clamp",
      extrapolateRight: "clamp",
      easing: EASE_OUT_CUBIC,
    }
  );

  const lockSpring =
    frame < beat3Start
      ? 0
      : spring({
          frame: frame - beat3Start,
          fps,
          config: SPRING_HEAVY,
        });

  const particles = useMemo(() => {
    return Array.from({ length: 36 }, (_, i) => ({
      id: i,
      angle: random(`gm-a-${metaphorKey}-${i}`) * Math.PI * 2,
      radius: 130 + random(`gm-r-${metaphorKey}-${i}`) * 150,
      speed: 0.6 + random(`gm-s-${metaphorKey}-${i}`) * 0.9,
      size: 4 + random(`gm-sz-${metaphorKey}-${i}`) * 4,
    }));
  }, [metaphorKey]);

  const stageW = CONTENT_WIDTH;
  const stageH = 740;
  const cx = stageW / 2;
  const cy = stageH / 2 + 20;

  // 橡皮筋张力曲线或通用能量弧线
  const bowOffset = isElastic
    ? interpolate(stretchProgress, [0, 0.75, 1], [0, -185, -145]) +
      Math.sin(((frame - beat3Start) / fps) * Math.PI * 4) *
        (frame >= beat3Start ? Math.exp(-(frame - beat3Start) * 0.08) * 18 : 0)
    : interpolate(stretchProgress, [0, 1], [0, -120]);

  const leftAnchorX = 160;
  const rightAnchorX = stageW - 160;
  const anchorY = cy + 60;
  const curvePath = `M ${leftAnchorX} ${anchorY} Q ${cx} ${(anchorY + bowOffset).toFixed(1)} ${rightAnchorX} ${anchorY}`;
  const evolvedCurve = evolvePath(
    interpolate(frame, [4, beat2Start], [0, 1], {
      extrapolateLeft: "clamp",
      extrapolateRight: "clamp",
      easing: EASE_OUT_CUBIC,
    }),
    curvePath
  );

  const liveValue = Math.round(
    interpolate(stretchProgress, [0, 1], [rangeStart, rangeEnd])
  );
  const unitSuffix =
    typeof dynamicRange === "string" && dynamicRange.includes("%")
      ? "%"
      : typeof dynamicRange === "string" && /x|倍/i.test(dynamicRange)
        ? "x"
        : "";

  const orbitRotation = (frame / fps) * 0.45;

  return (
    <>
      <MicroSfx
        type="whoosh"
        atFrame={beat2Start}
        volume={0.4}
        muted={!soundEnabled}
      />
      <MicroSfx
        type="pop"
        atFrame={beat3Start}
        volume={0.45}
        muted={!soundEnabled}
      />

      <div
        style={{
          position: "absolute",
          left: SAFE_MARGIN_X,
          top: LAYOUT.stageTop + 90,
          width: stageW,
          height: 780,
          borderRadius: 28,
          backgroundColor: COLORS.bgSurface,
          border: `1.5px solid ${lockSpring > 0.2 ? accentColor : COLORS.borderSubtle}`,
          boxShadow: BENTO_CARD_SHADOW,
          overflow: "hidden",
          opacity: interpolate(enterSpring, [0, 0.4], [0, 1], {
            extrapolateRight: "clamp",
          }),
          transform: `scale(${interpolate(enterSpring, [0, 1], [0.95, 1])})`,
        }}
      >
        <svg width={stageW} height={stageH} viewBox={`0 0 ${stageW} ${stageH}`}>
          {/* 背景参考同心环 */}
          <circle
            cx={cx}
            cy={cy}
            r={210}
            fill="none"
            stroke={COLORS.borderSubtle}
            strokeWidth={1.5}
            strokeDasharray="8 10"
            opacity={0.6}
          />
          <circle
            cx={cx}
            cy={cy}
            r={120 + stretchProgress * 40}
            fill="none"
            stroke={accentColor}
            strokeWidth={1.5}
            opacity={0.28 + lockSpring * 0.35}
          />

          {/* 确定性动态粒子簇 */}
          {particles.map((p) => {
            const theta = p.angle + orbitRotation * p.speed;
            const r = interpolate(
              stretchProgress,
              [0, 1],
              [p.radius, isElastic ? p.radius * 0.88 : p.radius * 0.62]
            );
            const px = cx + Math.cos(theta) * r;
            const py = cy + Math.sin(theta) * r * 0.72;
            return (
              <circle
                key={p.id}
                cx={px}
                cy={py}
                r={p.size}
                fill={p.id % 3 === 0 ? accentColor : COLORS.accentCyan}
                opacity={0.32 + stretchProgress * 0.45}
              />
            );
          })}

          {/* 张力弧线 / 能量连线 */}
          <path
            d={curvePath}
            fill="none"
            stroke={accentColor}
            strokeWidth={isElastic ? 7 : 4.5}
            strokeLinecap="round"
            strokeDasharray={evolvedCurve.strokeDasharray}
            strokeDashoffset={evolvedCurve.strokeDashoffset}
            opacity={0.92}
          />

          {/* 左右锚点 */}
          <circle
            cx={leftAnchorX}
            cy={anchorY}
            r={12}
            fill={COLORS.bgPrimary}
            stroke={COLORS.accentCyan}
            strokeWidth={3}
          />
          <circle
            cx={rightAnchorX}
            cy={anchorY}
            r={12}
            fill={COLORS.bgPrimary}
            stroke={accentColor}
            strokeWidth={3}
          />

          {/* 中心脉冲核心节点 */}
          <circle
            cx={cx}
            cy={anchorY + bowOffset * 0.5}
            r={18 + lockSpring * 8}
            fill={accentColor}
            opacity={0.85}
          />
        </svg>

        {/* 上方动态读数（仅当明确传入数值范围时展示，避免无意义孤立大数字） */}
        {hasExplicitNumericRange ? (
          <div
            style={{
              position: "absolute",
              top: 56,
              left: 0,
              right: 0,
              textAlign: "center",
            }}
          >
            <span
              style={{
                fontFamily: FONT_FAMILY.mono,
                fontSize: 88,
                fontWeight: 900,
                fontVariantNumeric: "tabular-nums",
                color: stretchProgress > 0.75 ? accentColor : COLORS.textPrimary,
                letterSpacing: "-0.02em",
              }}
            >
              {liveValue}
              {unitSuffix}
            </span>
          </div>
        ) : (
          <div
            style={{
              position: "absolute",
              top: 48,
              left: 48,
              right: 48,
              display: "flex",
              justifyContent: "center",
            }}
          >
            <div
              style={{
                display: "inline-flex",
                alignItems: "center",
                gap: 10,
                padding: "10px 24px",
                borderRadius: 999,
                backgroundColor: COLORS.accentBlueBg,
                border: `1.5px solid ${COLORS.accentBlueBorder}`,
              }}
            >
              <Sparkles size={22} color={accentColor} />
              <span
                style={{
                  fontFamily: FONT_FAMILY.zh,
                  fontSize: 24,
                  fontWeight: 800,
                  color: COLORS.textPrimary,
                }}
              >
                机制动态推演
              </span>
            </div>
          </div>
        )}

        {/* Beat 3 底部结论高亮条 */}
        <div
          style={{
            position: "absolute",
            bottom: 52,
            left: 48,
            right: 48,
            display: "flex",
            justifyContent: "center",
            opacity: interpolate(
              frame,
              [beat3Start - 4, beat3Start + 8],
              [0.35, 1],
              { extrapolateLeft: "clamp", extrapolateRight: "clamp" }
            ),
            transform: `translate3d(0, ${interpolate(lockSpring, [0, 1], [14, 0])}px, 0) scale(${interpolate(lockSpring, [0, 1], [0.94, 1])})`,
          }}
        >
          <div
            style={{
              padding: "16px 34px",
              borderRadius: 999,
              backgroundColor: COLORS.bgPrimary,
              border: `2px solid ${lockSpring > 0.2 ? accentColor : COLORS.borderSubtle}`,
              boxShadow: BENTO_CARD_SHADOW,
            }}
          >
            <span
              style={{
                fontFamily: FONT_FAMILY.zh,
                fontSize: 32,
                fontWeight: 800,
                color: lockSpring > 0.2 ? accentColor : COLORS.textPrimary,
              }}
            >
              {metricLabel}
            </span>
          </div>
        </div>
      </div>
    </>
  );
};

/**
 * 双车道 20G 并道至单车道 10G 收费站拦截舞台（dual_lane_to_single_toll）：
 * Beat 1（0~32%）：左侧 2000MB/s 硬盘向两条并行 10G 车道发车；
 * Beat 2（32%~66%）：右侧电脑接口收费站落下第二车道闸机并亮红灯拦截，速度读数自 2000 跌至 1000；
 * Beat 3（66%~100%）：两排数据货车被迫并成单列慢速通行，顶部锁定 1000MB/s，底部点亮结论胶囊。
 */
const DualLaneToSingleTollStage: React.FC<{
  metricLabel: string;
  accentColor: string;
  totalFrames: number;
  soundEnabled: boolean;
}> = ({ metricLabel, accentColor, totalFrames, soundEnabled }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const beat2Start = Math.max(18, Math.round(totalFrames * 0.3));
  const beat3Start = Math.max(beat2Start + 20, Math.round(totalFrames * 0.64));

  const enterSpring = spring({ frame, fps, config: SPRING_CRISP });
  const gateDropProgress = interpolate(
    frame,
    [beat2Start, beat2Start + 18],
    [0, 1],
    {
      extrapolateLeft: "clamp",
      extrapolateRight: "clamp",
      easing: EASE_OUT_CUBIC,
    }
  );
  const speedDropProgress = interpolate(
    frame,
    [beat2Start + 6, beat3Start + 8],
    [0, 1],
    {
      extrapolateLeft: "clamp",
      extrapolateRight: "clamp",
      easing: EASE_OUT_CUBIC,
    }
  );
  const lockSpring =
    frame < beat3Start
      ? 0
      : spring({
          frame: frame - beat3Start,
          fps,
          config: SPRING_HEAVY,
        });

  const liveSpeed = Math.round(interpolate(speedDropProgress, [0, 1], [2000, 1000]));
  const pulse = 0.5 + 0.5 * Math.sin((frame / fps) * Math.PI * 3.0);

  const stageW = CONTENT_WIDTH;
  const stageH = 740;
  const roadTopY = 128;
  const lane1Y = roadTopY + 62;
  const lane2Y = roadTopY + 182;
  const roadX1 = 172;
  const roadX2 = 696;
  const tollX = 632;

  // Lane 1 trucks: steady stream moving left -> right
  const lane1Trucks = [0, 1, 2, 3].map((idx) => {
    const cycle = ((frame * 3.6 + idx * 125) % 520) / 520;
    const x = roadX1 + 20 + cycle * (roadX2 - roadX1 - 30);
    return { id: `l1-${idx}`, x, y: lane1Y, blocked: false };
  });

  // Lane 2 trucks: before Beat 2 move straight; after Beat 2 merge smoothly up into Lane 1 before tollX
  const lane2Trucks = [0, 1, 2].map((idx) => {
    const cycle = ((frame * 3.2 + idx * 155) % 480) / 480;
    const rawX = roadX1 + 20 + cycle * (roadX2 - roadX1 - 30);
    if (gateDropProgress < 0.35) {
      return { id: `l2-${idx}`, x: rawX, y: lane2Y, blocked: false };
    }
    const mergeStart = tollX - 180;
    const mergeEnd = tollX - 42;
    const mergeT = interpolate(rawX, [mergeStart, mergeEnd], [0, 1], {
      extrapolateLeft: "clamp",
      extrapolateRight: "clamp",
      easing: EASE_OUT_CUBIC,
    });
    const y = interpolate(mergeT, [0, 1], [lane2Y, lane1Y]);
    return { id: `l2-${idx}`, x: rawX, y, blocked: rawX > mergeStart && rawX < tollX };
  });

  const barrierAngle = interpolate(gateDropProgress, [0, 1], [-68, 0]);

  return (
    <>
      <MicroSfx
        type="thud"
        atFrame={beat2Start}
        volume={0.44}
        muted={!soundEnabled}
      />
      <MicroSfx
        type="pop"
        atFrame={beat3Start}
        volume={0.44}
        muted={!soundEnabled}
      />
      <div
        style={{
          position: "absolute",
          left: SAFE_MARGIN_X,
          top: LAYOUT.stageTop + 90,
          width: stageW,
          height: 780,
          borderRadius: 28,
          backgroundColor: COLORS.bgSurface,
          border: `1.5px solid ${lockSpring > 0.2 ? accentColor : COLORS.borderSubtle}`,
          boxShadow: BENTO_CARD_SHADOW,
          padding: "30px 28px",
          boxSizing: "border-box",
          display: "flex",
          flexDirection: "column",
          alignItems: "center",
          justifyContent: "space-between",
          opacity: interpolate(enterSpring, [0, 0.4], [0, 1], {
            extrapolateRight: "clamp",
          }),
          transform: `scale(${interpolate(enterSpring, [0, 1], [0.95, 1])})`,
        }}
      >
        {/* 顶部实时速率数字条 */}
        <div style={{ textAlign: "center" }}>
          <div
            style={{
              fontFamily: FONT_FAMILY.mono,
              fontSize: 20,
              fontWeight: 700,
              letterSpacing: "0.08em",
              color: gateDropProgress > 0.4 ? COLORS.accentRed : COLORS.accentCyan,
              marginBottom: 6,
            }}
          >
            {gateDropProgress > 0.4
              ? "LANE 2 BLOCKED · 2×10G → 1×10G"
              : "DUAL-LANE SSD · 2×10G ACTIVE"}
          </div>
          <div
            style={{
              fontFamily: FONT_FAMILY.mono,
              fontSize: 82,
              fontWeight: 900,
              fontVariantNumeric: "tabular-nums",
              lineHeight: 1.04,
              color: speedDropProgress > 0.65 ? accentColor : COLORS.textPrimary,
            }}
          >
            {liveSpeed}
            <span
              style={{
                fontFamily: FONT_FAMILY.mono,
                fontSize: 34,
                fontWeight: 700,
                marginLeft: 10,
                color: COLORS.textSecondary,
              }}
            >
              MB/s
            </span>
          </div>
        </div>

        {/* 中央矢量双车道并单车道收费站 */}
        <svg
          width={stageW - 56}
          height={390}
          viewBox={`0 0 ${stageW - 56} 390`}
          style={{ overflow: "visible" }}
        >
          {/* 道路背景板 */}
          <rect
            x={roadX1}
            y={roadTopY}
            width={roadX2 - roadX1}
            height={240}
            rx={22}
            fill={COLORS.bgPrimary}
            stroke={COLORS.borderSubtle}
            strokeWidth={2}
          />

          {/* 车道 1 (10G 上车道) */}
          <rect
            x={roadX1 + 8}
            y={lane1Y - 40}
            width={roadX2 - roadX1 - 16}
            height={80}
            rx={14}
            fill={COLORS.accentBlueBg}
            stroke={COLORS.accentBlueBorder}
            strokeWidth={1.5}
          />
          <text
            x={roadX1 + 24}
            y={lane1Y - 18}
            fill={COLORS.accentCyan}
            fontSize={16}
            fontFamily={FONT_FAMILY.mono}
            fontWeight={700}
          >
            LANE 1 · 10Gbps
          </text>

          {/* 车道 2 (10G 下车道，Beat 2 红灯拦截) */}
          <rect
            x={roadX1 + 8}
            y={lane2Y - 40}
            width={roadX2 - roadX1 - 16}
            height={80}
            rx={14}
            fill={
              gateDropProgress > 0.4
                ? COLORS.accentRedBg
                : COLORS.accentBlueBg
            }
            stroke={
              gateDropProgress > 0.4
                ? COLORS.accentRedBorder
                : COLORS.accentBlueBorder
            }
            strokeWidth={1.5}
          />
          <text
            x={roadX1 + 24}
            y={lane2Y - 18}
            fill={gateDropProgress > 0.4 ? COLORS.accentRed : COLORS.accentCyan}
            fontSize={16}
            fontFamily={FONT_FAMILY.mono}
            fontWeight={700}
          >
            {gateDropProgress > 0.4 ? "LANE 2 · 无20G红灯拦截" : "LANE 2 · 10Gbps"}
          </text>

          {/* 车道中线 */}
          <line
            x1={roadX1 + 20}
            y1={(lane1Y + lane2Y) / 2}
            x2={roadX2 - 20}
            y2={(lane1Y + lane2Y) / 2}
            stroke={COLORS.progressTrackBg}
            strokeWidth={3}
            strokeDasharray="14 12"
          />

          {/* 并道引导虚线 */}
          {gateDropProgress > 0.3 ? (
            <path
              d={`M ${tollX - 185} ${lane2Y} C ${tollX - 120} ${lane2Y}, ${tollX - 105} ${lane1Y}, ${tollX - 36} ${lane1Y}`}
              fill="none"
              stroke={accentColor}
              strokeWidth={3}
              strokeDasharray="8 8"
              opacity={0.78}
            />
          ) : null}

          {/* 左侧：2000MB/s 外接固态硬盘模块 */}
          <g>
            <rect
              x={8}
              y={roadTopY + 18}
              width={148}
              height={204}
              rx={20}
              fill={COLORS.bgSurface}
              stroke={COLORS.accentCyan}
              strokeWidth={2.5}
            />
            <text
              x={82}
              y={roadTopY + 86}
              textAnchor="middle"
              fill={COLORS.textPrimary}
              fontSize={24}
              fontFamily={FONT_FAMILY.zh}
              fontWeight={800}
            >
              外接固态
            </text>
            <text
              x={82}
              y={roadTopY + 126}
              textAnchor="middle"
              fill={COLORS.accentCyan}
              fontSize={22}
              fontFamily={FONT_FAMILY.mono}
              fontWeight={800}
            >
              2000MB/s
            </text>
            <rect
              x={26}
              y={roadTopY + 148}
              width={112}
              height={34}
              rx={10}
              fill="rgba(56, 189, 248, 0.16)"
            />
            <text
              x={82}
              y={roadTopY + 171}
              textAnchor="middle"
              fill={COLORS.accentCyan}
              fontSize={16}
              fontFamily={FONT_FAMILY.zh}
              fontWeight={700}
            >
              双道并发
            </text>
          </g>

          {/* 右侧：电脑接口收费站 */}
          <g>
            <rect
              x={roadX2 + 16}
              y={roadTopY + 18}
              width={158}
              height={204}
              rx={20}
              fill={COLORS.bgSurface}
              stroke={gateDropProgress > 0.4 ? accentColor : COLORS.borderSubtle}
              strokeWidth={2.5}
            />
            <text
              x={roadX2 + 95}
              y={roadTopY + 86}
              textAnchor="middle"
              fill={COLORS.textPrimary}
              fontSize={24}
              fontFamily={FONT_FAMILY.zh}
              fontWeight={800}
            >
              电脑接口
            </text>
            <text
              x={roadX2 + 95}
              y={roadTopY + 126}
              textAnchor="middle"
              fill={accentColor}
              fontSize={22}
              fontFamily={FONT_FAMILY.mono}
              fontWeight={800}
            >
              仅 10Gbps
            </text>
            <rect
              x={roadX2 + 34}
              y={roadTopY + 148}
              width={122}
              height={34}
              rx={10}
              fill="rgba(245, 158, 11, 0.18)"
            />
            <text
              x={roadX2 + 95}
              y={roadTopY + 171}
              textAnchor="middle"
              fill={accentColor}
              fontSize={16}
              fontFamily={FONT_FAMILY.zh}
              fontWeight={700}
            >
              单车道限行
            </text>
          </g>

          {/* 收费站红绿灯与 Lane 2 闸机 */}
          <g>
            {/* Lane 1 绿灯通行 */}
            <circle cx={tollX} cy={lane1Y - 22} r={9} fill={COLORS.accentGreen} />
            {/* Lane 2 红灯 + 落杆 */}
            <circle
              cx={tollX}
              cy={lane2Y - 22}
              r={10 + (gateDropProgress > 0.5 ? pulse * 2.5 : 0)}
              fill={gateDropProgress > 0.3 ? COLORS.accentRed : COLORS.accentGreen}
            />
            <g transform={`translate(${tollX}, ${lane2Y - 4}) rotate(${barrierAngle})`}>
              <rect
                x={-6}
                y={-2}
                width={12}
                height={52}
                rx={4}
                fill={COLORS.accentRed}
                stroke={COLORS.textOnAccent}
                strokeWidth={1.5}
              />
            </g>
          </g>

          {/* 移动的数据货车方块 */}
          {[...lane1Trucks, ...lane2Trucks].map((t) => (
            <g key={t.id} transform={`translate(${t.x}, ${t.y + 8})`}>
              <rect
                x={-22}
                y={-14}
                width={44}
                height={28}
                rx={7}
                fill={t.blocked ? accentColor : COLORS.accentCyan}
                stroke={COLORS.textOnAccent}
                strokeWidth={2}
              />
              <rect x={8} y={-8} width={10} height={16} rx={3} fill={COLORS.terminalBg} opacity={0.55} />
            </g>
          ))}
        </svg>

        {/* 底部结论胶囊 */}
        <div
          style={{
            opacity: interpolate(
              frame,
              [beat3Start - 4, beat3Start + 8],
              [0.38, 1],
              { extrapolateLeft: "clamp", extrapolateRight: "clamp" }
            ),
            transform: `translate3d(0, ${interpolate(lockSpring, [0, 1], [12, 0])}px, 0) scale(${interpolate(lockSpring, [0, 1], [0.95, 1])})`,
          }}
        >
          <div
            style={{
              padding: "16px 34px",
              borderRadius: 999,
              backgroundColor: COLORS.bgPrimary,
              border: `2px solid ${lockSpring > 0.2 ? accentColor : COLORS.borderSubtle}`,
              boxShadow: BENTO_CARD_SHADOW,
            }}
          >
            <span
              style={{
                fontFamily: FONT_FAMILY.zh,
                fontSize: 32,
                fontWeight: 800,
                color: lockSpring > 0.2 ? accentColor : COLORS.textPrimary,
              }}
            >
              {metricLabel}
            </span>
          </div>
        </div>
      </div>
    </>
  );
};

/**
 * 24 车道收费站针脚削减 X 光透视舞台（toll_lanes_24_to_4）：
 * Beat 1（0~45%）：展示上下对称 24 条车道（A1-A12 / B1-B12），读数从 24 骤降至 4；
 * Beat 2（45%~100%）：18 条高速/视频车道熄灭变灰并显示虚线空置框，仅保留中间基础供电细丝，底部锁定结论胶囊。
 */
const TollLanesStage: React.FC<{
  metricLabel: string;
  accentColor: string;
  totalFrames: number;
  soundEnabled: boolean;
}> = ({ metricLabel, accentColor, totalFrames, soundEnabled }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const beat2Start = Math.max(18, Math.round(totalFrames * 0.44));
  const enterSpring = spring({ frame, fps, config: SPRING_CRISP });
  const dropProgress = interpolate(
    frame,
    [10, beat2Start],
    [0, 1],
    {
      extrapolateLeft: "clamp",
      extrapolateRight: "clamp",
      easing: EASE_OUT_CUBIC,
    }
  );
  const lockSpring =
    frame < beat2Start
      ? 0
      : spring({
          frame: frame - beat2Start,
          fps,
          config: SPRING_HEAVY,
        });

  const livePins = Math.round(interpolate(dropProgress, [0, 1], [24, 4]));
  const pulse = 0.5 + 0.5 * Math.sin((frame / fps) * Math.PI * 2.5);

  const topPins = [
    { id: "A1", kind: "pwr", name: "GND" },
    { id: "A2", kind: "hs", name: "TX1+" },
    { id: "A3", kind: "hs", name: "TX1-" },
    { id: "A4", kind: "pwr", name: "VBUS" },
    { id: "A5", kind: "hs", name: "CC1" },
    { id: "A6", kind: "pwr", name: "D+" },
    { id: "A7", kind: "pwr", name: "D-" },
    { id: "A8", kind: "hs", name: "SBU1" },
    { id: "A9", kind: "hs", name: "VBUS" },
    { id: "A10", kind: "hs", name: "RX2-" },
    { id: "A11", kind: "hs", name: "RX2+" },
    { id: "A12", kind: "pwr", name: "GND" },
  ];
  const botPins = [
    { id: "B12", kind: "hs", name: "GND" },
    { id: "B11", kind: "hs", name: "RX1+" },
    { id: "B10", kind: "hs", name: "RX1-" },
    { id: "B9", kind: "hs", name: "VBUS" },
    { id: "B8", kind: "hs", name: "SBU2" },
    { id: "B7", kind: "hs", name: "D-" },
    { id: "B6", kind: "hs", name: "D+" },
    { id: "B5", kind: "hs", name: "CC2" },
    { id: "B4", kind: "hs", name: "VBUS" },
    { id: "B3", kind: "hs", name: "TX2-" },
    { id: "B2", kind: "hs", name: "TX2+" },
    { id: "B1", kind: "hs", name: "GND" },
  ];
  // 保留 A1/A4/A6/A7/A12/B4 等基础供电与 USB2.0 共 5 针，其余 19 针高速/视频通道空置
  const isKeptPin = (id: string) =>
    id === "A1" || id === "A4" || id === "A6" || id === "A7" || id === "A12";

  const stageW = CONTENT_WIDTH;
  const stageH = 740;

  return (
    <>
      <MicroSfx
        type="click"
        atFrame={beat2Start}
        volume={0.44}
        muted={!soundEnabled}
      />
      <div
        style={{
          position: "absolute",
          left: SAFE_MARGIN_X,
          top: LAYOUT.stageTop + 90,
          width: stageW,
          height: 780,
          borderRadius: 28,
          backgroundColor: COLORS.bgSurface,
          border: `1.5px solid ${lockSpring > 0.2 ? accentColor : COLORS.borderSubtle}`,
          boxShadow: BENTO_CARD_SHADOW,
          padding: "38px 36px",
          boxSizing: "border-box",
          display: "flex",
          flexDirection: "column",
          alignItems: "center",
          justifyContent: "space-between",
          opacity: interpolate(enterSpring, [0, 0.4], [0, 1], {
            extrapolateRight: "clamp",
          }),
          transform: `scale(${interpolate(enterSpring, [0, 1], [0.95, 1])})`,
        }}
      >
        {/* 上方实时可用针脚读数 */}
        <div style={{ textAlign: "center" }}>
          <div
            style={{
              fontFamily: FONT_FAMILY.mono,
              fontSize: 20,
              fontWeight: 700,
              letterSpacing: "0.08em",
              color: COLORS.accentCyan,
              marginBottom: 8,
            }}
          >
            X-RAY PINOUT · 24 → 4~6 PINS
          </div>
          <div
            style={{
              fontFamily: FONT_FAMILY.mono,
              fontSize: 82,
              fontWeight: 900,
              fontVariantNumeric: "tabular-nums",
              lineHeight: 1.05,
              color: dropProgress > 0.75 ? accentColor : COLORS.textPrimary,
            }}
          >
            {livePins}
            <span
              style={{
                fontFamily: FONT_FAMILY.zh,
                fontSize: 34,
                fontWeight: 700,
                marginLeft: 10,
                color: COLORS.textSecondary,
              }}
            >
              / 24 针导通
            </span>
          </div>
        </div>

        {/* 中央 X 光 24 车道收费站矩阵 */}
        <div
          style={{
            width: "100%",
            borderRadius: 22,
            backgroundColor: COLORS.bgPrimary,
            border: `1.5px solid ${COLORS.borderSubtle}`,
            padding: "26px 22px",
            boxSizing: "border-box",
            display: "flex",
            flexDirection: "column",
            gap: 16,
          }}
        >
          {[topPins, botPins].map((row, rIdx) => (
            <div
              key={rIdx}
              style={{
                display: "grid",
                gridTemplateColumns: "repeat(12, 1fr)",
                gap: 8,
              }}
            >
              {row.map((pin) => {
                const kept = isKeptPin(pin.id);
                const emptyProgress = kept ? 0 : dropProgress;
                const laneOpacity = kept
                  ? 0.82 + pulse * 0.18
                  : interpolate(emptyProgress, [0, 1], [0.9, 0.2]);
                return (
                  <div
                    key={pin.id}
                    style={{
                      height: 92,
                      borderRadius: 10,
                      border: kept
                        ? `1.5px solid ${accentColor}`
                        : emptyProgress > 0.45
                          ? `1.5px dashed ${COLORS.progressDotInactive}`
                          : `1.5px solid ${COLORS.accentBlueBorder}`,
                      backgroundColor: kept
                        ? COLORS.accentYellowBg
                        : emptyProgress > 0.45
                          ? COLORS.terminalBg
                          : COLORS.accentBlueBg,
                      display: "flex",
                      flexDirection: "column",
                      alignItems: "center",
                      justifyContent: "space-between",
                      padding: "8px 2px",
                      boxSizing: "border-box",
                      opacity: laneOpacity,
                    }}
                  >
                    <span
                      style={{
                        fontFamily: FONT_FAMILY.mono,
                        fontSize: 13,
                        fontWeight: 700,
                        color: kept ? accentColor : COLORS.textSecondary,
                      }}
                    >
                      {pin.id}
                    </span>
                    <div
                      style={{
                        width: kept ? 4 : 2,
                        height: 28,
                        borderRadius: 2,
                        backgroundColor: kept
                          ? accentColor
                          : emptyProgress > 0.45
                            ? "rgba(148, 163, 184, 0.22)"
                            : COLORS.accentCyan,
                      }}
                    />
                    <span
                      style={{
                        fontFamily: FONT_FAMILY.mono,
                        fontSize: 11,
                        fontWeight: 600,
                        color: kept ? COLORS.textPrimary : COLORS.textSecondary,
                      }}
                    >
                      {kept ? pin.name : emptyProgress > 0.65 ? "空" : pin.name}
                    </span>
                  </div>
                );
              })}
            </div>
          ))}
        </div>

        {/* 底部结论胶囊 */}
        <div
          style={{
            opacity: interpolate(
              frame,
              [beat2Start - 4, beat2Start + 8],
              [0.38, 1],
              { extrapolateLeft: "clamp", extrapolateRight: "clamp" }
            ),
            transform: `translate3d(0, ${interpolate(lockSpring, [0, 1], [12, 0])}px, 0) scale(${interpolate(lockSpring, [0, 1], [0.95, 1])})`,
          }}
        >
          <div
            style={{
              padding: "16px 34px",
              borderRadius: 999,
              backgroundColor: COLORS.bgPrimary,
              border: `2px solid ${lockSpring > 0.2 ? accentColor : COLORS.borderSubtle}`,
              boxShadow: BENTO_CARD_SHADOW,
            }}
          >
            <span
              style={{
                fontFamily: FONT_FAMILY.zh,
                fontSize: 32,
                fontWeight: 800,
                color: lockSpring > 0.2 ? accentColor : COLORS.textPrimary,
              }}
            >
              {metricLabel}
            </span>
          </div>
        </div>
      </div>
    </>
  );
};

/**
 * 电脑全功能 C 口连便携屏测试舞台（full_function_port_screen_test）：
 * Beat 1（0~36%）：待测线一端插【电脑全功能C口】，另一端连便携屏，视频信号脉冲沿24针通道发送；
 * Beat 2（36%~72%）：便携屏点亮画面，读数由4跃升至24，明确标注“亮屏=24针视频通”（不暗示100W）；
 * Beat 3（72%~100%）：线头弹出亮蓝“全功能视频线”标签贴纸，底部锁定结论胶囊。
 */
const ScreenTestStage: React.FC<{
  metricLabel: string;
  accentColor: string;
  totalFrames: number;
  soundEnabled: boolean;
}> = ({ metricLabel, accentColor, totalFrames, soundEnabled }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const beat2Start = Math.max(18, Math.round(totalFrames * 0.36));
  const beat3Start = Math.max(beat2Start + 18, Math.round(totalFrames * 0.72));

  const enterSpring = spring({ frame, fps, config: SPRING_CRISP });
  const signalProgress = interpolate(
    frame,
    [8, beat2Start],
    [0, 1],
    {
      extrapolateLeft: "clamp",
      extrapolateRight: "clamp",
      easing: EASE_OUT_CUBIC,
    }
  );
  const screenOnSpring =
    frame < beat2Start
      ? 0
      : spring({ frame: frame - beat2Start, fps, config: SPRING_HEAVY });
  const tagSpring =
    frame < beat3Start
      ? 0
      : spring({ frame: frame - beat3Start, fps, config: SPRING_CRISP });

  const livePins = Math.round(interpolate(signalProgress, [0, 1], [4, 24]));
  const pulseX = ((frame % 36) / 36) * 100;

  return (
    <>
      <MicroSfx
        type="ding"
        atFrame={beat2Start}
        volume={0.44}
        muted={!soundEnabled}
      />
      <MicroSfx
        type="pop"
        atFrame={beat3Start}
        volume={0.44}
        muted={!soundEnabled}
      />
      <div
        style={{
          position: "absolute",
          left: SAFE_MARGIN_X,
          top: LAYOUT.stageTop + 90,
          width: CONTENT_WIDTH,
          height: 780,
          borderRadius: 28,
          backgroundColor: COLORS.bgSurface,
          border: `1.5px solid ${screenOnSpring > 0.2 ? accentColor : COLORS.borderSubtle}`,
          boxShadow: BENTO_CARD_SHADOW,
          padding: "38px 36px",
          boxSizing: "border-box",
          display: "flex",
          flexDirection: "column",
          alignItems: "center",
          justifyContent: "space-between",
          opacity: interpolate(enterSpring, [0, 0.4], [0, 1], {
            extrapolateRight: "clamp",
          }),
          transform: `scale(${interpolate(enterSpring, [0, 1], [0.95, 1])})`,
        }}
      >
        {/* 顶部通道读数 */}
        <div style={{ textAlign: "center" }}>
          <div
            style={{
              fontFamily: FONT_FAMILY.mono,
              fontSize: 20,
              fontWeight: 700,
              letterSpacing: "0.08em",
              color: accentColor,
              marginBottom: 8,
            }}
          >
            DP ALT MODE · VIDEO CHANNEL TEST
          </div>
          <div
            style={{
              fontFamily: FONT_FAMILY.mono,
              fontSize: 74,
              fontWeight: 900,
              fontVariantNumeric: "tabular-nums",
              lineHeight: 1.05,
              color: screenOnSpring > 0.2 ? accentColor : COLORS.textPrimary,
            }}
          >
            {livePins}
            <span
              style={{
                fontFamily: FONT_FAMILY.zh,
                fontSize: 32,
                fontWeight: 700,
                marginLeft: 10,
                color: COLORS.textSecondary,
              }}
            >
              针视频通道
            </span>
          </div>
        </div>

        {/* 中央连接示意图：电脑全功能C口 ──[待测线+标签]──> 便携屏 */}
        <div
          style={{
            width: "100%",
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            gap: 16,
            padding: "20px 10px",
            boxSizing: "border-box",
          }}
        >
          {/* 左侧：电脑全功能C口 */}
          <div
            style={{
              width: 248,
              height: 250,
              borderRadius: 20,
              backgroundColor: COLORS.bgPrimary,
              border: `2px solid ${accentColor}`,
              display: "flex",
              flexDirection: "column",
              alignItems: "center",
              justifyContent: "center",
              gap: 14,
              padding: "16px",
              boxSizing: "border-box",
            }}
          >
            <svg width="96" height="68" viewBox="0 0 96 68" fill="none">
              <rect
                x="12"
                y="6"
                width="72"
                height="46"
                rx="6"
                stroke={accentColor}
                strokeWidth="3"
                fill={COLORS.accentBlueBg}
              />
              <path
                d="M4 58 H92"
                stroke={COLORS.textSecondary}
                strokeWidth="4"
                strokeLinecap="round"
              />
              <circle cx="48" cy="29" r="8" fill={accentColor} opacity="0.85" />
            </svg>
            <div
              style={{
                fontFamily: FONT_FAMILY.zh,
                fontSize: 25,
                fontWeight: 800,
                color: COLORS.textPrimary,
                textAlign: "center",
              }}
            >
              电脑全功能C口
            </div>
            <div
              style={{
                padding: "4px 12px",
                borderRadius: 999,
                backgroundColor: COLORS.accentBlueBg,
                fontFamily: FONT_FAMILY.mono,
                fontSize: 15,
                fontWeight: 700,
                color: accentColor,
              }}
            >
              TX/RX VIDEO OUT
            </div>
          </div>

          {/* 中间：视频通道脉冲 + Beat 3 标签贴纸 */}
          <div
            style={{
              flex: 1,
              position: "relative",
              height: 180,
              display: "flex",
              flexDirection: "column",
              alignItems: "center",
              justifyContent: "center",
            }}
          >
            <div
              style={{
                width: "100%",
                height: 10,
                borderRadius: 999,
                backgroundColor: COLORS.progressTrackBg,
                position: "relative",
                overflow: "hidden",
              }}
            >
              <div
                style={{
                  width: `${Math.round(signalProgress * 100)}%`,
                  height: "100%",
                  backgroundColor: accentColor,
                }}
              />
              <div
                style={{
                  position: "absolute",
                  top: -2,
                  left: `${pulseX}%`,
                  width: 36,
                  height: 14,
                  borderRadius: 999,
                  backgroundColor: COLORS.textPrimary,
                  boxShadow: `0 0 16px ${accentColor}`,
                  opacity: signalProgress > 0.2 ? 0.95 : 0,
                }}
              />
            </div>

            {tagSpring > 0.02 ? (
              <div
                style={{
                  marginTop: 22,
                  padding: "10px 20px",
                  borderRadius: 12,
                  backgroundColor: accentColor,
                  color: COLORS.textOnAccent,
                  fontFamily: FONT_FAMILY.zh,
                  fontSize: 24,
                  fontWeight: 900,
                  boxShadow: BENTO_CARD_SHADOW,
                  opacity: tagSpring,
                  transform: `scale(${interpolate(tagSpring, [0, 1], [0.75, 1])})`,
                  whiteSpace: "nowrap",
                }}
              >
                全功能视频线
              </div>
            ) : (
              <div
                style={{
                  marginTop: 22,
                  fontFamily: FONT_FAMILY.zh,
                  fontSize: 22,
                  fontWeight: 700,
                  color: COLORS.textSecondary,
                }}
              >
                视频信号传输中
              </div>
            )}
          </div>

          {/* 右侧：便携屏 */}
          <div
            style={{
              width: 248,
              height: 250,
              borderRadius: 20,
              backgroundColor:
                screenOnSpring > 0.3
                  ? COLORS.accentBlueBg
                  : COLORS.bgPrimary,
              border: `2px solid ${screenOnSpring > 0.3 ? COLORS.accentGreen : COLORS.borderSubtle}`,
              boxShadow: BENTO_CARD_SHADOW,
              display: "flex",
              flexDirection: "column",
              alignItems: "center",
              justifyContent: "center",
              gap: 14,
              padding: "16px",
              boxSizing: "border-box",
            }}
          >
            <div
              style={{
                width: 144,
                height: 92,
                borderRadius: 10,
                border: `2.5px solid ${screenOnSpring > 0.3 ? accentColor : COLORS.textSecondary}`,
                backgroundColor:
                  screenOnSpring > 0.3
                    ? COLORS.accentBlueBg
                    : COLORS.terminalBg,
                display: "flex",
                alignItems: "center",
                justifyContent: "center",
                fontFamily: FONT_FAMILY.zh,
                fontSize: 22,
                fontWeight: 800,
                color:
                  screenOnSpring > 0.3 ? COLORS.accentBlue : COLORS.textSecondary,
              }}
            >
              {screenOnSpring > 0.3 ? "已亮屏 ✓" : "黑屏等待"}
            </div>
            <div
              style={{
                fontFamily: FONT_FAMILY.zh,
                fontSize: 25,
                fontWeight: 800,
                color: COLORS.textPrimary,
              }}
            >
              便携屏
            </div>
            <div
              style={{
                fontFamily: FONT_FAMILY.zh,
                fontSize: 18,
                fontWeight: 700,
                color:
                  screenOnSpring > 0.3
                    ? COLORS.accentGreen
                    : COLORS.textSecondary,
              }}
            >
              {screenOnSpring > 0.3 ? "24针视频通" : "检测引脚中"}
            </div>
          </div>
        </div>

        {/* 底部结论高亮条 */}
        <div
          style={{
            opacity: interpolate(
              frame,
              [beat2Start - 4, beat2Start + 8],
              [0.42, 1],
              { extrapolateLeft: "clamp", extrapolateRight: "clamp" }
            ),
            transform: `scale(${interpolate(screenOnSpring, [0, 1], [0.95, 1])})`,
          }}
        >
          <div
            style={{
              padding: "16px 34px",
              borderRadius: 999,
              backgroundColor: COLORS.bgPrimary,
              border: `2px solid ${screenOnSpring > 0.2 ? accentColor : COLORS.borderSubtle}`,
              boxShadow: BENTO_CARD_SHADOW,
            }}
          >
            <span
              style={{
                fontFamily: FONT_FAMILY.zh,
                fontSize: 30,
                fontWeight: 800,
                color: screenOnSpring > 0.2 ? accentColor : COLORS.textPrimary,
              }}
            >
              {metricLabel}
            </span>
          </div>
        </div>
      </div>
    </>
  );
};

/**
 * 3.7V 升压 5V 水箱能量守恒压缩舞台（当 beer_charge 传入降序 dynamicRange 如 [10000, 7400] 时触发）：
 * Beat 1（0~28%）：左侧 3.7V 蓝光大水箱满载 startVal（10000mAh / 37Wh）；
 * Beat 2（28%~68%）：水流经过中间 5V 升压泵管道加压，颗粒流动 + 右侧等效容量随能量守恒压缩至 endVal；
 * Beat 3（68%~100%）：右侧读数锁定 endVal（7400mAh）并点亮顶部与底部结论胶囊，粒子保持柔和脉冲。
 */
const VoltageBoostStage: React.FC<{
  metricLabel: string;
  accentColor: string;
  startVal: number;
  endVal: number;
  totalFrames: number;
  soundEnabled: boolean;
}> = ({
  metricLabel,
  accentColor,
  startVal,
  endVal,
  totalFrames,
  soundEnabled,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const beat2Start = Math.max(18, Math.round(totalFrames * 0.28));
  const beat3Start = Math.max(beat2Start + 24, Math.round(totalFrames * 0.68));

  const enterSpring = spring({ frame, fps, config: SPRING_CRISP });
  const pumpProgress = interpolate(
    frame,
    [beat2Start, beat3Start],
    [0, 1],
    {
      extrapolateLeft: "clamp",
      extrapolateRight: "clamp",
      easing: EASE_OUT_CUBIC,
    }
  );
  const lockSpring =
    frame < beat3Start
      ? 0
      : spring({
          frame: frame - beat3Start,
          fps,
          config: SPRING_HEAVY,
        });

  const leftLevel = interpolate(pumpProgress, [0, 1], [1, 0.72]);
  const rightLevel = interpolate(pumpProgress, [0, 1], [0.06, endVal / Math.max(1, startVal)]);
  const liveOutputVal = Math.round(
    interpolate(pumpProgress, [0, 1], [startVal, endVal])
  );
  const pulse = 0.5 + 0.5 * Math.sin((frame / fps) * Math.PI * 2.4);

  const flowParticles = useMemo(
    () =>
      Array.from({ length: 14 }, (_, i) => ({
        id: i,
        offset: i / 14,
        yJitter: (random(`vb-yj-${i}`) - 0.5) * 14,
        r: 4 + random(`vb-r-${i}`) * 3,
      })),
    []
  );

  const stageW = CONTENT_WIDTH;
  const stageH = 740;
  const subBadge = frame >= beat3Start ? `剩 ${endVal}mAh` : "3.7V → 5V";

  return (
    <>
      <MicroSfx
        type="click"
        atFrame={beat2Start}
        volume={0.42}
        muted={!soundEnabled}
      />
      <MicroSfx
        type="ding"
        atFrame={beat3Start}
        volume={0.45}
        muted={!soundEnabled}
      />

      <TopMetricHeader
        label={metricLabel}
        accentColor={frame >= beat3Start ? COLORS.accentYellow : accentColor}
        subBadge={subBadge}
      />

      <div
        style={{
          position: "absolute",
          left: SAFE_MARGIN_X,
          top: 258,
          width: stageW,
          height: stageH,
          borderRadius: 28,
          backgroundColor: COLORS.bgSurface,
          border: `1.5px solid ${lockSpring > 0.2 ? COLORS.accentYellow : COLORS.borderSubtle}`,
          boxShadow: BENTO_CARD_SHADOW,
          padding: "36px 34px",
          boxSizing: "border-box",
          display: "flex",
          flexDirection: "column",
          alignItems: "center",
          justifyContent: "space-between",
          opacity: interpolate(enterSpring, [0, 0.4], [0, 1], {
            extrapolateRight: "clamp",
          }),
          transform: `scale(${interpolate(enterSpring, [0, 1], [0.95, 1])})`,
        }}
      >
        {/* 顶部物理换算锚点 */}
        <div
          style={{
            display: "flex",
            alignItems: "center",
            gap: 14,
            padding: "8px 22px",
            borderRadius: 999,
            backgroundColor: COLORS.bgPrimary,
            border: `1px solid ${COLORS.borderSubtle}`,
          }}
        >
          <span
            style={{
              fontFamily: FONT_FAMILY.mono,
              fontSize: 22,
              fontWeight: 700,
              color: accentColor,
            }}
          >
            3.7V × 10Ah = 37Wh
          </span>
          <span style={{ color: COLORS.textSecondary, fontSize: 20 }}>➔</span>
          <span
            style={{
              fontFamily: FONT_FAMILY.mono,
              fontSize: 22,
              fontWeight: 700,
              color: COLORS.accentYellow,
            }}
          >
            37Wh ÷ 5V = {endVal}mAh
          </span>
        </div>

        {/* 中央三段式水箱加压舞台：3.7V 大水箱 ──[5V 升压泵]──> 5V 输出量杯 */}
        <div
          style={{
            width: "100%",
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            gap: 14,
          }}
        >
          {/* 左侧：3.7V 电芯水箱 */}
          <div
            style={{
              width: 274,
              display: "flex",
              flexDirection: "column",
              alignItems: "center",
              gap: 12,
            }}
          >
            <div
              style={{
                fontFamily: FONT_FAMILY.zh,
                fontSize: 24,
                fontWeight: 800,
                color: accentColor,
              }}
            >
              3.7V 电芯水箱
            </div>
            <div
              style={{
                position: "relative",
                width: 230,
                height: 350,
                borderRadius: 24,
                backgroundColor: COLORS.bgPrimary,
                border: `2px solid ${accentColor}`,
                overflow: "hidden",
                boxShadow: "0 0 36px rgba(56, 189, 248, 0.16)",
              }}
            >
              <div
                style={{
                  position: "absolute",
                  left: 0,
                  right: 0,
                  bottom: 0,
                  height: `${Math.round(leftLevel * 100)}%`,
                  backgroundColor: accentColor,
                  opacity: 0.28,
                }}
              />
              <div
                style={{
                  position: "absolute",
                  left: 0,
                  right: 0,
                  bottom: `${Math.round(leftLevel * 100)}%`,
                  height: 4,
                  backgroundColor: accentColor,
                }}
              />
              <div
                style={{
                  position: "absolute",
                  inset: 0,
                  display: "flex",
                  flexDirection: "column",
                  alignItems: "center",
                  justifyContent: "center",
                  gap: 6,
                }}
              >
                <span
                  style={{
                    fontFamily: FONT_FAMILY.mono,
                    fontSize: 44,
                    fontWeight: 900,
                    fontVariantNumeric: "tabular-nums",
                    color: COLORS.textPrimary,
                  }}
                >
                  {startVal}
                </span>
                <span
                  style={{
                    fontFamily: FONT_FAMILY.mono,
                    fontSize: 20,
                    fontWeight: 700,
                    color: accentColor,
                  }}
                >
                  mAh @ 3.7V
                </span>
              </div>
            </div>
          </div>

          {/* 中央：5V 升压泵管道 */}
          <div
            style={{
              flex: 1,
              height: 220,
              display: "flex",
              flexDirection: "column",
              alignItems: "center",
              justifyContent: "center",
              gap: 14,
            }}
          >
            <div
              style={{
                padding: "10px 18px",
                borderRadius: 14,
                backgroundColor:
                  pumpProgress > 0.1
                    ? "rgba(250, 204, 21, 0.16)"
                    : "rgba(56, 189, 248, 0.14)",
                border: `1.5px solid ${
                  pumpProgress > 0.1 ? COLORS.accentYellow : accentColor
                }`,
                fontFamily: FONT_FAMILY.zh,
                fontSize: 23,
                fontWeight: 800,
                color:
                  pumpProgress > 0.1 ? COLORS.accentYellow : COLORS.textPrimary,
                transform: `scale(${1 + pulse * 0.03})`,
                whiteSpace: "nowrap",
              }}
            >
              5V 升压泵
            </div>

            <svg width="100%" height="56" viewBox="0 0 240 56">
              <rect
                x="4"
                y="18"
                width="232"
                height="20"
                rx="10"
                fill={COLORS.bgPrimary}
                stroke={COLORS.borderSubtle}
                strokeWidth="2"
              />
              {flowParticles.map((p) => {
                const progress = ((frame / 42 + p.offset) % 1);
                const px = 14 + progress * 212;
                const py = 28 + p.yJitter * 0.45;
                const isAfterPump = progress > 0.5;
                return (
                  <circle
                    key={p.id}
                    cx={px}
                    cy={py}
                    r={p.r}
                    fill={isAfterPump ? COLORS.accentYellow : accentColor}
                    opacity={pumpProgress > 0.02 ? 0.88 : 0.35}
                  />
                );
              })}
            </svg>

            <div
              style={{
                fontFamily: FONT_FAMILY.zh,
                fontSize: 20,
                fontWeight: 700,
                color: COLORS.textSecondary,
                whiteSpace: "nowrap",
              }}
            >
              {pumpProgress > 0.15 ? "电压↑ · 毫安压缩" : "准备升压换算"}
            </div>
          </div>

          {/* 右侧：5V 升压输出水箱 */}
          <div
            style={{
              width: 274,
              display: "flex",
              flexDirection: "column",
              alignItems: "center",
              gap: 12,
            }}
          >
            <div
              style={{
                fontFamily: FONT_FAMILY.zh,
                fontSize: 24,
                fontWeight: 800,
                color:
                  lockSpring > 0.2 ? COLORS.accentYellow : COLORS.textPrimary,
              }}
            >
              5V 升压输出
            </div>
            <div
              style={{
                position: "relative",
                width: 230,
                height: 350,
                borderRadius: 24,
                backgroundColor: COLORS.bgPrimary,
                border: `2.5px solid ${
                  lockSpring > 0.2 ? COLORS.accentYellow : COLORS.borderSubtle
                }`,
                overflow: "hidden",
                boxShadow:
                  lockSpring > 0.2
                    ? "0 0 40px rgba(250, 204, 21, 0.24)"
                    : "none",
              }}
            >
              {/* 原 10000 刻度虚线 */}
              <div
                style={{
                  position: "absolute",
                  left: 16,
                  right: 16,
                  top: 24,
                  borderTop: "1.5px dashed rgba(148, 163, 184, 0.35)",
                }}
              />
              <div
                style={{
                  position: "absolute",
                  left: 0,
                  right: 0,
                  bottom: 0,
                  height: `${Math.round(rightLevel * 100)}%`,
                  backgroundColor:
                    lockSpring > 0.2 ? COLORS.accentYellow : accentColor,
                  opacity: 0.32,
                }}
              />
              <div
                style={{
                  position: "absolute",
                  left: 0,
                  right: 0,
                  bottom: `${Math.round(rightLevel * 100)}%`,
                  height: 4,
                  backgroundColor:
                    lockSpring > 0.2 ? COLORS.accentYellow : accentColor,
                }}
              />
              <div
                style={{
                  position: "absolute",
                  inset: 0,
                  display: "flex",
                  flexDirection: "column",
                  alignItems: "center",
                  justifyContent: "center",
                  gap: 6,
                }}
              >
                <span
                  style={{
                    fontFamily: FONT_FAMILY.mono,
                    fontSize: 48,
                    fontWeight: 900,
                    fontVariantNumeric: "tabular-nums",
                    color:
                      lockSpring > 0.2
                        ? COLORS.accentYellow
                        : COLORS.textPrimary,
                  }}
                >
                  {liveOutputVal}
                </span>
                <span
                  style={{
                    fontFamily: FONT_FAMILY.mono,
                    fontSize: 20,
                    fontWeight: 700,
                    color:
                      lockSpring > 0.2
                        ? COLORS.accentYellow
                        : COLORS.textSecondary,
                  }}
                >
                  mAh @ 5V
                </span>
              </div>
            </div>
          </div>
        </div>

        {/* 底部结论胶囊 */}
        <div
          style={{
            opacity: interpolate(
              frame,
              [beat2Start - 4, beat2Start + 10],
              [0.45, 1],
              { extrapolateLeft: "clamp", extrapolateRight: "clamp" }
            ),
            transform: `scale(${interpolate(lockSpring, [0, 1], [0.96, 1.02])})`,
          }}
        >
          <div
            style={{
              padding: "14px 32px",
              borderRadius: 999,
              backgroundColor: COLORS.bgPrimary,
              border: `2px solid ${
                lockSpring > 0.2 ? COLORS.accentYellow : accentColor
              }`,
              boxShadow: BENTO_CARD_SHADOW,
            }}
          >
            <span
              style={{
                fontFamily: FONT_FAMILY.zh,
                fontSize: 30,
                fontWeight: 800,
                color:
                  lockSpring > 0.2 ? COLORS.accentYellow : COLORS.textPrimary,
              }}
            >
              {`功率守恒换算：电量压缩至 ${Math.round((endVal / Math.max(1, startVal)) * 100)}%`}
            </span>
          </div>
        </div>
      </div>
    </>
  );
};

/**
 * 锁电闸门与自适应刷新率表盘舞台（charge_lock_gate）：
 * Beat 1（0~25%）：像素电荷舱与青色机械闸门就位；
 * Beat 2（25%~52%）：底部手指上滑轨迹触发刷新率表盘飙升至 120Hz；
 * Beat 3（52%~78%）：手指停驻，闸门干脆闭合锁死电荷粒子，表盘回落至 1Hz 平稳呼吸；
 * Beat 4（78%~100%）：亮出底部绿标「120Hz → 1Hz」与「省约 20%」。
 */
const ChargeLockGateStage: React.FC<{
  metricLabel: string;
  accentColor: string;
  totalFrames: number;
  soundEnabled: boolean;
}> = ({ metricLabel, accentColor, totalFrames, soundEnabled }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const beat2Start = Math.max(14, Math.round(totalFrames * 0.25));
  const beat3Start = Math.max(beat2Start + 18, Math.round(totalFrames * 0.52));
  const beat4Start = Math.max(beat3Start + 16, Math.round(totalFrames * 0.78));

  const enterSpring = spring({ frame, fps, config: SPRING_CRISP });
  const swipeProg = interpolate(frame, [beat2Start, beat3Start - 6], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
    easing: EASE_OUT_CUBIC,
  });
  const lockSpring =
    frame < beat3Start
      ? 0
      : spring({
          frame: frame - beat3Start,
          fps,
          config: SPRING_HEAVY,
        });
  const badgeSpring =
    frame < beat4Start
      ? 0
      : spring({
          frame: frame - beat4Start,
          fps,
          config: SPRING_CRISP,
        });

  // 刷新率读数：Beat 1 保持 60Hz -> Beat 2 飙到 120Hz -> Beat 3 锁死后降至 1Hz
  const currentHz =
    frame < beat2Start
      ? Math.round(interpolate(enterSpring, [0, 1], [60, 60]))
      : frame < beat3Start
        ? Math.round(interpolate(swipeProg, [0, 1], [60, 120]))
        : Math.max(1, Math.round(interpolate(lockSpring, [0, 1], [120, 1])));

  const isLocked = lockSpring > 0.35;
  const isSurging = frame >= beat2Start && !isLocked;
  const activeTone = isLocked
    ? accentColor
    : isSurging
      ? COLORS.accentCyan
      : COLORS.textPrimary;

  // 表盘角度 (-120° 到 +120°)
  const dialRatio = (currentHz - 1) / 119;
  const needleAngleDeg = -120 + dialRatio * 240;
  const needleRad = ((needleAngleDeg - 90) * Math.PI) / 180;
  const dialCx = 660;
  const dialCy = 310;
  const needleLen = 112;
  const nx = dialCx + Math.cos(needleRad) * needleLen;
  const ny = dialCy + Math.sin(needleRad) * needleLen;

  const breath = 0.5 + 0.5 * Math.sin((frame / fps) * Math.PI * (isLocked ? 1.4 : 4.2));

  const particles = useMemo(
    () =>
      Array.from({ length: 14 }, (_, i) => ({
        id: i,
        bx: 150 + (i % 4) * 52 + random(`clg-x-${i}`) * 14,
        by: 275 + Math.floor(i / 4) * 44 + random(`clg-y-${i}`) * 10,
        phase: random(`clg-p-${i}`) * Math.PI * 2,
      })),
    []
  );

  // 闸门下压闭合位移 (0=开启高悬, 1=闭合锁死)
  const gateDrop = interpolate(lockSpring, [0, 1], [0, 64]);

  return (
    <>
      <MicroSfx
        type="whoosh"
        atFrame={beat2Start}
        volume={0.4}
        muted={!soundEnabled}
      />
      <MicroSfx
        type="click"
        atFrame={beat3Start}
        volume={0.48}
        muted={!soundEnabled}
      />
      <MicroSfx
        type="pop"
        atFrame={beat4Start}
        volume={0.44}
        muted={!soundEnabled}
      />

      <div
        style={{
          position: "absolute",
          left: SAFE_MARGIN_X,
          top: LAYOUT.stageTop + 70,
          width: CONTENT_WIDTH,
          height: 840,
          borderRadius: 28,
          backgroundColor: COLORS.bgSurface,
          border: `1.5px solid ${isLocked ? accentColor : COLORS.borderSubtle}`,
          boxShadow: BENTO_CARD_SHADOW,
          overflow: "hidden",
          opacity: interpolate(enterSpring, [0, 0.35], [0, 1], {
            extrapolateRight: "clamp",
          }),
          transform: `scale(${interpolate(enterSpring, [0, 1], [0.95, 1])})`,
        }}
      >
        {/* 顶部状态标签 */}
        <div
          style={{
            position: "absolute",
            top: 34,
            left: 40,
            right: 40,
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
          }}
        >
          <div
            style={{
              padding: "10px 22px",
              borderRadius: 999,
              backgroundColor: COLORS.bgPrimary,
              border: `1.5px solid ${COLORS.accentCyan}`,
              fontFamily: FONT_FAMILY.zh,
              fontSize: 24,
              fontWeight: 800,
              color: COLORS.accentCyan,
            }}
          >
            {isLocked ? "锁电闸门 · 已闭合锁存" : "锁电闸门 · 预备动态变频"}
          </div>
          <div
            style={{
              padding: "10px 22px",
              borderRadius: 999,
              backgroundColor: isLocked
                ? "rgba(34, 197, 94, 0.16)"
                : "rgba(56, 189, 248, 0.16)",
              border: `1.5px solid ${activeTone}`,
              fontFamily: FONT_FAMILY.mono,
              fontSize: 26,
              fontWeight: 900,
              color: activeTone,
            }}
          >
            {`${currentHz} Hz`}
          </div>
        </div>

        <svg width={CONTENT_WIDTH} height={820} viewBox={`0 0 ${CONTENT_WIDTH} 820`}>
          {/* 左侧：像素电荷舱 + 机械锁电闸门 */}
          <rect
            x={92}
            y={220}
            width={296}
            height={260}
            rx={24}
            fill={COLORS.bgPrimary}
            stroke={isLocked ? accentColor : COLORS.accentCyan}
            strokeWidth={2.5}
          />
          <text
            x={240}
            y={520}
            textAnchor="middle"
            fill={COLORS.textSecondary}
            fontFamily={FONT_FAMILY.zh}
            fontSize={24}
            fontWeight={700}
          >
            像素电荷舱
          </text>

          {/* 舱内电荷粒子：未锁定时快速躁动，锁定后平稳呼吸 */}
          {particles.map((p) => {
            const amp = isLocked ? 2 : isSurging ? 14 : 7;
            const spd = isLocked ? 1.5 : 7.5;
            const px = p.bx + Math.sin((frame / fps) * spd + p.phase) * amp;
            const py = p.by + Math.cos((frame / fps) * spd + p.phase) * amp * 0.65;
            return (
              <circle
                key={p.id}
                cx={px}
                cy={py}
                r={isLocked ? 8.5 : 7}
                fill={isLocked ? accentColor : COLORS.accentCyan}
                opacity={isLocked ? 0.78 + breath * 0.22 : 0.85}
              />
            );
          })}

          {/* 上方青色机械闸门（Beat 3 下落锁死通道） */}
          <g transform={`translate(0, ${gateDrop.toFixed(1)})`}>
            <rect
              x={116}
              y={146}
              width={248}
              height={34}
              rx={10}
              fill={isLocked ? accentColor : COLORS.accentCyan}
              opacity={0.92}
            />
            <rect
              x={216}
              y={114}
              width={48}
              height={36}
              rx={8}
              fill={COLORS.bgPrimary}
              stroke={isLocked ? accentColor : COLORS.accentCyan}
              strokeWidth={2.5}
            />
            <line
              x1={150}
              y1={163}
              x2={330}
              y2={163}
              stroke={COLORS.textOnAccent}
              strokeWidth={4}
              strokeDasharray="16 10"
            />
          </g>

          {/* 左下方：抽象手指滑动轨迹 */}
          <rect
            x={108}
            y={566}
            width={264}
            height={68}
            rx={34}
            fill={COLORS.bgPrimary}
            stroke={COLORS.borderSubtle}
            strokeWidth={1.5}
          />
          {(() => {
            const fingerX = isLocked
              ? 320
              : 148 + swipeProg * 172;
            return (
              <>
                <line
                  x1={148}
                  y1={600}
                  x2={fingerX}
                  y2={600}
                  stroke={isLocked ? accentColor : COLORS.accentCyan}
                  strokeWidth={5}
                  strokeLinecap="round"
                  opacity={0.75}
                />
                <circle
                  cx={fingerX}
                  cy={600}
                  r={16}
                  fill={isLocked ? accentColor : COLORS.accentCyan}
                  opacity={0.95}
                />
                <text
                  x={240}
                  y={666}
                  textAnchor="middle"
                  fill={isLocked ? accentColor : COLORS.textSecondary}
                  fontFamily={FONT_FAMILY.zh}
                  fontSize={22}
                  fontWeight={700}
                >
                  {isLocked
                    ? "手指停驻 · 咔嗒锁住"
                    : isSurging
                      ? "手指上滑 · 飙升 120Hz"
                      : "触控待机"}
                </text>
              </>
            );
          })()}

          {/* 右侧：刷新率弧形仪表盘 */}
          <circle
            cx={dialCx}
            cy={dialCy}
            r={154}
            fill={COLORS.bgPrimary}
            stroke={isLocked ? accentColor : isSurging ? COLORS.accentCyan : COLORS.borderSubtle}
            strokeWidth={3}
          />
          <circle
            cx={dialCx}
            cy={dialCy}
            r={132}
            fill="none"
            stroke={COLORS.progressTrackBg}
            strokeWidth={12}
            strokeDasharray="552 830"
            transform={`rotate(150 ${dialCx} ${dialCy})`}
            strokeLinecap="round"
          />
          <line
            x1={dialCx}
            y1={dialCy}
            x2={nx}
            y2={ny}
            stroke={activeTone}
            strokeWidth={8}
            strokeLinecap="round"
          />
          <circle cx={dialCx} cy={dialCy} r={14} fill={activeTone} />

          <text
            x={dialCx}
            y={dialCy + 84}
            textAnchor="middle"
            fill={activeTone}
            fontFamily={FONT_FAMILY.mono}
            fontSize={48}
            fontWeight={900}
          >
            {`${currentHz}Hz`}
          </text>
          <text
            x={dialCx}
            y={520}
            textAnchor="middle"
            fill={isLocked ? accentColor : COLORS.textSecondary}
            fontFamily={FONT_FAMILY.zh}
            fontSize={24}
            fontWeight={700}
          >
            {isLocked ? "静止偷懒 · 每秒仅 1 次" : "高频响应状态"}
          </text>
        </svg>

        {/* Beat 4 底部亮绿指标胶囊 */}
        <div
          style={{
            position: "absolute",
            bottom: 36,
            left: 48,
            right: 48,
            display: "flex",
            justifyContent: "center",
            gap: 18,
            opacity: interpolate(
              frame,
              [beat4Start - 6, beat4Start + 8],
              [0.35, 1],
              { extrapolateLeft: "clamp", extrapolateRight: "clamp" }
            ),
            transform: `translate3d(0, ${interpolate(badgeSpring, [0, 1], [14, 0])}px, 0) scale(${interpolate(badgeSpring, [0, 1], [0.95, 1.02])})`,
          }}
        >
          <div
            style={{
              padding: "14px 30px",
              borderRadius: 999,
              backgroundColor: COLORS.bgPrimary,
              border: `2px solid ${isLocked ? accentColor : COLORS.borderSubtle}`,
              boxShadow: BENTO_CARD_SHADOW,
            }}
          >
            <span
              style={{
                fontFamily: FONT_FAMILY.mono,
                fontSize: 30,
                fontWeight: 900,
                color: isLocked ? accentColor : COLORS.textPrimary,
              }}
            >
              {metricLabel}
            </span>
          </div>
          <div
            style={{
              padding: "14px 28px",
              borderRadius: 999,
              backgroundColor: "rgba(34, 197, 94, 0.16)",
              border: `2px solid ${accentColor}`,
              boxShadow: BENTO_CARD_SHADOW,
              opacity: badgeSpring > 0.15 ? 1 : 0.4,
            }}
          >
            <span
              style={{
                fontFamily: FONT_FAMILY.zh,
                fontSize: 30,
                fontWeight: 800,
                color: accentColor,
              }}
            >
              省约 20%
            </span>
          </div>
        </div>
      </div>
    </>
  );
};

/**
 * 最高亮度与纯白画面耗电隐喻舞台（brightness_white_drain）：
 * Beat 1（0~48%）：太阳强光推动亮度滑条飙升至 100%，右侧垂直电量柱急速泄流变橙；
 * Beat 2（48%~100%）：高发光纯白像素矩阵全亮，电量柱转为红色警报并弹出「吃电大头」核心标。
 */
const BrightnessWhiteDrainStage: React.FC<{
  metricLabel: string;
  accentColor: string;
  totalFrames: number;
  soundEnabled: boolean;
}> = ({ metricLabel, accentColor, totalFrames, soundEnabled }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const beat2Start = Math.max(18, Math.round(totalFrames * 0.48));
  const enterSpring = spring({ frame, fps, config: SPRING_CRISP });

  const brightProg = interpolate(frame, [8, beat2Start - 4], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
    easing: EASE_OUT_CUBIC,
  });
  const whiteSpring =
    frame < beat2Start
      ? 0
      : spring({
          frame: frame - beat2Start,
          fps,
          config: SPRING_HEAVY,
        });

  const brightnessPct = Math.round(interpolate(brightProg, [0, 1], [42, 100]));
  const batteryPct =
    frame < beat2Start
      ? Math.round(interpolate(brightProg, [0, 1], [86, 44]))
      : Math.round(interpolate(whiteSpring, [0, 1], [44, 18]));

  const isAlert = whiteSpring > 0.25;
  const barColor = isAlert
    ? accentColor
    : brightProg > 0.45
      ? "#F97316"
      : COLORS.accentYellow;
  const flash = 0.65 + 0.35 * Math.sin((frame / fps) * Math.PI * 5);

  const matrixCells = useMemo(
    () =>
      Array.from({ length: 24 }, (_, idx) => ({
        id: idx,
        col: idx % 6,
        row: Math.floor(idx / 6),
      })),
    []
  );

  return (
    <>
      <MicroSfx
        type="whoosh"
        atFrame={8}
        volume={0.38}
        muted={!soundEnabled}
      />
      <MicroSfx
        type="pop"
        atFrame={beat2Start}
        volume={0.46}
        muted={!soundEnabled}
      />

      <div
        style={{
          position: "absolute",
          left: SAFE_MARGIN_X,
          top: LAYOUT.stageTop + 70,
          width: CONTENT_WIDTH,
          height: 840,
          borderRadius: 28,
          backgroundColor: COLORS.bgSurface,
          border: `1.5px solid ${isAlert ? accentColor : COLORS.borderSubtle}`,
          boxShadow: BENTO_CARD_SHADOW,
          overflow: "hidden",
          opacity: interpolate(enterSpring, [0, 0.35], [0, 1], {
            extrapolateRight: "clamp",
          }),
          transform: `scale(${interpolate(enterSpring, [0, 1], [0.95, 1])})`,
        }}
      >
        <div
          style={{
            position: "absolute",
            top: 34,
            left: 42,
            right: 42,
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
          }}
        >
          <div
            style={{
              padding: "10px 22px",
              borderRadius: 999,
              backgroundColor: COLORS.accentYellowBg,
              border: `1.5px solid ${COLORS.accentYellowBorder}`,
              fontFamily: FONT_FAMILY.zh,
              fontSize: 24,
              fontWeight: 800,
              color: COLORS.accentYellow,
            }}
          >
            {`户外亮度 ${brightnessPct}%`}
          </div>
          <div
            style={{
              padding: "10px 22px",
              borderRadius: 999,
              backgroundColor: isAlert
                ? COLORS.accentRedBg
                : "rgba(249, 115, 22, 0.14)",
              border: `1.5px solid ${barColor}`,
              fontFamily: FONT_FAMILY.mono,
              fontSize: 24,
              fontWeight: 900,
              color: barColor,
            }}
          >
            {`剩余电量 ${batteryPct}%`}
          </div>
        </div>

        <svg width={CONTENT_WIDTH} height={820} viewBox={`0 0 ${CONTENT_WIDTH} 820`}>
          {/* 太阳强光图标 + 亮度滑条 */}
          <g transform="translate(134, 180)">
            <circle cx={0} cy={0} r={22} fill="#F59E0B" opacity={0.95} />
            {Array.from({ length: 8 }, (_, i) => {
              const a = (i * Math.PI) / 4 + (frame / fps) * 0.6;
              return (
                <line
                  key={i}
                  x1={Math.cos(a) * 30}
                  y1={Math.sin(a) * 30}
                  x2={Math.cos(a) * 42}
                  y2={Math.sin(a) * 42}
                  stroke="#F59E0B"
                  strokeWidth={4}
                  strokeLinecap="round"
                />
              );
            })}
          </g>

          <rect
            x={206}
            y={164}
            width={410}
            height={32}
            rx={16}
            fill={COLORS.bgPrimary}
            stroke={COLORS.borderSubtle}
            strokeWidth={2}
          />
          <rect
            x={210}
            y={168}
            width={Math.max(40, Math.round(402 * (brightnessPct / 100)))}
            height={24}
            rx={12}
            fill={COLORS.accentYellow}
          />
          <text
            x={411}
            y={230}
            textAnchor="middle"
            fill={COLORS.textSecondary}
            fontFamily={FONT_FAMILY.zh}
            fontSize={22}
            fontWeight={700}
          >
            户外最高亮度激发
          </text>

          {/* 中央：纯白像素矩阵模拟屏（深色内胆衬托像素发光功耗） */}
          <rect
            x={96}
            y={268}
            width={520}
            height={376}
            rx={24}
            fill={isAlert ? COLORS.terminalHeaderBg : COLORS.terminalBg}
            stroke={isAlert ? COLORS.borderSubtle : COLORS.terminalBorder}
            strokeWidth={2.5}
          />
          {matrixCells.map((cell) => {
            const cx = 132 + cell.col * 78;
            const cy = 304 + cell.row * 74;
            const litAlpha = isAlert
              ? interpolate(whiteSpring, [0, 1], [0.25, 0.95])
              : 0.18 + brightProg * 0.16;
            return (
              <rect
                key={cell.id}
                x={cx}
                y={cy}
                width={58}
                height={54}
                rx={10}
                fill={isAlert ? COLORS.textOnAccent : COLORS.textSecondary}
                opacity={litAlpha}
              />
            );
          })}
          <text
            x={356}
            y={624}
            textAnchor="middle"
            fill={isAlert ? COLORS.textOnAccent : COLORS.subtitleEnColor}
            fontFamily={FONT_FAMILY.zh}
            fontSize={24}
            fontWeight={800}
          >
            {isAlert ? "满屏纯白 · 全像素高功耗点亮" : "像素发光负载攀升"}
          </text>

          {/* 右侧：垂直电量柱快速泄流 */}
          <rect
            x={728}
            y={144}
            width={52}
            height={18}
            rx={6}
            fill={barColor}
            opacity={isAlert ? flash : 0.9}
          />
          <rect
            x={674}
            y={166}
            width={160}
            height={478}
            rx={24}
            fill={COLORS.bgPrimary}
            stroke={barColor}
            strokeWidth={3}
          />
          {(() => {
            const fillH = Math.round(454 * (batteryPct / 100));
            return (
              <rect
                x={686}
                y={178 + (454 - fillH)}
                width={136}
                height={fillH}
                rx={16}
                fill={barColor}
                opacity={isAlert ? 0.45 + flash * 0.35 : 0.72}
              />
            );
          })()}
          <text
            x={754}
            y={420}
            textAnchor="middle"
            fill={COLORS.textPrimary}
            fontFamily={FONT_FAMILY.mono}
            fontSize={44}
            fontWeight={900}
          >
            {`${batteryPct}%`}
          </text>
        </svg>

        {/* Beat 2 红色警报结论胶囊 */}
        <div
          style={{
            position: "absolute",
            bottom: 36,
            left: 48,
            right: 48,
            display: "flex",
            justifyContent: "center",
            gap: 18,
            opacity: interpolate(
              frame,
              [beat2Start - 4, beat2Start + 8],
              [0.4, 1],
              { extrapolateLeft: "clamp", extrapolateRight: "clamp" }
            ),
            transform: `scale(${interpolate(whiteSpring, [0, 1], [0.95, 1.03])})`,
          }}
        >
          <div
            style={{
              padding: "14px 36px",
              borderRadius: 999,
              backgroundColor: isAlert ? "rgba(239, 68, 68, 0.2)" : COLORS.bgPrimary,
              border: `2px solid ${barColor}`,
              boxShadow: BENTO_CARD_SHADOW,
            }}
          >
            <span
              style={{
                fontFamily: FONT_FAMILY.zh,
                fontSize: 32,
                fontWeight: 900,
                color: isAlert ? accentColor : COLORS.textPrimary,
              }}
            >
              {`最高亮度 + 满屏纯白 = ${metricLabel}`}
            </span>
          </div>
        </div>
      </div>
    </>
  );
};

/**
 * PWM 低亮度手电筒开关与视网膜受刺激隐喻舞台（pwm_flashlight）：
 * Beat 1（0~30%）：手电筒每秒开关数百次，示波器展开 50% 方波；
 * Beat 2（30%~68%）：占空比随动画压至 90% 全黑 + 10% 猛亮尖峰，全屏数值实时绑定同一 dutyPct 变量；
 * Beat 3（68%~100%）：底部眼球/视网膜持续承受高对比度闪烁刺激并弹出视疲劳告警。
 */
const PwmFlashlightStage: React.FC<{
  metricLabel: string;
  accentColor: string;
  dynamicRange?: [number, number] | string;
  totalFrames: number;
  soundEnabled: boolean;
}> = ({ metricLabel, accentColor, dynamicRange, totalFrames, soundEnabled }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const beat2Start = Math.max(18, Math.round(totalFrames * 0.30));
  const beat3Start = Math.max(beat2Start + 24, Math.round(totalFrames * 0.68));

  const enterSpring = spring({ frame, fps, config: SPRING_CRISP });
  const beat2Prog = interpolate(frame, [beat2Start, beat2Start + 45], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
    easing: EASE_OUT_CUBIC,
  });
  const beat3Spring =
    frame < beat3Start
      ? 0
      : spring({
          frame: frame - beat3Start,
          fps,
          config: SPRING_HEAVY,
        });

  const dutyPct = Math.round(interpolate(beat2Prog, [0, 1], [50, 10]));
  const darkPct = 100 - dutyPct;
  const dutyRatio = dutyPct / 100;

  // 周期性开关脉冲（模拟高频闪烁）
  const cycleFrames = 10;
  const phase = (frame % cycleFrames) / cycleFrames;
  const isSpike = phase < Math.max(0.18, dutyRatio * 0.9);
  const pulseIntensity = isSpike ? 1 : 0.08;

  // 生成滚动方波路径（3 个周期）
  const waveX0 = 330;
  const waveW = 540;
  const waveYTop = 212;
  const waveYBot = 352;
  const periodW = waveW / 3;
  const scrollShift = ((frame * 5) % periodW);
  const waveSegments: string[] = [];
  for (let p = -1; p <= 3; p++) {
    const px = waveX0 + p * periodW - scrollShift;
    const onW = periodW * dutyRatio;
    const x1 = Math.max(waveX0, Math.min(waveX0 + waveW, px));
    const x2 = Math.max(waveX0, Math.min(waveX0 + waveW, px + onW));
    const x3 = Math.max(waveX0, Math.min(waveX0 + waveW, px + periodW));
    if (x2 > x1) {
      waveSegments.push(`M ${x1.toFixed(1)} ${waveYBot} L ${x1.toFixed(1)} ${waveYTop} L ${x2.toFixed(1)} ${waveYTop} L ${x2.toFixed(1)} ${waveYBot}`);
    }
    if (x3 > x2) {
      waveSegments.push(`M ${x2.toFixed(1)} ${waveYBot} L ${x3.toFixed(1)} ${waveYBot}`);
    }
  }
  const wavePath = waveSegments.join(" ");

  // Beat 3 视网膜受高对比度强光脉冲刺激（注意：人眼瞳孔反应极慢，不能跟随高频闪烁同步收缩）
  const stimulusPulse = frame >= beat3Start
    ? (isSpike ? 1 : 0.35)
    : 0.45;
  const phaseLabel =
    frame < beat2Start
      ? "手电筒每秒开关数百次"
      : frame < beat3Start
        ? `${darkPct}% 全黑 · 仅 ${dutyPct}% 猛亮`
        : "视网膜高频受刺激 · 视疲劳告警";
  // 任何传入的静态百分比均强制同步为当前帧实时 dutyPct/darkPct，严禁同屏出现矛盾数字
  const resolvedRangeText =
    typeof dynamicRange === "string" &&
    dynamicRange.trim() &&
    /[→↔~-]/.test(dynamicRange)
      ? `${darkPct}% 全黑 / ${dutyPct}% 猛亮`
      : `${darkPct}% 全黑 / ${dutyPct}% 猛亮`;
  const dynamicMetricLabel = /\d+(?:\.\d+)?%/.test(metricLabel)
    ? metricLabel.replace(/\d+(?:\.\d+)?%/g, `${dutyPct}%`)
    : `${metricLabel} · ${dutyPct}% 占空比`;

  return (
    <>
      <MicroSfx type="click" atFrame={4} volume={0.36} muted={!soundEnabled} />
      <MicroSfx type="pop" atFrame={beat2Start} volume={0.44} muted={!soundEnabled} />
      <MicroSfx type="thud" atFrame={beat3Start} volume={0.46} muted={!soundEnabled} />

      <div
        style={{
          position: "absolute",
          left: SAFE_MARGIN_X,
          top: LAYOUT.stageTop + 70,
          width: CONTENT_WIDTH,
          height: 850,
          borderRadius: 28,
          backgroundColor: "rgba(15, 23, 42, 0.88)",
          border: `1.5px solid ${frame >= beat3Start ? COLORS.accentRed : accentColor}`,
          boxShadow: BENTO_CARD_SHADOW,
          overflow: "hidden",
          opacity: interpolate(enterSpring, [0, 0.35], [0, 1], {
            extrapolateRight: "clamp",
          }),
          transform: `scale(${interpolate(enterSpring, [0, 1], [0.95, 1]).toFixed(4)})`,
        }}
      >
        {/* 顶部双徽章 */}
        <div
          style={{
            position: "absolute",
            top: 32,
            left: 40,
            right: 40,
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
          }}
        >
          <div
            style={{
              padding: "10px 22px",
              borderRadius: 999,
              backgroundColor: COLORS.accentYellowBg,
              border: `1.5px solid ${accentColor}`,
              fontFamily: FONT_FAMILY.zh,
              fontSize: 24,
              fontWeight: 800,
              color: accentColor,
            }}
          >
            {phaseLabel}
          </div>
          <div
            style={{
              padding: "10px 22px",
              borderRadius: 999,
              backgroundColor: frame >= beat2Start ? COLORS.accentRedBg : COLORS.bgPrimary,
              border: `1.5px solid ${frame >= beat2Start ? COLORS.accentRed : COLORS.borderSubtle}`,
              fontFamily: FONT_FAMILY.mono,
              fontSize: 24,
              fontWeight: 900,
              color: frame >= beat2Start ? COLORS.accentRed : COLORS.textPrimary,
            }}
          >
            {`占空比 ${dutyPct}%`}
          </div>
        </div>

        <svg width={CONTENT_WIDTH} height={820} viewBox={`0 0 ${CONTENT_WIDTH} 820`}>
          {/* 左侧：手电筒与强光脉冲光锥 */}
          <g transform="translate(88, 224)">
            {/* 脉冲光锥 */}
            <polygon
              points="132,38 228,-18 228,128 132,72"
              fill={accentColor}
              opacity={isSpike ? 0.55 : 0.06}
            />
            <polygon
              points="132,46 218,6 218,104 132,64"
              fill="#FEF3C7"
              opacity={isSpike ? 0.72 : 0.04}
            />
            {/* 手电筒机身 */}
            <rect
              x={16}
              y={34}
              width={92}
              height={42}
              rx={10}
              fill={COLORS.bgPrimary}
              stroke={isSpike ? accentColor : COLORS.borderSubtle}
              strokeWidth={3}
            />
            <polygon
              points="108,34 136,20 136,90 108,76"
              fill={COLORS.terminalHeaderBg}
              stroke={isSpike ? accentColor : COLORS.borderSubtle}
              strokeWidth={3}
            />
            <circle
              cx={62}
              cy={55}
              r={8}
              fill={isSpike ? accentColor : COLORS.textSecondary}
            />
            <text
              x={76}
              y={132}
              textAnchor="middle"
              fill={isSpike ? accentColor : COLORS.textSecondary}
              fontFamily={FONT_FAMILY.zh}
              fontSize={22}
              fontWeight={800}
            >
              {isSpike ? "100% 猛亮" : "0% 全黑"}
            </text>
          </g>

          {/* 右侧：实时 PWM 方波示波器 */}
          <rect
            x={314}
            y={170}
            width={572}
            height={224}
            rx={20}
            fill={COLORS.terminalBg}
            stroke={COLORS.terminalBorder}
            strokeWidth={2}
          />
          <line
            x1={330}
            y1={waveYBot}
            x2={870}
            y2={waveYBot}
            stroke="rgba(148, 163, 184, 0.25)"
            strokeWidth={2}
            strokeDasharray="6 6"
          />
          <path
            d={wavePath}
            fill="none"
            stroke={frame >= beat2Start ? accentColor : "#38BDF8"}
            strokeWidth={5}
            strokeLinejoin="round"
            strokeLinecap="round"
          />
          <text
            x={600}
            y={382}
            textAnchor="middle"
            fill={COLORS.textSecondary}
            fontFamily={FONT_FAMILY.mono}
            fontSize={20}
            fontWeight={700}
          >
            {`PWM SQUARE WAVE · ${resolvedRangeText}`}
          </text>

          {/* 中层 Beat 2：占空比明暗占比条 */}
          <g transform="translate(64, 434)">
            <text
              x={0}
              y={0}
              fill={COLORS.textSecondary}
              fontFamily={FONT_FAMILY.zh}
              fontSize={22}
              fontWeight={700}
            >
              单周期亮暗分布：
            </text>
            <rect
              x={0}
              y={18}
              width={824}
              height={42}
              rx={21}
              fill="#020617"
              stroke={COLORS.borderSubtle}
              strokeWidth={2}
            />
            <rect
              x={4}
              y={22}
              width={Math.max(48, Math.round(816 * dutyRatio))}
              height={34}
              rx={17}
              fill={accentColor}
              opacity={0.7 + pulseIntensity * 0.3}
            />
            <text
              x={Math.max(76, Math.round(816 * dutyRatio) + 18)}
              y={46}
              fill={COLORS.textPrimary}
              fontFamily={FONT_FAMILY.zh}
              fontSize={21}
              fontWeight={800}
            >
              {`${dutyPct}% 强光尖峰 / ${darkPct}% 纯黑熄灭`}
            </text>
          </g>

          {/* 底层 Beat 3：视网膜高频受刺激视觉告警 */}
          <g
            transform={`translate(476, 618) scale(${(frame >= beat3Start ? interpolate(beat3Spring, [0, 1], [0.85, 1]) : 0.92).toFixed(3)})`}
            opacity={frame >= beat3Start ? 1 : 0.35}
          >
            {frame >= beat3Start ? (
              <circle
                cx={0}
                cy={0}
                r={94 + (isSpike ? 10 : 0)}
                fill="none"
                stroke={COLORS.accentRed}
                strokeWidth={3}
                strokeDasharray="10 8"
                opacity={isSpike ? 0.85 : 0.35}
              />
            ) : null}
            <path
              d="M -130 0 Q 0 -86 130 0 Q 0 86 -130 0 Z"
              fill={COLORS.bgPrimary}
              stroke={frame >= beat3Start ? COLORS.accentRed : COLORS.borderSubtle}
              strokeWidth={4}
            />
            <circle
              cx={0}
              cy={0}
              r={48}
              fill={frame >= beat3Start ? `rgba(239, 68, 68, ${(0.18 + stimulusPulse * 0.25).toFixed(2)})` : "rgba(56, 189, 248, 0.25)"}
              stroke={frame >= beat3Start && isSpike ? COLORS.accentRed : accentColor}
              strokeWidth={3}
            />
            <circle
              cx={0}
              cy={0}
              r={26}
              fill="#020617"
              stroke={frame >= beat3Start && isSpike ? COLORS.accentRed : "#FDE68A"}
              strokeWidth={2.5}
            />
            <circle cx={-10} cy={-10} r={5} fill="#FFFFFF" opacity={0.85} />
          </g>
        </svg>

        {/* 底部结论胶囊 */}
        <div
          style={{
            position: "absolute",
            bottom: 30,
            left: 48,
            right: 48,
            display: "flex",
            justifyContent: "center",
          }}
        >
          <div
            style={{
              padding: "13px 34px",
              borderRadius: 999,
              backgroundColor: frame >= beat3Start ? COLORS.accentRedBg : COLORS.bgPrimary,
              border: `2px solid ${frame >= beat3Start ? COLORS.accentRed : accentColor}`,
              boxShadow: BENTO_CARD_SHADOW,
            }}
          >
            <span
              style={{
                fontFamily: FONT_FAMILY.zh,
                fontSize: 30,
                fontWeight: 900,
                color: frame >= beat3Start ? COLORS.accentRed : accentColor,
              }}
            >
              {frame >= beat3Start ? `强光高频轰炸眼球 · ${dynamicMetricLabel}` : dynamicMetricLabel}
            </span>
          </div>
        </div>
      </div>
    </>
  );
};

/**
 * 单目录沙盒权限隔离舞台（folder_sandbox_gate）：
 * Beat 1（0~36%）：顶部点亮「先计划后执行」流转总开关，展开目录权限对比结构；
 * Beat 2（36%~100%）：左侧整盘目录落锁红屏拒绝，右侧仅「桌面/」单目录亮起翠绿沙盒放行。
 */
const FolderSandboxGateStage: React.FC<{
  metricLabel: string;
  accentColor: string;
  totalFrames: number;
  soundEnabled: boolean;
}> = ({ metricLabel, accentColor, totalFrames, soundEnabled }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const beat2Start = Math.max(16, Math.round(totalFrames * 0.36));
  const enterSpring = spring({ frame, fps, config: SPRING_CRISP });
  const gateProgress = interpolate(
    frame,
    [beat2Start - 6, beat2Start + 14],
    [0, 1],
    {
      extrapolateLeft: "clamp",
      extrapolateRight: "clamp",
      easing: EASE_OUT_CUBIC,
    }
  );
  const lockSpring =
    frame < beat2Start
      ? 0
      : spring({ frame: frame - beat2Start, fps, config: SPRING_HEAVY });
  const pulse = 0.5 + 0.5 * Math.sin((frame / fps) * Math.PI * 2.4);

  const stageW = CONTENT_WIDTH;
  const stageH = 740;
  const green = accentColor || COLORS.accentGreen;
  const treePaths = ["系统文件 /", "工作项目 /", "个人文档 /"];

  return (
    <>
      <MicroSfx
        type="click"
        atFrame={beat2Start}
        volume={0.44}
        muted={!soundEnabled}
      />
      <div
        style={{
          position: "absolute",
          left: SAFE_MARGIN_X,
          top: LAYOUT.stageTop + 90,
          width: stageW,
          height: 780,
          borderRadius: 28,
          backgroundColor: COLORS.bgSurface,
          border: `1.5px solid ${lockSpring > 0.2 ? green : COLORS.borderSubtle}`,
          boxShadow: BENTO_CARD_SHADOW,
          padding: "32px 34px",
          boxSizing: "border-box",
          display: "flex",
          flexDirection: "column",
          alignItems: "center",
          justifyContent: "space-between",
          opacity: interpolate(enterSpring, [0, 0.4], [0, 1], {
            extrapolateRight: "clamp",
          }),
          transform: `scale(${interpolate(enterSpring, [0, 1], [0.95, 1])})`,
        }}
      >
        {/* Beat 1 顶部「先计划后执行」开关胶囊 */}
        <div
          style={{
            width: "100%",
            padding: "16px 24px",
            borderRadius: 18,
            backgroundColor: COLORS.bgPrimary,
            border: `1.5px solid ${green}`,
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            boxSizing: "border-box",
          }}
        >
          <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
            <ShieldCheck size={28} color={green} />
            <span
              style={{
                fontFamily: FONT_FAMILY.zh,
                fontSize: 28,
                fontWeight: 800,
                color: COLORS.textPrimary,
              }}
            >
              先计划后执行
            </span>
          </div>
          <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
            <span
              style={{
                fontFamily: FONT_FAMILY.mono,
                fontSize: 18,
                fontWeight: 700,
                color: green,
              }}
            >
              PLAN MODE ON
            </span>
            <div
              style={{
                width: 62,
                height: 32,
                borderRadius: 999,
                backgroundColor: "rgba(16, 185, 129, 0.24)",
                border: `1.5px solid ${green}`,
                padding: 4,
                boxSizing: "border-box",
                display: "flex",
                alignItems: "center",
                justifyContent: "flex-end",
              }}
            >
              <div
                style={{
                  width: 22,
                  height: 22,
                  borderRadius: "50%",
                  backgroundColor: green,
                }}
              />
            </div>
          </div>
        </div>

        {/* Beat 2 左右对称目录隔离对比：整盘红锁 vs 桌面单目录绿框 */}
        <div
          style={{
            width: "100%",
            display: "grid",
            gridTemplateColumns: "1fr 1fr",
            gap: 24,
            alignItems: "stretch",
          }}
        >
          {/* 左侧：整盘目录被红锁隔离 */}
          <div
            style={{
              borderRadius: 22,
              backgroundColor: COLORS.bgPrimary,
              border: `1.5px dashed ${
                gateProgress > 0.35
                  ? "rgba(244, 63, 94, 0.65)"
                  : COLORS.borderSubtle
              }`,
              padding: "24px 22px",
              boxSizing: "border-box",
              display: "flex",
              flexDirection: "column",
              justifyContent: "space-between",
              gap: 16,
              opacity: interpolate(gateProgress, [0, 1], [0.95, 0.72]),
            }}
          >
            <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
              <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
                <HardDrive size={26} color={COLORS.accentRed} />
                <span
                  style={{
                    fontFamily: FONT_FAMILY.zh,
                    fontSize: 25,
                    fontWeight: 800,
                    color: COLORS.textPrimary,
                  }}
                >
                  整盘路径
                </span>
              </div>
              <div
                style={{
                  display: "inline-flex",
                  alignItems: "center",
                  gap: 6,
                  padding: "6px 12px",
                  borderRadius: 999,
                  backgroundColor: COLORS.accentRedBg,
                  border: `1px solid ${COLORS.accentRedBorder}`,
                }}
              >
                <Lock size={16} color={COLORS.accentRed} />
                <span
                  style={{
                    fontFamily: FONT_FAMILY.zh,
                    fontSize: 17,
                    fontWeight: 700,
                    color: COLORS.accentRed,
                  }}
                >
                  已落锁
                </span>
              </div>
            </div>

            <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
              {treePaths.map((dir) => (
                <div
                  key={dir}
                  style={{
                    padding: "14px 16px",
                    borderRadius: 12,
                    backgroundColor: COLORS.bgPrimary,
                    border: "1px solid rgba(148, 163, 184, 0.14)",
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "space-between",
                  }}
                >
                  <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
                    <Folder size={20} color={COLORS.textSecondary} />
                    <span
                      style={{
                        fontFamily: FONT_FAMILY.zh,
                        fontSize: 21,
                        fontWeight: 600,
                        color: COLORS.textSecondary,
                      }}
                    >
                      {dir}
                    </span>
                  </div>
                  <Ban size={18} color={COLORS.accentRed} />
                </div>
              ))}
            </div>

            <div
              style={{
                textAlign: "center",
                fontFamily: FONT_FAMILY.zh,
                fontSize: 20,
                fontWeight: 700,
                color: COLORS.accentRed,
              }}
            >
              不给整盘权限
            </div>
          </div>

          {/* 右侧：仅开放「桌面/」单个安全沙盒目录 */}
          <div
            style={{
              borderRadius: 22,
              backgroundColor: "rgba(16, 185, 129, 0.1)",
              border: `2px solid ${green}`,
              boxShadow: `0 0 36px rgba(16, 185, 129, ${0.12 + pulse * 0.12})`,
              padding: "24px 22px",
              boxSizing: "border-box",
              display: "flex",
              flexDirection: "column",
              justifyContent: "space-between",
              alignItems: "center",
              gap: 18,
              transform: `scale(${interpolate(lockSpring, [0, 1], [0.96, 1.01])})`,
            }}
          >
            <div
              style={{
                width: "100%",
                display: "flex",
                alignItems: "center",
                justifyContent: "space-between",
              }}
            >
              <span
                style={{
                  fontFamily: FONT_FAMILY.mono,
                  fontSize: 18,
                  fontWeight: 700,
                  color: green,
                }}
              >
                SANDBOX SCOPE
              </span>
              <div
                style={{
                  display: "inline-flex",
                  alignItems: "center",
                  gap: 6,
                  padding: "6px 12px",
                  borderRadius: 999,
                  backgroundColor: "rgba(16, 185, 129, 0.22)",
                  border: `1px solid ${green}`,
                }}
              >
                <CheckCircle2 size={16} color={green} />
                <span
                  style={{
                    fontFamily: FONT_FAMILY.zh,
                    fontSize: 17,
                    fontWeight: 700,
                    color: green,
                  }}
                >
                  已放行
                </span>
              </div>
            </div>

            <div
              style={{
                width: "100%",
                padding: "32px 18px",
                borderRadius: 18,
                backgroundColor: COLORS.bgPrimary,
                border: `2px solid ${green}`,
                display: "flex",
                flexDirection: "column",
                alignItems: "center",
                gap: 14,
              }}
            >
              <Folder size={58} color={green} />
              <div
                style={{
                  fontFamily: FONT_FAMILY.zh,
                  fontSize: 34,
                  fontWeight: 900,
                  color: COLORS.textPrimary,
                }}
              >
                桌面 /
              </div>
              <div
                style={{
                  fontFamily: FONT_FAMILY.zh,
                  fontSize: 20,
                  fontWeight: 600,
                  color: COLORS.textSecondary,
                }}
              >
                单一授权隔离区
              </div>
            </div>

            <div
              style={{
                fontFamily: FONT_FAMILY.zh,
                fontSize: 21,
                fontWeight: 800,
                color: green,
              }}
            >
              仅限单个目录读写
            </div>
          </div>
        </div>

        {/* 底部结论胶囊 */}
        <div
          style={{
            transform: `translate3d(0, ${interpolate(lockSpring, [0, 1], [10, 0])}px, 0)`,
          }}
        >
          <div
            style={{
              padding: "16px 38px",
              borderRadius: 999,
              backgroundColor: COLORS.bgPrimary,
              border: `2px solid ${green}`,
              boxShadow: BENTO_CARD_SHADOW,
            }}
          >
            <span
              style={{
                fontFamily: FONT_FAMILY.zh,
                fontSize: 32,
                fontWeight: 800,
                color: green,
              }}
            >
              {metricLabel}
            </span>
          </div>
        </div>
      </div>
    </>
  );
};

/**
 * 只移不删隔离区与日志撤回舞台（quarantine_vault_undo）：
 * Beat 1（0~30%）：顶部禁删标识确立「只移不删」铁律；
 * Beat 2（30%~66%）：疑似废件沿轨道流转至带锁的「_待确认清理」隔离区；
 * Beat 3（66%~100%）：展开操作日志轨迹与一键撤回通道，并提示数日后手动清空。
 */
const QuarantineVaultUndoStage: React.FC<{
  metricLabel: string;
  accentColor: string;
  totalFrames: number;
  soundEnabled: boolean;
}> = ({ metricLabel, accentColor, totalFrames, soundEnabled }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const beat2Start = Math.max(16, Math.round(totalFrames * 0.3));
  const beat3Start = Math.max(beat2Start + 18, Math.round(totalFrames * 0.64));
  const enterSpring = spring({ frame, fps, config: SPRING_CRISP });

  const flowProgress = interpolate(
    frame,
    [10, beat2Start + 16],
    [0, 1],
    {
      extrapolateLeft: "clamp",
      extrapolateRight: "clamp",
      easing: EASE_OUT_CUBIC,
    }
  );
  const undoSpring =
    frame < beat3Start
      ? 0
      : spring({ frame: frame - beat3Start, fps, config: SPRING_HEAVY });
  const pulse = 0.5 + 0.5 * Math.sin((frame / fps) * Math.PI * 2.2);

  const stageW = CONTENT_WIDTH;
  const stageH = 740;
  const sky = accentColor || COLORS.accentBlue;
  const flowArrowPath = "M 10 26 L 170 26";
  const evolvedFlow = evolvePath(flowProgress, flowArrowPath);

  return (
    <>
      <MicroSfx
        type="click"
        atFrame={beat2Start}
        volume={0.44}
        muted={!soundEnabled}
      />
      <MicroSfx
        type="ding"
        atFrame={beat3Start}
        volume={0.44}
        muted={!soundEnabled}
      />
      <div
        style={{
          position: "absolute",
          left: SAFE_MARGIN_X,
          top: LAYOUT.stageTop + 90,
          width: stageW,
          height: 780,
          borderRadius: 28,
          backgroundColor: COLORS.bgSurface,
          border: `1.5px solid ${flowProgress > 0.5 ? sky : COLORS.borderSubtle}`,
          boxShadow: BENTO_CARD_SHADOW,
          padding: "30px 34px",
          boxSizing: "border-box",
          display: "flex",
          flexDirection: "column",
          alignItems: "center",
          justifyContent: "space-between",
          opacity: interpolate(enterSpring, [0, 0.4], [0, 1], {
            extrapolateRight: "clamp",
          }),
          transform: `scale(${interpolate(enterSpring, [0, 1], [0.95, 1])})`,
        }}
      >
        {/* Beat 1 顶部禁删红牌：只移不删 */}
        <div
          style={{
            width: "100%",
            padding: "14px 24px",
            borderRadius: 18,
            backgroundColor: COLORS.bgPrimary,
            border: "1.5px solid rgba(244, 63, 94, 0.65)",
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            boxSizing: "border-box",
          }}
        >
          <div style={{ display: "flex", alignItems: "center", gap: 14 }}>
            <div
              style={{
                position: "relative",
                width: 38,
                height: 38,
                display: "flex",
                alignItems: "center",
                justifyContent: "center",
              }}
            >
              <Trash2 size={24} color="rgba(148, 163, 184, 0.55)" />
              <Ban
                size={36}
                color={COLORS.accentRed}
                style={{ position: "absolute", inset: 0 }}
              />
            </div>
            <span
              style={{
                fontFamily: FONT_FAMILY.zh,
                fontSize: 28,
                fontWeight: 800,
                color: COLORS.textPrimary,
              }}
            >
              只移不删铁律
            </span>
          </div>
          <span
            style={{
              fontFamily: FONT_FAMILY.zh,
              fontSize: 20,
              fontWeight: 700,
              color: COLORS.accentRed,
              padding: "6px 14px",
              borderRadius: 999,
              backgroundColor: "rgba(244, 63, 94, 0.14)",
            }}
          >
            禁止直接删除
          </span>
        </div>

        {/* Beat 2 中央三段式流转轨道：疑似废件 -> _待确认清理 隔离区 */}
        <div
          style={{
            width: "100%",
            padding: "26px 26px",
            borderRadius: 22,
            backgroundColor: COLORS.bgPrimary,
            border: `1.5px solid ${COLORS.borderSubtle}`,
            boxSizing: "border-box",
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            gap: 12,
          }}
        >
          {/* 疑似废件源 */}
          <div
            style={{
              width: 245,
              padding: "20px 16px",
              borderRadius: 18,
              backgroundColor: COLORS.bgSurface,
              border: `1.5px solid ${COLORS.borderSubtle}`,
              display: "flex",
              flexDirection: "column",
              alignItems: "center",
              gap: 10,
              boxSizing: "border-box",
            }}
          >
            <FileText size={38} color={COLORS.accentYellow} />
            <div
              style={{
                fontFamily: FONT_FAMILY.zh,
                fontSize: 24,
                fontWeight: 800,
                color: COLORS.textPrimary,
              }}
            >
              疑似废件
            </div>
            <div
              style={{
                fontFamily: FONT_FAMILY.zh,
                fontSize: 17,
                fontWeight: 600,
                color: COLORS.textSecondary,
              }}
            >
              旧截图 / 临时副本
            </div>
          </div>

          {/* 流转轨迹 */}
          <div
            style={{
              display: "flex",
              flexDirection: "column",
              alignItems: "center",
              gap: 6,
            }}
          >
            <span
              style={{
                fontFamily: FONT_FAMILY.zh,
                fontSize: 18,
                fontWeight: 700,
                color: sky,
              }}
            >
              安全移入
            </span>
            <svg width={180} height={52} viewBox="0 0 180 52">
              <path
                d={flowArrowPath}
                stroke="rgba(148, 163, 184, 0.2)"
                strokeWidth={5}
                strokeDasharray="8 8"
                fill="none"
              />
              <path
                d={flowArrowPath}
                stroke={sky}
                strokeWidth={5}
                strokeLinecap="round"
                fill="none"
                strokeDasharray={evolvedFlow.strokeDasharray}
                strokeDashoffset={evolvedFlow.strokeDashoffset}
              />
              <polygon
                points="168,17 180,26 168,35"
                fill={flowProgress > 0.65 ? sky : "rgba(148, 163, 184, 0.35)"}
              />
            </svg>
          </div>

          {/* 隔离区保险箱 */}
          <div
            style={{
              width: 320,
              padding: "20px 18px",
              borderRadius: 18,
              backgroundColor: "rgba(14, 165, 233, 0.12)",
              border: `2px solid ${sky}`,
              boxShadow: `0 0 32px rgba(14, 165, 233, ${0.14 + pulse * 0.12})`,
              display: "flex",
              flexDirection: "column",
              alignItems: "center",
              gap: 10,
              boxSizing: "border-box",
            }}
          >
            <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
              <Archive size={34} color={sky} />
              <Lock size={24} color={COLORS.accentYellow} />
            </div>
            <div
              style={{
                fontFamily: FONT_FAMILY.mono,
                fontSize: 22,
                fontWeight: 800,
                color: COLORS.textPrimary,
              }}
            >
              _待确认清理/
            </div>
            <div
              style={{
                fontFamily: FONT_FAMILY.zh,
                fontSize: 18,
                fontWeight: 700,
                color: sky,
              }}
            >
              隔离缓冲区 · 已加锁
            </div>
          </div>
        </div>

        {/* Beat 3 操作日志撤回轨 + 手动清空提示 */}
        <div
          style={{
            width: "100%",
            padding: "18px 24px",
            borderRadius: 18,
            backgroundColor: COLORS.bgPrimary,
            border: `1.5px solid ${
              undoSpring > 0.2 ? COLORS.accentGreen : COLORS.borderSubtle
            }`,
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            boxSizing: "border-box",
            opacity: interpolate(
              frame,
              [beat2Start, beat3Start + 6],
              [0.6, 1],
              { extrapolateLeft: "clamp", extrapolateRight: "clamp" }
            ),
          }}
        >
          <div style={{ display: "flex", alignItems: "center", gap: 14 }}>
            <div
              style={{
                width: 44,
                height: 44,
                borderRadius: 12,
                backgroundColor: "rgba(16, 185, 129, 0.14)",
                border: "1px solid rgba(16, 185, 129, 0.4)",
                display: "flex",
                alignItems: "center",
                justifyContent: "center",
              }}
            >
              <RotateCcw size={22} color={COLORS.accentGreen} />
            </div>
            <div>
              <div
                style={{
                  fontFamily: FONT_FAMILY.zh,
                  fontSize: 23,
                  fontWeight: 800,
                  color: COLORS.textPrimary,
                }}
              >
                保留操作日志 · 一键随时撤回
              </div>
              <div
                style={{
                  fontFamily: FONT_FAMILY.mono,
                  fontSize: 16,
                  fontWeight: 600,
                  color: COLORS.textSecondary,
                }}
              >
                cleanup_history.log → restore()
              </div>
            </div>
          </div>

          <div
            style={{
              display: "inline-flex",
              alignItems: "center",
              gap: 8,
              padding: "8px 16px",
              borderRadius: 999,
              backgroundColor: "rgba(250, 204, 21, 0.14)",
              border: "1px solid rgba(250, 204, 21, 0.45)",
            }}
          >
            <CalendarClock size={18} color={COLORS.accentYellow} />
            <span
              style={{
                fontFamily: FONT_FAMILY.zh,
                fontSize: 18,
                fontWeight: 700,
                color: COLORS.accentYellow,
              }}
            >
              数日后自清
            </span>
          </div>
        </div>

        {/* 底部结论胶囊 */}
        <div
          style={{
            transform: `translate3d(0, ${interpolate(undoSpring, [0, 1], [8, 0])}px, 0)`,
          }}
        >
          <div
            style={{
              padding: "16px 38px",
              borderRadius: 999,
              backgroundColor: COLORS.bgPrimary,
              border: `2px solid ${sky}`,
              boxShadow: BENTO_CARD_SHADOW,
            }}
          >
            <span
              style={{
                fontFamily: FONT_FAMILY.zh,
                fontSize: 32,
                fontWeight: 800,
                color: sky,
              }}
            >
              {metricLabel}
            </span>
          </div>
        </div>
      </div>
    </>
  );
};

/**
 * 裁缝不量尺就盲剪对比舞台（BlindTailorCutStage）：
 * - Beat 1（0~36%）：上方“缺失尺寸 = 靠概率盲剪”卡片，虚线残缺标尺 + ? 缺失尺寸，Scissors 剪刀随概率抖动斜切；
 * - Beat 2（36%~68%）：盲剪布料出现歪斜参差缺口，弹出亮珊瑚红警示标签；
 * - Beat 3（68%~100%）：下方“先量尺再落剪”卡片点亮，Ruler 精确标尺对齐，Scissors 沿直线整齐裁剪，弹出薄荷绿精准结果。
 * 全程逐帧驱动，严禁大号孤立数字（如 5）。
 */
const BlindTailorCutStage: React.FC<{
  metricLabel: string;
  accentColor: string;
  totalFrames: number;
  soundEnabled: boolean;
}> = ({ metricLabel, accentColor, totalFrames, soundEnabled }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const beat2Start = Math.max(16, Math.round(totalFrames * 0.34));
  const beat3Start = Math.max(beat2Start + 18, Math.round(totalFrames * 0.66));

  const enterSpring = spring({
    frame,
    fps,
    config: SPRING_CRISP,
  });

  const blindCutProgress = interpolate(frame, [10, beat2Start + 6], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
    easing: EASE_OUT_CUBIC,
  });

  const alertSpring =
    frame < beat2Start
      ? 0
      : spring({
          frame: frame - beat2Start,
          fps,
          config: SPRING_CRISP,
        });

  const measuredProgress = interpolate(
    frame,
    [beat3Start - 10, beat3Start + 14],
    [0, 1],
    {
      extrapolateLeft: "clamp",
      extrapolateRight: "clamp",
      easing: EASE_OUT_CUBIC,
    }
  );

  const lockSpring =
    frame < beat3Start
      ? 0
      : spring({
          frame: frame - beat3Start,
          fps,
          config: SPRING_HEAVY,
        });

  // 盲剪剪刀沿着歪斜抖动轨迹推进
  const blindX = interpolate(blindCutProgress, [0, 1], [150, 680]);
  const blindJitterY =
    Math.sin(blindCutProgress * Math.PI * 5) * 16 * (1 - blindCutProgress * 0.2);
  const blindY = 102 + blindJitterY;
  const blindRotate = -16 + Math.sin((frame / fps) * Math.PI * 4) * 12;

  // 量尺精准裁剪沿笔直参考线平滑推进
  const measuredX = interpolate(measuredProgress, [0, 1], [150, 680]);
  const blindPath = "M 140 104 Q 280 78, 410 116 T 690 92";
  const measuredPath = "M 140 104 L 690 104";
  const evolvedBlind = evolvePath(blindCutProgress, blindPath);
  const evolvedMeasured = evolvePath(measuredProgress, measuredPath);

  return (
    <>
      <MicroSfx
        type="swipe"
        atFrame={beat2Start}
        volume={0.42}
        muted={!soundEnabled}
      />
      <MicroSfx
        type="ding"
        atFrame={beat3Start}
        volume={0.45}
        muted={!soundEnabled}
      />

      <div
        style={{
          position: "absolute",
          left: SAFE_MARGIN_X,
          top: LAYOUT.stageTop + 56,
          width: CONTENT_WIDTH,
          height: 850,
          borderRadius: 24,
          backgroundColor: COLORS.bgSurface,
          border: `1.5px solid ${lockSpring > 0.2 ? COLORS.accentGreenBorder : COLORS.borderSubtle}`,
          boxShadow: BENTO_CARD_SHADOW,
          padding: "28px 34px",
          boxSizing: "border-box",
          display: "flex",
          flexDirection: "column",
          justifyContent: "space-between",
          gap: 20,
          opacity: interpolate(enterSpring, [0, 0.35], [0, 1], {
            extrapolateRight: "clamp",
          }),
          transform: `translate3d(0, ${interpolate(enterSpring, [0, 1], [20, 0]).toFixed(2)}px, 0) scale(${interpolate(enterSpring, [0, 1], [0.97, 1]).toFixed(4)})`,
        }}
      >
        {/* 上半区：缺失尺寸 = 靠概率盲剪 */}
        <div
          style={{
            flex: 1,
            borderRadius: 20,
            backgroundColor: COLORS.bgPrimary,
            border: `1.5px solid ${alertSpring > 0.2 ? COLORS.accentRedBorder : COLORS.borderSubtle}`,
            padding: "22px 26px",
            display: "flex",
            flexDirection: "column",
            justifyContent: "space-between",
            opacity: lockSpring > 0.3 ? interpolate(lockSpring, [0.3, 1], [1, 0.65]) : 1,
          }}
        >
          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
            <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
              <div
                style={{
                  width: 42,
                  height: 42,
                  borderRadius: 12,
                  backgroundColor: COLORS.accentRedBg,
                  border: `1px solid ${COLORS.accentRedBorder}`,
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "center",
                }}
              >
                <Ruler size={22} color={COLORS.accentRed} />
              </div>
              <div>
                <div
                  style={{
                    fontFamily: FONT_FAMILY.zh,
                    fontSize: 26,
                    fontWeight: 800,
                    color: COLORS.textPrimary,
                  }}
                >
                  缺失尺寸 · 直接下剪
                </div>
                <div
                  style={{
                    fontFamily: FONT_FAMILY.zh,
                    fontSize: 18,
                    fontWeight: 600,
                    color: COLORS.textSecondary,
                  }}
                >
                  未量腰围/衣长，全靠概率盲猜
                </div>
              </div>
            </div>

            <div
              style={{
                display: "inline-flex",
                alignItems: "center",
                gap: 8,
                padding: "8px 16px",
                borderRadius: 999,
                backgroundColor: COLORS.accentRedBg,
                border: `1.5px solid ${COLORS.accentRedBorder}`,
                opacity: Math.max(0.45, alertSpring),
                transform: `scale(${interpolate(alertSpring, [0, 1], [0.9, 1]).toFixed(4)})`,
              }}
            >
              <AlertTriangle size={18} color={COLORS.accentRed} />
              <span
                style={{
                  fontFamily: FONT_FAMILY.zh,
                  fontSize: 20,
                  fontWeight: 800,
                  color: COLORS.accentRed,
                }}
              >
                缺失尺寸 = 靠概率盲剪
              </span>
            </div>
          </div>

          {/* 盲剪画布 */}
          <div
            style={{
              position: "relative",
              height: 188,
              borderRadius: 16,
              backgroundColor: COLORS.terminalBg,
              border: `1px dashed ${COLORS.accentRedBorder}`,
              overflow: "hidden",
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
            }}
          >
            {/* 左侧缺失标尺问号标记 */}
            <div
              style={{
                position: "absolute",
                left: 24,
                top: 22,
                bottom: 22,
                width: 82,
                borderRadius: 12,
                backgroundColor: COLORS.bgSurface,
                border: `1.5px dashed ${COLORS.accentRedBorder}`,
                display: "flex",
                flexDirection: "column",
                alignItems: "center",
                justifyContent: "center",
                gap: 6,
              }}
            >
              <HelpCircle size={28} color={COLORS.accentRed} />
              <span
                style={{
                  fontFamily: FONT_FAMILY.zh,
                  fontSize: 16,
                  fontWeight: 700,
                  color: COLORS.accentRed,
                }}
              >
                无尺寸
              </span>
            </div>

            <svg
              width={800}
              height={188}
              viewBox="0 0 800 188"
              style={{ width: "100%", height: "100%" }}
            >
              {/* 布料块 */}
              <rect
                x={130}
                y={34}
                width={570}
                height={120}
                rx={14}
                fill={COLORS.bgSurface}
                stroke={COLORS.borderSubtle}
                strokeWidth={2}
              />
              {/* 歪斜概率盲剪轨迹 */}
              <path
                d={blindPath}
                fill="none"
                stroke={COLORS.accentRed}
                strokeWidth={5}
                strokeLinecap="round"
                strokeDasharray={evolvedBlind.strokeDasharray}
                strokeDashoffset={evolvedBlind.strokeDashoffset}
              />
              {/* 偏差标注点 */}
              {blindCutProgress > 0.5 ? (
                <>
                  <circle cx={310} cy={87} r={7} fill={COLORS.accentRed} />
                  <circle cx={495} cy={113} r={7} fill={COLORS.accentRed} />
                </>
              ) : null}
            </svg>

            {/* 移动中的剪刀图标 */}
            <div
              style={{
                position: "absolute",
                left: `${(blindX / 800) * 100}%`,
                top: blindY,
                transform: `translate(-50%, -50%) rotate(${blindRotate.toFixed(1)}deg)`,
                width: 48,
                height: 48,
                borderRadius: "50%",
                backgroundColor: COLORS.accentRedBg,
                border: `2px solid ${COLORS.accentRed}`,
                display: "flex",
                alignItems: "center",
                justifyContent: "center",
              }}
            >
              <Scissors size={24} color={COLORS.accentRed} />
            </div>
          </div>
        </div>

        {/* 下半区：先量尺定寸再落剪 */}
        <div
          style={{
            flex: 1,
            borderRadius: 20,
            backgroundColor: COLORS.bgPrimary,
            border: `1.5px solid ${lockSpring > 0.2 ? COLORS.accentGreen : COLORS.borderSubtle}`,
            padding: "22px 26px",
            display: "flex",
            flexDirection: "column",
            justifyContent: "space-between",
            opacity: interpolate(
              frame,
              [beat3Start - 16, beat3Start],
              [0.38, 1],
              { extrapolateLeft: "clamp", extrapolateRight: "clamp" }
            ),
            transform: `scale(${interpolate(lockSpring, [0, 1], [0.985, 1]).toFixed(4)})`,
          }}
        >
          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
            <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
              <div
                style={{
                  width: 42,
                  height: 42,
                  borderRadius: 12,
                  backgroundColor: COLORS.accentGreenBg,
                  border: `1px solid ${COLORS.accentGreenBorder}`,
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "center",
                }}
              >
                <Ruler size={22} color={COLORS.accentGreen} />
              </div>
              <div>
                <div
                  style={{
                    fontFamily: FONT_FAMILY.zh,
                    fontSize: 26,
                    fontWeight: 800,
                    color: COLORS.textPrimary,
                  }}
                >
                  先量尺再下剪 · 精准对齐
                </div>
                <div
                  style={{
                    fontFamily: FONT_FAMILY.zh,
                    fontSize: 18,
                    fontWeight: 600,
                    color: COLORS.textSecondary,
                  }}
                >
                  先问清需求边界，一次落剪成稿
                </div>
              </div>
            </div>

            <div
              style={{
                display: "inline-flex",
                alignItems: "center",
                gap: 8,
                padding: "8px 16px",
                borderRadius: 999,
                backgroundColor: COLORS.accentGreenBg,
                border: `1.5px solid ${COLORS.accentGreenBorder}`,
              }}
            >
              <CheckCircle2 size={18} color={COLORS.accentGreen} />
              <span
                style={{
                  fontFamily: FONT_FAMILY.zh,
                  fontSize: 20,
                  fontWeight: 800,
                  color: COLORS.accentGreen,
                }}
              >
                尺寸锁定 · 零返工
              </span>
            </div>
          </div>

          <div
            style={{
              position: "relative",
              height: 188,
              borderRadius: 16,
              backgroundColor: COLORS.terminalBg,
              border: `1.5px solid ${lockSpring > 0.2 ? COLORS.accentGreenBorder : COLORS.terminalBorder}`,
              overflow: "hidden",
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
            }}
          >
            {/* 左侧标尺精准锁定标志 */}
            <div
              style={{
                position: "absolute",
                left: 24,
                top: 22,
                bottom: 22,
                width: 82,
                borderRadius: 12,
                backgroundColor: COLORS.accentGreenBg,
                border: `1.5px solid ${COLORS.accentGreenBorder}`,
                display: "flex",
                flexDirection: "column",
                alignItems: "center",
                justifyContent: "center",
                gap: 6,
              }}
            >
              <Ruler size={26} color={COLORS.accentGreen} />
              <span
                style={{
                  fontFamily: FONT_FAMILY.zh,
                  fontSize: 16,
                  fontWeight: 800,
                  color: COLORS.accentGreen,
                }}
              >
                已定寸
              </span>
            </div>

            <svg
              width={800}
              height={188}
              viewBox="0 0 800 188"
              style={{ width: "100%", height: "100%" }}
            >
              <rect
                x={130}
                y={34}
                width={570}
                height={120}
                rx={14}
                fill={COLORS.bgSurface}
                stroke={COLORS.borderSubtle}
                strokeWidth={2}
              />
              {/* 刻度虚线辅助参考 */}
              <line
                x1={140}
                y1={104}
                x2={690}
                y2={104}
                stroke={COLORS.progressTrackBg}
                strokeWidth={2}
                strokeDasharray="10 8"
              />
              {/* 笔直精准裁剪线 */}
              <path
                d={measuredPath}
                fill="none"
                stroke={COLORS.accentGreen}
                strokeWidth={5}
                strokeLinecap="round"
                strokeDasharray={evolvedMeasured.strokeDasharray}
                strokeDashoffset={evolvedMeasured.strokeDashoffset}
              />
            </svg>

            <div
              style={{
                position: "absolute",
                left: `${(measuredX / 800) * 100}%`,
                top: 104,
                transform: "translate(-50%, -50%)",
                width: 48,
                height: 48,
                borderRadius: "50%",
                backgroundColor: COLORS.accentGreenBg,
                border: `2px solid ${COLORS.accentGreen}`,
                display: "flex",
                alignItems: "center",
                justifyContent: "center",
              }}
            >
              <Scissors size={24} color={COLORS.accentGreen} />
            </div>
          </div>
        </div>

        {/* 底部结论胶囊 */}
        <div style={{ display: "flex", justifyContent: "center" }}>
          <div
            style={{
              padding: "12px 30px",
              borderRadius: 999,
              backgroundColor: COLORS.bgPrimary,
              border: `2px solid ${lockSpring > 0.2 ? COLORS.accentGreen : accentColor}`,
              boxShadow: BENTO_CARD_SHADOW,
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
              {metricLabel}
            </span>
          </div>
        </div>
      </div>
    </>
  );
};

/**
 * U型注意力聚光灯舞台（u_curve_spotlight）：
 * Beat 1（0~32%）：展开 10 页长文档卡片；
 * Beat 2（32%~54%）：绘制向下凹陷的真实 U 型注意力曲线，第1/10页金色聚光高亮，第4~7页沉入低谷变暗迷失；
 * Beat 3（54%~100%）：保持高对比度结论与局部呼吸微动效。
 */
const UCurveSpotlightStage: React.FC<{
  metricLabel: string;
  accentColor: string;
  totalFrames: number;
  soundEnabled: boolean;
}> = ({ metricLabel, accentColor, totalFrames, soundEnabled }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const beat2Start = Math.max(16, Math.round(totalFrames * 0.33));
  const beat3Start = Math.max(beat2Start + 24, Math.round(totalFrames * 0.66));
  const beat3End = Math.max(beat3Start + 20, Math.round(totalFrames * 0.94));
  const enterSpring = spring({ frame, fps, config: SPRING_CRISP });

  // Beat 2 (33% -> 66%): 连续绘制向下凹陷的 U 型注意力曲线
  const curveDraw = interpolate(frame, [beat2Start, beat3Start], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
    easing: EASE_OUT_CUBIC,
  });
  // Beat 3 (66% -> 94%): 逐段点亮 P01/P10 金色聚光灯与 P04~P07 迷失暗区
  const dimFactor = interpolate(frame, [beat3Start, beat3End], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
    easing: EASE_OUT_CUBIC,
  });
  const lockSpring =
    frame < beat3Start
      ? 0
      : spring({ frame: frame - beat3Start, fps, config: SPRING_HEAVY });

  const gold = accentColor || COLORS.accentYellow;
  const stageW = CONTENT_WIDTH;
  const svgW = 880;
  const svgH = 260;

  // 10页真实U型注意力值（两端高、中间第4-7页深跌）
  const pages = [
    { num: "01", attn: 0.94, role: "head" as const },
    { num: "02", attn: 0.76, role: "edge" as const },
    { num: "03", attn: 0.52, role: "slope" as const },
    { num: "04", attn: 0.24, role: "mid" as const },
    { num: "05", attn: 0.14, role: "mid" as const },
    { num: "06", attn: 0.13, role: "mid" as const },
    { num: "07", attn: 0.23, role: "mid" as const },
    { num: "08", attn: 0.50, role: "slope" as const },
    { num: "09", attn: 0.75, role: "edge" as const },
    { num: "10", attn: 0.93, role: "tail" as const },
  ];

  const coords = pages.map((p, i) => ({
    x: 44 + i * 88,
    y: 232 - p.attn * 196,
    ...p,
  }));

  // 平滑U型三次贝塞尔路径
  const curvePath = coords.reduce((acc, pt, idx) => {
    if (idx === 0) return `M ${pt.x.toFixed(1)} ${pt.y.toFixed(1)}`;
    const prev = coords[idx - 1];
    const midX = (prev.x + pt.x) / 2;
    return `${acc} C ${midX.toFixed(1)} ${prev.y.toFixed(1)}, ${midX.toFixed(1)} ${pt.y.toFixed(1)}, ${pt.x.toFixed(1)} ${pt.y.toFixed(1)}`;
  }, "");

  const evolvedCurve = evolvePath(curveDraw, curvePath);
  const pulse = 0.5 + 0.5 * Math.sin((frame / fps) * Math.PI * 2.4);
  // Beat 1 扫描指示器（0~33%）与 Beat 2 游标位置，保证每秒都有显著视觉推进
  const scanIdx =
    frame < beat2Start
      ? Math.min(9, Math.floor((frame / beat2Start) * 10))
      : Math.min(9, Math.floor(curveDraw * 9.99));
  const scanX = 44 + scanIdx * 88;
  const activeCoordIdx = Math.min(9, Math.max(0, Math.round(curveDraw * 9)));
  const activePt = coords[activeCoordIdx];

  return (
    <>
      <MicroSfx
        type="whoosh"
        atFrame={beat2Start}
        volume={0.4}
        muted={!soundEnabled}
      />
      <MicroSfx
        type="ding"
        atFrame={beat3Start}
        volume={0.45}
        muted={!soundEnabled}
      />
      <TopMetricHeader label={metricLabel} accentColor={gold} />

      <div
        style={{
          position: "absolute",
          left: SAFE_MARGIN_X,
          top: LAYOUT.stageTop + 90,
          width: stageW,
          height: 780,
          borderRadius: 28,
          backgroundColor: COLORS.bgSurface,
          border: `1.5px solid ${lockSpring > 0.2 ? gold : COLORS.borderSubtle}`,
          boxShadow: BENTO_CARD_SHADOW,
          padding: "28px 36px",
          boxSizing: "border-box",
          display: "flex",
          flexDirection: "column",
          alignItems: "center",
          justifyContent: "space-between",
          opacity: interpolate(enterSpring, [0, 0.4], [0, 1], {
            extrapolateRight: "clamp",
          }),
          transform: `scale(${interpolate(enterSpring, [0, 1], [0.95, 1])})`,
        }}
      >
        {/* 顶部图例说明 */}
        <div
          style={{
            width: "100%",
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
          }}
        >
          <span
            style={{
              fontFamily: FONT_FAMILY.mono,
              fontSize: 20,
              fontWeight: 700,
              color: COLORS.textSecondary,
              letterSpacing: "0.03em",
            }}
          >
            Lost in the Middle · Attention Curve
          </span>
          <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
            <span
              style={{
                padding: "5px 14px",
                borderRadius: 999,
                backgroundColor: COLORS.accentYellowBg,
                border: `1px solid ${gold}`,
                fontFamily: FONT_FAMILY.zh,
                fontSize: 18,
                fontWeight: 700,
                color: gold,
              }}
            >
              首尾高关注
            </span>
            <span
              style={{
                padding: "5px 14px",
                borderRadius: 999,
                backgroundColor: COLORS.accentRedBg,
                border: `1px solid ${COLORS.accentRedBorder}`,
                fontFamily: FONT_FAMILY.zh,
                fontSize: 18,
                fontWeight: 700,
                color: COLORS.accentRed,
              }}
            >
              中间迷失
            </span>
          </div>
        </div>

        {/* 中部：真实向下凹陷 U 型曲线 + 聚光灯柱 */}
        <div
          style={{
            position: "relative",
            width: svgW,
            height: svgH,
            borderRadius: 20,
            backgroundColor: COLORS.terminalBg,
            border: `1px solid ${COLORS.terminalBorder}`,
            overflow: "hidden",
          }}
        >
          <svg
            width={svgW}
            height={svgH}
            viewBox={`0 0 ${svgW} ${svgH}`}
            style={{ display: "block" }}
          >
            <defs>
              <linearGradient id="uCurveGrad" x1="0%" y1="0%" x2="100%" y2="0%">
                <stop offset="0%" stopColor={gold} />
                <stop offset="28%" stopColor={gold} />
                <stop offset="50%" stopColor={COLORS.accentRed} />
                <stop offset="72%" stopColor={gold} />
                <stop offset="100%" stopColor={gold} />
              </linearGradient>
              <linearGradient id="spotBeam" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor={gold} stopOpacity="0.35" />
                <stop offset="100%" stopColor={gold} stopOpacity="0.02" />
              </linearGradient>
            </defs>

            {/* Beat 1 扫描光柱 + Beat 2 游标垂直指示线 */}
            <rect
              x={Math.max(0, (frame < beat2Start ? scanX : activePt.x) - 32)}
              y={0}
              width={64}
              height={svgH}
              fill="url(#spotBeam)"
              opacity={dimFactor > 0.2 ? 0 : 0.65}
            />

            {/* 第1页与第10页金色聚光柱 */}
            <polygon
              points={`44,36 4,260 84,260`}
              fill="url(#spotBeam)"
              opacity={dimFactor * (0.75 + 0.25 * pulse)}
            />
            <polygon
              points={`836,36 796,260 876,260`}
              fill="url(#spotBeam)"
              opacity={dimFactor * (0.75 + 0.25 * pulse)}
            />

            {/* 无参考基线 */}
            <line
              x1={24}
              y1={172}
              x2={svgW - 24}
              y2={172}
              stroke="rgba(248, 113, 113, 0.35)"
              strokeWidth={1.5}
              strokeDasharray="7 7"
            />
            <text
              x={34}
              y={162}
              fill="rgba(248, 113, 113, 0.78)"
              fontSize={15}
              fontFamily={FONT_FAMILY.zh}
              fontWeight={600}
            >
              准确率警告基线
            </text>

            {/* 真正向下凹陷的 U 型注意力曲线 */}
            <path
              d={curvePath}
              fill="none"
              stroke="url(#uCurveGrad)"
              strokeWidth={6}
              strokeLinecap="round"
              strokeDasharray={evolvedCurve.strokeDasharray}
              strokeDashoffset={evolvedCurve.strokeDashoffset}
            />

            {/* Beat 2 绘制移动亮球 */}
            {curveDraw > 0.02 && curveDraw < 0.99 ? (
              <g>
                <circle
                  cx={activePt.x}
                  cy={activePt.y}
                  r={22}
                  fill={gold}
                  opacity={0.28}
                />
                <circle
                  cx={activePt.x}
                  cy={activePt.y}
                  r={9}
                  fill="#FFFFFF"
                  stroke={gold}
                  strokeWidth={3}
                />
              </g>
            ) : null}

            {/* 两端金色高点与中间低谷红点 */}
            {coords.map((pt) => {
              const isEndpoint = pt.role === "head" || pt.role === "tail";
              const isMid = pt.role === "mid";
              const r = isEndpoint ? 10 : isMid ? 6 : 5;
              const fill = isEndpoint
                ? gold
                : isMid
                  ? COLORS.accentRed
                  : "rgba(255,255,255,0.45)";
              return (
                <g key={pt.num} opacity={curveDraw}>
                  {isEndpoint ? (
                    <circle
                      cx={pt.x}
                      cy={pt.y}
                      r={18 + pulse * 4}
                      fill={gold}
                      opacity={0.22}
                    />
                  ) : null}
                  <circle
                    cx={pt.x}
                    cy={pt.y}
                    r={r}
                    fill={fill}
                    stroke={COLORS.terminalBg}
                    strokeWidth={2.5}
                  />
                </g>
              );
            })}
          </svg>

          {/* 中间低谷“信息迷失”提示胶囊 */}
          <div
            style={{
              position: "absolute",
              left: "50%",
              bottom: 18,
              transform: "translateX(-50%)",
              padding: "6px 18px",
              borderRadius: 999,
              backgroundColor: COLORS.accentRedBg,
              border: `1.5px solid ${COLORS.accentRed}`,
              display: "inline-flex",
              alignItems: "center",
              gap: 8,
              opacity: dimFactor,
            }}
          >
            <AlertTriangle size={16} color={COLORS.accentRed} />
            <span
              style={{
                fontFamily: FONT_FAMILY.zh,
                fontSize: 19,
                fontWeight: 800,
                color: COLORS.accentRed,
                whiteSpace: "nowrap",
              }}
            >
              中间第4~7页 · 信息迷失低谷
            </span>
          </div>
        </div>

        {/* 下部：10页长文档卡片横向排列 */}
        <div
          style={{
            width: svgW,
            display: "flex",
            alignItems: "stretch",
            justifyContent: "space-between",
            gap: 8,
          }}
        >
          {pages.map((p, idx) => {
            const cardEnter = spring({
              frame: Math.max(0, frame - idx * 6),
              fps,
              config: SPRING_CRISP,
            });
            const isScanned = frame < beat3Start && idx === scanIdx;
            const isGold = p.role === "head" || p.role === "tail";
            const isEdge = p.role === "edge";
            const isMid = p.role === "mid";
            const cardOpacity = isMid
              ? interpolate(dimFactor, [0, 1], [0.95, 0.28])
              : 1;
            const borderCol = isScanned
              ? "#FFFFFF"
              : isGold
                ? gold
                : isEdge
                  ? "rgba(245, 158, 11, 0.5)"
                  : isMid
                    ? "rgba(239, 68, 68, 0.25)"
                    : COLORS.borderSubtle;

            return (
              <div
                key={p.num}
                style={{
                  flex: 1,
                  height: 186,
                  borderRadius: 14,
                  backgroundColor: isGold
                    ? "rgba(245, 158, 11, 0.14)"
                    : isScanned
                      ? "rgba(245, 158, 11, 0.08)"
                      : COLORS.terminalBg,
                  border: `${isGold || isScanned ? 2 : 1}px ${isMid ? "dashed" : "solid"} ${borderCol}`,
                  padding: "12px 8px",
                  boxSizing: "border-box",
                  display: "flex",
                  flexDirection: "column",
                  alignItems: "center",
                  justifyContent: "space-between",
                  opacity:
                    interpolate(cardEnter, [0, 0.4], [0, 1], {
                      extrapolateRight: "clamp",
                    }) * cardOpacity,
                  transform: `translateY(${isGold ? -8 * dimFactor : isMid ? 6 * dimFactor : 0}px)`,
                  boxShadow: isGold
                    ? `0 0 24px rgba(245, 158, 11, ${0.28 * dimFactor})`
                    : "none",
                }}
              >
                <span
                  style={{
                    fontFamily: FONT_FAMILY.mono,
                    fontSize: 18,
                    fontWeight: 800,
                    color: isGold
                      ? gold
                      : isMid
                        ? COLORS.textSecondary
                        : COLORS.textPrimary,
                  }}
                >
                  P{p.num}
                </span>

                <div
                  style={{
                    width: "100%",
                    display: "flex",
                    flexDirection: "column",
                    gap: 8,
                    padding: "0 4px",
                  }}
                >
                  {[0.9, 0.72, 0.85, 0.6].map((w, li) => (
                    <div
                      key={li}
                      style={{
                        width: `${w * 100}%`,
                        height: 6,
                        borderRadius: 4,
                        backgroundColor:
                          isGold && li === 1
                            ? gold
                            : isMid
                              ? "rgba(148, 163, 184, 0.3)"
                              : "rgba(255, 255, 255, 0.35)",
                      }}
                    />
                  ))}
                </div>

                <span
                  style={{
                    padding: "3px 8px",
                    borderRadius: 6,
                    backgroundColor: isGold
                      ? gold
                      : isMid
                        ? "rgba(239, 68, 68, 0.18)"
                        : "rgba(255, 255, 255, 0.08)",
                    fontFamily: FONT_FAMILY.zh,
                    fontSize: 14,
                    fontWeight: 800,
                    color: isGold
                      ? "#111827"
                      : isMid
                        ? COLORS.accentRed
                        : COLORS.textSecondary,
                    whiteSpace: "nowrap",
                  }}
                >
                  {isGold ? "高亮" : isMid ? "迷失" : "过渡"}
                </span>
              </div>
            );
          })}
        </div>

        {/* 底部高对比度结论栏 */}
        <div
          style={{
            padding: "12px 28px",
            borderRadius: 999,
            backgroundColor: COLORS.terminalBg,
            border: `1.5px solid ${gold}`,
            display: "inline-flex",
            alignItems: "center",
            gap: 10,
          }}
        >
          <Sparkles size={20} color={gold} />
          <span
            style={{
              fontFamily: FONT_FAMILY.zh,
              fontSize: 24,
              fontWeight: 800,
              color: COLORS.textPrimary,
            }}
          >
            第1页 &amp; 第10页 金光抓取 · 第4~7页 中间漏看
          </span>
        </div>
      </div>
    </>
  );
};

/**
 * 十条规矩首尾牢记/中间消散舞台（u_curve_rules_fade）：
 * Beat 1（0~32%）：10条规矩条带依次弹入排列；
 * Beat 2（32%~55%）：首尾（01-02、09-10）亮蓝/金色锁稳，中间（04-07）模糊降透明度消散，
 * 与 scene-03 的横向文档 U 型曲线彻底拉开版式差异。
 */
const UCurveRulesFadeStage: React.FC<{
  metricLabel: string;
  accentColor: string;
  totalFrames: number;
  soundEnabled: boolean;
}> = ({ metricLabel, accentColor, totalFrames, soundEnabled }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const beat2Start = Math.max(14, Math.round(totalFrames * 0.34));
  const beat3Start = Math.max(beat2Start + 20, Math.round(totalFrames * 0.78));
  const enterSpring = spring({ frame, fps, config: SPRING_CRISP });

  const fadeProgress = interpolate(frame, [beat2Start, beat3Start], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
    easing: EASE_OUT_CUBIC,
  });

  const sky = accentColor || "#38BDF8";
  const gold = COLORS.accentYellow;
  const stageW = CONTENT_WIDTH;

  const rules = [
    { id: "01", text: "第一条：开场核心目标必须对齐", group: "head" as const },
    { id: "02", text: "第二条：首段先定清晰格式标准", group: "head" as const },
    { id: "03", text: "第三条：常规材料按顺序补充", group: "normal" as const },
    { id: "04", text: "第四条：中间附加限制与例外条件", group: "mid" as const },
    { id: "05", text: "第五条：隐藏违约金与赔付上限", group: "mid" as const },
    { id: "06", text: "第六条：具体截止日期与核查细则", group: "mid" as const },
    { id: "07", text: "第七条：特殊情况的免责排除项", group: "mid" as const },
    { id: "08", text: "第八条：通用背景与参考说明", group: "normal" as const },
    { id: "09", text: "第九条：结尾前重点复核指令", group: "tail" as const },
    { id: "10", text: "第十条：最终输出前严禁自行脑补", group: "tail" as const },
  ];

  return (
    <>
      <MicroSfx
        type="pop"
        atFrame={6}
        volume={0.35}
        muted={!soundEnabled}
      />
      <MicroSfx
        type="whoosh"
        atFrame={beat2Start}
        volume={0.42}
        muted={!soundEnabled}
      />
      <TopMetricHeader label={metricLabel} accentColor={sky} />

      <div
        style={{
          position: "absolute",
          left: SAFE_MARGIN_X,
          top: LAYOUT.stageTop + 90,
          width: stageW,
          height: 780,
          borderRadius: 28,
          backgroundColor: COLORS.bgSurface,
          border: `1.5px solid ${fadeProgress > 0.3 ? sky : COLORS.borderSubtle}`,
          boxShadow: BENTO_CARD_SHADOW,
          padding: "24px 34px",
          boxSizing: "border-box",
          display: "flex",
          flexDirection: "column",
          justifyContent: "space-between",
          opacity: interpolate(enterSpring, [0, 0.4], [0, 1], {
            extrapolateRight: "clamp",
          }),
          transform: `scale(${interpolate(enterSpring, [0, 1], [0.95, 1])})`,
        }}
      >
        {/* 10条规矩纵向清单 */}
        <div
          style={{
            position: "relative",
            display: "flex",
            flexDirection: "column",
            gap: 8,
          }}
        >
          {rules.map((r, idx) => {
            const rowIn = spring({
              frame: Math.max(0, frame - idx * 2),
              fps,
              config: SPRING_CRISP,
            });
            const isLocked = r.group === "head" || r.group === "tail";
            const isMid = r.group === "mid";
            const blurPx = isMid ? fadeProgress * 3.8 : 0;
            const rowOpacity = isMid
              ? interpolate(fadeProgress, [0, 1], [1, 0.20])
              : isLocked
                ? 1
                : interpolate(fadeProgress, [0, 1], [0.92, 0.65]);

            const borderCol = isLocked
              ? fadeProgress > 0.25
                ? gold
                : sky
              : isMid
                ? "rgba(239, 68, 68, 0.25)"
                : COLORS.borderSubtle;

            return (
              <div
                key={r.id}
                style={{
                  height: 54,
                  borderRadius: 14,
                  padding: "0 18px",
                  backgroundColor:
                    isLocked && fadeProgress > 0.25
                      ? "rgba(250, 204, 21, 0.12)"
                      : COLORS.terminalBg,
                  border: `${isLocked ? 1.8 : 1}px solid ${borderCol}`,
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "space-between",
                  opacity:
                    interpolate(rowIn, [0, 0.4], [0, 1], {
                      extrapolateRight: "clamp",
                    }) * rowOpacity,
                  filter: blurPx > 0.1 ? `blur(${blurPx.toFixed(1)}px)` : "none",
                  transform: `translateX(${interpolate(rowIn, [0, 1], [-16, 0]).toFixed(1)}px)`,
                }}
              >
                <div style={{ display: "flex", alignItems: "center", gap: 14 }}>
                  <span
                    style={{
                      width: 36,
                      height: 30,
                      borderRadius: 8,
                      backgroundColor:
                        isLocked && fadeProgress > 0.25
                          ? gold
                          : isMid
                            ? "rgba(148, 163, 184, 0.18)"
                            : "rgba(56, 189, 248, 0.18)",
                      display: "inline-flex",
                      alignItems: "center",
                      justifyContent: "center",
                      fontFamily: FONT_FAMILY.mono,
                      fontSize: 17,
                      fontWeight: 800,
                      color:
                        isLocked && fadeProgress > 0.25
                          ? "#111827"
                          : isMid
                            ? COLORS.textSecondary
                            : sky,
                    }}
                  >
                    {r.id}
                  </span>
                  <span
                    style={{
                      fontFamily: FONT_FAMILY.zh,
                      fontSize: 22,
                      fontWeight: isLocked ? 800 : 600,
                      color: isLocked ? COLORS.textPrimary : COLORS.textSecondary,
                    }}
                  >
                    {r.text}
                  </span>
                </div>

                {isLocked && fadeProgress > 0.2 ? (
                  <span
                    style={{
                      display: "inline-flex",
                      alignItems: "center",
                      gap: 6,
                      padding: "4px 12px",
                      borderRadius: 999,
                      backgroundColor: "rgba(250, 204, 21, 0.18)",
                      fontFamily: FONT_FAMILY.zh,
                      fontSize: 17,
                      fontWeight: 800,
                      color: gold,
                    }}
                  >
                    <CheckCircle2 size={16} color={gold} />
                    记得牢
                  </span>
                ) : isMid ? (
                  <span
                    style={{
                      fontFamily: FONT_FAMILY.zh,
                      fontSize: 16,
                      fontWeight: 700,
                      color: COLORS.accentRed,
                    }}
                  >
                    易漏
                  </span>
                ) : null}
              </div>
            );
          })}

          {/* 悬浮在模糊中间段 04~07 之上的高对比度警示标签（不被 blur） */}
          {fadeProgress > 0.15 ? (
            <div
              style={{
                position: "absolute",
                left: "50%",
                top: "50%",
                transform: `translate(-50%, -50%) scale(${interpolate(fadeProgress, [0.15, 1], [0.88, 1]).toFixed(3)})`,
                padding: "12px 26px",
                borderRadius: 999,
                backgroundColor: "rgba(28, 31, 38, 0.94)",
                border: `2px solid ${COLORS.accentRed}`,
                boxShadow: "0 12px 32px rgba(0, 0, 0, 0.55)",
                display: "inline-flex",
                alignItems: "center",
                gap: 10,
                opacity: interpolate(fadeProgress, [0.15, 0.5], [0, 1], {
                  extrapolateRight: "clamp",
                }),
              }}
            >
              <AlertTriangle size={22} color={COLORS.accentRed} />
              <span
                style={{
                  fontFamily: FONT_FAMILY.zh,
                  fontSize: 24,
                  fontWeight: 800,
                  color: COLORS.textPrimary,
                  whiteSpace: "nowrap",
                }}
              >
                中间 04~07 条 · 转眼就糊
              </span>
            </div>
          ) : null}
        </div>

        {/* 底部高对比度结论栏 */}
        <div
          style={{
            display: "flex",
            justifyContent: "center",
          }}
        >
          <div
            style={{
              padding: "10px 26px",
              borderRadius: 999,
              backgroundColor: COLORS.terminalBg,
              border: `1.5px solid ${sky}`,
              display: "inline-flex",
              alignItems: "center",
              gap: 10,
            }}
          >
            <span
              style={{
                fontFamily: FONT_FAMILY.zh,
                fontSize: 23,
                fontWeight: 800,
                color: COLORS.textPrimary,
              }}
            >
              两头（01-02 / 09-10）高亮锁稳 · 中间迅速消散
            </span>
          </div>
        </div>
      </div>
    </>
  );
};

/**
 * 专属光学隐喻舞台：后置主摄红外滤光片像纱窗一样专挡红外线
 * Beat 1：镜头模组切入，红外滤光片滑入感光元件前方
 * Beat 2：滤光片展开为细密纱窗网格，拦截弹回红色红外线并放行日常可见光
 */
const IrFilterScreenStage: React.FC<{
  metricLabel: string;
  accentColor: string;
  totalFrames: number;
  soundEnabled: boolean;
}> = ({ metricLabel, accentColor, totalFrames, soundEnabled }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const beat2Start = Math.max(18, Math.round(totalFrames * 0.44));
  const enterSpring = spring({ frame, fps, config: SPRING_CRISP });
  const filterInsert = spring({
    frame: Math.max(0, frame - 10),
    fps,
    config: SPRING_CRISP,
  });
  const meshProgress = interpolate(frame, [beat2Start, beat2Start + 20], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
    easing: EASE_OUT_CUBIC,
  });
  const beamProgress = interpolate(
    frame,
    [beat2Start + 4, Math.max(beat2Start + 24, totalFrames - 12)],
    [0, 1],
    {
      extrapolateLeft: "clamp",
      extrapolateRight: "clamp",
      easing: EASE_OUT_CUBIC,
    }
  );

  const amber = accentColor || "#F59E0B";
  const irRed = "#EF4444";
  const visCyan = "#38BDF8";
  const stageW = CONTENT_WIDTH;

  const filterYOffset = interpolate(filterInsert, [0, 1], [-150, 0]);
  const meshScaleX = interpolate(meshProgress, [0, 1], [1, 1.35]);
  const irInX = interpolate(Math.min(beamProgress * 1.45, 1), [0, 1], [130, 442]);
  const irBounceT = Math.max(0, (beamProgress - 0.36) / 0.64);
  const irBounceX = interpolate(irBounceT, [0, 1], [442, 215]);
  const irBounceYUp = interpolate(irBounceT, [0, 1], [175, 105]);
  const irBounceYMid = interpolate(irBounceT, [0, 1], [275, 225]);
  const visPassX = interpolate(beamProgress, [0, 1], [130, 725]);
  const isBeat2 = frame >= beat2Start;

  return (
    <>
      <MicroSfx
        type="whoosh"
        atFrame={6}
        volume={0.36}
        muted={!soundEnabled}
      />
      <MicroSfx
        type="pop"
        atFrame={beat2Start}
        volume={0.42}
        muted={!soundEnabled}
      />
      <TopMetricHeader label={metricLabel} accentColor={amber} />

      <div
        style={{
          position: "absolute",
          left: SAFE_MARGIN_X,
          top: LAYOUT.stageTop + 90,
          width: stageW,
          height: 780,
          borderRadius: 28,
          backgroundColor: COLORS.bgSurface,
          border: `1.5px solid ${isBeat2 ? amber : COLORS.borderSubtle}`,
          boxShadow: BENTO_CARD_SHADOW,
          padding: "26px 32px",
          boxSizing: "border-box",
          display: "flex",
          flexDirection: "column",
          justifyContent: "space-between",
          opacity: interpolate(enterSpring, [0, 0.4], [0, 1], {
            extrapolateRight: "clamp",
          }),
          transform: `scale(${interpolate(enterSpring, [0, 1], [0.95, 1])})`,
        }}
      >
        {/* 顶栏状态标 */}
        <div
          style={{
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
          }}
        >
          <span
            style={{
              padding: "6px 16px",
              borderRadius: 999,
              backgroundColor: COLORS.terminalBg,
              border: `1px solid ${COLORS.borderSubtle}`,
              fontFamily: FONT_FAMILY.zh,
              fontSize: 20,
              fontWeight: 700,
              color: COLORS.textSecondary,
            }}
          >
            后置主摄光路剖面
          </span>
          <span
            style={{
              padding: "6px 16px",
              borderRadius: 999,
              backgroundColor: isBeat2
                ? "rgba(245, 158, 11, 0.16)"
                : COLORS.accentBlueBg,
              border: `1px solid ${isBeat2 ? amber : COLORS.accentBlueBorder}`,
              fontFamily: FONT_FAMILY.zh,
              fontSize: 20,
              fontWeight: 800,
              color: isBeat2 ? amber : visCyan,
            }}
          >
            {isBeat2 ? "纱窗网格拦截红外线" : "红外滤光片嵌入光路"}
          </span>
        </div>

        {/* 核心光路 SVG */}
        <svg
          viewBox="0 0 888 550"
          width="100%"
          height="550"
          style={{ display: "block", overflow: "visible" }}
        >
          <defs>
            <linearGradient id="lensGlassGrad" x1="0" y1="0" x2="1" y2="1">
              <stop offset="0%" stopColor="rgba(56, 189, 248, 0.35)" />
              <stop offset="100%" stopColor="rgba(56, 189, 248, 0.08)" />
            </linearGradient>
            <linearGradient id="irFilterGrad" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor="rgba(245, 158, 11, 0.45)" />
              <stop offset="50%" stopColor="rgba(250, 204, 21, 0.28)" />
              <stop offset="100%" stopColor="rgba(245, 158, 11, 0.45)" />
            </linearGradient>
            <pattern
              id="screenMeshPattern"
              width="14"
              height="14"
              patternUnits="userSpaceOnUse"
            >
              <path
                d="M 14 0 L 0 0 0 14"
                fill="none"
                stroke="#FBBF24"
                strokeWidth="1.5"
                strokeOpacity={0.35 + meshProgress * 0.55}
              />
            </pattern>
          </defs>

          {/* 暗灰镜头模组腔体框 */}
          <rect
            x="44"
            y="62"
            width="800"
            height="420"
            rx="24"
            fill="#13161C"
            stroke="rgba(255,255,255,0.09)"
            strokeWidth="1.5"
          />

          {/* 左侧：手机后置主摄镜片组 */}
          <g>
            <rect
              x="76"
              y="120"
              width="74"
              height="304"
              rx="18"
              fill="#1E2430"
              stroke="rgba(148,163,184,0.35)"
              strokeWidth="2"
            />
            <path
              d="M 110 138 Q 142 272 110 406 Q 94 272 110 138 Z"
              fill="url(#lensGlassGrad)"
              stroke="#38BDF8"
              strokeWidth="2"
            />
            <text
              x="113"
              y="456"
              textAnchor="middle"
              fill="#CBD5E1"
              fontSize="21"
              fontWeight="700"
              fontFamily={FONT_FAMILY.zh}
            >
              后置主摄镜头
            </text>
          </g>

          {/* 中部：红外滤光片（Beat 1 滑入 + Beat 2 展开为纱窗网格） */}
          <g transform={`translate(0, ${filterYOffset.toFixed(1)})`}>
            {/* 滤光片发光背晕 */}
            <rect
              x={448 - 16 * meshScaleX}
              y="112"
              width={32 * meshScaleX}
              height="320"
              rx="10"
              fill="url(#irFilterGrad)"
              stroke={amber}
              strokeWidth="2.5"
            />
            {/* 细密纱窗网格层 */}
            <rect
              x={448 - 16 * meshScaleX}
              y="112"
              width={32 * meshScaleX}
              height="320"
              rx="10"
              fill="url(#screenMeshPattern)"
              opacity={0.35 + meshProgress * 0.65}
            />
            {/* 顶部标签 */}
            <rect
              x="358"
              y="72"
              width="208"
              height="34"
              rx="17"
              fill="rgba(245, 158, 11, 0.2)"
              stroke={amber}
              strokeWidth="1.5"
            />
            <text
              x="462"
              y="96"
              textAnchor="middle"
              fill="#FDE68A"
              fontSize="19"
              fontWeight="800"
              fontFamily={FONT_FAMILY.zh}
            >
              {isBeat2 ? "红外滤光片 · 纱窗" : "红外滤光片"}
            </text>
          </g>

          {/* 右侧：CMOS 感光元件 */}
          <g>
            <rect
              x="718"
              y="148"
              width="88"
              height="248"
              rx="14"
              fill="#18202C"
              stroke="#38BDF8"
              strokeWidth="2"
            />
            {/* CMOS 像素阵格 */}
            {[0, 1, 2, 3, 4, 5].map((r) => (
              <rect
                key={r}
                x="732"
                y={166 + r * 36}
                width="60"
                height="24"
                rx="5"
                fill="rgba(56, 189, 248, 0.14)"
                stroke="rgba(56, 189, 248, 0.35)"
                strokeWidth="1"
              />
            ))}
            <text
              x="762"
              y="432"
              textAnchor="middle"
              fill="#F8FAFC"
              fontSize="20"
              fontWeight="800"
              fontFamily={FONT_FAMILY.zh}
            >
              CMOS 传感器
            </text>
            <text
              x="762"
              y="458"
              textAnchor="middle"
              fill={isBeat2 ? "#F87171" : "#94A3B8"}
              fontSize="17"
              fontWeight="700"
              fontFamily={FONT_FAMILY.zh}
            >
              {isBeat2 ? "收不到红外线" : "待成像区域"}
            </text>
          </g>

          {/* Beat 2 光线动效：红色红外线被纱窗弹回 + 可见光穿透 */}
          {isBeat2 ? (
            <g>
              {/* 红色红外光束 1 (上) */}
              <line
                x1="152"
                y1="175"
                x2={irInX}
                y2="175"
                stroke={irRed}
                strokeWidth="5"
                strokeLinecap="round"
                strokeDasharray="12 8"
              />
              {/* 红色红外光束 2 (中) */}
              <line
                x1="152"
                y1="275"
                x2={irInX}
                y2="275"
                stroke={irRed}
                strokeWidth="5"
                strokeLinecap="round"
                strokeDasharray="12 8"
              />

              {/* 撞击弹回 */}
              {irBounceT > 0.02 ? (
                <g opacity={Math.min(1, irBounceT * 2)}>
                  {/* 弹回波纹点 */}
                  <circle
                    cx="434"
                    cy="175"
                    r={6 + Math.sin(frame * 0.4) * 3}
                    fill={irRed}
                  />
                  <circle
                    cx="434"
                    cy="275"
                    r={6 + Math.cos(frame * 0.4) * 3}
                    fill={irRed}
                  />
                  {/* 弹回射线 */}
                  <line
                    x1="434"
                    y1="175"
                    x2={irBounceX}
                    y2={irBounceYUp}
                    stroke="#FCA5A5"
                    strokeWidth="4"
                    strokeLinecap="round"
                  />
                  <line
                    x1="434"
                    y1="275"
                    x2={irBounceX}
                    y2={irBounceYMid}
                    stroke="#FCA5A5"
                    strokeWidth="4"
                    strokeLinecap="round"
                  />
                  {/* 弹回箭头标注 */}
                  <rect
                    x="185"
                    y="108"
                    width="196"
                    height="36"
                    rx="18"
                    fill="rgba(239, 68, 68, 0.22)"
                    stroke={irRed}
                    strokeWidth="1.5"
                  />
                  <text
                    x="283"
                    y="133"
                    textAnchor="middle"
                    fill="#FECACA"
                    fontSize="19"
                    fontWeight="800"
                    fontFamily={FONT_FAMILY.zh}
                  >
                    红外线被直接弹回
                  </text>
                </g>
              ) : null}

              {/* 日常可见光穿透纱窗 */}
              <line
                x1="152"
                y1="355"
                x2={visPassX}
                y2="355"
                stroke={visCyan}
                strokeWidth="4"
                strokeLinecap="round"
              />
              {visPassX > 520 ? (
                <g>
                  <circle cx={visPassX} cy="355" r="7" fill="#BAE6FD" />
                  <rect
                    x="512"
                    y="314"
                    width="180"
                    height="32"
                    rx="16"
                    fill="rgba(56, 189, 248, 0.18)"
                    stroke={visCyan}
                    strokeWidth="1.2"
                  />
                  <text
                    x="602"
                    y="336"
                    textAnchor="middle"
                    fill="#BAE6FD"
                    fontSize="18"
                    fontWeight="700"
                    fontFamily={FONT_FAMILY.zh}
                  >
                    日常可见光穿过
                  </text>
                </g>
              ) : null}
            </g>
          ) : (
            <g opacity={0.85}>
              <text
                x="290"
                y="272"
                textAnchor="middle"
                fill="#94A3B8"
                fontSize="21"
                fontWeight="700"
                fontFamily={FONT_FAMILY.zh}
              >
                入射光线路径 ➔
              </text>
            </g>
          )}
        </svg>

        {/* 底部高对比度结论栏 */}
        <div style={{ display: "flex", justifyContent: "center" }}>
          <div
            style={{
              padding: "10px 28px",
              borderRadius: 999,
              backgroundColor: COLORS.terminalBg,
              border: `1.5px solid ${amber}`,
              display: "inline-flex",
              alignItems: "center",
              gap: 10,
            }}
          >
            <span
              style={{
                fontFamily: FONT_FAMILY.zh,
                fontSize: 23,
                fontWeight: 800,
                color: COLORS.textPrimary,
              }}
            >
              {isBeat2
                ? "像一道细密纱窗 · 专挡红外线进传感器"
                : "主摄内置红外滤光片 · 准备拦截红外光"}
            </span>
          </div>
        </div>
      </div>
    </>
  );
};

/**
 * 专属同轴反光光学舞台：关灯拉帘 + 手电贴眼角扫插座/报警器 + 玻璃镜片原路弹回亮点
 * Beat 1：暗室环境，手电贴近眼角视线水平射出光束
 * Beat 2：光束横扫墙面插座孔与天花板报警器
 * Beat 3：光束击中隐藏曲面玻璃镜片，沿同轴原路弹回并爆出一颗锐利亮点
 */
const CoaxialLensReflectionStage: React.FC<{
  metricLabel: string;
  accentColor: string;
  totalFrames: number;
  soundEnabled: boolean;
}> = ({ metricLabel, accentColor, totalFrames, soundEnabled }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const beat2Start = Math.max(18, Math.round(totalFrames * 0.32));
  const beat3Start = Math.max(beat2Start + 24, Math.round(totalFrames * 0.65));
  const enterSpring = spring({ frame, fps, config: SPRING_CRISP });

  const scanProgress = interpolate(
    frame,
    [beat2Start, beat3Start - 6],
    [0, 1],
    {
      extrapolateLeft: "clamp",
      extrapolateRight: "clamp",
      easing: EASE_OUT_CUBIC,
    }
  );
  const hitProgress = interpolate(
    frame,
    [beat3Start, Math.min(totalFrames - 8, beat3Start + 24)],
    [0, 1],
    {
      extrapolateLeft: "clamp",
      extrapolateRight: "clamp",
      easing: EASE_OUT_CUBIC,
    }
  );

  const sky = accentColor || "#38BDF8";
  const stageW = CONTENT_WIDTH;

  // 光束瞄准目标 Y：Beat1 水平(305) -> Beat2 先扫上方报警器(155) 再落回插座孔(378) -> Beat3 锁定插座隐藏镜片(378)
  const targetY =
    frame < beat2Start
      ? 305
      : frame < beat3Start
        ? scanProgress < 0.5
          ? interpolate(scanProgress, [0, 0.5], [305, 155])
          : interpolate(scanProgress, [0.5, 1], [155, 378])
        : 378;

  const returnBeamX = interpolate(hitProgress, [0, 1], [748, 185]);
  const returnBeamY = interpolate(hitProgress, [0, 1], [378, 305]);
  const glintPulse =
    frame >= beat3Start
      ? 1 + Math.sin((frame - beat3Start) * 0.35) * 0.16
      : 0;

  const beatStage =
    frame >= beat3Start ? 3 : frame >= beat2Start ? 2 : 1;

  return (
    <>
      <MicroSfx
        type="whoosh"
        atFrame={6}
        volume={0.36}
        muted={!soundEnabled}
      />
      <MicroSfx
        type="ding"
        atFrame={beat3Start}
        volume={0.48}
        muted={!soundEnabled}
      />
      <TopMetricHeader
        label={metricLabel}
        accentColor={beatStage === 3 ? COLORS.accentYellow : sky}
      />

      <div
        style={{
          position: "absolute",
          left: SAFE_MARGIN_X,
          top: LAYOUT.stageTop + 90,
          width: stageW,
          height: 780,
          borderRadius: 28,
          backgroundColor: COLORS.bgSurface,
          border: `1.5px solid ${beatStage === 3 ? COLORS.accentYellow : sky}`,
          boxShadow: BENTO_CARD_SHADOW,
          padding: "26px 32px",
          boxSizing: "border-box",
          display: "flex",
          flexDirection: "column",
          justifyContent: "space-between",
          opacity: interpolate(enterSpring, [0, 0.4], [0, 1], {
            extrapolateRight: "clamp",
          }),
          transform: `scale(${interpolate(enterSpring, [0, 1], [0.95, 1])})`,
        }}
      >
        {/* 顶栏节拍状态 */}
        <div
          style={{
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
          }}
        >
          <span
            style={{
              padding: "6px 16px",
              borderRadius: 999,
              backgroundColor: COLORS.terminalBg,
              border: `1px solid ${COLORS.borderSubtle}`,
              fontFamily: FONT_FAMILY.zh,
              fontSize: 20,
              fontWeight: 700,
              color: COLORS.textSecondary,
            }}
          >
            关灯拉严窗帘 · 暗室同轴扫描
          </span>
          <span
            style={{
              padding: "6px 16px",
              borderRadius: 999,
              backgroundColor:
                beatStage === 3 ? COLORS.accentYellowBg : COLORS.accentBlueBg,
              border: `1px solid ${beatStage === 3 ? COLORS.accentYellowBorder : COLORS.accentBlueBorder}`,
              fontFamily: FONT_FAMILY.zh,
              fontSize: 20,
              fontWeight: 800,
              color: beatStage === 3 ? COLORS.accentYellow : sky,
            }}
          >
            {beatStage === 1
              ? "手电贴近眼角水平射出"
              : beatStage === 2
                ? "横扫插座与报警器孔洞"
                : "镜片原路弹回锐利亮点"}
          </span>
        </div>

        {/* 暗室同轴反射 SVG */}
        <svg
          viewBox="0 0 888 550"
          width="100%"
          height="550"
          style={{ display: "block", overflow: "visible" }}
        >
          <defs>
            <linearGradient id="torchBeamGrad" x1="0" y1="0" x2="1" y2="0">
              <stop offset="0%" stopColor="rgba(56, 189, 248, 0.42)" />
              <stop offset="70%" stopColor="rgba(56, 189, 248, 0.16)" />
              <stop offset="100%" stopColor="rgba(56, 189, 248, 0.04)" />
            </linearGradient>
            <radialGradient id="glintGlowGrad" cx="50%" cy="50%" r="50%">
              <stop offset="0%" stopColor="#FFFFFF" stopOpacity="1" />
              <stop offset="35%" stopColor="#FACC15" stopOpacity="0.9" />
              <stop offset="100%" stopColor="#38BDF8" stopOpacity="0" />
            </radialGradient>
          </defs>

          {/* 暗室房间底框 */}
          <rect
            x="44"
            y="48"
            width="800"
            height="448"
            rx="24"
            fill="#0F131A"
            stroke="rgba(255,255,255,0.08)"
            strokeWidth="1.5"
          />
          {/* 天花板与右侧墙面结构线 */}
          <line
            x1="44"
            y1="108"
            x2="844"
            y2="108"
            stroke="rgba(148, 163, 184, 0.2)"
            strokeWidth="2"
          />
          <line
            x1="710"
            y1="108"
            x2="710"
            y2="496"
            stroke="rgba(148, 163, 184, 0.2)"
            strokeWidth="2"
          />

          {/* 左侧窗帘剪影 */}
          <path
            d="M 56 58 L 106 58 L 106 486 L 56 486 Z"
            fill="rgba(30, 41, 59, 0.55)"
          />
          <text
            x="81"
            y="100"
            textAnchor="middle"
            fill="#64748B"
            fontSize="15"
            fontWeight="700"
            fontFamily={FONT_FAMILY.zh}
          >
            拉严窗帘
          </text>

          {/* 扫描聚光锥形光束 */}
          <polygon
            points={`185,305 748,${(targetY - 62).toFixed(1)} 748,${(targetY + 62).toFixed(1)}`}
            fill="url(#torchBeamGrad)"
          />

          {/* 左侧：人眼 + 手电筒贴眼角 */}
          <g>
            {/* 眼睛轮廓 */}
            <path
              d="M 116 268 Q 148 242 180 268 Q 148 294 116 268 Z"
              fill="#1E293B"
              stroke="#E2E8F0"
              strokeWidth="2.5"
            />
            <circle cx="148" cy="268" r="10" fill={sky} />
            <circle cx="148" cy="268" r="4" fill="#0F172A" />
            {/* 手电筒紧贴眼角下方 */}
            <rect
              x="122"
              y="296"
              width="62"
              height="20"
              rx="6"
              fill="#334155"
              stroke="#94A3B8"
              strokeWidth="2"
            />
            <rect x="176" y="294" width="12" height="24" rx="3" fill={sky} />
            <rect
              x="86"
              y="334"
              width="148"
              height="34"
              rx="17"
              fill="rgba(56, 189, 248, 0.16)"
              stroke={sky}
              strokeWidth="1.4"
            />
            <text
              x="160"
              y="357"
              textAnchor="middle"
              fill="#E0F2FE"
              fontSize="18"
              fontWeight="800"
              fontFamily={FONT_FAMILY.zh}
            >
              手电贴近眼角
            </text>
          </g>

          {/* 右上：天花板烟感报警器 */}
          <g>
            <path
              d="M 656 108 L 764 108 L 750 148 L 670 148 Z"
              fill="#1E293B"
              stroke={
                beatStage === 2 && scanProgress < 0.65 ? sky : "#475569"
              }
              strokeWidth="2"
            />
            <circle cx="710" cy="148" r="6" fill="#0F172A" stroke="#64748B" />
            <text
              x="710"
              y="182"
              textAnchor="middle"
              fill="#CBD5E1"
              fontSize="18"
              fontWeight="700"
              fontFamily={FONT_FAMILY.zh}
            >
              天花板报警器
            </text>
          </g>

          {/* 右下：墙面插座 + 隐藏曲面玻璃镜片 */}
          <g>
            <rect
              x="718"
              y="318"
              width="78"
              height="120"
              rx="14"
              fill="#1E293B"
              stroke={beatStage === 3 ? COLORS.accentYellow : "#64748B"}
              strokeWidth="2.5"
            />
            {/* 常规插孔 */}
            <line
              x1="742"
              y1="340"
              x2="742"
              y2="354"
              stroke="#64748B"
              strokeWidth="4"
              strokeLinecap="round"
            />
            <line
              x1="772"
              y1="340"
              x2="772"
              y2="354"
              stroke="#64748B"
              strokeWidth="4"
              strokeLinecap="round"
            />
            {/* 隐藏微型玻璃镜片小孔 */}
            <circle
              cx="748"
              cy="378"
              r="11"
              fill="#090D16"
              stroke={beatStage === 3 ? COLORS.accentYellow : "#94A3B8"}
              strokeWidth="2"
            />
            <path
              d="M 742 372 Q 752 378 742 384"
              fill="none"
              stroke="#BAE6FD"
              strokeWidth="2.5"
            />
            <text
              x="757"
              y="468"
              textAnchor="middle"
              fill="#E2E8F0"
              fontSize="18"
              fontWeight="700"
              fontFamily={FONT_FAMILY.zh}
            >
              墙面插座孔洞
            </text>
          </g>

          {/* Beat 3：同轴原路弹回光束 + 星芒高亮反光点 */}
          {beatStage === 3 ? (
            <g>
              {/* 原路弹回高光射线 */}
              <line
                x1="748"
                y1="378"
                x2={returnBeamX}
                y2={returnBeamY}
                stroke="#FACC15"
                strokeWidth="4.5"
                strokeLinecap="round"
              />
              <line
                x1="748"
                y1="378"
                x2={returnBeamX}
                y2={returnBeamY}
                stroke="#FFFFFF"
                strokeWidth="2"
                strokeDasharray="10 8"
              />
              {/* 镜片位置爆裂高光星芒 */}
              <g
                transform={`translate(748, 378) scale(${glintPulse.toFixed(3)})`}
              >
                <circle cx="0" cy="0" r="34" fill="url(#glintGlowGrad)" />
                <path
                  d="M -26 0 L -5 -5 L 0 -26 L 5 -5 L 26 0 L 5 5 L 0 26 L -5 5 Z"
                  fill="#FFFFFF"
                />
                <circle cx="0" cy="0" r="6" fill="#FEF08A" />
              </g>
              {/* 原路弹回文字提示 */}
              <rect
                x="358"
                y="296"
                width="244"
                height="38"
                rx="19"
                fill="rgba(250, 204, 21, 0.2)"
                stroke={COLORS.accentYellow}
                strokeWidth="1.6"
              />
              <text
                x="480"
                y="322"
                textAnchor="middle"
                fill="#FEF08A"
                fontSize="20"
                fontWeight="800"
                fontFamily={FONT_FAMILY.zh}
              >
                光线原路弹回 · 闪出亮点
              </text>
            </g>
          ) : null}
        </svg>

        {/* 底部高对比度结论栏 */}
        <div style={{ display: "flex", justifyContent: "center" }}>
          <div
            style={{
              padding: "10px 28px",
              borderRadius: 999,
              backgroundColor: COLORS.terminalBg,
              border: `1.5px solid ${beatStage === 3 ? COLORS.accentYellow : sky}`,
              display: "inline-flex",
              alignItems: "center",
              gap: 10,
            }}
          >
            <span
              style={{
                fontFamily: FONT_FAMILY.zh,
                fontSize: 23,
                fontWeight: 800,
                color: COLORS.textPrimary,
              }}
            >
              {beatStage === 3
                ? "玻璃镜片必反光 · 原路弹回一颗清晰亮点"
                : beatStage === 2
                  ? "逐个横扫床尾插座与天花板报警器"
                  : "手电筒贴近眼角 · 保持光线与视线同轴"}
            </span>
          </div>
        </div>
      </div>
    </>
  );
};

const WEIGHTED_DICE_SAMPLES = [
  { label: "7", illusionPct: 22, realPct: 70, tone: "warn" as const, tag: "高频扎堆" },
  { label: "13", illusionPct: 22, realPct: 12, tone: "muted" as const, tag: "" },
  { label: "27", illusionPct: 22, realPct: 14, tone: "muted" as const, tag: "" },
  { label: "42", illusionPct: 22, realPct: 92, tone: "danger" as const, tag: "36% 撞车峰" },
  { label: "58", illusionPct: 22, realPct: 10, tone: "muted" as const, tag: "" },
  { label: "68", illusionPct: 22, realPct: 11, tone: "muted" as const, tag: "" },
  { label: "84", illusionPct: 22, realPct: 9, tone: "muted" as const, tag: "" },
  { label: "93", illusionPct: 22, realPct: 13, tone: "muted" as const, tag: "" },
];

/**
 * 概率接龙骰子揭秘舞台（weighted_dice_histogram）：
 * Beat 1（0~40%）：展示 3D 脑核与看似等概率的 AI 伪随机骰子外壳；
 * Beat 2（40%~100%）：掀开外壳演变为高耸的 42 / 7 概率柱状图，直观呈现高频词凑数。
 */
const WeightedDiceHistogramStage: React.FC<{
  metricLabel: string;
  accentColor: string;
  totalFrames: number;
  iconSrc: string | null;
  soundEnabled: boolean;
}> = ({ metricLabel, accentColor, totalFrames, iconSrc, soundEnabled }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const beat2Start = Math.max(24, Math.round(totalFrames * 0.40));
  const enterOpacity = interpolate(frame, [0, 4], [0.88, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  const beat2Progress = interpolate(
    frame,
    [beat2Start, beat2Start + 18],
    [0, 1],
    {
      extrapolateLeft: "clamp",
      extrapolateRight: "clamp",
      easing: EASE_OUT_CUBIC,
    }
  );
  const beat2Spring =
    frame < beat2Start
      ? 0
      : spring({
          frame: frame - beat2Start,
          fps,
          config: SPRING_HEAVY,
        });

  const isBeat2 = beat2Progress > 0.25;
  const floatY = Math.sin((frame / fps) * 2.4) * 8;
  const shellOpacity = interpolate(beat2Progress, [0, 0.55], [1, 0], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  const histOpacity = interpolate(beat2Progress, [0.2, 0.85], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  const trialCount = Math.round(
    interpolate(frame, [beat2Start, totalFrames - 8], [100, 1000], {
      extrapolateLeft: "clamp",
      extrapolateRight: "clamp",
    })
  );
  const scanPct = interpolate(
    frame,
    [beat2Start, totalFrames - 6],
    [0, 100],
    {
      extrapolateLeft: "clamp",
      extrapolateRight: "clamp",
    }
  );

  return (
    <>
      <MicroSfx
        type="pop"
        atFrame={beat2Start}
        volume={0.45}
        muted={!soundEnabled}
      />
      <div
        style={{
          position: "absolute",
          left: SAFE_MARGIN_X,
          top: LAYOUT.stageTop + 40,
          width: CONTENT_WIDTH,
          height: 900,
          borderRadius: 28,
          backgroundColor: "rgba(38, 42, 52, 0.92)",
          border: `1.5px solid ${isBeat2 ? accentColor : COLORS.borderSubtle}`,
          boxShadow: BENTO_CARD_SHADOW,
          padding: "32px 38px",
          display: "flex",
          flexDirection: "column",
          justifyContent: "space-between",
          overflow: "hidden",
          opacity: enterOpacity,
        }}
      >
        {/* 顶栏状态标签：Beat 1 伪装骰子 -> Beat 2 概率接龙 */}
        <div
          style={{
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            gap: 16,
          }}
        >
          <div
            style={{
              display: "inline-flex",
              alignItems: "center",
              gap: 10,
              padding: "10px 22px",
              borderRadius: 999,
              backgroundColor: isBeat2
                ? "rgba(255, 159, 28, 0.16)"
                : COLORS.accentBlueBg,
              border: `1.5px solid ${isBeat2 ? accentColor : COLORS.accentBlueBorder}`,
            }}
          >
            <AlertTriangle
              size={22}
              color={isBeat2 ? accentColor : COLORS.accentBlue}
            />
            <span
              style={{
                fontFamily: FONT_FAMILY.zh,
                fontSize: 24,
                fontWeight: 800,
                color: isBeat2 ? accentColor : COLORS.textPrimary,
              }}
            >
              {isBeat2
                ? "掀开底层 · 概率接龙凑高频"
                : "表面假象 · 看似随机摇骰子"}
            </span>
          </div>

          <div
            style={{
              padding: "8px 18px",
              borderRadius: 999,
              backgroundColor: COLORS.terminalBg,
              border: `1px solid ${COLORS.borderSubtle}`,
              fontFamily: FONT_FAMILY.mono,
              fontSize: 21,
              fontWeight: 700,
              fontVariantNumeric: "tabular-nums",
              color: isBeat2 ? "#F87171" : COLORS.textSecondary,
            }}
          >
            {isBeat2 ? `实测 n=${trialCount} · 42/7 扎堆` : "1 ~ 100 等概率?"}
          </div>
        </div>

        {/* 主舞台：Beat 1 伪随机骰子外壳 -> Beat 2 高耸 42/7 概率柱状图 */}
        <div
          style={{
            position: "relative",
            flex: 1,
            marginTop: 22,
            marginBottom: 22,
            borderRadius: 22,
            backgroundColor: COLORS.terminalBg,
            border: `1px solid ${COLORS.terminalBorder}`,
            overflow: "hidden",
          }}
        >
          {/* Beat 1：AI 脑核 + 看似均匀的骰子候选壳 */}
          <div
            style={{
              position: "absolute",
              inset: 0,
              display: "flex",
              flexDirection: "column",
              alignItems: "center",
              justifyContent: "center",
              gap: 28,
              opacity: shellOpacity,
              transform: `translate3d(0, ${(-beat2Progress * 36).toFixed(1)}px, 0) scale(${(1 - beat2Progress * 0.08).toFixed(4)})`,
            }}
          >
            {iconSrc ? (
              <div
                style={{
                  position: "relative",
                  width: 240,
                  height: 240,
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "center",
                  transform: `translate3d(0, ${floatY.toFixed(1)}px, 0)`,
                }}
              >
                <div
                  style={{
                    position: "absolute",
                    width: 220,
                    height: 220,
                    borderRadius: "50%",
                    background:
                      "radial-gradient(circle, rgba(59,130,246,0.28) 0%, rgba(19,22,28,0) 70%)",
                  }}
                />
                <Img
                  src={iconSrc}
                  maxRetries={0}
                  style={{
                    width: 210,
                    height: 210,
                    objectFit: "contain",
                  }}
                />
              </div>
            ) : null}

            <div
              style={{
                display: "flex",
                alignItems: "center",
                gap: 16,
              }}
            >
              {["13", "27", "42", "7", "68", "84"].map((num, idx) => (
                <div
                  key={num}
                  style={{
                    width: 102,
                    height: 102,
                    borderRadius: 18,
                    backgroundColor: COLORS.bgSurface,
                    border: `1.5px solid ${COLORS.accentBlueBorder}`,
                    display: "flex",
                    flexDirection: "column",
                    alignItems: "center",
                    justifyContent: "center",
                    gap: 4,
                    transform: `translate3d(0, ${(Math.sin((frame / fps) * 3 + idx) * 5).toFixed(1)}px, 0)`,
                  }}
                >
                  <span
                    style={{
                      fontFamily: FONT_FAMILY.mono,
                      fontSize: 32,
                      fontWeight: 900,
                      color: COLORS.textPrimary,
                    }}
                  >
                    {num}
                  </span>
                  <span
                    style={{
                      fontFamily: FONT_FAMILY.mono,
                      fontSize: 16,
                      color: COLORS.textSecondary,
                    }}
                  >
                    1%?
                  </span>
                </div>
              ))}
            </div>

            <div
              style={{
                padding: "10px 24px",
                borderRadius: 999,
                backgroundColor: COLORS.accentBlueBg,
                border: `1px solid ${COLORS.accentBlueBorder}`,
                fontFamily: FONT_FAMILY.zh,
                fontSize: 25,
                fontWeight: 700,
                color: COLORS.textPrimary,
              }}
            >
              外壳伪装成均匀随机骰子 · 正在掀开底层机制...
            </div>
          </div>

          {/* Beat 2：掀开外壳后的 42 / 7 高耸概率柱状图 */}
          <div
            style={{
              position: "absolute",
              inset: 0,
              padding: "28px 34px 26px",
              display: "flex",
              flexDirection: "column",
              justifyContent: "space-between",
              opacity: histOpacity,
              transform: `translate3d(0, ${((1 - beat2Progress) * 28).toFixed(1)}px, 0)`,
            }}
          >
            {/* 小型紧凑脑核提示行 */}
            <div
              style={{
                display: "flex",
                alignItems: "center",
                justifyContent: "space-between",
              }}
            >
              <div
                style={{
                  display: "flex",
                  alignItems: "center",
                  gap: 12,
                }}
              >
                {iconSrc ? (
                  <Img
                    src={iconSrc}
                    maxRetries={0}
                    style={{ width: 52, height: 52, objectFit: "contain" }}
                  />
                ) : null}
                <span
                  style={{
                    fontFamily: FONT_FAMILY.zh,
                    fontSize: 26,
                    fontWeight: 800,
                    color: COLORS.textPrimary,
                  }}
                >
                  实测输出概率分布（无真实骰子）
                </span>
              </div>
              <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
                <span
                  style={{
                    padding: "6px 12px",
                    borderRadius: 999,
                    backgroundColor: "rgba(59, 130, 246, 0.14)",
                    border: "1px dashed rgba(59, 130, 246, 0.55)",
                    fontFamily: FONT_FAMILY.zh,
                    fontSize: 17,
                    fontWeight: 700,
                    color: COLORS.accentBlue,
                  }}
                >
                  --- 理想均匀线
                </span>
                <span
                  style={{
                    padding: "6px 14px",
                    borderRadius: 999,
                    backgroundColor: "rgba(248, 113, 113, 0.18)",
                    border: "1px solid rgba(248, 113, 113, 0.45)",
                    fontFamily: FONT_FAMILY.zh,
                    fontSize: 20,
                    fontWeight: 800,
                    color: "#F87171",
                  }}
                >
                  高频套路严重偏科
                </span>
              </div>
            </div>

            {/* 柱状图画布 */}
            <div
              style={{
                position: "relative",
                flex: 1,
                marginTop: 18,
                display: "flex",
                alignItems: "flex-end",
                justifyContent: "space-between",
                gap: 16,
                padding: "44px 12px 0",
                borderBottom: `2px solid ${COLORS.borderSubtle}`,
              }}
            >
              {/* 理想均匀虚线基准 */}
              <div
                style={{
                  position: "absolute",
                  left: 0,
                  right: 0,
                  bottom: "22%",
                  borderTop: "2px dashed rgba(59, 130, 246, 0.45)",
                  pointerEvents: "none",
                }}
              />

              {WEIGHTED_DICE_SAMPLES.map((bar, idx) => {
                const wave =
                  beat2Progress > 0.3
                    ? Math.sin((frame / fps) * 3.6 + idx * 0.85) * 2.2
                    : 0;
                const heightPct =
                  interpolate(
                    beat2Progress,
                    [0, 1],
                    [bar.illusionPct, bar.realPct]
                  ) + wave;
                const pulse =
                  bar.tone === "danger"
                    ? 1 + 0.03 * Math.sin((frame / fps) * 6)
                    : 1;
                const barColor =
                  bar.tone === "danger"
                    ? "#FF4D4F"
                    : bar.tone === "warn"
                      ? "#FF9F1C"
                      : "#475569";

                return (
                  <div
                    key={bar.label}
                    style={{
                      flex: 1,
                      height: "100%",
                      display: "flex",
                      flexDirection: "column",
                      alignItems: "center",
                      justifyContent: "flex-end",
                      gap: 10,
                    }}
                  >
                    {bar.tag ? (
                      <div
                        style={{
                          padding: "4px 10px",
                          borderRadius: 999,
                          backgroundColor:
                            bar.tone === "danger"
                              ? "rgba(255, 77, 79, 0.22)"
                              : "rgba(255, 159, 28, 0.22)",
                          border: `1px solid ${barColor}`,
                          fontFamily: FONT_FAMILY.zh,
                          fontSize: 17,
                          fontWeight: 800,
                          color: barColor,
                          whiteSpace: "nowrap",
                          transform: `scale(${pulse.toFixed(4)})`,
                        }}
                      >
                        {bar.tag}
                      </div>
                    ) : null}

                    <div
                      style={{
                        width: "76%",
                        height: `${Math.max(6, heightPct).toFixed(1)}%`,
                        borderRadius: "12px 12px 4px 4px",
                        background:
                          bar.tone === "muted"
                            ? barColor
                            : `linear-gradient(180deg, ${barColor} 0%, ${barColor}99 100%)`,
                        boxShadow:
                          bar.tone !== "muted"
                            ? `0 0 ${(20 + 8 * Math.sin((frame / fps) * 4 + idx)).toFixed(1)}px ${barColor}66`
                            : "none",
                      }}
                    />

                    <span
                      style={{
                        paddingBottom: 10,
                        fontFamily: FONT_FAMILY.mono,
                        fontSize: bar.tone !== "muted" ? 28 : 22,
                        fontWeight: 900,
                        color:
                          bar.tone !== "muted" ? barColor : COLORS.textSecondary,
                      }}
                    >
                      {bar.label}
                    </span>
                  </div>
                );
              })}
            </div>
            {/* 底部细进度条保证连续逐帧推进 */}
            <div
              style={{
                marginTop: 10,
                height: 4,
                borderRadius: 999,
                backgroundColor: "rgba(255,255,255,0.08)",
                overflow: "hidden",
              }}
            >
              <div
                style={{
                  width: `${scanPct.toFixed(1)}%`,
                  height: "100%",
                  borderRadius: 999,
                  background: "linear-gradient(90deg, #FF9F1C 0%, #FF4D4F 100%)",
                }}
              />
            </div>
          </div>
        </div>

        {/* 底部结论胶囊 */}
        <div style={{ display: "flex", justifyContent: "center" }}>
          <div
            style={{
              padding: "14px 32px",
              borderRadius: 999,
              backgroundColor: COLORS.terminalBg,
              border: `2px solid ${beat2Spring > 0.2 ? accentColor : COLORS.borderSubtle}`,
              transform: `scale(${interpolate(beat2Spring, [0, 1], [0.96, 1]).toFixed(4)})`,
            }}
          >
            <span
              style={{
                fontFamily: FONT_FAMILY.zh,
                fontSize: 30,
                fontWeight: 800,
                color: isBeat2 ? accentColor : COLORS.textPrimary,
              }}
            >
              {metricLabel}
            </span>
          </div>
        </div>
      </div>
    </>
  );
};

const UNIFORM_BUCKETS = [
  { label: "01-10", spikedPct: 76, uniformPct: 56 },
  { label: "11-20", spikedPct: 14, uniformPct: 54 },
  { label: "21-30", spikedPct: 16, uniformPct: 57 },
  { label: "31-40", spikedPct: 12, uniformPct: 55 },
  { label: "41-50", spikedPct: 92, uniformPct: 56 },
  { label: "51-60", spikedPct: 15, uniformPct: 54 },
  { label: "61-70", spikedPct: 22, uniformPct: 57 },
  { label: "71-80", spikedPct: 11, uniformPct: 55 },
  { label: "81-90", spikedPct: 18, uniformPct: 56 },
  { label: "91-100", spikedPct: 13, uniformPct: 55 },
];

/**
 * 本地系统随机库均匀分布舞台（uniform_random_bars）：
 * Beat 1（0~44%）：展示安全盾锁图标与 Python secrets 调用代码，底图呈现 AI 猜数畸高尖峰；
 * Beat 2（44%~100%）：全部柱条迅速齐平为亮绿均匀分布并贴合理想均匀基准线。
 */
const UniformRandomBarsStage: React.FC<{
  metricLabel: string;
  accentColor: string;
  totalFrames: number;
  iconSrc: string | null;
  soundEnabled: boolean;
}> = ({ metricLabel, accentColor, totalFrames, iconSrc, soundEnabled }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const beat2Start = Math.max(24, Math.round(totalFrames * 0.44));
  const enterOpacity = interpolate(frame, [0, 4], [0.88, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  const levelProgress = interpolate(
    frame,
    [beat2Start, beat2Start + 20],
    [0, 1],
    {
      extrapolateLeft: "clamp",
      extrapolateRight: "clamp",
      easing: EASE_OUT_CUBIC,
    }
  );
  const beat2Spring =
    frame < beat2Start
      ? 0
      : spring({
          frame: frame - beat2Start,
          fps,
          config: SPRING_HEAVY,
        });

  const isBeat2 = levelProgress > 0.35;
  const floatY = Math.sin((frame / fps) * 2.4) * 6;
  const sampleCount = Math.round(
    interpolate(frame, [0, totalFrames - 15], [100, 10000], {
      extrapolateLeft: "clamp",
      extrapolateRight: "clamp",
    })
  );

  return (
    <>
      <MicroSfx
        type="ding"
        atFrame={beat2Start}
        volume={0.45}
        muted={!soundEnabled}
      />
      <div
        style={{
          position: "absolute",
          left: SAFE_MARGIN_X,
          top: LAYOUT.stageTop + 40,
          width: CONTENT_WIDTH,
          height: 900,
          borderRadius: 28,
          backgroundColor: "rgba(38, 42, 52, 0.92)",
          border: `1.5px solid ${isBeat2 ? accentColor : COLORS.borderSubtle}`,
          boxShadow: BENTO_CARD_SHADOW,
          padding: "32px 38px",
          display: "flex",
          flexDirection: "column",
          justifyContent: "space-between",
          overflow: "hidden",
          opacity: enterOpacity,
        }}
      >
        {/* 顶栏步骤切换 */}
        <div
          style={{
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            gap: 16,
          }}
        >
          <div
            style={{
              display: "inline-flex",
              alignItems: "center",
              gap: 10,
              padding: "10px 22px",
              borderRadius: 999,
              backgroundColor: isBeat2
                ? "rgba(34, 197, 94, 0.16)"
                : COLORS.accentBlueBg,
              border: `1.5px solid ${isBeat2 ? accentColor : COLORS.accentBlueBorder}`,
            }}
          >
            {isBeat2 ? (
              <CheckCircle2 size={22} color={accentColor} />
            ) : (
              <Lock size={22} color={COLORS.accentBlue} />
            )}
            <span
              style={{
                fontFamily: FONT_FAMILY.zh,
                fontSize: 24,
                fontWeight: 800,
                color: isBeat2 ? accentColor : COLORS.textPrimary,
              }}
            >
              {isBeat2
                ? "本地运行 · 全段摇号真均匀 ✓"
                : "步骤 1 · 调用系统安全随机库"}
            </span>
          </div>

          <div
            style={{
              padding: "8px 18px",
              borderRadius: 999,
              backgroundColor: COLORS.terminalBg,
              border: `1px solid ${COLORS.borderSubtle}`,
              fontFamily: FONT_FAMILY.mono,
              fontSize: 20,
              fontWeight: 700,
              fontVariantNumeric: "tabular-nums",
              color: isBeat2 ? accentColor : COLORS.textSecondary,
            }}
          >
            n = {sampleCount.toLocaleString("en-US")}
          </div>
        </div>

        {/* 上半区：安全盾锁图标 + 本地执行代码卡 */}
        <div
          style={{
            marginTop: 20,
            padding: "20px 26px",
            borderRadius: 22,
            backgroundColor: COLORS.terminalBg,
            border: `1.5px solid ${isBeat2 ? accentColor : COLORS.accentBlueBorder}`,
            display: "flex",
            alignItems: "center",
            gap: 24,
          }}
        >
          {iconSrc ? (
            <div
              style={{
                width: 112,
                height: 112,
                flexShrink: 0,
                display: "flex",
                alignItems: "center",
                justifyContent: "center",
                transform: `translate3d(0, ${floatY.toFixed(1)}px, 0)`,
              }}
            >
              <Img
                src={iconSrc}
                maxRetries={0}
                style={{ width: 108, height: 108, objectFit: "contain" }}
              />
            </div>
          ) : null}

          <div
            style={{
              flex: 1,
              display: "flex",
              flexDirection: "column",
              gap: 8,
            }}
          >
            <div
              style={{
                fontFamily: FONT_FAMILY.mono,
                fontSize: 23,
                fontWeight: 700,
                color: "#7DD3FC",
              }}
            >
              secrets.SystemRandom().sample(range(1, 101), 5)
            </div>
            <div
              style={{
                fontFamily: FONT_FAMILY.zh,
                fontSize: 23,
                fontWeight: 700,
                color: isBeat2 ? accentColor : COLORS.textSecondary,
              }}
            >
              {isBeat2
                ? "本地 OS 熵池抽样完成 · 各区间概率齐平 (~10%)"
                : "正在替换 AI 畸高猜数尖峰 · 切换系统 CSPRNG..."}
            </div>
          </div>
        </div>

        {/* 主直方图：Beat 1 红橙畸高尖峰 -> Beat 2 亮绿齐平分布 */}
        <div
          style={{
            position: "relative",
            flex: 1,
            marginTop: 20,
            marginBottom: 20,
            padding: "46px 24px 12px",
            borderRadius: 22,
            backgroundColor: COLORS.terminalBg,
            border: `1px solid ${COLORS.terminalBorder}`,
            display: "flex",
            alignItems: "flex-end",
            justifyContent: "space-between",
            gap: 12,
          }}
        >
          {/* 顶部 Beat 状态横幅 */}
          <div
            style={{
              position: "absolute",
              top: 16,
              left: 24,
              right: 24,
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
            }}
          >
            <span
              style={{
                fontFamily: FONT_FAMILY.zh,
                fontSize: 22,
                fontWeight: 800,
                color: isBeat2 ? accentColor : "#F87171",
              }}
            >
              {isBeat2
                ? "全段平齐分布 · 每次抽号互不相关"
                : "对比基线：AI 直接猜数扎堆峰 (42 / 7)"}
            </span>
            <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
              <span
                style={{
                  padding: "4px 12px",
                  borderRadius: 999,
                  backgroundColor: isBeat2
                    ? "rgba(34, 197, 94, 0.10)"
                    : "rgba(148, 163, 184, 0.10)",
                  border: `1px dashed ${isBeat2 ? accentColor : "rgba(148, 163, 184, 0.45)"}`,
                  fontFamily: FONT_FAMILY.zh,
                  fontSize: 17,
                  fontWeight: 700,
                  color: isBeat2 ? accentColor : COLORS.textSecondary,
                }}
              >
                --- 理想均匀线 10%/桶
              </span>
              <span
                style={{
                  padding: "4px 12px",
                  borderRadius: 999,
                  backgroundColor: isBeat2
                    ? "rgba(34, 197, 94, 0.18)"
                    : "rgba(248, 113, 113, 0.16)",
                  border: `1px solid ${isBeat2 ? accentColor : "#F87171"}`,
                  fontFamily: FONT_FAMILY.zh,
                  fontSize: 18,
                  fontWeight: 800,
                  color: isBeat2 ? accentColor : "#F87171",
                }}
              >
                {isBeat2 ? "分布齐平 ✓" : "严重偏斜 ✗"}
              </span>
            </div>
          </div>

          {/* 理想均匀基准线 */}
          <div
            style={{
              position: "absolute",
              left: 20,
              right: 20,
              bottom: "58%",
              borderTop: `2.5px dashed ${isBeat2 ? accentColor : "rgba(148, 163, 184, 0.4)"}`,
              pointerEvents: "none",
            }}
          />

          {UNIFORM_BUCKETS.map((b, idx) => {
            const subtleWave =
              isBeat2
                ? Math.sin((frame / fps) * 3.5 + idx * 0.7) * 1.6
                : 0;
            const hPct =
              interpolate(
                levelProgress,
                [0, 1],
                [b.spikedPct, b.uniformPct]
              ) + subtleWave;
            const isSpike = b.spikedPct > 50;
            const barColor = isBeat2
              ? accentColor
              : isSpike
                ? "#FF4D4F"
                : "#475569";

            return (
              <div
                key={b.label}
                style={{
                  flex: 1,
                  height: "100%",
                  display: "flex",
                  flexDirection: "column",
                  alignItems: "center",
                  justifyContent: "flex-end",
                  gap: 8,
                }}
              >
                <span
                  style={{
                    fontFamily: FONT_FAMILY.mono,
                    fontSize: 16,
                    fontWeight: 700,
                    color: isBeat2
                      ? accentColor
                      : isSpike
                        ? "#F87171"
                        : COLORS.textSecondary,
                  }}
                >
                  {isBeat2 ? "10%" : isSpike ? "扎堆" : "3%"}
                </span>
                <div
                  style={{
                    width: "80%",
                    height: `${Math.max(8, hPct).toFixed(1)}%`,
                    borderRadius: "10px 10px 4px 4px",
                    background:
                      isBeat2 || isSpike
                        ? `linear-gradient(180deg, ${barColor} 0%, ${barColor}99 100%)`
                        : barColor,
                    boxShadow: isBeat2
                      ? `0 0 18px ${accentColor}44`
                      : isSpike
                        ? "0 0 18px rgba(255, 77, 79, 0.4)"
                        : "none",
                  }}
                />
                <span
                  style={{
                    fontFamily: FONT_FAMILY.mono,
                    fontSize: 15,
                    fontWeight: 700,
                    color: COLORS.textSecondary,
                  }}
                >
                  {b.label}
                </span>
              </div>
            );
          })}
        </div>

        {/* 底部结论胶囊 */}
        <div style={{ display: "flex", justifyContent: "center" }}>
          <div
            style={{
              padding: "14px 32px",
              borderRadius: 999,
              backgroundColor: COLORS.terminalBg,
              border: `2px solid ${beat2Spring > 0.2 ? accentColor : COLORS.borderSubtle}`,
              transform: `scale(${interpolate(beat2Spring, [0, 1], [0.96, 1]).toFixed(4)})`,
            }}
          >
            <span
              style={{
                fontFamily: FONT_FAMILY.zh,
                fontSize: 30,
                fontWeight: 800,
                color: isBeat2 ? accentColor : COLORS.textPrimary,
              }}
            >
              {metricLabel}
            </span>
          </div>
        </div>
      </div>
    </>
  );
};

/**
 * 统一暗调概念类比与机制拆解模板：
 * 整合 ParticleAnalogy (rice_grab / beer_charge / desk_cards) 与 TokenSplitter (token_split)，
 * 并为裁缝盲剪、rubber_band 及任意自定义 metaphorType 提供确定性多节拍几何/粒子动效兜底。
 */
export const VisualMetaphor: React.FC<VisualMetaphorProps> = ({
  metaphorType,
  metricLabel,
  accentColor = COLORS.accentBlue,
  dynamicRange,
  asset,
  brollVideoPath,
  icon3dPath,
  imageBankPath,
  bgImagePath,
  collageItems,
  collageTag,
  stepTriggersMs,
  durationInFrames: propDurationInFrames,
  soundEnabled = false,
}) => {
  const frame = useCurrentFrame();
  const { durationInFrames: ctxDuration } = useVideoConfig();
  const [brollFailed, setBrollFailed] = useState(false);
  const [iconFailed, setIconFailed] = useState(false);
  const [imageFailed, setImageFailed] = useState(false);

  const totalFrames = Math.max(60, propDurationInFrames ?? ctxDuration);
  const key = normalizeMetaphorKey(metaphorType);

  const rawBrollPath =
    asset?.type === "broll_video"
      ? asset.path
      : brollVideoPath ?? asset?.brollPath;
  const rawIconPath =
    asset?.type === "icon_3d"
      ? asset.path
      : icon3dPath ?? asset?.iconPath;
  const rawImagePath =
    asset?.type === "image_bank"
      ? asset.path
      : imageBankPath ??
        bgImagePath ??
        asset?.imagePath ??
        (asset?.path && /image_bank\/.*\.png$/i.test(asset.path) ? asset.path : undefined);

  const brollSrc = useMemo(
    () => (brollFailed ? null : resolveStaticBankSrc(rawBrollPath)),
    [brollFailed, rawBrollPath]
  );
  const iconSrc = useMemo(
    () => (iconFailed ? null : resolveStaticBankSrc(rawIconPath)),
    [iconFailed, rawIconPath]
  );
  const imageSrc = useMemo(
    () => (imageFailed ? null : resolveStaticBankSrc(rawImagePath)),
    [imageFailed, rawImagePath]
  );

  const renderLegacySvgStage = (): React.ReactNode => {

  const isTailorMetaphor =
    /tailor|scissor|ruler|cloth|fabric|blind_cut|unmeasured|measure_cut|裁缝|量尺|剪布|盲剪/.test(
      key
    ) || /裁缝|量尺|剪布|盲剪|缺失尺寸/.test(metricLabel);

  if (isTailorMetaphor) {
    return (
      <AbsoluteFill style={{ pointerEvents: "none" }}>
        <BlindTailorCutStage
          metricLabel={metricLabel}
          accentColor={accentColor}
          totalFrames={totalFrames}
          soundEnabled={soundEnabled}
        />
      </AbsoluteFill>
    );
  }

  if (key === "u_curve_spotlight") {
    return (
      <AbsoluteFill style={{ pointerEvents: "none" }}>
        <UCurveSpotlightStage
          metricLabel={metricLabel}
          accentColor={accentColor}
          totalFrames={totalFrames}
          soundEnabled={soundEnabled}
        />
      </AbsoluteFill>
    );
  }

  if (key === "u_curve_rules_fade") {
    return (
      <AbsoluteFill style={{ pointerEvents: "none" }}>
        <UCurveRulesFadeStage
          metricLabel={metricLabel}
          accentColor={accentColor}
          totalFrames={totalFrames}
          soundEnabled={soundEnabled}
        />
      </AbsoluteFill>
    );
  }

  if (key === "folder_sandbox_gate") {
    return (
      <AbsoluteFill style={{ pointerEvents: "none" }}>
        <FolderSandboxGateStage
          metricLabel={metricLabel}
          accentColor={accentColor}
          totalFrames={totalFrames}
          soundEnabled={soundEnabled}
        />
      </AbsoluteFill>
    );
  }

  if (key === "quarantine_vault_undo") {
    return (
      <AbsoluteFill style={{ pointerEvents: "none" }}>
        <QuarantineVaultUndoStage
          metricLabel={metricLabel}
          accentColor={accentColor}
          totalFrames={totalFrames}
          soundEnabled={soundEnabled}
        />
      </AbsoluteFill>
    );
  }

  if (key === "charge_lock_gate") {
    return (
      <AbsoluteFill style={{ pointerEvents: "none" }}>
        <ChargeLockGateStage
          metricLabel={metricLabel}
          accentColor={accentColor}
          totalFrames={totalFrames}
          soundEnabled={soundEnabled}
        />
      </AbsoluteFill>
    );
  }

  if (key === "pwm_flashlight") {
    return (
      <AbsoluteFill style={{ pointerEvents: "none" }}>
        <PwmFlashlightStage
          metricLabel={metricLabel}
          accentColor={accentColor}
          dynamicRange={dynamicRange}
          totalFrames={totalFrames}
          soundEnabled={soundEnabled}
        />
      </AbsoluteFill>
    );
  }

  if (key === "brightness_white_drain") {
    return (
      <AbsoluteFill style={{ pointerEvents: "none" }}>
        <BrightnessWhiteDrainStage
          metricLabel={metricLabel}
          accentColor={accentColor}
          totalFrames={totalFrames}
          soundEnabled={soundEnabled}
        />
      </AbsoluteFill>
    );
  }

  if (key === "toll_lanes_24_to_4") {
    return (
      <AbsoluteFill style={{ pointerEvents: "none" }}>
        <TollLanesStage
          metricLabel={metricLabel}
          accentColor={accentColor}
          totalFrames={totalFrames}
          soundEnabled={soundEnabled}
        />
      </AbsoluteFill>
    );
  }

  if (key === "dual_lane_to_single_toll") {
    return (
      <AbsoluteFill style={{ pointerEvents: "none" }}>
        <DualLaneToSingleTollStage
          metricLabel={metricLabel}
          accentColor={accentColor}
          totalFrames={totalFrames}
          soundEnabled={soundEnabled}
        />
      </AbsoluteFill>
    );
  }

  if (key === "full_function_port_screen_test") {
    return (
      <AbsoluteFill style={{ pointerEvents: "none" }}>
        <ScreenTestStage
          metricLabel={metricLabel}
          accentColor={accentColor}
          totalFrames={totalFrames}
          soundEnabled={soundEnabled}
        />
      </AbsoluteFill>
    );
  }

  if (key === "ir_filter_screen") {
    return (
      <AbsoluteFill style={{ pointerEvents: "none" }}>
        <IrFilterScreenStage
          metricLabel={metricLabel}
          accentColor={accentColor}
          totalFrames={totalFrames}
          soundEnabled={soundEnabled}
        />
      </AbsoluteFill>
    );
  }

  if (key === "coaxial_lens_reflection") {
    return (
      <AbsoluteFill style={{ pointerEvents: "none" }}>
        <CoaxialLensReflectionStage
          metricLabel={metricLabel}
          accentColor={accentColor}
          totalFrames={totalFrames}
          soundEnabled={soundEnabled}
        />
      </AbsoluteFill>
    );
  }

  if (key === "rice_grab" || key === "blind_rice") {
    const guessRange = parseGuessRange(dynamicRange);
    return (
      <AbsoluteFill style={{ pointerEvents: "none" }}>
        <TopMetricHeader label={metricLabel} accentColor={accentColor} />
        <ParticleAnalogy
          mode="rice-grab"
          guessRange={guessRange}
          soundEnabled={soundEnabled}
        />
      </AbsoluteFill>
    );
  }

  if (key === "token_split" || key === "word_chunk") {
    const parsed = buildTokensFromProps(metricLabel, dynamicRange);
    const splitFrame =
      totalFrames > 120
        ? Math.min(54, Math.max(20, Math.round(totalFrames * 0.26)))
        : Math.min(28, Math.max(16, Math.round(totalFrames * 0.24)));
    const predictionsDelayFrames =
      totalFrames > 120
        ? Math.min(44, Math.max(14, Math.round(totalFrames * 0.22)))
        : Math.min(18, Math.max(10, Math.round(totalFrames * 0.14)));
    return (
      <AbsoluteFill style={{ pointerEvents: "none" }}>
        <TokenSplitter
          sentence={parsed.sentence}
          tokens={parsed.tokens}
          predictions={parsed.predictions}
          predictionTitle={parsed.predictionTitle}
          splitFrame={splitFrame}
          predictionsDelayFrames={predictionsDelayFrames}
          label={metricLabel}
          soundEnabled={soundEnabled}
        />
      </AbsoluteFill>
    );
  }

  if (key === "beer_charge" || key === "fast_charge") {
    if (
      Array.isArray(dynamicRange) &&
      dynamicRange.length >= 2 &&
      Number.isFinite(Number(dynamicRange[0])) &&
      Number.isFinite(Number(dynamicRange[1])) &&
      Number(dynamicRange[0]) > Number(dynamicRange[1])
    ) {
      return (
        <AbsoluteFill style={{ pointerEvents: "none" }}>
          <VoltageBoostStage
            metricLabel={metricLabel}
            accentColor={accentColor}
            startVal={Number(dynamicRange[0])}
            endVal={Number(dynamicRange[1])}
            totalFrames={totalFrames}
            soundEnabled={soundEnabled}
          />
        </AbsoluteFill>
      );
    }

    const subBadge = frame >= 55 ? "80%→100% 缓充" : "0%→80% 疾充";
    return (
      <AbsoluteFill style={{ pointerEvents: "none" }}>
        <TopMetricHeader
          label={metricLabel}
          accentColor={frame >= 55 ? COLORS.accentYellow : COLORS.accentBlue}
          subBadge={subBadge}
        />
        <ParticleAnalogy mode="beer-charge" soundEnabled={soundEnabled} />
      </AbsoluteFill>
    );
  }

  if (key === "desk_cards" || key === "context_window") {
    const customCards =
      typeof dynamicRange === "string" && /[|,]/.test(dynamicRange)
        ? dynamicRange
            .split(/[|,]+/)
            .map((s) => s.trim())
            .filter(Boolean)
        : undefined;
    return (
      <AbsoluteFill style={{ pointerEvents: "none" }}>
        <TopMetricHeader label={metricLabel} accentColor={accentColor} />
        <ParticleAnalogy
          mode="desk-cards"
          cards={customCards}
          soundEnabled={soundEnabled}
        />
      </AbsoluteFill>
    );
  }

  if (imageSrc) {
    return (
      <ImageBankStageCard
        metricLabel={metricLabel}
        accentColor={accentColor}
        dynamicRange={dynamicRange}
        totalFrames={totalFrames}
      />
    );
  }

  return (
    <AbsoluteFill style={{ pointerEvents: "none" }}>
      <GenericMetaphorStage
        metaphorKey={key}
        metricLabel={metricLabel}
        accentColor={accentColor}
        dynamicRange={dynamicRange}
        totalFrames={totalFrames}
        soundEnabled={soundEnabled}
      />
    </AbsoluteFill>
  );
  };

  const backdropNode = imageSrc ? (
    <ImageBankBackdrop
      src={imageSrc}
      totalFrames={totalFrames}
      onError={() => setImageFailed(true)}
    />
  ) : brollSrc ? (
    <BrollBackdrop src={brollSrc} onError={() => setBrollFailed(true)} />
  ) : null;

  if (
    key === "dark_collage" ||
    key === "collage" ||
    key === "paper_collage" ||
    key === "editorial_collage"
  ) {
    return (
      <AbsoluteFill style={{ pointerEvents: "none" }}>
        {backdropNode}
        <DarkCollageStage
          metricLabel={metricLabel}
          collageItems={collageItems}
          collageTag={collageTag}
          stepTriggersMs={stepTriggersMs}
          dynamicRange={dynamicRange}
          iconSrc={iconSrc}
          accentColor={accentColor}
          totalFrames={totalFrames}
          onIconError={() => setIconFailed(true)}
        />
      </AbsoluteFill>
    );
  }

  if (key === "weighted_dice_histogram") {
    return (
      <AbsoluteFill style={{ pointerEvents: "none" }}>
        {backdropNode}
        <WeightedDiceHistogramStage
          metricLabel={metricLabel}
          accentColor={accentColor}
          totalFrames={totalFrames}
          iconSrc={iconSrc}
          soundEnabled={soundEnabled}
        />
      </AbsoluteFill>
    );
  }

  if (key === "uniform_random_bars") {
    return (
      <AbsoluteFill style={{ pointerEvents: "none" }}>
        {backdropNode}
        <UniformRandomBarsStage
          metricLabel={metricLabel}
          accentColor={accentColor}
          totalFrames={totalFrames}
          iconSrc={iconSrc}
          soundEnabled={soundEnabled}
        />
      </AbsoluteFill>
    );
  }

  if (iconSrc) {
    return (
      <AbsoluteFill style={{ pointerEvents: "none" }}>
        {backdropNode}
        <Icon3DFloatingStage
          iconSrc={iconSrc}
          metricLabel={metricLabel}
          accentColor={accentColor}
          dynamicRange={dynamicRange}
          totalFrames={totalFrames}
          onError={() => setIconFailed(true)}
        />
      </AbsoluteFill>
    );
  }

  if (backdropNode) {
    return (
      <AbsoluteFill style={{ pointerEvents: "none" }}>
        {backdropNode}
        {renderLegacySvgStage()}
      </AbsoluteFill>
    );
  }

  return <>{renderLegacySvgStage()}</>;
};
