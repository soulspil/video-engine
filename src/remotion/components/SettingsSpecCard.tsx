import React, { useMemo } from "react";
import {
  AbsoluteFill,
  interpolate,
  spring,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";
import {
  AlertTriangle,
  CheckCircle2,
  Cpu,
  Info,
  ShieldCheck,
  SlidersHorizontal,
  Smartphone,
  XCircle,
  type LucideIcon,
} from "lucide-react";
import {
  COLORS,
  CONTENT_WIDTH,
  FONT_FAMILY,
  LAYOUT,
  SAFE_MARGIN_X,
  SPRING_CRISP,
} from "../../theme";
import { SpotlightCard } from "../../components/SpotlightCard";

export type SettingsRowKind = "toggle" | "param" | "status";
export type SettingsRowStatus = "ok" | "warn" | "bad" | "neutral";
export type SettingsIconName =
  | "settings"
  | "phone"
  | "cpu"
  | "shield"
  | "info";

export interface SettingsSpecRow {
  /** Primary setting or spec name (keep concise, <= 10 CJK chars) */
  label: string;
  /** Optional short description beneath label */
  sublabel?: string;
  /** Row rendering style: toggle switch, parameter value, or status badge */
  kind?: SettingsRowKind;
  /** Toggle state when kind="toggle" */
  enabled?: boolean;
  /** Parameter value text when kind="param" (e.g. "120Hz", "USB 3.2") */
  value?: string;
  /** Optional status tone for value/badge/highlight */
  status?: SettingsRowStatus;
  /** Short badge pill label when kind="status" or alongside value */
  badge?: string;
}

export interface SettingsHighlightStep {
  /** 0-based row index or label substring */
  row: number | string;
  /** Optional ratio (0..1) of scene duration when this row gains focus */
  startRatio?: number;
  /** Optional explicit local frame when this row gains focus */
  startFrame?: number;
  /** Optional accent tone when focused */
  tone?: "blue" | "yellow" | "red" | "green";
}

export interface SettingsSpecCardProps {
  /** Card header title (do not duplicate Zone 1 zone1Title verbatim) */
  title: string;
  /** Optional short subtitle (e.g. lookup path or comparison scope) */
  subtitle?: string;
  /** Optional platform / category pill (e.g. "iOS · 设置", "安卓 · 规格") */
  platformTag?: string;
  /** Optional right-aligned header status badge */
  badge?: string;
  /** Header icon preset */
  headerIcon?: SettingsIconName;
  /** Structured rows rendered deterministically by Remotion (1~6 rows) */
  rows: readonly SettingsSpecRow[];
  /** Explicit row highlight sequence synced to narration beats */
  highlightSequence?: readonly SettingsHighlightStep[];
  /** Optional single highlighted row (0-based index or label keyword) */
  highlightRow?: number | string;
  /** Optional bottom self-check / lookup footer note (e.g. "快速确认：设置 → 关于本机") */
  footerNote?: string;
  /** Theme accent color */
  accentColor?: string;
  /** Scene total frames */
  durationInFrames?: number;
}

const STATUS_PALETTE: Record<
  SettingsRowStatus,
  { color: string; bg: string; border: string; Icon: LucideIcon }
> = {
  ok: {
    color: COLORS.accentGreen,
    bg: COLORS.accentGreenBg,
    border: COLORS.accentGreenBorder,
    Icon: CheckCircle2,
  },
  warn: {
    color: COLORS.accentYellow,
    bg: COLORS.accentYellowBg,
    border: COLORS.accentYellowBorder,
    Icon: AlertTriangle,
  },
  bad: {
    color: COLORS.accentRed,
    bg: COLORS.accentRedBg,
    border: COLORS.accentRedBorder,
    Icon: XCircle,
  },
  neutral: {
    color: COLORS.textSecondary,
    bg: "rgba(255, 255, 255, 0.06)",
    border: "rgba(255, 255, 255, 0.14)",
    Icon: Info,
  },
};

const HEADER_ICON_MAP: Record<SettingsIconName, LucideIcon> = {
  settings: SlidersHorizontal,
  phone: Smartphone,
  cpu: Cpu,
  shield: ShieldCheck,
  info: Info,
};

const HIGHLIGHT_TONE_COLORS = {
  blue: COLORS.accentBlue,
  yellow: "#FFD60A",
  red: COLORS.accentRed,
  green: COLORS.accentGreen,
} as const;

const matchRowIndex = (
  rows: readonly SettingsSpecRow[],
  target: number | string
): number => {
  if (typeof target === "number" && Number.isFinite(target)) {
    const idx = Math.floor(target);
    return idx >= 0 && idx < rows.length ? idx : -1;
  }
  const needle = String(target).trim().toLowerCase();
  if (!needle) return -1;
  return rows.findIndex(
    (r) =>
      r.label.toLowerCase().includes(needle) ||
      (r.sublabel?.toLowerCase().includes(needle) ?? false) ||
      (r.value?.toLowerCase().includes(needle) ?? false)
  );
};

/**
 * SettingsSpecCard: Data-driven dark-mode UI / mobile settings / hardware spec card.
 * Replaces AI-generated UI screenshots so menus, toggles, parameters, and compare lists
 * render with crisp vector typography and zero garbled text.
 * All motion is strictly frame-driven (useCurrentFrame / interpolate / spring).
 */
export const SettingsSpecCard: React.FC<SettingsSpecCardProps> = ({
  title,
  subtitle,
  platformTag,
  badge,
  headerIcon = "settings",
  rows,
  highlightSequence,
  highlightRow,
  footerNote,
  accentColor = COLORS.accentBlue,
  durationInFrames: propDurationInFrames,
}) => {
  const frame = useCurrentFrame();
  const { fps, durationInFrames: ctxDuration } = useVideoConfig();
  const totalFrames = Math.max(45, propDurationInFrames ?? ctxDuration);

  const visibleRows = useMemo(() => {
    const base =
      rows.length > 0
        ? rows
        : [
            { label: "参数项示例", kind: "param" as const, value: "以官方参数为准" },
            { label: "开关示例", kind: "toggle" as const, enabled: true },
          ];
    return base.slice(0, 6);
  }, [rows]);

  const cardEnter = spring({
    frame,
    fps,
    config: SPRING_CRISP,
  });

  const activeStep = useMemo(() => {
    if (highlightSequence && highlightSequence.length > 0) {
      let chosen: { idx: number; color: string; startF: number } = {
        idx: -1,
        color: accentColor,
        startF: 0,
      };
      for (const step of highlightSequence) {
        const startF =
          typeof step.startFrame === "number"
            ? Math.max(0, Math.round(step.startFrame))
            : Math.round(Math.max(0, Math.min(0.95, step.startRatio ?? 0)) * totalFrames);
        if (frame >= startF) {
          const matched = matchRowIndex(visibleRows, step.row);
          if (matched >= 0) {
            chosen = {
              idx: matched,
              color: step.tone ? HIGHLIGHT_TONE_COLORS[step.tone] : accentColor,
              startF,
            };
          }
        }
      }
      return chosen;
    }

    if (highlightRow !== undefined) {
      const matched = matchRowIndex(visibleRows, highlightRow);
      if (matched >= 0) {
        return { idx: matched, color: accentColor, startF: 10 };
      }
    }

    // Auto-cycle active row every ~1.4s so the card stays visually alive (<=2.0s anti-static)
    const stepFrames = Math.max(24, Math.floor((totalFrames - 12) / visibleRows.length));
    const idx = Math.min(
      visibleRows.length - 1,
      Math.floor(Math.max(0, frame - 6) / stepFrames)
    );
    return { idx, color: accentColor, startF: 6 + idx * stepFrames };
  }, [highlightSequence, highlightRow, visibleRows, frame, totalFrames, accentColor]);

  const HeaderIcon = HEADER_ICON_MAP[headerIcon] ?? SlidersHorizontal;
  const dense = visibleRows.length >= 5;
  const rowPadY = dense ? 18 : 22;
  const rowGap = dense ? 12 : 16;
  const footerEnter = spring({
    frame: Math.max(0, frame - Math.round(totalFrames * 0.42)),
    fps,
    config: SPRING_CRISP,
  });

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
          alignItems: "center",
          opacity: interpolate(cardEnter, [0, 1], [0, 1], {
            extrapolateLeft: "clamp",
            extrapolateRight: "clamp",
          }),
          transform: `translate3d(0, ${interpolate(cardEnter, [0, 1], [22, 0]).toFixed(2)}px, 0)`,
        }}
      >
        <SpotlightCard
          accentColor={accentColor}
          secondaryColor="#FFD60A"
          borderRadius={28}
          style={{
            width: "100%",
            padding: dense ? "28px 32px" : "34px 36px",
          }}
        >
          {/* Optional platform / status top bar */}
          <div
            style={{
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
              gap: 16,
              marginBottom: 22,
            }}
          >
            <div style={{ display: "flex", alignItems: "center", gap: 14, minWidth: 0 }}>
              <div
                style={{
                  width: 52,
                  height: 52,
                  borderRadius: 15,
                  backgroundColor: `${accentColor}22`,
                  border: `1px solid ${accentColor}55`,
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "center",
                  flexShrink: 0,
                }}
              >
                <HeaderIcon size={26} color={accentColor} />
              </div>
              <div style={{ minWidth: 0 }}>
                <div
                  style={{
                    fontFamily: FONT_FAMILY.zh,
                    fontSize: 32,
                    fontWeight: 800,
                    color: COLORS.textPrimary,
                    lineHeight: 1.2,
                    whiteSpace: "nowrap",
                    overflow: "hidden",
                    textOverflow: "ellipsis",
                  }}
                >
                  {title}
                </div>
                {subtitle ? (
                  <div
                    style={{
                      fontFamily: FONT_FAMILY.zh,
                      fontSize: 22,
                      fontWeight: 500,
                      color: COLORS.textSecondary,
                      marginTop: 4,
                      whiteSpace: "nowrap",
                      overflow: "hidden",
                      textOverflow: "ellipsis",
                    }}
                  >
                    {subtitle}
                  </div>
                ) : null}
              </div>
            </div>

            <div style={{ display: "flex", alignItems: "center", gap: 10, flexShrink: 0 }}>
              {platformTag ? (
                <div
                  style={{
                    padding: "7px 14px",
                    borderRadius: 999,
                    backgroundColor: "rgba(255, 255, 255, 0.06)",
                    border: "1px solid rgba(255, 255, 255, 0.14)",
                    fontFamily: FONT_FAMILY.zh,
                    fontSize: 20,
                    fontWeight: 700,
                    color: COLORS.textPrimary,
                    whiteSpace: "nowrap",
                  }}
                >
                  {platformTag}
                </div>
              ) : null}
              {badge ? (
                <div
                  style={{
                    padding: "7px 14px",
                    borderRadius: 999,
                    backgroundColor: `${accentColor}22`,
                    border: `1px solid ${accentColor}55`,
                    fontFamily: FONT_FAMILY.zh,
                    fontSize: 20,
                    fontWeight: 800,
                    color: accentColor,
                    whiteSpace: "nowrap",
                  }}
                >
                  {badge}
                </div>
              ) : null}
            </div>
          </div>

          {/* Inner dark settings / spec sheet container */}
          <div
            style={{
              backgroundColor: COLORS.terminalBg,
              borderRadius: 20,
              border: `1px solid ${COLORS.terminalBorder}`,
              padding: dense ? 14 : 18,
              display: "flex",
              flexDirection: "column",
              gap: rowGap,
            }}
          >
            {visibleRows.map((row, idx) => {
              const rowEnter = spring({
                frame: Math.max(0, frame - 4 - idx * 5),
                fps,
                config: SPRING_CRISP,
              });
              const isActive = idx === activeStep.idx;
              const focusProgress = isActive
                ? spring({
                    frame: Math.max(0, frame - activeStep.startF),
                    fps,
                    config: SPRING_CRISP,
                  })
                : 0;
              const statusKey: SettingsRowStatus =
                row.status ?? (row.kind === "toggle" ? (row.enabled ? "ok" : "neutral") : "neutral");
              const st = STATUS_PALETTE[statusKey];
              const StatusIcon = st.Icon;
              const kind: SettingsRowKind =
                row.kind ?? (typeof row.enabled === "boolean" ? "toggle" : row.value ? "param" : "status");

              // Deterministic toggle knob animation starting shortly after row appears
              const toggleAnim =
                kind === "toggle"
                  ? spring({
                      frame: Math.max(0, frame - 10 - idx * 7),
                      fps,
                      config: { damping: 18, stiffness: 200, mass: 0.65 },
                    })
                  : 0;
              const knobX = row.enabled
                ? interpolate(toggleAnim, [0, 1], [6, 46])
                : interpolate(toggleAnim, [0, 1], [46, 6]);
              const pulseAlpha = isActive
                ? 0.14 + 0.05 * Math.sin(((frame - activeStep.startF) / 14) * Math.PI)
                : 0;
              const rowAccent = isActive ? activeStep.color : st.color;

              return (
                <div
                  key={`${row.label}-${idx}`}
                  style={{
                    position: "relative",
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "space-between",
                    gap: 18,
                    padding: `${rowPadY}px 22px`,
                    borderRadius: 16,
                    backgroundColor: isActive
                      ? `${rowAccent}${Math.round(pulseAlpha * 255)
                          .toString(16)
                          .padStart(2, "0")}`
                      : COLORS.terminalRowBg,
                    border: `1.5px solid ${
                      isActive ? `${rowAccent}AA` : "rgba(255, 255, 255, 0.06)"
                    }`,
                    opacity: interpolate(rowEnter, [0, 1], [0, 1], {
                      extrapolateLeft: "clamp",
                      extrapolateRight: "clamp",
                    }),
                    transform: `translate3d(0, ${interpolate(rowEnter, [0, 1], [14, 0]).toFixed(2)}px, 0) scale(${(
                      1 + focusProgress * 0.014
                    ).toFixed(4)})`,
                  }}
                >
                  {/* Left: index indicator + label/sublabel */}
                  <div
                    style={{
                      display: "flex",
                      alignItems: "center",
                      gap: 16,
                      minWidth: 0,
                      flex: 1,
                    }}
                  >
                    <div
                      style={{
                        width: 6,
                        height: row.sublabel ? 46 : 30,
                        borderRadius: 999,
                        backgroundColor: isActive ? rowAccent : "rgba(255, 255, 255, 0.16)",
                        flexShrink: 0,
                      }}
                    />
                    <div style={{ minWidth: 0, flex: 1 }}>
                      <div
                        style={{
                          fontFamily: FONT_FAMILY.zh,
                          fontSize: dense ? 26 : 30,
                          fontWeight: 700,
                          color: COLORS.textPrimary,
                          lineHeight: 1.25,
                          whiteSpace: "nowrap",
                          overflow: "hidden",
                          textOverflow: "ellipsis",
                        }}
                      >
                        {row.label}
                      </div>
                      {row.sublabel ? (
                        <div
                          style={{
                            fontFamily: FONT_FAMILY.zh,
                            fontSize: dense ? 19 : 21,
                            fontWeight: 500,
                            color: COLORS.textSecondary,
                            marginTop: 3,
                            lineHeight: 1.25,
                            whiteSpace: "nowrap",
                            overflow: "hidden",
                            textOverflow: "ellipsis",
                          }}
                        >
                          {row.sublabel}
                        </div>
                      ) : null}
                    </div>
                  </div>

                  {/* Right: data-driven toggle / parameter value / status badge */}
                  <div
                    style={{
                      display: "flex",
                      alignItems: "center",
                      gap: 12,
                      flexShrink: 0,
                    }}
                  >
                    {kind === "toggle" ? (
                      <>
                        {row.value ? (
                          <span
                            style={{
                              fontFamily: FONT_FAMILY.zh,
                              fontSize: 22,
                              fontWeight: 700,
                              color: row.enabled ? COLORS.accentGreen : COLORS.textSecondary,
                              whiteSpace: "nowrap",
                            }}
                          >
                            {row.value}
                          </span>
                        ) : null}
                        <div
                          style={{
                            position: "relative",
                            width: 88,
                            height: 48,
                            borderRadius: 999,
                            backgroundColor: row.enabled
                              ? `${COLORS.accentGreen}CC`
                              : "rgba(148, 163, 184, 0.28)",
                            border: `1px solid ${
                              row.enabled
                                ? COLORS.accentGreenBorder
                                : "rgba(255, 255, 255, 0.16)"
                            }`,
                          }}
                        >
                          <div
                            style={{
                              position: "absolute",
                              top: 6,
                              left: 0,
                              width: 34,
                              height: 34,
                              borderRadius: 999,
                              backgroundColor: "#FFFFFF",
                              boxShadow: "0 3px 8px rgba(0, 0, 0, 0.35)",
                              transform: `translate3d(${knobX.toFixed(2)}px, 0, 0)`,
                            }}
                          />
                        </div>
                      </>
                    ) : null}

                    {kind === "param" ? (
                      <div
                        style={{
                          padding: "8px 16px",
                          borderRadius: 12,
                          backgroundColor: st.bg,
                          border: `1px solid ${st.border}`,
                          fontFamily: FONT_FAMILY.mono,
                          fontSize: dense ? 22 : 25,
                          fontWeight: 700,
                          color: row.status ? st.color : COLORS.textPrimary,
                          whiteSpace: "nowrap",
                        }}
                      >
                        {row.value ?? row.badge ?? "—"}
                      </div>
                    ) : null}

                    {kind === "status" ? (
                      <div
                        style={{
                          display: "flex",
                          alignItems: "center",
                          gap: 8,
                          padding: "8px 16px",
                          borderRadius: 999,
                          backgroundColor: st.bg,
                          border: `1px solid ${st.border}`,
                          fontFamily: FONT_FAMILY.zh,
                          fontSize: dense ? 21 : 23,
                          fontWeight: 700,
                          color: st.color,
                          whiteSpace: "nowrap",
                        }}
                      >
                        <StatusIcon size={20} color={st.color} />
                        <span>{row.badge ?? row.value ?? (statusKey === "ok" ? "支持" : statusKey === "bad" ? "不支持" : "待确认")}</span>
                      </div>
                    ) : null}
                  </div>
                </div>
              );
            })}
          </div>

          {/* Optional bottom lookup / quick self-check callout */}
          {footerNote ? (
            <div
              style={{
                marginTop: 20,
                padding: "14px 20px",
                borderRadius: 14,
                backgroundColor: `${accentColor}16`,
                border: `1px solid ${accentColor}44`,
                display: "flex",
                alignItems: "center",
                gap: 12,
                opacity: interpolate(footerEnter, [0, 1], [0, 1], {
                  extrapolateLeft: "clamp",
                  extrapolateRight: "clamp",
                }),
                transform: `translate3d(0, ${interpolate(footerEnter, [0, 1], [10, 0]).toFixed(2)}px, 0)`,
              }}
            >
              <Info size={22} color={accentColor} style={{ flexShrink: 0 }} />
              <span
                style={{
                  fontFamily: FONT_FAMILY.zh,
                  fontSize: 22,
                  fontWeight: 700,
                  color: COLORS.textPrimary,
                  lineHeight: 1.3,
                  whiteSpace: "nowrap",
                  overflow: "hidden",
                  textOverflow: "ellipsis",
                }}
              >
                {footerNote}
              </span>
            </div>
          ) : null}
        </SpotlightCard>
      </div>
    </AbsoluteFill>
  );
};
