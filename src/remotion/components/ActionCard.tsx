import React, { useMemo } from "react";
import {
  AbsoluteFill,
  interpolate,
  spring,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";
import { Bookmark, Check, HelpCircle, MessageSquare, Sparkles } from "lucide-react";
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
import { MicroSfx } from "../../components/MicroSfx";
import { BorderBeam } from "../../components/BorderBeam";

export interface ActionCardProps {
  /** 实操动作步骤列表（推荐 2~4 步） */
  steps: string[];
  /** 可选纯画面展示的提示词文本（仅显示于视频画面，不占口播字数、不读） */
  promptText?: string;
  /** 提示词框左上角标头（默认 "画面提示词 · 直接照抄"） */
  promptLabel?: string;
  /** 提示词框右上角可选徽标文案（传入时显示，未传则隐藏以避免非 AI 场景漏出 PROMPT） */
  tagLabel?: string;
  /** 底部互动提示或行动号召文案（保持在 subtitleBottom=420 安全区之上） */
  ctaText?: string;
  /** 极轻量的收藏引导提示（如 "建议先收藏，睡前照着设"），紧贴 ctaText 气泡上方呈现 */
  bookmarkHint?: string;
  /** 强调色，默认苹果蓝 #2563EB */
  accentColor?: string;
  /** 顶部标头文案（默认 "立即可用实操清单"） */
  headerLabel?: string;
  /** 右上角状态标签（checklist 模式默认 "x / y"，teaser 模式默认 "悬念拆解"） */
  badgeText?: string;
  /** 卡片形态："checklist"（默认实操清单打勾）或 "teaser"（下期悬念预告） */
  variant?: "checklist" | "teaser";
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

/**
 * 柔光深灰暗调风 · 结尾实操动作卡片模板：
 * - 柔光深灰 Bento 主卡片 #262A34 + 细亮边框 + 薄荷绿打勾状态；
 * - 提示词/命令代码块采用带红/黄/绿按钮的 macOS 深色悬浮窗（#13161C）；
 * - 整体重心下沉贴近字幕区上方（bottomOffset=420）。
 */
export const ActionCard: React.FC<ActionCardProps> = ({
  steps,
  promptText,
  promptLabel,
  tagLabel,
  ctaText,
  bookmarkHint,
  accentColor = COLORS.accentBlue,
  headerLabel,
  badgeText,
  variant = "checklist",
  durationInFrames: propDurationInFrames,
  soundEnabled = false,
}) => {
  const isTeaser = variant === "teaser";
  const resolvedHeaderLabel =
    headerLabel?.trim() || (isTeaser ? "下期预告" : "立即可用实操清单");
  const trimmedPrompt = promptText?.trim() ?? "";
  const hasPromptBox = trimmedPrompt.length > 0;
  const resolvedPromptLabel =
    promptLabel?.trim() || "画面提示词 · 直接照抄";
  const resolvedTagLabel = tagLabel?.trim() ?? "";
  const frame = useCurrentFrame();
  const { fps, durationInFrames: ctxDuration } = useVideoConfig();

  const visibleSteps = useMemo(
    () => (steps.length > 0 ? steps.slice(0, 4) : ["锁定核心约束", "生成前先校验"]),
    [steps]
  );

  const totalFrames = Math.max(60, propDurationInFrames ?? ctxDuration);
  const promptFrame = Math.min(82, Math.max(20, Math.round(totalFrames * 0.32)));
  const ctaFrame = Math.min(
    118,
    Math.max(36, Math.round(totalFrames * (hasPromptBox ? 0.45 : 0.42)))
  );

  const stepTriggerFrames = useMemo(() => {
    const count = visibleSteps.length;
    if (count === 1) {
      return [6];
    }
    const step2Frame = Math.min(48, Math.max(18, Math.round(totalFrames * 0.2)));
    if (count === 2) {
      return [6, step2Frame];
    }
    const lastStepFrame = Math.min(
      92,
      Math.max(step2Frame + 12, Math.round(totalFrames * 0.36))
    );
    return visibleSteps.map((_, idx) => {
      if (idx === 0) return 6;
      if (idx === 1) return step2Frame;
      const ratio = (idx - 1) / (count - 1);
      return Math.round(step2Frame + ratio * (lastStepFrame - step2Frame));
    });
  }, [visibleSteps, totalFrames]);

  const cardSpring = spring({
    frame,
    fps,
    config: SPRING_CRISP,
  });
  const cardOpacity = interpolate(frame, [0, 5], [0.35, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });

  const ctaSpring =
    frame < ctaFrame
      ? 0
      : spring({
          frame: frame - ctaFrame,
          fps,
          config: SPRING_CRISP,
        });
  const ctaOpacity = interpolate(frame, [ctaFrame, ctaFrame + 6], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });

  const promptSpring =
    !hasPromptBox || frame < promptFrame
      ? 0
      : spring({
          frame: frame - promptFrame,
          fps,
          config: SPRING_CRISP,
        });
  const promptOpacity = hasPromptBox
    ? interpolate(frame, [promptFrame, promptFrame + 8], [0, 1], {
        extrapolateLeft: "clamp",
        extrapolateRight: "clamp",
      })
    : 0;

  const progressRatio = interpolate(
    frame,
    [0, Math.max(1, totalFrames - 6)],
    [0, 1],
    {
      extrapolateLeft: "clamp",
      extrapolateRight: "clamp",
      easing: EASE_OUT_CUBIC,
    }
  );

  // 1.5s 周期微扫光与轻呼吸，确保主舞台无 >=3.0s 静态帧
  const shimmerPeriod = Math.max(24, Math.round(fps * 1.5));
  const shimmerCycle = (frame % shimmerPeriod) / shimmerPeriod;
  const shimmerLeftPct = Math.round(interpolate(shimmerCycle, [0, 1], [-35, 135]));
  const cardBreathY = Math.sin((frame / fps) * Math.PI * 1.5) * 3;

  const isCompact = visibleSteps.length >= 4 || hasPromptBox;

  return (
    <AbsoluteFill style={{ pointerEvents: "none" }}>
      {stepTriggerFrames.map((sf, idx) => (
        <MicroSfx
          key={`step-sfx-${idx}`}
          type="click"
          atFrame={sf}
          volume={0.38}
          muted={!soundEnabled}
        />
      ))}
      <MicroSfx
        type="pop"
        atFrame={ctaFrame}
        volume={0.44}
        muted={!soundEnabled}
      />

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
          gap: 28,
          opacity: cardOpacity,
          transform: `translate3d(0, ${(interpolate(cardSpring, [0, 1], [22, 0]) + cardBreathY).toFixed(2)}px, 0)`,
        }}
      >
        {/* 主实操步骤 Bento 卡片 */}
        <div
          style={{
            position: "relative",
            overflow: "hidden",
            width: CONTENT_WIDTH,
            borderRadius: 24,
            backgroundColor: COLORS.bgSurface,
            border: `1px solid ${COLORS.borderSubtle}`,
            boxShadow: BENTO_CARD_SHADOW,
            padding: isCompact ? "32px 34px" : "38px 38px",
            boxSizing: "border-box",
            display: "flex",
            flexDirection: "column",
            gap: isCompact ? 18 : 24,
          }}
        >
          <BorderBeam
            borderRadius={24}
            colorFrom={accentColor}
            colorTo={COLORS.accentGreen}
            opacity={0.72}
          />
          {/* 顶部动作标头 */}
          <div
            style={{
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
              paddingBottom: 16,
              borderBottom: `1px solid ${COLORS.borderSubtle}`,
            }}
          >
            <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
              <span
                style={{
                  width: 12,
                  height: 12,
                  borderRadius: "50%",
                  backgroundColor: accentColor,
                }}
              />
              <span
                style={{
                  fontFamily: FONT_FAMILY.zh,
                  fontSize: 28,
                  fontWeight: 800,
                  color: COLORS.textPrimary,
                  letterSpacing: "0.01em",
                }}
              >
                {resolvedHeaderLabel}
              </span>
            </div>

            <span
              style={{
                fontFamily: isTeaser ? FONT_FAMILY.zh : FONT_FAMILY.mono,
                fontSize: 20,
                fontWeight: 700,
                fontVariantNumeric: "tabular-nums",
                color: accentColor,
                padding: "4px 12px",
                borderRadius: 999,
                backgroundColor: COLORS.accentBlueBg,
              }}
            >
              {badgeText?.trim() ||
                (isTeaser
                  ? "悬念拆解"
                  : `${stepTriggerFrames.filter((sf) => frame >= sf).length} / ${visibleSteps.length}`)}
            </span>
          </div>

          {/* 逐项点亮打勾的步骤条 */}
          <div
            style={{
              display: "flex",
              flexDirection: "column",
              gap: isCompact ? 14 : 18,
            }}
          >
            {visibleSteps.map((stepText, idx) => {
              const triggerAt = stepTriggerFrames[idx];
              const isLit = frame >= triggerAt;
              const checkAt = triggerAt + 8;
              const isChecked = frame >= checkAt;

              const litSpring = !isLit
                ? 0
                : spring({
                    frame: frame - triggerAt,
                    fps,
                    config: SPRING_CRISP,
                  });
              const checkSpring = !isChecked
                ? 0
                : spring({
                    frame: frame - checkAt,
                    fps,
                    config: SPRING_CRISP,
                  });

              const rowOpacity = isLit
                ? interpolate(litSpring, [0, 1], [0.45, 1])
                : 0.45;
              const rowScale = isLit
                ? interpolate(litSpring, [0, 1], [0.985, 1])
                : 0.985;

              return (
                  <div
                    key={`step-${idx}`}
                    style={{
                      position: "relative",
                      overflow: "hidden",
                      display: "flex",
                    alignItems: "center",
                    justifyContent: "space-between",
                    gap: 18,
                    padding: isCompact ? "18px 22px" : "24px 26px",
                    borderRadius: 18,
                    backgroundColor: isChecked
                      ? isTeaser
                        ? COLORS.accentBlueBg
                        : COLORS.accentGreenBg
                      : COLORS.bgPrimary,
                    border: `1.5px solid ${
                      isChecked
                        ? isTeaser
                          ? accentColor
                          : COLORS.accentGreen
                        : isLit
                          ? accentColor
                          : COLORS.borderSubtle
                    }`,
                    opacity: rowOpacity,
                    transform: `scale(${rowScale.toFixed(4)})`,
                  }}
                >
                    {isChecked ? (
                      <div
                        style={{
                          position: "absolute",
                          top: 0,
                          bottom: 0,
                          left: `${shimmerLeftPct}%`,
                          width: "28%",
                          background:
                            "linear-gradient(105deg, transparent 0%, rgba(255,255,255,0.08) 50%, transparent 100%)",
                          pointerEvents: "none",
                        }}
                      />
                    ) : null}
                    <div
                      style={{
                        display: "flex",
                      alignItems: "center",
                      gap: 18,
                      flex: 1,
                    }}
                  >
                    <div
                      style={{
                        width: 46,
                        height: 46,
                        borderRadius: 12,
                        backgroundColor: isLit
                          ? COLORS.bgSurface
                          : COLORS.bgMuted,
                        border: `1.5px solid ${
                          isChecked
                            ? isTeaser
                              ? accentColor
                              : COLORS.accentGreen
                            : isLit
                              ? accentColor
                              : COLORS.borderSubtle
                        }`,
                        display: "flex",
                        alignItems: "center",
                        justifyContent: "center",
                        fontFamily: FONT_FAMILY.mono,
                        fontSize: 22,
                        fontWeight: 800,
                        color: isLit ? accentColor : COLORS.textSecondary,
                        flexShrink: 0,
                      }}
                    >
                      {isTeaser ? (
                        <Sparkles
                          size={20}
                          color={isLit ? accentColor : COLORS.textSecondary}
                        />
                      ) : (
                        idx + 1
                      )}
                    </div>

                    <div
                      style={{
                        fontFamily: FONT_FAMILY.zh,
                        fontSize: isCompact ? 29 : 33,
                        fontWeight: 800,
                        lineHeight: 1.32,
                        color: COLORS.textPrimary,
                      }}
                    >
                      {stepText}
                    </div>
                  </div>

                  {/* 右侧状态圆章：清单模式打翡翠绿底 + 白勾 */}
                  <div
                    style={{
                      width: 40,
                      height: 40,
                      borderRadius: "50%",
                      backgroundColor: isChecked
                        ? isTeaser
                          ? COLORS.bgSurface
                          : COLORS.accentGreen
                        : COLORS.bgSurface,
                      border: `2px solid ${
                        isChecked
                          ? isTeaser
                            ? accentColor
                            : COLORS.accentGreen
                          : COLORS.borderSubtle
                      }`,
                      display: "flex",
                      alignItems: "center",
                      justifyContent: "center",
                      transform: `scale(${isChecked ? interpolate(checkSpring, [0, 1], [0.65, 1]).toFixed(4) : 1})`,
                      flexShrink: 0,
                    }}
                  >
                    {isChecked ? (
                      isTeaser ? (
                        <HelpCircle
                          size={22}
                          strokeWidth={2.5}
                          color={accentColor}
                        />
                      ) : (
                        <Check size={22} strokeWidth={3} color={COLORS.textOnAccent} />
                      )
                    ) : null}
                  </div>
                </div>
              );
            })}
          </div>

          {/* macOS 风格深色悬浮提示词/代码窗（#13161C + 红黄绿三色点） */}
          {hasPromptBox ? (
            <div
              style={{
                borderRadius: 20,
                backgroundColor: COLORS.terminalBg,
                border: "1.5px solid rgba(148, 163, 184, 0.34)",
                boxShadow: TERMINAL_CARD_SHADOW,
                overflow: "hidden",
                display: "flex",
                flexDirection: "column",
                opacity: promptOpacity,
                transform: `translate3d(0, ${interpolate(promptSpring, [0, 1], [14, 0]).toFixed(2)}px, 0)`,
              }}
            >
              <div
                style={{
                  height: 50,
                  padding: "0 22px",
                  backgroundColor: COLORS.terminalHeaderBg,
                  borderBottom: "1px solid rgba(148, 163, 184, 0.22)",
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "space-between",
                }}
              >
                <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                  <span style={{ width: 11, height: 11, borderRadius: "50%", backgroundColor: COLORS.windowDotRed }} />
                  <span style={{ width: 11, height: 11, borderRadius: "50%", backgroundColor: COLORS.windowDotYellow }} />
                  <span style={{ width: 11, height: 11, borderRadius: "50%", backgroundColor: COLORS.windowDotGreen }} />
                  <span
                    style={{
                      marginLeft: 10,
                      fontFamily: FONT_FAMILY.zh,
                      fontSize: 22,
                      fontWeight: 800,
                      color: "#93C5FD",
                    }}
                  >
                    {resolvedPromptLabel}
                  </span>
                </div>
                {resolvedTagLabel ? (
                  <span
                    style={{
                      fontFamily: /[^\x00-\x7F]/.test(resolvedTagLabel)
                        ? FONT_FAMILY.zh
                        : FONT_FAMILY.mono,
                      fontSize: 16,
                      fontWeight: 800,
                      color: "#FDE047",
                      padding: "3px 12px",
                      borderRadius: 999,
                      backgroundColor: "rgba(250, 204, 21, 0.22)",
                      border: "1px solid rgba(250, 204, 21, 0.45)",
                    }}
                  >
                    {resolvedTagLabel}
                  </span>
                ) : null}
              </div>
              <div
                style={{
                  padding: "20px 24px",
                  fontFamily: FONT_FAMILY.zh,
                  fontSize: visibleSteps.length >= 3 ? 25 : 27,
                  fontWeight: 600,
                  lineHeight: 1.52,
                  color: "#FFFFFF",
                  whiteSpace: "pre-wrap",
                  wordBreak: "normal",
                  overflowWrap: "break-word",
                  lineBreak: "strict",
                }}
              >
                {trimmedPrompt}
              </div>
            </div>
          ) : null}

          {/* 卡片底部微推进线 */}
          <div
            style={{
              height: 4,
              width: "100%",
              borderRadius: 2,
              backgroundColor: COLORS.borderSubtle,
              overflow: "hidden",
            }}
          >
            <div
              style={{
                width: `${Math.round(progressRatio * 100)}%`,
                height: "100%",
                backgroundColor: accentColor,
              }}
            />
          </div>
        </div>

        {/* Beat 3：轻量收藏提示 + 底部互动高亮框（严守 subtitleBottom=420 安全区上方） */}
        {bookmarkHint?.trim() ? (
          <div
            style={{
              width: CONTENT_WIDTH,
              display: "flex",
              justifyContent: "center",
              opacity: ctaOpacity,
              transform: `translate3d(0, ${interpolate(ctaSpring, [0, 1], [12, 0]).toFixed(2)}px, 0)`,
            }}
          >
            <div
              style={{
                display: "inline-flex",
                alignItems: "center",
                gap: 8,
                padding: "7px 18px",
                borderRadius: 999,
                backgroundColor: "rgba(250, 204, 21, 0.12)",
                border: "1px solid rgba(250, 204, 21, 0.42)",
              }}
            >
              <Bookmark size={18} color="#FACC15" style={{ flexShrink: 0 }} />
              <span
                style={{
                  fontFamily: FONT_FAMILY.zh,
                  fontSize: 20,
                  fontWeight: 700,
                  color: "#FDE68A",
                }}
              >
                {bookmarkHint.trim()}
              </span>
            </div>
          </div>
        ) : null}

        {ctaText ? (
          <div
            style={{
              width: CONTENT_WIDTH,
              display: "flex",
              justifyContent: "center",
              opacity: ctaOpacity,
              transform: `translate3d(0, ${interpolate(ctaSpring, [0, 1], [18, 0]).toFixed(2)}px, 0) scale(${interpolate(ctaSpring, [0, 1], [0.92, 1]).toFixed(4)})`,
            }}
          >
            <div
              style={{
                display: "inline-flex",
                alignItems: "center",
                gap: 14,
                padding: "16px 34px",
                borderRadius: 999,
                backgroundColor: COLORS.bgSurface,
                border: `2px solid ${accentColor}`,
                boxShadow: BENTO_CARD_SHADOW,
                maxWidth: CONTENT_WIDTH,
              }}
            >
              <MessageSquare
                size={26}
                color={accentColor}
                style={{ flexShrink: 0 }}
              />
              <span
                style={{
                  fontFamily: FONT_FAMILY.zh,
                  fontSize: 28,
                  fontWeight: 800,
                  color: COLORS.textPrimary,
                  textAlign: "center",
                }}
              >
                {ctaText}
              </span>
            </div>
          </div>
        ) : null}
      </div>
    </AbsoluteFill>
  );
};
