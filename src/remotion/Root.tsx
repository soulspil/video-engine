import React from "react";
import { Composition, type CalculateMetadataFunction } from "remotion";
import { FPS, VIDEO_HEIGHT, VIDEO_WIDTH } from "../theme";
import {
  DEFAULT_STORYBOARD_PROPS,
  MainVideo,
  calculateStoryboardDurationFrames,
  type MainVideoProps,
} from "./MainVideo";

export const calculateMainVideoMetadata: CalculateMetadataFunction<
  MainVideoProps
> = ({ props }) => {
  const hasCustomScenes = Boolean(props.scenes && props.scenes.length > 0);
  const mergedProps: MainVideoProps = {
    ...DEFAULT_STORYBOARD_PROPS,
    ...props,
    videoConfig: {
      ...DEFAULT_STORYBOARD_PROPS.videoConfig,
      ...props.videoConfig,
      chapters:
        props.videoConfig?.chapters ??
        (hasCustomScenes ? undefined : DEFAULT_STORYBOARD_PROPS.videoConfig?.chapters),
    },
    chapters:
      props.chapters ??
      (hasCustomScenes ? undefined : DEFAULT_STORYBOARD_PROPS.chapters),
    scenes: hasCustomScenes ? props.scenes : DEFAULT_STORYBOARD_PROPS.scenes,
  };

  const fps = mergedProps.videoConfig?.fps ?? FPS;
  const width = mergedProps.videoConfig?.width ?? VIDEO_WIDTH;
  const height = mergedProps.videoConfig?.height ?? VIDEO_HEIGHT;
  const durationInFrames = calculateStoryboardDurationFrames(mergedProps);

  return {
    fps,
    width,
    height,
    durationInFrames,
    props: mergedProps,
  };
};

export const RemotionRoot: React.FC = () => {
  const initialDuration = calculateStoryboardDurationFrames(
    DEFAULT_STORYBOARD_PROPS
  );

  return (
    <Composition
      id="MainVideo"
      component={MainVideo}
      durationInFrames={initialDuration}
      fps={FPS}
      width={VIDEO_WIDTH}
      height={VIDEO_HEIGHT}
      defaultProps={DEFAULT_STORYBOARD_PROPS}
      calculateMetadata={calculateMainVideoMetadata}
    />
  );
};
