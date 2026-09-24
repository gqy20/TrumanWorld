"use client";

import { type ThreeEvent, useFrame, useThree } from "@react-three/fiber";
import { type MutableRefObject, useEffect, useLayoutEffect, useMemo, useRef } from "react";
import * as THREE from "three";

import {
  advanceVoxelLocomotion,
  buildVoxelMotionPath,
  calculateVoxelAvoidanceOffset,
  calculateVoxelEndpointBlend,
  calculateVoxelGaitStrength,
  calculateVoxelLookAheadDistance,
  calculateVoxelStridePhase,
  findNearestVoxelPathDistance,
  resolveVoxelJunctionSpeedScales,
  resolveVoxelWalkingSpeed,
  offsetVoxelMotionSample,
  sampleVoxelMotionPath,
  sampleVoxelMotionPathAtDistance,
  type VoxelMotionPath,
} from "./agent-motion";
import type { VoxelMovementFormation, VoxelMoveTrail } from "./event-plan";
import {
  buildPixelSpriteSheet,
  PIXEL_SPRITE_WALK_FRAME_DISTANCE,
} from "./pixel-sprite";
import type { VoxelAgentPlan } from "./types";

export type AgentPoseMap = MutableRefObject<Map<string, THREE.Vector3>>;

type AgentAnimation = {
  arrivalRotationY: number;
  authoritativeDistance: number;
  distance: number;
  eventId: string;
  formation: VoxelMovementFormation;
  junctions: Array<{ distance: number; id: string }>;
  path: VoxelMotionPath;
  skipNextFrame: boolean;
  speed: number;
  walkingSpeed: number;
};

type AgentRuntime = {
  animation: AgentAnimation | null;
  avoidanceOffset: THREE.Vector3;
  avoidanceTarget: THREE.Vector3;
  avoidanceWeight: number;
  basePosition: THREE.Vector3;
  bodyBob: number;
  completedMotionId: string | null;
  position: THREE.Vector3;
  resting: boolean;
  rotationY: number;
};

type AgentSpriteAsset = {
  height: number;
  idle: THREE.DataTexture;
  phase: number;
  walk: THREE.DataTexture[];
  width: number;
};

type AgentSpriteEntry = {
  frameKey: string;
  material: THREE.SpriteMaterial;
  shadow: THREE.Mesh | null;
  sprite: THREE.Sprite | null;
};

