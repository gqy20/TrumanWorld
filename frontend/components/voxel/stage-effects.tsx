"use client";

import { useFrame, useThree } from "@react-three/fiber";
import { useEffect, useMemo, useRef } from "react";
import * as THREE from "three";

import { buildRadialShadowData } from "./pixel-textures";
import type { VoxelBlock, VoxelPlot } from "./types";

let contactShadowTexture: THREE.DataTexture | null = null;

function getContactShadowTexture(): THREE.DataTexture {
  if (!contactShadowTexture) {
    const radial = buildRadialShadowData();
    contactShadowTexture = new THREE.DataTexture(radial.data, radial.size, radial.size);
    contactShadowTexture.needsUpdate = true;
  }
  return contactShadowTexture;
}

type ShadowSpot = {
  depth: number;
  id: string;
  width: number;
  x: number;
  z: number;
};

const SHADOWED_DISTRICTS = new Set(["civic", "commerce", "home"]);

/**
 * 接触阴影层：建筑与行道树脚下的径向软影，让物体在正南俯视下"落地"。
 */
export function ContactShadowLayer({ plots }: { plots: VoxelPlot[] }) {
  const spots = useMemo<ShadowSpot[]>(
    () =>
      plots.flatMap((plot) => {
        const result: ShadowSpot[] = [];
        if (SHADOWED_DISTRICTS.has(plot.district)) {
          result.push({
            depth: plot.footprint.depth * 1.5,
            id: plot.id,
            width: plot.footprint.width * 1.5,
            x: plot.center.x,
            z: plot.center.z,
          });
        }
        const tree = plot.decorationAnchors.find((anchor) => anchor.kind === "tree");
        if (tree && plot.district !== "center" && plot.district !== "green") {
          result.push({
            depth: 0.72,
            id: `${plot.id}-tree`,
            width: 0.85,
            x: tree.x,
            z: tree.z,
          });
        }
        return result;
      }),
    [plots],
  );

  return (
    <group>
      {spots.map((spot) => (
        <mesh
          key={spot.id}
          position={[spot.x, 0.034, spot.z]}
          rotation-x={-Math.PI / 2}
          renderOrder={1}
          scale={[spot.width, spot.depth, 1]}
        >
          <planeGeometry args={[1, 1]} />
          <meshBasicMaterial
            color={0x14200f}
            map={getContactShadowTexture()}
            transparent
            depthWrite={false}
            toneMapped={false}
          />
        </mesh>
      ))}
    </group>
  );
}

type SeaGlint = {
  offset: number;
  speed: number;
  x: number;
  z: number;
};

/**
 * 海面波光：几条亮色横纹在水面上缓慢漂移，离散步进（约 3Hz）保持像素感。
 */
export function SeaGlintsLayer({ blocks }: { blocks: VoxelBlock[] }) {
  const sea = useMemo(
    () => blocks.find((block) => block.id.startsWith("ambient-sea")),
    [blocks],
  );
  const glintCount = 4;
  const refs = useRef<(THREE.Mesh | null)[]>([]);
  const clockRef = useRef(0);
  const stepRef = useRef(-1);
  const invalidate = useThree((state) => state.invalidate);
  const glints = useMemo<SeaGlint[]>(
    () =>
      sea
        ? Array.from({ length: glintCount }, (_, index) => ({
            offset: (index + 0.5) / glintCount,
            speed: 0.05 + (index % 3) * 0.02,
            x: 0,
            z: sea.position.z + ((index % 2) * 2 - 1) * sea.size.z * (0.12 + index * 0.05),
          }))
        : [],
    [sea],
  );

  useFrame((_state, delta) => {
    if (!sea || glints.length === 0) return;
    clockRef.current += delta;
    const step = Math.floor(clockRef.current * 3);
    if (step === stepRef.current) return;
    stepRef.current = step;
    const spanX = sea.size.x * 0.44;
    glints.forEach((glint, index) => {
      const mesh = refs.current[index];
      if (!mesh) return;
      const travel = ((step * 0.045 * (glint.speed / 0.05)) + glint.offset) % 1;
      mesh.position.set(
        sea.position.x - spanX + travel * spanX * 2,
        sea.position.y + sea.size.y / 2 + 0.006,
        glint.z,
      );
    });
    invalidate();
  });

  if (!sea) return null;
  return (
    <group>
      {glints.map((glint, index) => (
        <mesh
          key={index}
          ref={(mesh) => {
            refs.current[index] = mesh;
          }}
          position={[sea.position.x, sea.position.y + sea.size.y / 2 + 0.006, glint.z]}
          renderOrder={3}
        >
          <boxGeometry args={[0.9 + (index % 2) * 0.5, 0.012, 0.12]} />
          <meshBasicMaterial color={0xeef8f5} transparent opacity={0.7} depthWrite={false} />
        </mesh>
      ))}
    </group>
  );
}

/**
 * 夜灯暖晕：傍晚/夜晚时路灯脚下出现一圈暖色光晕。
 */
export function NightLampGlowLayer({
  plots,
  visible,
}: {
  plots: VoxelPlot[];
  visible: boolean;
}) {
  const lamps = useMemo(
    () =>
      plots.flatMap((plot) => {
        const lamp = plot.decorationAnchors.find((anchor) => anchor.kind === "lamp");
        return lamp ? [{ id: plot.id, x: lamp.x, z: lamp.z }] : [];
      }),
    [plots],
  );

  if (!visible) return null;
  return (
    <group>
      {lamps.map((lamp) => (
        <mesh
          key={lamp.id}
          position={[lamp.x, 0.036, lamp.z]}
          rotation-x={-Math.PI / 2}
          renderOrder={1}
          scale={[1.1, 1.1, 1]}
        >
          <planeGeometry args={[1, 1]} />
          <meshBasicMaterial
            color={0xf2b45b}
            map={getContactShadowTexture()}
            transparent
            depthWrite={false}
            opacity={0.5}
            toneMapped={false}
          />
        </mesh>
      ))}
    </group>
  );
}
