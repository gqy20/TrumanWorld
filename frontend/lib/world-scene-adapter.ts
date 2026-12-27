import { inferAgentStatus, parseMentalState, type AgentStatus } from "@/lib/agent-utils";
import { EVENT_MOVE, EVENT_SPEECH, EVENT_TALK } from "@/lib/simulation-protocol";
import type { AgentSummary, WorldSnapshot } from "@/lib/types";
import {
  buildWorldNameMaps,
  calculateLocationHeat,
  getTimeOfDay,
  getTimeOfDayStyle,
  type TimeOfDay,
} from "@/lib/world-utils";

export type SceneLocationVisual = {
  visualPreset?: string;
  glyph?: string;
};

export type SceneAgentVisual = {
  visualPreset?: string;
  marker?: string;
};

export type SceneStagePalette = {
  backgroundColor?: string;
  headerColor?: string;
  headerAlpha?: number;
  vignetteColor?: string;
  vignetteAlpha?: number;
  labelColor?: string;
};

export type SceneLocation = {
  id: string;
  name: string;
  locationType: string;
  visual: SceneLocationVisual;
  x: number;
  y: number;
  capacity: number;
  occupantCount: number;
  heat: number;
};

export type SceneAgent = {
  id: string;
  name: string;
  occupation?: string;
  locationId: string;
  status: AgentStatus;
  slotIndex: number;
  visual?: SceneAgentVisual;
  movementId?: string;
  reaction?: { id: string; label: string };
  directorNote?: string;
  activity?: {
    label: string;
    marker: string;
    progress?: number;
  };
};

export type SceneMoveTrail = {
  id: string;
  actorId?: string;
  actorName: string;
  fromLocationId: string;
  toLocationId: string;
  recencyIndex: number;
  initialProgress?: number;
  isActive?: boolean;
  routeNodeIds?: string[];
  speed?: number;
};

export type SceneNavigation = {
  nodes: Array<{ id: string; x: number; z: number }>;
  edges: Array<{ fromNodeId: string; toNodeId: string; distance: number }>;
  locationEntrances: Record<string, string>;
};

export type SceneBubble = {
  id: string;
  conversationId?: string;
  listenerId?: string;
  tick?: number;
  text: string;
  speakerAgentId?: string;
  speakerName: string;
  locationId: string;
  recencyIndex: number;
};

export type SceneWorld = {
  directorAccess?: boolean;
  tick?: number;
  runId: string;
  isRunning: boolean;
  locations: SceneLocation[];
  agents: SceneAgent[];
  activeMovements: SceneMoveTrail[];
  moveTrails: SceneMoveTrail[];
  bubbles: SceneBubble[];
  navigation?: SceneNavigation;
  ambience: {
    label: string;
    overlayColor: string;
    isDark: boolean;
    hour?: number;
    timeOfDay?: TimeOfDay;
  };
  stage: {
    theme?: string;
    groundPreset?: string;
    palette?: SceneStagePalette;
  };
};