export function AgentLayer({
  agents,
  moveTrails,
  poseMap,
  isPaused,
  prefersReducedMotion,
  onAgentClick,
}: {
  agents: VoxelAgentPlan[];
  moveTrails: VoxelMoveTrail[];
  poseMap: AgentPoseMap;
  isPaused: boolean;
  prefersReducedMotion: boolean;
  onAgentClick?: (agentId: string) => void;
}) {
  const entriesRef = useRef<Map<string, AgentSpriteEntry>>(new Map());
  const runtimesRef = useRef<Map<string, AgentRuntime>>(new Map());
  const idleClockRef = useRef(0);
  const lastIdleTickRef = useRef(0);
  const previousPausedRef = useRef(isPaused);
  const invalidate = useThree((state) => state.invalidate);
  const spriteAssets = useMemo(
    () => new Map(agents.map((agent) => [agent.id, buildAgentSpriteAsset(agent)])),
    [agents],
  );
  const shadowGeometry = useMemo(() => new THREE.CircleGeometry(0.24, 12), []);
  const shadowMaterial = useMemo(
    () =>
      new THREE.MeshBasicMaterial({
        color: 0x1c2a1a,
        depthWrite: false,
        opacity: 0.28,
        transparent: true,
      }),
    [],
  );
  const motionByAgentId = useMemo(() => {
    const motions = new Map<string, VoxelMoveTrail>();
    for (const trail of moveTrails) {
      if (trail.actorId && !motions.has(trail.actorId)) motions.set(trail.actorId, trail);
    }
    return motions;
  }, [moveTrails]);

  useLayoutEffect(() => {
    const wasPaused = previousPausedRef.current;
    previousPausedRef.current = isPaused;
    const activeAgentIds = new Set(agents.map((agent) => agent.id));
    for (const agentId of runtimesRef.current.keys()) {
      if (activeAgentIds.has(agentId)) continue;
      runtimesRef.current.delete(agentId);
      poseMap.current.delete(agentId);
    }

    for (const agent of agents) {
      const motion = motionByAgentId.get(agent.id);
      const runtime = getOrCreateRuntime(runtimesRef.current, agent);
      synchronizeAgentRuntime(
        runtime,
        agent,
        motion,
        isPaused,
        prefersReducedMotion,
        wasPaused,
      );
      publishAgentPose(poseMap, agent.id, runtime.position);
    }
    updateAgentSprites(entriesRef.current, runtimesRef.current, spriteAssets, idleClockRef.current);
    invalidate();
  }, [
    agents,
    invalidate,
    isPaused,
    motionByAgentId,
    poseMap,
    prefersReducedMotion,
    spriteAssets,
  ]);

  useEffect(
    () => () => {
      for (const agentId of runtimesRef.current.keys()) poseMap.current.delete(agentId);
    },
    [poseMap],
  );

  useEffect(
    () => () => {
      for (const asset of spriteAssets.values()) disposeAgentSpriteAsset(asset);
    },
    [spriteAssets],
  );

  useEffect(
    () => () => {
      shadowGeometry.dispose();
      shadowMaterial.dispose();
    },
    [shadowGeometry, shadowMaterial],
  );

  useFrame((_state, delta) => {
    if (isPaused) return;
    idleClockRef.current += delta;
    const { changed, needsNextFrame } = advanceAgentAnimations(
      runtimesRef.current,
      poseMap,
      delta,
    );
    updateAgentSprites(
      entriesRef.current,
      runtimesRef.current,
      spriteAssets,
      idleClockRef.current,
    );
    // 闲置呼吸是 2Hz 离散跳动（像素风两帧待机），只在档位翻转时重绘
    const idleTick = Math.floor(idleClockRef.current * 4);
    const idleTickChanged = idleTick !== lastIdleTickRef.current;
    lastIdleTickRef.current = idleTick;
    if (changed || needsNextFrame || idleTickChanged) invalidate();
  });

  const handleAgentClick = (agentId: string) => (event: ThreeEvent<MouseEvent>) => {
    event.stopPropagation();
    onAgentClick?.(agentId);
  };

  const bindEntry = (agentId: string, slot: "shadow" | "sprite") =>
    (object: THREE.Sprite | THREE.Mesh | null) => {
      const entries = entriesRef.current;
      if (!object) {
        entries.delete(agentId);
        return;
      }
      const existing = entries.get(agentId);
      const asset = spriteAssets.get(agentId);
      if (!asset) return;
      if (slot === "sprite" && object instanceof THREE.Sprite) {
        const material = existing?.material ?? new THREE.SpriteMaterial({
          alphaTest: 0.05,
          map: asset.idle,
        });
        object.material = material;
        object.center.set(0.5, 0);
        object.scale.set(asset.width, asset.height, 1);
        entries.set(agentId, {
          frameKey: existing?.frameKey ?? "idle",
          material,
          shadow: existing?.shadow ?? null,
          sprite: object,
        });
      }
      if (slot === "shadow" && object instanceof THREE.Mesh) {
        entries.set(agentId, {
          frameKey: existing?.frameKey ?? "idle",
          material: existing?.material ?? new THREE.SpriteMaterial({
            alphaTest: 0.05,
            map: asset.idle,
          }),
          shadow: object,
          sprite: existing?.sprite ?? null,
        });
      }
    };

  if (agents.length === 0) return null;
  return (
    <group>
      {agents.map((agent) => (
        <group key={agent.id}>
          <sprite
            ref={bindEntry(agent.id, "sprite")}
            frustumCulled={false}
            onClick={handleAgentClick(agent.id)}
          />
          <mesh
            ref={bindEntry(agent.id, "shadow")}
            geometry={shadowGeometry}
            material={shadowMaterial}
            rotation-x={-Math.PI / 2}
            scale={[1, 0.72, 1]}
            renderOrder={2}
          />
        </group>
      ))}
    </group>
  );
}

function buildAgentSpriteAsset(agent: VoxelAgentPlan): AgentSpriteAsset {
  const sheet = buildPixelSpriteSheet(agent.appearance);
  const makeTexture = (data: Uint8Array) => {
    const texture = new THREE.DataTexture(data, sheet.width, sheet.height);
    texture.magFilter = THREE.NearestFilter;
    texture.minFilter = THREE.NearestFilter;
    texture.colorSpace = THREE.SRGBColorSpace;
    texture.needsUpdate = true;
    return texture;
  };
  const idle = makeTexture(sheet.idle);
  const walk = sheet.walk.map((frame) => (frame === sheet.idle ? idle : makeTexture(frame)));
  const height = 0.92 * agent.appearance.heightScale;
  return {
    height,
    idle,
    phase: stablePhase(agent.id),
    walk,
    width: height * (sheet.width / sheet.height),
  };
}

