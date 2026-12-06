import React from "react";
import {
  AbsoluteFill,
  interpolate,
  spring,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";
import { COLORS, SPRING_CAMERA } from "../theme";
import { MicroSfx } from "./MicroSfx";

export interface CameraNode {
  /** 唯一节点标识 */
  id: string;
  /** 逻辑大画布上的中心 X 坐标 (px) */
  x: number;
  /** 逻辑大画布上的中心 Y 坐标 (px) */
  y: number;
  /** 节点容器宽度 (px)，默认 540 */
  width?: number;
  /** 节点容器高度 (px，可选) */
  height?: number;
  /** 该节点成为焦点时的默认缩放倍率，默认 1.35 */
  focusScale?: number;
  /** 该节点成为焦点时的 3D 俯仰角 (deg) */
  rotateX?: number;
  rotateY?: number;
  rotateZ?: number;
  /** 节点渲染内容 */
  content: React.ReactNode;
}

export interface CameraKeyframe {
  /** 切换至该焦点的帧号 */
  atFrame: number;
  /** 目标节点下标（-1 表示退出特写返回大画布全景，所有节点均亮起） */
  nodeIndex: number;
  /** 覆盖目标缩放倍率 */
  scale?: number;
  /** 覆盖 3D 角度 */
  rotateX?: number;
  rotateY?: number;
  rotateZ?: number;
  /** 镜头切换过渡参考帧数 */
  transitionFrames?: number;
  /** 切换镜头时是否触发 whoosh 微音效（默认 atFrame > 0 为 true） */
  sfx?: boolean;
  /** 音效音量 */
  sfxVolume?: number;
}

export interface CameraCanvasProps {
  /** 逻辑大画布上的全部机制节点 */
  nodes: readonly CameraNode[];
  /** 时间轴关键帧数组（推荐：在 Remotion 确定性渲染中自动丝滑插值） */
  keyframes?: readonly CameraKeyframe[];
  /** 受控当前激活节点下标（未传 keyframes 时使用） */
  activeNodeIndex?: number;
  /** 受控上一个激活节点下标（未传 keyframes 时配合 transitionStartFrame 平滑插值） */
  prevNodeIndex?: number;
  /** 受控切换起始帧（未传 keyframes 时使用，默认 0） */
  transitionStartFrame?: number;
  /** 全景模式缩放倍率，默认 0.65 */
  overviewScale?: number;
  /** 垂直焦点偏移（px），默认 -110（上移以避开底部双语字幕区） */
  verticalFocusBias?: number;
  /** 3D 透视景深距离 (px)，默认 1200 */
  perspective?: number;
  /** 是否在相邻节点之间绘制科技连线，默认 true */
  showConnectors?: boolean;
  /** 连线颜色，默认 COLORS.accentBlueBorder */
  connectorColor?: string;
  /** 是否开启镜头切换 whoosh 音效，默认 true */
  soundEnabled?: boolean;
  /** 默认音效音量，默认 0.4 */
  sfxVolume?: number;
}

interface CameraPose {
  x: number;
  y: number;
  scale: number;
  rotateX: number;
  rotateY: number;
  rotateZ: number;
  nodeIndex: number;
}

const getOverviewPose = (
  nodes: readonly CameraNode[],
  overviewScale: number
): CameraPose => {
  if (nodes.length === 0) {
    return {
      x: 0,
      y: 0,
      scale: overviewScale,
      rotateX: 0,
      rotateY: 0,
      rotateZ: 0,
      nodeIndex: -1,
    };
  }
  let minX = Infinity;
  let maxX = -Infinity;
  let minY = Infinity;
  let maxY = -Infinity;
  for (const n of nodes) {
    minX = Math.min(minX, n.x);
    maxX = Math.max(maxX, n.x);
    minY = Math.min(minY, n.y);
    maxY = Math.max(maxY, n.y);
  }
  return {
    x: (minX + maxX) / 2,
    y: (minY + maxY) / 2,
    scale: overviewScale,
    rotateX: 0,
    rotateY: 0,
    rotateZ: 0,
    nodeIndex: -1,
  };
};

const resolvePoseForKeyframe = (
  kf: CameraKeyframe,
  nodes: readonly CameraNode[],
  overviewScale: number
): CameraPose => {
  if (kf.nodeIndex < 0 || kf.nodeIndex >= nodes.length) {
    const ov = getOverviewPose(nodes, overviewScale);
    return {
      ...ov,
      scale: kf.scale ?? ov.scale,
      rotateX: kf.rotateX ?? 0,
      rotateY: kf.rotateY ?? 0,
      rotateZ: kf.rotateZ ?? 0,
    };
  }
  const node = nodes[kf.nodeIndex];
  return {
    x: node.x,
    y: node.y,
    scale: kf.scale ?? node.focusScale ?? 1.35,
    rotateX: kf.rotateX ?? node.rotateX ?? 0,
    rotateY: kf.rotateY ?? node.rotateY ?? 0,
    rotateZ: kf.rotateZ ?? node.rotateZ ?? 0,
    nodeIndex: kf.nodeIndex,
  };
};

/**
 * 大画布虚拟摄像机组件：
 * 在超大逻辑画布上摆放多个机制节点，随 activeNodeIndex / keyframes 自动平滑插值 scale 与 translate3d，
 * 对非激活节点施加 opacity: 0.25 与 blur(4px)，并在切换镜头时自动触发 whoosh 微音效。
 */
export const CameraCanvas: React.FC<CameraCanvasProps> = ({
  nodes,
  keyframes,
  activeNodeIndex,
  prevNodeIndex,
  transitionStartFrame = 0,
  overviewScale = 0.65,
  verticalFocusBias = -110,
  perspective = 1200,
  showConnectors = true,
  connectorColor = COLORS.accentBlueBorder,
  soundEnabled = true,
  sfxVolume = 0.4,
}) => {
  const frame = useCurrentFrame();
  const { fps, width, height, durationInFrames } = useVideoConfig();

  if (nodes.length === 0) {
    return null;
  }

  // 解析关键帧时间线：优先使用显式 keyframes；否则根据 activeNodeIndex 或节点数自动平分构建
  let effectiveKeyframes: CameraKeyframe[];
  if (keyframes && keyframes.length > 0) {
    effectiveKeyframes = [...keyframes].sort((a, b) => a.atFrame - b.atFrame);
  } else if (activeNodeIndex !== undefined) {
    const fromIdx = prevNodeIndex ?? activeNodeIndex;
    effectiveKeyframes =
      fromIdx !== activeNodeIndex
        ? [
            { atFrame: 0, nodeIndex: fromIdx, sfx: false },
            { atFrame: transitionStartFrame, nodeIndex: activeNodeIndex, sfx: true },
          ]
        : [{ atFrame: 0, nodeIndex: activeNodeIndex, sfx: false }];
  } else {
    const slice = Math.max(30, Math.floor(durationInFrames / nodes.length));
    effectiveKeyframes = nodes.map((_, idx) => ({
      atFrame: idx * slice,
      nodeIndex: idx,
      sfx: idx > 0,
    }));
  }

  // 确定当前所处关键帧区间 [prevKf, currKf]
  let currIdx = 0;
  for (let i = 0; i < effectiveKeyframes.length; i++) {
    if (frame >= effectiveKeyframes[i].atFrame) {
      currIdx = i;
    } else {
      break;
    }
  }

  const currKf = effectiveKeyframes[currIdx];
  const prevKf = currIdx > 0 ? effectiveKeyframes[currIdx - 1] : currKf;

  const currPose = resolvePoseForKeyframe(currKf, nodes, overviewScale);
  const prevPose = resolvePoseForKeyframe(prevKf, nodes, overviewScale);

  const camProgress =
    currIdx === 0 && frame <= currKf.atFrame
      ? 1
      : spring({
          frame: Math.max(0, frame - currKf.atFrame),
          fps,
          config: SPRING_CAMERA,
        });

  const camX = interpolate(camProgress, [0, 1], [prevPose.x, currPose.x]);
  const camY = interpolate(camProgress, [0, 1], [prevPose.y, currPose.y]);
  const camScale = interpolate(
    camProgress,
    [0, 1],
    [prevPose.scale, currPose.scale]
  );
  const camRotateX = interpolate(
    camProgress,
    [0, 1],
    [prevPose.rotateX, currPose.rotateX]
  );
  const camRotateY = interpolate(
    camProgress,
    [0, 1],
    [prevPose.rotateY, currPose.rotateY]
  );
  const camRotateZ = interpolate(
    camProgress,
    [0, 1],
    [prevPose.rotateZ, currPose.rotateZ]
  );

  // 屏幕聚焦中心（略上移避让底部字幕）
  const anchorX = width / 2;
  const anchorY = height / 2 + verticalFocusBias;

  // 计算所有需要绘制的连线边界盒尺寸
  let maxWorldX = 1200;
  let maxWorldY = 1200;
  for (const n of nodes) {
    maxWorldX = Math.max(maxWorldX, Math.abs(n.x) + 800);
    maxWorldY = Math.max(maxWorldY, Math.abs(n.y) + 800);
  }

  return (
    <AbsoluteFill style={{ overflow: "hidden", pointerEvents: "none" }}>
      {/* 每次切换镜头时自动挂载 whoosh 微音效 */}
      {effectiveKeyframes.map((kf, idx) => {
        const shouldPlay = kf.sfx ?? kf.atFrame > 0;
        if (!shouldPlay) return null;
        return (
          <MicroSfx
            key={`cam-sfx-${idx}-${kf.atFrame}`}
            type="whoosh"
            atFrame={kf.atFrame}
            volume={kf.sfxVolume ?? sfxVolume}
            muted={!soundEnabled}
          />
        );
      })}

      {/* 虚拟摄像机变换层：先将世界中心移至 (0,0) 再缩放旋转，最后平移至屏幕焦点 */}
      <div
        style={{
          position: "absolute",
          left: 0,
          top: 0,
          width: 0,
          height: 0,
          transformOrigin: "0 0",
          transformStyle: "preserve-3d",
          transform: `translate3d(${anchorX}px, ${anchorY}px, 0) perspective(${perspective}px) rotateX(${camRotateX.toFixed(2)}deg) rotateY(${camRotateY.toFixed(2)}deg) rotateZ(${camRotateZ.toFixed(2)}deg) scale(${camScale.toFixed(4)}) translate3d(${-camX.toFixed(2)}px, ${-camY.toFixed(2)}px, 0)`,
        }}
      >
        {/* 相邻机制节点间的逻辑连线 */}
        {showConnectors && nodes.length > 1 ? (
          <svg
            width={maxWorldX * 2}
            height={maxWorldY * 2}
            viewBox={`${-maxWorldX} ${-maxWorldY} ${maxWorldX * 2} ${maxWorldY * 2}`}
            style={{
              position: "absolute",
              left: -maxWorldX,
              top: -maxWorldY,
              pointerEvents: "none",
              overflow: "visible",
            }}
          >
            {nodes.slice(0, -1).map((node, i) => {
              const next = nodes[i + 1];
              const midX = (node.x + next.x) / 2;
              const pathD = `M ${node.x} ${node.y} C ${midX} ${node.y}, ${midX} ${next.y}, ${next.x} ${next.y}`;
              return (
                <g key={`conn-${node.id}-${next.id}`}>
                  <path
                    d={pathD}
                    fill="none"
                    stroke={connectorColor}
                    strokeWidth={3}
                    strokeDasharray="10 8"
                  />
                  <circle cx={next.x} cy={next.y} r={6} fill={COLORS.accentCyan} opacity={0.45} />
                </g>
              );
            })}
          </svg>
        ) : null}

        {/* 画布节点渲染：非激活节点自动施加 opacity: 0.25 + blur(4px) */}
        {nodes.map((node, idx) => {
          const isPrevActive =
            prevPose.nodeIndex === -1 || prevPose.nodeIndex === idx;
          const isCurrActive =
            currPose.nodeIndex === -1 || currPose.nodeIndex === idx;

          const focusWeight = interpolate(
            camProgress,
            [0, 1],
            [isPrevActive ? 1 : 0, isCurrActive ? 1 : 0]
          );

          const nodeOpacity = interpolate(focusWeight, [0, 1], [0.25, 1]);
          const nodeBlur = interpolate(focusWeight, [0, 1], [4, 0]);
          const nodeWidth = node.width ?? 540;

          return (
            <div
              key={node.id}
              style={{
                position: "absolute",
                left: node.x,
                top: node.y,
                width: nodeWidth,
                height: node.height,
                transform: "translate3d(-50%, -50%, 0)",
                opacity: nodeOpacity,
                filter: nodeBlur > 0.05 ? `blur(${nodeBlur.toFixed(2)}px)` : undefined,
                zIndex: isCurrActive ? 10 : 1,
              }}
            >
              {node.content}
            </div>
          );
        })}
      </div>
    </AbsoluteFill>
  );
};
