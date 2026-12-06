import React from "react";
import { AbsoluteFill } from "remotion";
import {
  TransitionSeries,
  linearTiming,
  type TransitionPresentation,
} from "@remotion/transitions";
import { slide, type SlideProps } from "@remotion/transitions/slide";
import { wipe, type WipeProps } from "@remotion/transitions/wipe";
import { fade, type FadeProps } from "@remotion/transitions/fade";
import { EASE_OUT_CUBIC } from "../theme";
import { MicroSfx } from "./MicroSfx";

export type SceneTransitionKind =
  | "fade"
  | "slide-left"
  | "slide-right"
  | "slide-up"
  | "slide-down"
  | "slide-from-left"
  | "slide-from-right"
  | "slide-from-top"
  | "slide-from-bottom"
  | "wipe-left"
  | "wipe-right"
  | "wipe-up"
  | "wipe-down"
  | "wipe-from-left"
  | "wipe-from-right"
  | "wipe-from-top"
  | "wipe-from-bottom";

export interface SceneTransitionItem {
  /** 唯一分镜 ID */
  id: string;
  /** 分镜持续帧数 */
  durationInFrames: number;
  /** 分镜渲染内容 */
  content: React.ReactNode;
  /** 进入本幕所使用的转场类型（第 0 幕忽略），默认 "slide-left" */
  transitionIn?: SceneTransitionKind;
  /** 转场持续帧数，默认 12 */
  transitionDurationInFrames?: number;
  /** 是否在转场开始帧触发 whoosh 微音效，默认 true */
  sfx?: boolean;
  /** 转场音效音量，默认 0.4 */
  sfxVolume?: number;
}

export interface SceneTransitionProps {
  /** 顺序分镜数组 */
  scenes: readonly SceneTransitionItem[];
  /** 全局默认转场类型，默认 "slide-left" */
  defaultTransition?: SceneTransitionKind;
  /** 全局默认转场帧数，默认 12 */
  defaultDurationInFrames?: number;
  /** 是否开启转场 whoosh 音效，默认 true */
  soundEnabled?: boolean;
  /** 全局转场音效默认音量，默认 0.4 */
  sfxVolume?: number;
}

/**
 * 将直观语义方向映射为 @remotion/transitions 的 slide/wipe presentation。
 * 注：slide-left 表示新分镜从右侧推入、旧分镜向左滑出。
 */
export const getSceneTransitionPresentation = (
  kind: SceneTransitionKind = "slide-left"
):
  | TransitionPresentation<SlideProps>
  | TransitionPresentation<WipeProps>
  | TransitionPresentation<FadeProps> => {
  switch (kind) {
    case "fade":
      return fade({ shouldFadeOutExitingScene: true });
    case "slide-left":
    case "slide-from-right":
      return slide({ direction: "from-right" });
    case "slide-right":
    case "slide-from-left":
      return slide({ direction: "from-left" });
    case "slide-up":
    case "slide-from-bottom":
      return slide({ direction: "from-bottom" });
    case "slide-down":
    case "slide-from-top":
      return slide({ direction: "from-top" });
    case "wipe-left":
    case "wipe-from-right":
      return wipe({ direction: "from-right" });
    case "wipe-right":
    case "wipe-from-left":
      return wipe({ direction: "from-left" });
    case "wipe-up":
    case "wipe-from-bottom":
      return wipe({ direction: "from-bottom" });
    case "wipe-down":
    case "wipe-from-top":
      return wipe({ direction: "from-top" });
  }
};

/**
 * 精确计算 TransitionSeries 叠化转场后的总帧数。
 */
export const calculateTransitionSeriesDuration = (
  scenes: readonly Pick<
    SceneTransitionItem,
    "durationInFrames" | "transitionDurationInFrames"
  >[],
  defaultDurationInFrames = 12
): number => {
  if (scenes.length === 0) {
    return 0;
  }
  let total = 0;
  for (let i = 0; i < scenes.length; i++) {
    total += scenes[i].durationInFrames;
    if (i > 0) {
      const overlap =
        scenes[i].transitionDurationInFrames ?? defaultDurationInFrames;
      total -= overlap;
    }
  }
  return Math.max(0, total);
};

/**
 * 基于 @remotion/transitions (TransitionSeries + slide / wipe + linearTiming)
 * 封装的干脆分镜切换组件，彻底替代手写透明度叠字脏帧，并在每次转场精确挂载 whoosh 微音效。
 */
export const SceneTransition: React.FC<SceneTransitionProps> = ({
  scenes,
  defaultTransition = "slide-left",
  defaultDurationInFrames = 12,
  soundEnabled = true,
  sfxVolume = 0.4,
}) => {
  if (scenes.length === 0) {
    return null;
  }

  // 计算每次转场的全局起始帧，用于精确挂载 whoosh 音效
  const sfxTriggers: Array<{ key: string; atFrame: number; volume: number }> =
    [];
  let timelineCursor = 0;

  for (let i = 0; i < scenes.length; i++) {
    const scene = scenes[i];
    if (i > 0) {
      const tDur =
        scene.transitionDurationInFrames ?? defaultDurationInFrames;
      const transitionStart = Math.max(0, timelineCursor - tDur);
      if (soundEnabled && scene.sfx !== false) {
        sfxTriggers.push({
          key: `sfx-${scene.id}-${i}`,
          atFrame: transitionStart,
          volume: scene.sfxVolume ?? sfxVolume,
        });
      }
      timelineCursor = transitionStart + scene.durationInFrames;
    } else {
      timelineCursor += scene.durationInFrames;
    }
  }

  return (
    <AbsoluteFill>
      <TransitionSeries>
        {scenes.map((scene, index) => {
          const tDur =
            scene.transitionDurationInFrames ?? defaultDurationInFrames;
          const presentation = getSceneTransitionPresentation(
            scene.transitionIn ?? defaultTransition
          );

          return (
            <React.Fragment key={scene.id}>
              {index > 0 ? (
                <TransitionSeries.Transition
                  presentation={
                    presentation as TransitionPresentation<
                      Record<string, unknown>
                    >
                  }
                  timing={linearTiming({
                    durationInFrames: tDur,
                    easing: EASE_OUT_CUBIC,
                  })}
                />
              ) : null}
              <TransitionSeries.Sequence
                durationInFrames={scene.durationInFrames}
                name={scene.id}
              >
                {scene.content}
              </TransitionSeries.Sequence>
            </React.Fragment>
          );
        })}
      </TransitionSeries>

      {sfxTriggers.map((trig) => (
        <MicroSfx
          key={trig.key}
          type="whoosh"
          atFrame={trig.atFrame}
          volume={trig.volume}
          muted={!soundEnabled}
        />
      ))}
    </AbsoluteFill>
  );
};

export { TransitionSeries, linearTiming, slide, wipe, fade };