function disposeAgentSpriteAsset(asset: AgentSpriteAsset): void {
  asset.idle.dispose();
  for (const texture of asset.walk) {
    if (texture !== asset.idle) texture.dispose();
  }
}

function updateAgentSprites(
  entries: Map<string, AgentSpriteEntry>,
  runtimes: Map<string, AgentRuntime>,
  assets: Map<string, AgentSpriteAsset>,
  elapsedSeconds: number,
): void {
  for (const [agentId, entry] of entries) {
    const runtime = runtimes.get(agentId);
    const asset = assets.get(agentId);
    if (!runtime || !asset || !entry.sprite) continue;
    const animation = runtime.animation;
    const frameKey = animation
      ? `walk:${Math.floor(animation.distance / PIXEL_SPRITE_WALK_FRAME_DISTANCE) % 4}`
      : "idle";
    if (frameKey !== entry.frameKey) {
      entry.frameKey = frameKey;
      entry.material.map = animation
        ? asset.walk[Math.floor(animation.distance / PIXEL_SPRITE_WALK_FRAME_DISTANCE) % 4]
        : asset.idle;
    }
    const bob = animation
      ? runtime.bodyBob
      : (Math.floor(elapsedSeconds + asset.phase) % 2) * 0.014;
    const sitOffset = runtime.resting && !animation ? -0.12 : 0;
    entry.sprite.position.set(
      runtime.position.x,
      runtime.position.y + bob + sitOffset,
      runtime.position.z,
    );
    entry.shadow?.position.set(
      runtime.position.x + 0.05,
      runtime.position.y + 0.008,
      runtime.position.z - 0.04,
    );
  }
}

function advanceAgentAnimations(
  runtimes: Map<string, AgentRuntime>,
  poseMap: AgentPoseMap,
  delta: number,
): { changed: boolean; needsNextFrame: boolean } {
  let changed = false;
  let needsNextFrame = false;
  const junctionSpeedScales = resolveVoxelJunctionSpeedScales(
    Array.from(runtimes, ([agentId, runtime]) => runtime.animation
      ? {
          agentId,
          distance: runtime.animation.distance,
          formationId: runtime.animation.formation.id,
          junctions: runtime.animation.junctions,
        }
      : null).filter((state) => state !== null),
  );
  for (const [agentId, runtime] of runtimes) {
    const animation = runtime.animation;
    if (!animation) continue;
    if (animation.skipNextFrame) {
      animation.skipNextFrame = false;
      needsNextFrame = true;
      continue;
    }
    const locomotion = advanceVoxelLocomotion(
      animation.path,
      { distance: animation.distance, speed: animation.speed },
      delta,
      {
        authoritativeDistance: animation.authoritativeDistance,
        maxSpeed: animation.walkingSpeed * (junctionSpeedScales.get(agentId) ?? 1),
      },
    );
    animation.distance = locomotion.distance;
    animation.speed = locomotion.speed;
    const sample = offsetVoxelMotionSample(
      animation.path,
      animation.distance,
      sampleVoxelMotionPathAtDistance(animation.path, animation.distance),
      animation.formation.laneOffset,
      animation.formation.longitudinalOffset,
    );
    runtime.basePosition.set(sample.position.x, sample.position.y, sample.position.z);
    const lookAheadDistance = Math.min(
      animation.path.totalLength,
      animation.distance + calculateVoxelLookAheadDistance(animation.speed),
    );
    const lookAhead = offsetVoxelMotionSample(
      animation.path,
      lookAheadDistance,
      sampleVoxelMotionPathAtDistance(animation.path, lookAheadDistance),
      animation.formation.laneOffset,
      animation.formation.longitudinalOffset,
    );
    const lookDirection = {
      x: lookAhead.position.x - sample.position.x,
      z: lookAhead.position.z - sample.position.z,
    };
    const isArriving = animation.distance >= animation.path.totalLength - Number.EPSILON;
    const targetRotationY = isArriving
      ? animation.arrivalRotationY
      : Math.atan2(
          Math.abs(lookDirection.x) + Math.abs(lookDirection.z) > Number.EPSILON
            ? lookDirection.x
            : sample.tangent.x,
          Math.abs(lookDirection.x) + Math.abs(lookDirection.z) > Number.EPSILON
            ? lookDirection.z
            : sample.tangent.z,
        );
    runtime.rotationY = dampAngle(
      runtime.rotationY,
      targetRotationY,
      isArriving ? 7 : 9,
      delta,
    );
    const gaitPhase = calculateVoxelStridePhase(animation.distance);
    const gaitStrength = calculateVoxelGaitStrength(
      animation.speed,
      animation.walkingSpeed,
    );
    runtime.bodyBob = Math.abs(Math.sin(gaitPhase)) * 0.025 * gaitStrength;
    runtime.avoidanceWeight = calculateVoxelEndpointBlend(
      animation.distance,
      animation.path.totalLength,
    );
    changed = true;
    if (!isArriving || angleDistance(runtime.rotationY, animation.arrivalRotationY) > 0.015) {
      needsNextFrame = true;
    } else {
      runtime.rotationY = animation.arrivalRotationY;
      runtime.completedMotionId = animation.eventId;
      runtime.animation = null;
      runtime.avoidanceWeight = 0;
      resetAgentGait(runtime);
    }
  }

  const neighbors = Array.from(runtimes, ([id, runtime]) => ({
    id,
    position: {
      x: runtime.basePosition.x,
      y: runtime.basePosition.y,
      z: runtime.basePosition.z,
    },
  }));
  const avoidanceDamping = 1 - Math.exp(-10 * Math.min(delta, 0.1));
  for (const [agentId, runtime] of runtimes) {
    const target = runtime.avoidanceWeight > 0
      ? calculateVoxelAvoidanceOffset(agentId, runtime.basePosition, neighbors)
      : { x: 0, y: 0, z: 0 };
    runtime.avoidanceTarget.set(
      target.x * runtime.avoidanceWeight,
      0,
      target.z * runtime.avoidanceWeight,
    );
    runtime.avoidanceOffset.lerp(runtime.avoidanceTarget, avoidanceDamping);
    if (runtime.avoidanceOffset.lengthSq() < 0.000001) runtime.avoidanceOffset.set(0, 0, 0);
    runtime.position.copy(runtime.basePosition).add(runtime.avoidanceOffset);
    publishAgentPose(poseMap, agentId, runtime.position);
    if (runtime.avoidanceOffset.lengthSq() > 0) {
      changed = true;
      needsNextFrame = true;
    }
  }
  return { changed, needsNextFrame };
}