export function buildSceneWorld(world: WorldSnapshot, directorAccess = false): SceneWorld {
  const agents: SceneAgent[] = [];
  const { agentNameMap } = buildWorldNameMaps(world);
  const locationIds = new Set(world.locations.map((location) => location.id));
  const timeOfDay = getTimeOfDay(world.world_clock?.hour ?? 12);
  const timeStyle = getTimeOfDayStyle(timeOfDay);
  const worldAgents = resolveWorldAgents(world);
  const tick = world.run.current_tick ?? world.tick ?? 0;
  const events = world.recent_events.filter((event) =>
    (event.visibility === undefined || event.visibility === "public") &&
    event.tick_no <= tick
  );
  const current = events.filter((event) => event.tick_no === tick);
  const navigation = centerNavigation(world.navigation);
  const agentsByAnchorLocation = new Map<string, AgentSummary[]>();

  for (const agent of worldAgents) {
    const anchorLocationId = agent.movement?.from_location_id ?? agent.current_location_id;
    if (!anchorLocationId || !locationIds.has(anchorLocationId)) continue;
    const locationAgents = agentsByAnchorLocation.get(anchorLocationId) ?? [];
    locationAgents.push(agent);
    agentsByAnchorLocation.set(anchorLocationId, locationAgents);
  }

  for (const [locationId, locationAgents] of agentsByAnchorLocation) {
    locationAgents
      .sort((left, right) => left.id.localeCompare(right.id))
      .forEach((agent, index) => {
        const status = agent.movement
          ? "moving"
          : inferAgentStatus(agent.id, current);
        const agentVisualConfig = world.ui_config?.stage?.agents?.statuses?.[
          status
        ];
        agents.push({
          id: agent.id,
          name: agent.name,
          occupation: agent.occupation,
          locationId,
          status,
          slotIndex: index,
          movementId: agent.movement?.id,
          activity: describeSceneActivity(agent),
          reaction: publicReaction(agent, current),
          directorNote: directorAccess ? describeMind(agent) : undefined,
          visual: {
            visualPreset: agentVisualConfig?.visual_preset ?? undefined,
            marker: agentVisualConfig?.marker ?? undefined,
          },
        });
      });
  }

  const activeMovements = worldAgents.flatMap((agent, index) => {
    const movement = agent.movement;
    if (
      !movement ||
      !locationIds.has(movement.from_location_id) ||
      !locationIds.has(movement.to_location_id)
    ) {
      return [];
    }
    const durationTicks = Math.max(1, movement.arrival_tick - movement.started_tick);
    const currentTick = world.run.current_tick ?? movement.started_tick;
    return [
      {
        id: movement.id,
        actorId: agent.id,
        actorName: agent.name,
        fromLocationId: movement.from_location_id,
        toLocationId: movement.to_location_id,
        recencyIndex: index,
        initialProgress: Math.min(
          1,
          Math.max(0, (currentTick - movement.started_tick) / durationTicks),
        ),
        isActive: true,
        routeNodeIds: movement.route_node_ids,
        speed: movement.speed,
      },
    ];
  });
  const activeMovementIds = new Set(activeMovements.map((movement) => movement.id));

  return {
    runId: world.run.id,
    tick,
    directorAccess,
    isRunning: world.run.status === "running",
    locations: world.locations.map((location) => {
      const visualConfig = world.ui_config?.stage?.location_types?.[location.location_type];
      return {
        id: location.id,
        name: location.name,
        locationType: location.location_type,
        visual: {
          visualPreset: visualConfig?.visual_preset ?? location.location_type,
          glyph: visualConfig?.glyph ?? undefined,
        },
        x: location.x,
        y: location.y,
        capacity: location.capacity,
        occupantCount: location.occupants.length,
        heat: calculateLocationHeat(location.id, events),
      };
    }),
    agents,
    activeMovements,
    moveTrails: events
      .filter((event) => event.event_type === EVENT_MOVE)
      .slice(0, 4)
      .map((event, index) => {
        const fromLocationId = String(event.payload.from_location_id ?? "");
        const toLocationId = String(event.payload.to_location_id ?? event.location_id ?? "");
        return {
          id: String(event.payload.movement_id ?? event.id),
          actorId: event.actor_agent_id,
          actorName:
            agentNameMap[event.actor_agent_id ?? ""] ?? event.actor_name ?? event.actor_agent_id ?? "某人",
          fromLocationId,
          toLocationId,
          recencyIndex: index,
          speed: typeof event.payload.speed === "number" && event.payload.speed > 0
            ? event.payload.speed
            : undefined,
          routeNodeIds: Array.isArray(event.payload.route_node_ids)
            ? event.payload.route_node_ids.filter(
                (nodeId): nodeId is string => typeof nodeId === "string",
              )
            : undefined,
        };
      })
      .filter(
        (trail) => locationIds.has(trail.fromLocationId) && locationIds.has(trail.toLocationId)
      )
      .filter((trail) => !activeMovementIds.has(trail.id)),
    bubbles: events
      .filter((event) => event.event_type === EVENT_SPEECH || event.event_type === EVENT_TALK)
      .map((event, index) => {
        const text = typeof event.payload.message === "string" ? event.payload.message.trim() : "";
        const locationId = String(event.location_id ?? "");
        return {
          id: event.id,
          text,
          tick: event.tick_no,
          listenerId: event.target_agent_id,
          conversationId: typeof event.payload.conversation_id === "string"
            ? event.payload.conversation_id : undefined,
          speakerAgentId: event.actor_agent_id,
          speakerName:
            agentNameMap[event.actor_agent_id ?? ""] ?? event.actor_name ?? event.actor_agent_id ?? "某人",
          locationId,
          recencyIndex: index,
        };
      })
      .filter((bubble) => bubble.text.length > 0 && locationIds.has(bubble.locationId))
      .filter((bubble, i, turns) => turns.findIndex((turn) => turn.id === bubble.id) === i),
    navigation,
    ambience: {
      label: timeStyle.label,
      overlayColor: timeStyle.overlayColor,
      isDark: timeStyle.isDark,
      hour: world.world_clock?.hour ?? 12,
      timeOfDay,
    },
    stage: {
      theme: world.ui_config?.stage?.theme ?? undefined,
      groundPreset: world.ui_config?.stage?.ground_preset ?? undefined,
      palette: {
        backgroundColor: world.ui_config?.stage?.palette?.background_color ?? undefined,
        headerColor: world.ui_config?.stage?.palette?.header_color ?? undefined,
        headerAlpha: world.ui_config?.stage?.palette?.header_alpha ?? undefined,
        vignetteColor: world.ui_config?.stage?.palette?.vignette_color ?? undefined,
        vignetteAlpha: world.ui_config?.stage?.palette?.vignette_alpha ?? undefined,
        labelColor: world.ui_config?.stage?.palette?.label_color ?? undefined,
      },
    },
  };
}

