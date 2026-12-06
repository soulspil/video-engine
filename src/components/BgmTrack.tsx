import React from "react";
import { Audio, Sequence, interpolate, useVideoConfig } from "remotion";

export interface CaptionRange {
  startFrame: number;
  endFrame: number;
}

export interface BgmTrackProps {
  /** BGM 音频资源路径（建议使用 staticFile() 传入） */
  src: string;
  /** 人声字幕区间，区间内自动平滑压低音量 */
  captions: readonly CaptionRange[];
  /** 无人声留白时的背景音量，默认 0.14 */
  idleVolume?: number;
  /** 人声说话期间的闪避音量，默认 0.06 */
  duckedVolume?: number;
  /** Ducking 前后平滑过渡帧数，默认 6 */
  duckTransitionFrames?: number;
  /** 片尾平滑淡出帧数，默认 45 */
  fadeOutFrames?: number;
  /** 是否循环播放，默认 true */
  loop?: boolean;
  /** 关键转折/报错帧数组：命中前后 emphasisWindowFrames 内自动压低至 30% */
  emphasisFrames?: readonly number[];
  /** 重点帧前后闪避窗口半宽（帧），默认 15 */
  emphasisWindowFrames?: number;
  /** 重点帧闪避倍率，默认 0.30（例如 0.14 -> ~0.042） */
  emphasisDuckRatio?: number;
  /** 可选低频重音音效（Sub-drop / Boom）路径；未传入或为空时不挂载 <Audio> 防报错 */
  sfxSrc?: string;
  /** 低频重音音效音量，默认 0.65 */
  sfxVolume?: number;
}

export interface ComputeBgmVolumeOptions {
  captions: readonly CaptionRange[];
  idleVolume?: number;
  duckedVolume?: number;
  duckTransitionFrames?: number;
  fadeOutFrames?: number;
  emphasisFrames?: readonly number[];
  emphasisWindowFrames?: number;
  emphasisDuckRatio?: number;
}

/**
 * 纯函数计算指定帧的 BGM 音量：
 * - 人声字幕区间平滑 Ducking；
 * - 关键转折/报错 emphasisFrames 前后 15 帧内平滑压低至 30%（例如 0.14 -> ~0.04）；
 * - 片尾平滑淡出到 0。
 */
export const computeBgmVolume = (
  frame: number,
  durationInFrames: number,
  {
    captions,
    idleVolume = 0.14,
    duckedVolume = 0.06,
    duckTransitionFrames = 6,
    fadeOutFrames = 45,
    emphasisFrames = [],
    emphasisWindowFrames = 15,
    emphasisDuckRatio = 0.3,
  }: ComputeBgmVolumeOptions
): number => {
  const transition = Math.max(1, duckTransitionFrames);
  let maxDuckFactor = 0;

  for (let i = 0; i < captions.length; i++) {
    const { startFrame, endFrame } = captions[i];
    if (endFrame < startFrame) {
      continue;
    }

    const rampInStart = startFrame - transition;
    const rampOutEnd = endFrame + transition;

    if (frame < rampInStart || frame > rampOutEnd) {
      continue;
    }

    let duck = 0;
    if (frame < startFrame) {
      duck = interpolate(frame, [rampInStart, startFrame], [0, 1], {
        extrapolateLeft: "clamp",
        extrapolateRight: "clamp",
      });
    } else if (frame <= endFrame) {
      duck = 1;
    } else {
      duck = interpolate(frame, [endFrame, rampOutEnd], [1, 0], {
        extrapolateLeft: "clamp",
        extrapolateRight: "clamp",
      });
    }

    if (duck > maxDuckFactor) {
      maxDuckFactor = duck;
    }
  }

  let baseVolume = interpolate(
    maxDuckFactor,
    [0, 1],
    [idleVolume, duckedVolume],
    {
      extrapolateLeft: "clamp",
      extrapolateRight: "clamp",
    }
  );

  // 关键转折/报错帧（emphasisFrames）前后 15 帧平滑压低至 30%
  if (emphasisFrames.length > 0 && emphasisWindowFrames > 0) {
    const halfWin = Math.max(1, emphasisWindowFrames);
    let maxEmphasisDuck = 0;

    for (let i = 0; i < emphasisFrames.length; i++) {
      const ef = emphasisFrames[i];
      if (!Number.isFinite(ef)) {
        continue;
      }
      const dist = Math.abs(frame - ef);
      if (dist <= halfWin) {
        const duckStrength = interpolate(dist, [0, halfWin], [1, 0], {
          extrapolateLeft: "clamp",
          extrapolateRight: "clamp",
        });
        if (duckStrength > maxEmphasisDuck) {
          maxEmphasisDuck = duckStrength;
        }
      }
    }

    const emphasisMultiplier = interpolate(
      maxEmphasisDuck,
      [0, 1],
      [1, Math.max(0, Math.min(1, emphasisDuckRatio))],
      {
        extrapolateLeft: "clamp",
        extrapolateRight: "clamp",
      }
    );
    baseVolume *= emphasisMultiplier;
  }

  if (fadeOutFrames <= 0 || durationInFrames <= 1) {
    return Math.max(0, baseVolume);
  }

  const fadeEnd = Math.max(1, durationInFrames - 1);
  const fadeStart = Math.max(
    0,
    Math.min(fadeEnd - 1, durationInFrames - fadeOutFrames)
  );
  const outroMultiplier = interpolate(frame, [fadeStart, fadeEnd], [1, 0], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });

  return Math.max(0, baseVolume * outroMultiplier);
};

/**
 * 全局背景音乐组件：
 * - 人声说话区间自动平滑 Ducking；
 * - 命中 emphasisFrames 前后 15 帧内平滑压低至 30%（如 0.14 -> 0.04）；
 * - 仅在传入有效 sfxSrc 时才挂载可选低频重音音效（Sub-drop / Boom），防止缺失资源报错。
 */
export const BgmTrack: React.FC<BgmTrackProps> = ({
  src,
  captions,
  idleVolume = 0.14,
  duckedVolume = 0.06,
  duckTransitionFrames = 6,
  fadeOutFrames = 45,
  loop = true,
  emphasisFrames = [],
  emphasisWindowFrames = 15,
  emphasisDuckRatio = 0.3,
  sfxSrc,
  sfxVolume = 0.65,
}) => {
  const { durationInFrames } = useVideoConfig();
  const hasValidSfx = typeof sfxSrc === "string" && sfxSrc.trim().length > 0;

  return (
    <>
      <Audio
        src={src}
        loop={loop}
        volume={(frame) =>
          computeBgmVolume(frame, durationInFrames, {
            captions,
            idleVolume,
            duckedVolume,
            duckTransitionFrames,
            fadeOutFrames,
            emphasisFrames,
            emphasisWindowFrames,
            emphasisDuckRatio,
          })
        }
      />

      {hasValidSfx
        ? emphasisFrames.map((ef, idx) => {
            if (!Number.isFinite(ef) || ef < 0 || ef >= durationInFrames) {
              return null;
            }
            const safeFrom = Math.max(0, Math.round(ef));
            return (
              <Sequence
                key={`subdrop-${idx}-${safeFrom}`}
                from={safeFrom}
                layout="none"
                name={`subdrop@${safeFrom}`}
              >
                <Audio
                  src={sfxSrc.trim()}
                  volume={Math.max(0, Math.min(1, sfxVolume))}
                />
              </Sequence>
            );
          })
        : null}
    </>
  );
};