function getOrCreateRuntime(
  runtimes: Map<string, AgentRuntime>,
  agent: VoxelAgentPlan,
): AgentRuntime {
  const existing = runtimes.get(agent.id);
  if (existing) return existing;
  const runtime: AgentRuntime = {
    animation: null,
    avoidanceOffset: new THREE.Vector3(),
    avoidanceTarget: new THREE.Vector3(),
    avoidanceWeight: 0,
    basePosition: new THREE.Vector3(
      agent.anchor.position.x,
      agent.anchor.position.y,
      agent.anchor.position.z,
    ),
    bodyBob: 0,
    completedMotionId: null,
    position: new THREE.Vector3(
      agent.anchor.position.x,
      agent.anchor.position.y,
      agent.anchor.position.z,
    ),
    resting: agent.source.status === "resting",
    rotationY: agent.rotationY,
  };
  runtimes.set(agent.id, runtime);
  return runtime;
}

function synchronizeAgentRuntime(
  runtime: AgentRuntime,
  agent: VoxelAgentPlan,
  motion: VoxelMoveTrail | undefined,
  isPaused: boolean,
  prefersReducedMotion: boolean,
  wasPaused: boolean,
): void {
  runtime.resting = agent.source.status === "resting";
  if (!motion) {
    runtime.animation = null;
    runtime.avoidanceOffset.set(0, 0, 0);
    runtime.avoidanceWeight = 0;
    runtime.completedMotionId = null;
    resetAgentGait(runtime);
    runtime.position.set(
      agent.anchor.position.x,
      agent.anchor.position.y,
      agent.anchor.position.z,
    );
    runtime.basePosition.copy(runtime.position);
    runtime.rotationY = agent.rotationY;
    return;
  }

  const path = buildVoxelMotionPath(motion.points);
  const finalPoint = path.points.at(-1);
  if (prefersReducedMotion || path.totalLength === 0 || path.points.length < 2) {
    runtime.animation = null;
    runtime.completedMotionId = motion.isActive ? null : motion.id;
    resetAgentGait(runtime);
    const progress = motion.isActive ? clampProgress(motion.initialProgress) : 1;
    setRuntimePosition(runtime, sampleVoxelMotionPath(path, progress));
    runtime.rotationY = agent.rotationY;
    return;
  }

  if (runtime.completedMotionId === motion.id) {
    resetAgentGait(runtime);
    if (finalPoint) {
      runtime.basePosition.set(finalPoint.x, finalPoint.y, finalPoint.z);
      runtime.position.copy(runtime.basePosition);
    }
    runtime.avoidanceOffset.set(0, 0, 0);
    runtime.avoidanceWeight = 0;
    runtime.rotationY = agent.rotationY;
    return;
  }

  const activeAnimation = runtime.animation;
  if (activeAnimation?.eventId === motion.id) {
    const previousProgress = activeAnimation.path.totalLength > 0
      ? activeAnimation.distance / activeAnimation.path.totalLength
      : 0;
    activeAnimation.path = path;
    activeAnimation.distance = Math.min(path.totalLength, previousProgress * path.totalLength);
    activeAnimation.arrivalRotationY = agent.rotationY;
    activeAnimation.formation = motion.formation;
    activeAnimation.junctions = motion.junctions.map((junction) => ({
      distance: findNearestVoxelPathDistance(path, junction.position),
      id: junction.id,
    }));
    activeAnimation.walkingSpeed = resolveVoxelWalkingSpeed(
      motion.formation.size > 1 ? motion.formation.id : agent.id,
      motion.speed,
    );
    const authoritativeProgress = clampProgress(motion.initialProgress);
    activeAnimation.authoritativeDistance = authoritativeProgress * path.totalLength;
    if (wasPaused && !isPaused) activeAnimation.skipNextFrame = true;
    if (isPaused) resetAgentGait(runtime);
    return;
  }

  const initialProgress = clampProgress(motion.initialProgress);
  const initialDistance = initialProgress * path.totalLength;
  setRuntimePosition(
    runtime,
    offsetVoxelMotionSample(
      path,
      initialDistance,
      sampleVoxelMotionPathAtDistance(path, initialDistance),
      motion.formation.laneOffset,
      motion.formation.longitudinalOffset,
    ),
  );
  const walkingSpeed = resolveVoxelWalkingSpeed(
    motion.formation.size > 1 ? motion.formation.id : agent.id,
    motion.speed,
  );
  runtime.animation = {
    arrivalRotationY: agent.rotationY,
    authoritativeDistance: initialDistance,
    distance: initialDistance,
    eventId: motion.id,
    formation: motion.formation,
    junctions: motion.junctions.map((junction) => ({
      distance: findNearestVoxelPathDistance(path, junction.position),
      id: junction.id,
    })),
    path,
    skipNextFrame: wasPaused && !isPaused,
    speed: initialProgress > 0 && initialProgress < 1 ? walkingSpeed * 0.72 : 0,
    walkingSpeed,
  };
}

