import type { SceneLocation, SceneNavigation } from "@/lib/world-scene-adapter";

import type { VoxelPlot, VoxelPoint, VoxelSize } from "./types";
import {
  VOXEL_AGENT_FORMATION_OFFSETS,
  VOXEL_CONVERSATION_OFFSETS,
  VOXEL_REST_OFFSETS,
  VOXEL_WORK_OFFSETS,
} from "./scene-scale";
import { resolveVoxelLocationSpec } from "./voxel-kit";

/**
 * 地块布局吸附到 4 单位粗网格：让地块按街区网格排布，道路在地块之间
 * 走出横平竖直的街道，而不是点到点的斜线连接。
 */
export const VOXEL_PLOT_GRID_CELL_SIZE = 4;

export function buildVoxelPlots(
  locations: SceneLocation[],
  navigation?: SceneNavigation,
): VoxelPlot[] {
  const nodes = new Map(navigation?.nodes.map((node) => [node.id, node]) ?? []);
  const occupied = new Set<string>();
  return locations
    .slice()
    .sort((left, right) => left.id.localeCompare(right.id))
    .map((location) => {
      const entranceNode = nodes.get(navigation?.locationEntrances[location.id] ?? "");
      const desired = entranceNode
        ? { x: entranceNode.x, z: entranceNode.z - 1 }
        : { x: location.x * 2, z: location.y * 2 };
      const center = resolveGridCellCenter(desired, occupied);
      occupied.add(pointKey(center));
      const spec = resolveVoxelLocationSpec(
        location.locationType,
        location.visual.visualPreset,
      );
      const entrance = { x: center.x, z: center.z + spec.size.depth / 2 + 0.2 };
      return {
        id: `plot-${location.id}`,
        locationId: location.id,
        locationType: location.locationType,
        district: spec.district,
        center,
        size: spec.size,
        footprint: spec.footprint,
        entrance,
        agentAnchors: buildAgentAnchors(center, entrance, VOXEL_AGENT_FORMATION_OFFSETS),
        activityAnchors: {
          talking: buildAgentAnchors(center, entrance, VOXEL_CONVERSATION_OFFSETS),
          working: buildAgentAnchors(center, entrance, VOXEL_WORK_OFFSETS),
          resting: buildAgentAnchors(center, entrance, VOXEL_REST_OFFSETS),
        },
        decorationAnchors: buildDecorationAnchors(center, spec.size),
        source: location,
      };
    });
}

export function findPlotForLocation(plots: VoxelPlot[], locationId: string): VoxelPlot | undefined {
  return plots.find((plotItem) => plotItem.locationId === locationId);
}

/**
 * 把期望位置吸附到最近的空闲网格单元中心。冲突时按切比雪夫距离
 * 逐圈向外螺旋查找，保证确定性。
 */
function resolveGridCellCenter(desired: VoxelPoint, occupied: Set<string>): VoxelPoint {
  // `+ 0` 把 Math.round 可能产生的 -0 规范化为 0，避免 pointKey 出现 "-0" 键
  const originCellX = Math.round(desired.x / VOXEL_PLOT_GRID_CELL_SIZE) + 0;
  const originCellZ = Math.round(desired.z / VOXEL_PLOT_GRID_CELL_SIZE) + 0;
  for (let radius = 0; radius <= occupied.size + 1; radius += 1) {
    const candidates: VoxelPoint[] = [];
    for (let cellZ = originCellZ - radius; cellZ <= originCellZ + radius; cellZ += 1) {
      for (let cellX = originCellX - radius; cellX <= originCellX + radius; cellX += 1) {
        if (Math.max(Math.abs(cellX - originCellX), Math.abs(cellZ - originCellZ)) !== radius) {
          continue;
        }
        candidates.push({
          x: cellX * VOXEL_PLOT_GRID_CELL_SIZE,
          z: cellZ * VOXEL_PLOT_GRID_CELL_SIZE,
        });
      }
    }
    const available = candidates.find((candidate) => !occupied.has(pointKey(candidate)));
    if (available) return available;
  }
  return {
    x: originCellX * VOXEL_PLOT_GRID_CELL_SIZE,
    z: originCellZ * VOXEL_PLOT_GRID_CELL_SIZE,
  };
}

function buildAgentAnchors(
  center: VoxelPoint,
  entrance: VoxelPoint,
  offsets: ReadonlyArray<VoxelPoint>,
): VoxelPoint[] {
  const deltaX = entrance.x - center.x;
  const deltaZ = entrance.z - center.z;
  const distance = Math.hypot(deltaX, deltaZ) || 1;
  const forward = { x: deltaX / distance, z: deltaZ / distance };
  const right = { x: forward.z, z: -forward.x };
  return offsets.map((offset) => ({
    x: entrance.x + right.x * offset.x + forward.x * offset.z,
    z: entrance.z + right.z * offset.x + forward.z * offset.z,
  }));
}

function buildDecorationAnchors(center: VoxelPoint, size: VoxelSize): VoxelPlot["decorationAnchors"] {
  return [
    { kind: "tree", x: center.x - size.width / 2 + 0.28, z: center.z - size.depth / 2 + 0.28 },
    { kind: "lamp", x: center.x + size.width / 2 - 0.24, z: center.z + size.depth / 2 - 0.3 },
    { kind: "flowers", x: center.x - size.width / 2 + 0.3, z: center.z + size.depth / 2 - 0.32 },
  ];
}

function pointKey(point: VoxelPoint): string {
  return `${point.x}:${point.z}`;
}
