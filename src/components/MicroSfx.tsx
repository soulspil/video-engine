import React from "react";
import { Audio, Sequence, staticFile } from "remotion";

export type MicroSfxType =
  | "whoosh"
  | "pop"
  | "click"
  | "typing"
  | "ding"
  | "thud"
  | "swipe";

export interface MicroSfxProps {
  /** 预设轻量音效类型 */
  type?: MicroSfxType;
  /** 自定义音频源（传入时优先于默认 staticFile(`sfx/${type}.wav`)） */
  src?: string;
  /** 触发起始帧（相对于当前序列上下文，默认 0） */
  atFrame?: number;
  /** 音量 (0..1)，默认 0.45 */
  volume?: number;
  /** 可选持续帧数截断 */
  durationInFrames?: number;
  /** 播放倍速，默认 1 */
  playbackRate?: number;
  /** 静音开关，为 true 时不渲染音频标签 */
  muted?: boolean;
}

export const getMicroSfxSrc = (type: MicroSfxType): string => {
  return staticFile(`sfx/${type}.wav`);
};

/**
 * 帧级绑定微音效组件：将 <Audio> 精确卡点到指定动画触发帧。
 */
export const MicroSfx: React.FC<MicroSfxProps> = ({
  type = "pop",
  src,
  atFrame = 0,
  volume = 0.45,
  durationInFrames,
  playbackRate = 1,
  muted = false,
}) => {
  if (muted || volume <= 0) {
    return null;
  }

  const safeFrom = Math.max(0, Math.round(atFrame));
  const resolvedSrc = src ?? getMicroSfxSrc(type);

  return (
    <Sequence
      from={safeFrom}
      durationInFrames={durationInFrames}
      layout="none"
      name={`sfx-${type}@${safeFrom}`}
    >
      <Audio
        src={resolvedSrc}
        volume={Math.max(0, Math.min(1, volume))}
        playbackRate={playbackRate}
      />
    </Sequence>
  );
};