function setRuntimePosition(
  runtime: AgentRuntime,
  sample: ReturnType<typeof sampleVoxelMotionPath>,
): void {
  runtime.basePosition.set(sample.position.x, sample.position.y, sample.position.z);
  runtime.avoidanceOffset.set(0, 0, 0);
  runtime.avoidanceWeight = 0;
  runtime.position.copy(runtime.basePosition);
}

function publishAgentPose(poseMap: AgentPoseMap, agentId: string, position: THREE.Vector3): void {
  const current = poseMap.current.get(agentId);
  if (current) current.copy(position);
  else poseMap.current.set(agentId, position.clone());
}

function resetAgentGait(runtime: AgentRuntime): void {
  runtime.bodyBob = 0;
}

function stablePhase(agentId: string): number {
  let hash = 0;
  for (const character of agentId) hash = (hash * 31 + character.charCodeAt(0)) >>> 0;
  return (hash % 628) / 100;
}

function dampAngle(current: number, target: number, smoothing: number, delta: number): number {
  const difference = Math.atan2(Math.sin(target - current), Math.cos(target - current));
  return current + difference * (1 - Math.exp(-smoothing * delta));
}

function angleDistance(current: number, target: number): number {
  return Math.abs(Math.atan2(Math.sin(target - current), Math.cos(target - current)));
}

function clampProgress(progress: number | undefined): number {
  return Math.min(1, Math.max(0, progress ?? 0));
}