function publicReaction(agent: AgentSummary, events: WorldSnapshot["recent_events"]) {
  for (const event of events) {
    if (event.event_type === "director_power_outage" && event.location_id === agent.current_location_id && event.location_id)
      return { id: event.id, label: "ϟ 停电" };
    if (event.actor_agent_id === agent.id && event.event_type.endsWith("_rejected"))
      return { id: event.id, label: "! 受阻" };
    if (event.event_type !== EVENT_SPEECH || event.target_agent_id !== agent.id) continue;
    const impact = event.payload.relationship_impact;
    if (impact && typeof impact === "object" && "applied" in impact && impact.applied === true &&
        "affinity_delta" in impact && typeof impact.affinity_delta === "number" &&
        Number.isFinite(impact.affinity_delta) && impact.affinity_delta > 0)
      return { id: event.id, label: "♥ 好感提升" };
  }
}

function describeMind(agent: AgentSummary) {
  const emotions = parseMentalState(agent.status)?.emotions;
  const labels = { joy: "喜悦", sadness: "难过", fear: "害怕", anger: "生气" };
  const strongest = emotions && (Object.keys(labels) as (keyof typeof labels)[])
    .sort((a, b) => emotions[b] - emotions[a])[0];
  const mood = strongest && emotions[strongest] > 0
    ? `${labels[strongest]} ${Math.round(emotions[strongest] * 100)}%` : "";
  return [mood, agent.current_goal].filter(Boolean).join(" · ");
}

function describeSceneActivity(agent: AgentSummary): SceneAgent["activity"] {
  const activity = agent.activity;
  if (!activity || ["completed", "interrupted", "failed", "cancelled"].includes(activity.status)) {
    return undefined;
  }
  const actionLabels: Record<string, string> = {
    drink: "喝咖啡",
    order_coffee: "点咖啡",
    sit: "入座",
  };
  const activityLabels: Record<string, string> = {
    drink_coffee: "喝咖啡",
    plaza_jog: "慢跑",
    prepare_meal: "准备餐点",
    relax_at_home: "居家休息",
    sit_in_plaza: "广场小坐",
  };
  const visualMarkers: Record<string, string> = {
    drink: "☕",
    jog: "◌",
    queue: "…",
    sit: "↘",
    talk: "💬",
    use_object: "·",
    walk: "→",
  };
  const label =
    actionLabels[activity.current_action ?? ""] ??
    activityLabels[activity.activity_type] ??
    activity.activity_type.replaceAll("_", " ");
  return {
    label: activity.status === "waiting_for_resource" ? "排队等候" :
      activity.status === "paused" ? (activity.paused_for_conversation_id ? "交谈中" : "已暂停") : label,
    marker: visualMarkers[activity.visual_state ?? ""] ?? "•",
    progress: activity.progress ?? undefined,
  };
}

function centerNavigation(navigation: WorldSnapshot["navigation"]): SceneNavigation {
  if (!navigation || navigation.nodes.length === 0) {
    return { nodes: [], edges: [], locationEntrances: {} };
  }
  const minX = Math.min(...navigation.nodes.map((node) => node.x));
  const maxX = Math.max(...navigation.nodes.map((node) => node.x));
  const minY = Math.min(...navigation.nodes.map((node) => node.y));
  const maxY = Math.max(...navigation.nodes.map((node) => node.y));
  const offsetX = (minX + maxX) / 2;
  const offsetY = (minY + maxY) / 2;
  return {
    nodes: navigation.nodes.map((node) => ({
      id: node.id,
      x: node.x - offsetX,
      z: node.y - offsetY,
    })),
    edges: navigation.edges.map((edge) => ({
      fromNodeId: edge.from_node_id,
      toNodeId: edge.to_node_id,
      distance: edge.distance,
    })),
    locationEntrances: navigation.location_entrances,
  };
}

function resolveWorldAgents(world: WorldSnapshot): AgentSummary[] {
  if (world.agents) return world.agents;
  const agents = world.locations.flatMap((location) => location.occupants);
  return agents.filter(
    (agent, index) => agents.findIndex((candidate) => candidate.id === agent.id) === index,
  );
}
