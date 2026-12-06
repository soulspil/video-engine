import React from "react";
import { interpolate, useCurrentFrame, useVideoConfig } from "remotion";
import { COLORS, FONT_FAMILY, LAYOUT } from "../theme";

export interface ChapterSegment {
  /** 章节标题（如 "痛点" / "原理" / "避坑"） */
  label: string;
  /** 章节起始帧（含） */
  startFrame: number;
  /** 章节结束帧（不含） */
  endFrame: number;
}

export interface ChapterProgressBarProps {
  /** 章节分段列表 */
  chapters: readonly ChapterSegment[];
  /** 距顶部距离，默认 LAYOUT.progressBarTop (110px) */
  top?: number;
  /** 进度条强调色，默认亮苹果蓝 COLORS.progressActiveColor (#3B82F6) */
  accentColor?: string;
}

/**
 * 顶部常驻章节进度条（柔光深灰主题）：
 * 位于安全区 top: 110px、左右边距 70px，消除顶部空洞并建立清晰科普叙事进度。
 * 严格使用 frame 逐帧插值，不使用任何 CSS transition/animation。
 */
export const ChapterProgressBar: React.FC<ChapterProgressBarProps> = ({
  chapters,
  top = LAYOUT.progressBarTop,
  accentColor = COLORS.progressActiveColor,
}) => {
  const frame = useCurrentFrame();
  const { durationInFrames } = useVideoConfig();

  if (chapters.length === 0) {
    return null;
  }

  // 按 startFrame 稳定升序排列，彻底防止上游传参乱序导致“避坑 1/3”索引错位
  const orderedChapters = chapters
    .map((ch, originalIndex) => ({ ch, originalIndex }))
    .sort((a, b) => {
      if (a.ch.startFrame !== b.ch.startFrame) {
        return a.ch.startFrame - b.ch.startFrame;
      }
      return a.originalIndex - b.originalIndex;
    })
    .map((item) => item.ch);

  // 优先精确命中 [startFrame, endFrame) 区间；边界或末尾外回退到最后一个 startFrame <= frame 的章节
  let activeIdx = 0;
  const exactIdx = orderedChapters.findIndex(
    (ch) => frame >= ch.startFrame && frame < ch.endFrame
  );
  if (exactIdx >= 0) {
    activeIdx = exactIdx;
  } else {
    for (let i = 0; i < orderedChapters.length; i++) {
      if (frame >= orderedChapters[i].startFrame) {
        activeIdx = i;
      }
    }
  }

  const totalStart = orderedChapters[0].startFrame;
  const totalEnd = Math.max(
    totalStart + 1,
    orderedChapters[orderedChapters.length - 1].endFrame || durationInFrames
  );
  const overallProgress = interpolate(frame, [totalStart, totalEnd], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });

  const activeChapter = orderedChapters[activeIdx];

  return (
    <div
      className="pointer-events-none absolute flex flex-col gap-3"
      style={{
        left: LAYOUT.safeMarginX,
        width: LAYOUT.contentWidth,
        top,
        zIndex: 40,
      }}
    >
      {/* 上排：分段标签导航 + 当前章节高亮胶囊 */}
      <div className="flex items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          {orderedChapters.map((ch, idx) => {
            const isActive = idx === activeIdx;
            const isPassed = idx < activeIdx;
            return (
              <React.Fragment key={`${ch.label}-${idx}`}>
                {idx > 0 ? (
                  <span
                    style={{
                      fontFamily: FONT_FAMILY.zh,
                      fontSize: 20,
                      fontWeight: 600,
                      color: COLORS.progressDotInactive,
                    }}
                  >
                    ·
                  </span>
                ) : null}
                <div
                  className="inline-flex items-center gap-1.5 rounded-full"
                  style={{
                    padding: isActive ? "4px 14px" : "4px 6px",
                    backgroundColor: isActive
                      ? COLORS.accentBlueBg
                      : "transparent",
                    border: isActive
                      ? `1px solid ${COLORS.accentBlueBorder}`
                      : "1px solid transparent",
                  }}
                >
                  <span
                    style={{
                      width: 7,
                      height: 7,
                      borderRadius: "50%",
                      backgroundColor: isActive
                        ? accentColor
                        : isPassed
                          ? COLORS.accentGreen
                          : COLORS.progressDotInactive,
                    }}
                  />
                  <span
                    style={{
                      fontFamily: FONT_FAMILY.zh,
                      fontSize: 22,
                      fontWeight: isActive ? 800 : 600,
                      letterSpacing: "0.02em",
                      color: isActive
                        ? COLORS.textPrimary
                        : isPassed
                          ? COLORS.progressText
                          : COLORS.textSecondary,
                    }}
                  >
                    {ch.label}
                  </span>
                </div>
              </React.Fragment>
            );
          })}
        </div>

        {/* 右侧当前进度指示 */}
        <div
          className="inline-flex items-center gap-2 rounded-full"
          style={{
            padding: "4px 12px",
            backgroundColor: COLORS.bgSurface,
            border: `1px solid ${COLORS.borderSubtle}`,
          }}
        >
          <span
            style={{
              fontFamily: FONT_FAMILY.zh,
              fontSize: 18,
              fontWeight: 700,
              color: accentColor,
            }}
          >
            {activeChapter.label}
          </span>
          <span
            style={{
              fontFamily: FONT_FAMILY.mono,
              fontSize: 17,
              fontWeight: 700,
              fontVariantNumeric: "tabular-nums",
              color: COLORS.progressText,
            }}
          >
            {activeIdx + 1}/{orderedChapters.length}
          </span>
        </div>
      </div>

      {/* 下排：4px 深灰半透轨道 + 亮蓝实时进度条 */}
      <div
        className="w-full overflow-hidden rounded-full"
        style={{
          height: 4,
          backgroundColor: COLORS.progressTrackBg,
        }}
      >
        <div
          style={{
            width: `${(overallProgress * 100).toFixed(2)}%`,
            height: "100%",
            borderRadius: 999,
            backgroundColor: accentColor,
          }}
        />
      </div>
    </div>
  );
};
