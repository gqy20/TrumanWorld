import type { TimeOfDay } from "@/lib/world-utils";

export const WORLD_V2_PALETTE = {
  moss: "#667C5B",
  leaf: "#7F9A68",
  brick: "#A45345",
  ember: "#D86F45",
  limewash: "#E7E7E1",
  slate: "#526B7A",
  ink: "#172033",
  paving: "#B9B4AA",
  windowAmber: "#F2B45B",
  night: "#172338",
} as const;

export type WorldLightingProfile = {
  background: string;
  fog: string;
  hemisphereSky: string;
  hemisphereGround: string;
  hemisphereIntensity: number;
  sun: string;
  sunIntensity: number;
  sunPosition: [number, number, number];
  exposure: number;
  windowEmissiveIntensity: number;
};

// 正南 3/4 俯视下，立体感主要靠光影塑造：压低半球环境光、降低太阳高度角，
// 让投影拉长投向建筑后上方，立面保持受光（参考 RimWorld / Townscaper 的定向光思路）。
const PROFILES: Record<TimeOfDay, WorldLightingProfile> = {
  dawn: {
    background: "#B8C8C4", fog: "#C7D1CC", hemisphereSky: "#C8D9D7",
    hemisphereGround: "#667C5B", hemisphereIntensity: 1.05,
    sun: "#F2B45B", sunIntensity: 2.7, sunPosition: [-8, 5, 5], exposure: 1.08,
    windowEmissiveIntensity: 0.55,
  },
  morning: {
    background: "#CCD9D2", fog: "#D7DED6", hemisphereSky: "#E4ECE8",
    hemisphereGround: "#667C5B", hemisphereIntensity: 1.16,
    sun: "#FFF0CE", sunIntensity: 3.1, sunPosition: [-6, 6.5, 7], exposure: 1.14,
    windowEmissiveIntensity: 0.16,
  },
  noon: {
    background: "#D7E1DB", fog: "#E1E6DF", hemisphereSky: "#F1F4EF",
    hemisphereGround: "#72846A", hemisphereIntensity: 1.22,
    sun: "#FFF7E6", sunIntensity: 3.2, sunPosition: [5, 9, 4], exposure: 1.1,
    windowEmissiveIntensity: 0.04,
  },
  afternoon: {
    background: "#D4D9CF", fog: "#DDDCD1", hemisphereSky: "#ECE8DD",
    hemisphereGround: "#756F58", hemisphereIntensity: 1.1,
    sun: "#FFD49A", sunIntensity: 3.0, sunPosition: [8, 6, -5], exposure: 1.08,
    windowEmissiveIntensity: 0.1,
  },
  evening: {
    background: "#8B9191", fog: "#969A95", hemisphereSky: "#A3A5A4",
    hemisphereGround: "#4D584D", hemisphereIntensity: 0.92,
    sun: "#F19A69", sunIntensity: 2.5, sunPosition: [9, 4, -6], exposure: 0.98,
    windowEmissiveIntensity: 0.75,
  },
  night: {
    background: WORLD_V2_PALETTE.night, fog: "#26353D", hemisphereSky: "#526B7A",
    hemisphereGround: "#172033", hemisphereIntensity: 0.62,
    sun: "#B9CEE6", sunIntensity: 1.35, sunPosition: [-5, 7, -3], exposure: 0.78,
    windowEmissiveIntensity: 1.2,
  },
};

export function resolveWorldLightingProfile(timeOfDay?: TimeOfDay): WorldLightingProfile {
  return PROFILES[timeOfDay ?? "noon"];
}
