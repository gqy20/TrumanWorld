export type WorldAssetKind = "building" | "character" | "landmark" | "prop" | "vegetation";
export type WorldAssetStatus = "planned" | "ready";

export type WorldAssetDefinition = {
  id: string;
  kind: WorldAssetKind;
  uri: `/world/${string}.glb`;
  status: WorldAssetStatus;
  fallbackPrefab: string;
  maxTriangles: number;
  variants: readonly string[];
  locationTypes?: readonly string[];
  visualPresets?: readonly string[];
  authoredSize: { width: number; depth: number };
  scaleTo: "footprint" | "plot";
};

/** Golden-slice contract. Planned entries never trigger a network request. */
export const WORLD_ASSET_REGISTRY: readonly WorldAssetDefinition[] = [
  {
    id: "cafe.corner",
    kind: "building",
    uri: "/world/buildings/cafe-corner.glb",
    status: "ready",
    fallbackPrefab: "cafe",
    maxTriangles: 18_000,
    variants: ["limewash", "brick"],
    locationTypes: ["cafe"],
    visualPresets: ["cafe"],
    authoredSize: { width: 1.5, depth: 1.4 },
    scaleTo: "footprint",
  },
  {
    id: "home.row",
    kind: "building",
    uri: "/world/buildings/home-row.glb",
    status: "ready",
    fallbackPrefab: "home",
    maxTriangles: 14_000,
    variants: ["moss", "slate", "brick"],
    locationTypes: ["home", "dorm", "apartment"],
    visualPresets: ["home", "house", "dorm", "apartment"],
    authoredSize: { width: 1.5, depth: 1.4 },
    scaleTo: "footprint",
  },
  {
    id: "office.midrise",
    kind: "building",
    uri: "/world/buildings/office-midrise.glb",
    status: "ready",
    fallbackPrefab: "office",
    maxTriangles: 18_000,
    variants: ["moss", "slate"],
    locationTypes: ["office", "tower"],
    visualPresets: ["office", "tower"],
    authoredSize: { width: 1.42, depth: 1.42 },
    scaleTo: "footprint",
  },
  {
    id: "clinic.corner",
    kind: "building",
    uri: "/world/buildings/clinic-corner.glb",
    status: "ready",
    fallbackPrefab: "hospital",
    maxTriangles: 16_000,
    variants: ["limewash", "moss"],
    locationTypes: ["hospital", "clinic"],
    visualPresets: ["hospital", "clinic"],
    authoredSize: { width: 1.47, depth: 1.47 },
    scaleTo: "footprint",
  },
  {
    id: "park.old-oak",
    kind: "vegetation",
    uri: "/world/vegetation/old-oak.glb",
    status: "ready",
    fallbackPrefab: "green",
    maxTriangles: 7_500,
    variants: ["summer"],
    locationTypes: ["park", "grove", "quad"],
    visualPresets: ["park", "grove", "quad"],
    authoredSize: { width: 1.8, depth: 1.8 },
    scaleTo: "plot",
  },
  {
    id: "civic.clock",
    kind: "landmark",
    uri: "/world/landmarks/civic-clock.glb",
    status: "ready",
    fallbackPrefab: "clock",
    maxTriangles: 8_000,
    variants: ["brick"],
    locationTypes: ["plaza"],
    authoredSize: { width: 1.78, depth: 1.78 },
    scaleTo: "footprint",
  },
  {
    id: "mall.harbor",
    kind: "building",
    uri: "/world/buildings/mall-harbor.glb",
    status: "ready",
    fallbackPrefab: "cafe",
    maxTriangles: 8_000,
    variants: ["marine"],
    locationTypes: ["shop", "mall", "store"],
    authoredSize: { width: 2.43, depth: 1.7 },
    scaleTo: "footprint",
  },
  {
    id: "home.central",
    kind: "building",
    uri: "/world/buildings/home-central.glb",
    status: "ready",
    fallbackPrefab: "home",
    maxTriangles: 8_000,
    variants: ["brick"],
    authoredSize: { width: 1.59, depth: 1.64 },
    scaleTo: "footprint",
  },
  { id: "street.furniture", kind: "prop", uri: "/world/props/street-furniture.glb", status: "planned", fallbackPrefab: "street", maxTriangles: 6_000, variants: ["bench", "lamp", "bicycle", "sign"], authoredSize: { width: 1, depth: 1 }, scaleTo: "footprint" },
  { id: "resident.base", kind: "character", uri: "/world/characters/resident-base.glb", status: "planned", fallbackPrefab: "agent", maxTriangles: 9_000, variants: ["adult-a", "adult-b", "adult-c"], authoredSize: { width: 1, depth: 1 }, scaleTo: "footprint" },
] as const;

export function getReadyWorldAsset(id: string): WorldAssetDefinition | null {
  return WORLD_ASSET_REGISTRY.find((asset) => asset.id === id && asset.status === "ready") ?? null;
}

export function resolveReadyWorldAsset(
  locationType: string,
  visualPreset?: string,
  entranceOrId?: string,
): WorldAssetDefinition | null {
  const normalizedType = locationType.toLowerCase();
  if (
    normalizedType === "home" &&
    (entranceOrId === "route:bachelor-apt:entrance" || entranceOrId === "bachelor-apt")
  ) return getReadyWorldAsset("home.central");
  const byType = WORLD_ASSET_REGISTRY.find(
    (asset) => asset.status === "ready" && asset.locationTypes?.includes(normalizedType),
  );
  if (byType) return byType;
  const normalizedPreset = visualPreset?.toLowerCase();
  return (
    WORLD_ASSET_REGISTRY.find(
      (asset) =>
        asset.status === "ready" &&
        normalizedPreset && asset.visualPresets?.includes(normalizedPreset),
    ) ?? null
  );
}
