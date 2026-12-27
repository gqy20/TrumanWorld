import type { EventType } from "@/lib/simulation-protocol";

export type RunSummary = {
  id: string;
  name: string;
  status: string;
  scenario_type?: string;
  current_tick?: number;
  tick_minutes?: number;
  was_running_before_restart?: boolean;
  agent_count?: number;
  location_count?: number;
  event_count?: number;
  started_at?: string | null; // ISO8601 UTC, 最近一次启动时间
  elapsed_seconds?: number;   // 已累计运行秒数（暂停期间停止累加）
  created_at?: string | null; // ISO8601 UTC, 创建时间
};

export type CreateRunResponse = {
  id: string;
  name: string;
  status: string;
  scenario_type?: string;
};

export type ScenarioSummary = {
  id: string;
  name: string;
  version: number;
};

export type TickResponse = {
  run_id: string;
  tick_no: number;
  accepted_count: number;
  rejected_count: number;
};

export type TimelineEvent = {
  id: string;
  tick_no: number;
  event_type: EventType;
  importance?: number;
  payload: Record<string, unknown>;
  world_time?: string;  // HH:MM
  world_date?: string;  // YYYY-MM-DD
};

export type TimelineRunInfo = {
  current_tick: number;
  tick_minutes: number;
  world_start_iso: string;
  current_world_time_iso: string;
};

export type TimelineResponse = {
  run_id: string;
  events: TimelineEvent[];
  total: number;
  filtered: number;
  run_info?: TimelineRunInfo;
};

export type TimelineFilter = {
  tick_from?: number;
  tick_to?: number;
  world_datetime_from?: string;
  world_datetime_to?: string;
  event_type?: string;
  agent_id?: string;
  limit?: number;
  offset?: number;
  order_desc?: boolean;
};

export type WorldClock = {
  iso: string;
  date: string;
  time: string;
  year: number;
  month: number;
  day: number;
  hour: number;
  minute: number;
  weekday: number;
  weekday_name: string;
  weekday_name_cn: string;
  is_weekend: boolean;
  time_period: string;
  time_period_cn: string;
};

export type AgentMovement = {
  id: string;
  state: "in_transit" | "paused";
  from_location_id: string;
  to_location_id: string;
  started_tick: number;
  arrival_tick: number;
  route_node_ids?: string[];
  distance?: number;
  speed?: number;
  speed_mps?: number;
  started_at_world_time?: string | null;
  expected_arrival_world_time?: string | null;
  duration_seconds?: number | null;
  progress?: number | null;
  activity_id?: string | null;
  paused_at_world_time?: string | null;
  paused_progress?: number | null;
  paused_for_encounter_id?: string | null;
  paused_for_conversation_id?: string | null;
};

export type WorldMapTopology = {
  version: number;
  nodes: Array<{ id: string; x: number; y: number }>;
  edges: Array<{ from_node_id: string; to_node_id: string; distance: number }>;
  location_entrances: Record<string, string>;
};

export type AgentSummary = {
  id: string;
  name: string;
  occupation?: string;
  current_goal?: string;
  current_location_id?: string | null;
  movement?: AgentMovement | null;
  activity?: AgentActivity | null;
  status?: Record<string, unknown>;
  profile?: Record<string, unknown>;
  config_id?: string; // agent 配置 ID，用于加载自定义 logo
  visual_asset_id?: string | null;
  position_meters?: [number, number, number] | null;
  facing_radians?: number;
  zone_id?: string | null;
};

export type AgentActivity = {
  id: string;
  activity_type: string;
  status: string;
  current_action?: string | null;
  visual_state?: string | null;
  progress?: number | null;
  elapsed_seconds?: number;
  current_step_id?: string | null;
  zone_id?: string | null;
  queue_position?: number | null;
  claimed_resource_ids?: string[];
  paused_at_world_time?: string | null;
  pause_reason?: string | null;
  paused_for_encounter_id?: string | null;
  paused_for_conversation_id?: string | null;
  resume_status?: string | null;
  paused_position_meters?: [number, number, number] | null;
};

export type WorldEvent = {
  id: string;
  visibility?: string;
  tick_no: number;
  event_type: EventType;
  importance?: number;
  location_id?: string;
  actor_agent_id?: string;
  target_agent_id?: string;
  actor_name?: string;
  target_name?: string;
  location_name?: string;
  payload: Record<string, unknown>;
};

export type WorldLocation = {
  id: string;
  name: string;
  location_type: string;
  x: number;
  y: number;
  capacity: number;
  occupants: AgentSummary[];
};

export type WorldStageLocationVisual = {
  visual_preset?: string | null;
  glyph?: string | null;
};

export type WorldStagePalette = {
  background_color?: string | null;
  header_color?: string | null;
  header_alpha?: number | null;
  vignette_color?: string | null;
  vignette_alpha?: number | null;
  label_color?: string | null;
};

export type WorldStageAgentStatusVisual = {
  visual_preset?: string | null;
  marker?: string | null;
};

export type WorldUiConfig = {
  stage?: {
    renderer?: string | null;
    theme?: string | null;
    ground_preset?: string | null;
    palette?: WorldStagePalette;
    agents?: {
      statuses?: Record<string, WorldStageAgentStatusVisual>;
    };
    location_types?: Record<string, WorldStageLocationVisual>;
  };
};

export type TownSociety = {
  projects?: Array<{
    id: string;
    name: string;
    location_id: string;
    proposer_id: string;
    worker_id: string;
    status: string;
    reason: string;
    rights: string;
    site?: number;
    complaints?: number;
    moves?: number;
    decision?: string;
    source?: string;
    x: number;
    y: number;
    width: number;
    depth: number;
    clearance: number;
    cost: number;
    paid: number;
    labor: number;
    users: string[];
    visits: number;
    seats: number;
    changed: number;
    until: number;
    support: number;
    oppose: number;
    abstain: number;
    positions: Array<{ id: string; stance: string; reason: string }>;
  }> | null;
  residents?: Array<{
    tier?: "core" | "ordinary";
    id: string;
    cash: number;
    income: number;
    spent: number;
    arrears: number;
  }>;
  businesses?: Array<{
    id: string;
    name: string;
    location_id: string;
    balance: number;
    price: number;
    stock: number;
    sales: number;
    visitors?: number;
    served?: number;
    lost?: number;
    wait_minutes?: number;
    outdoor_sales?: number;
    meal_sales?: number;
    costs: number;
    wages: number;
    arrears: number;
    closing_hour: number;
  }>;
  issues?: Array<{
    id: string;
    title: string;
    proposer_id: string;
    status: string;
    support: number;
    oppose: number;
    abstain: number;
    deadline: number;
    result: string;
    positions: Array<{ id: string; stance: string; reason: string }>;
  }>;
  contracts?: Array<{
    id: string;
    kind: string;
    from_id: string;
    to_id: string;
    amount: number;
    due: number;
    status: string;
    compensation: number;
  }>;
  organizations?: Array<{
    id: string;
    name: string;
    goal: string;
    balance: number;
    members: Array<{ id: string; role: string }>;
  }>;
};

export type WorldSnapshot = {
  run: RunSummary;
  town_society?: TownSociety | null;
  world_clock?: WorldClock;
  subject_agent_id?: string | null;
  agents?: AgentSummary[];
  locations: WorldLocation[];
  navigation?: WorldMapTopology;
  recent_events: WorldEvent[];
  tick?: number;
  world_time?: string;
  run_status?: string;
  simulation_speed?: number;
  scenario_id?: string | null;
  map_id?: string | null;
  map_content_hash?: string | null;
  object_states?: Array<Record<string, unknown>>;
  conversations?: Array<Record<string, unknown>>;
  director_stats?: {
    total: number;
    executed: number; // 已消费数量，沿用后端字段名兼容现有接口
    execution_rate: number; // 消费率，沿用后端字段名兼容现有接口
  };
  daily_stats?: {
    talk_count: number;
    move_count: number;
    rejection_count: number;
    total_input_tokens: number;
    total_output_tokens: number;
    total_reasoning_tokens: number;
    total_cache_read_tokens: number;
    total_cache_creation_tokens: number;
    total_cost_usd: number;
    llm_provider?: string | null;
    llm_model?: string | null;
  };
  health_metrics_config?: {
    continuity_penalty_factor: number;
    continuity_warning_threshold: number;
    continuity_trend_down_threshold: number;
    continuity_trend_stable_threshold: number;
    social_baseline_talks_per_person_per_day: number;
    social_trend_up_threshold: number;
    social_trend_stable_threshold: number;
    // Location heat display
    heat_normalization_baseline: number;
    heat_threshold_very_active: number;
    heat_threshold_active: number;
    heat_threshold_mild: number;
    heat_glow_threshold: number;
    // UI config
    ui_location_detail_max_events: number;
    ui_intelligence_stream_max_events: number;
    ui_intelligence_stream_poll_interval: number;
    ui_director_panel_max_memories: number;
  };
  ui_config?: WorldUiConfig;
};

export type WorldPulse = {
  run: RunSummary;
  world_clock?: WorldClock;
  daily_stats?: WorldSnapshot["daily_stats"];
};

export type DemoAccessStatus = {
  write_protected: boolean;
  admin_authorized: boolean;
};

export type DirectorMemory = {
  id: string;
  tick_no: number;
  scene_goal: string;
  priority: string;
  urgency: string;
  message_hint?: string | null;
  target_agent_id?: string | null;
  target_agent_name?: string | null;
  target_agent_ids: string[];
  target_agent_names: string[];
  location_hint?: string | null;
  location_name?: string | null;
  reason?: string | null;
  was_executed: boolean; // 是否已被某个 tick 消费
  delivery_status: "queued" | "consumed" | "expired" | "active" | "evaluating"
    | "succeeded" | "failed" | "cancelled";
  effectiveness_score?: number | null;
  trigger_subject_alert_score: number;
  trigger_continuity_risk: string;
  cooldown_ticks: number;
  cooldown_until_tick?: number | null;
  created_at: string;
};

export type DirectorObservation = {
  run_id: string;
  current_tick: number;
  subject_agent_id?: string | null;
  subject_alert_tracking_enabled: boolean;
  subject_alert_score?: number | null;
  suspicion_level: string;
  continuity_risk: string;
  focus_agent_ids: string[];
  notes: string[];
};

export type DirectorGovernanceRecord = {
  id: string;
  tick_no: number;
  source_event_id?: string | null;
  agent_id: string;
  agent_name?: string | null;
  location_id?: string | null;
  location_name?: string | null;
  action_type: string;
  decision: string;
  reason?: string | null;
  observed: boolean;
  observation_score: number;
  intervention_score: number;
  metadata: Record<string, unknown>;
};

export type SystemMetrics = {
  processResidentMemoryBytes: number;
  processVirtualMemoryBytes: number;
  processCpuSecondsTotal: number;
  processOpenFileDescriptors?: number | null;
  activeRuns: number;
  tickTotal: {
    inlineSuccess: number;
    inlineError: number;
    isolatedSuccess: number;
    isolatedError: number;
  };
  llmCallTotal: number;
  llmCostUsdTotal: number;
  llmTokensTotal: {
    input: number;
    output: number;
    cacheRead: number;
    cacheCreation: number;
  };
  scrapedAt: number;
};

export type SystemOverviewComponent = {
  status: "available" | "unavailable";
  rssBytes: number;
  uniqueBytes?: number | null;
  vmsBytes: number;
  cpuSeconds: number;
  cpuPercent: number;
  processCount: number;
};

export type SystemOverview = {
  collectedAt: number;
  components: {
    backend: SystemOverviewComponent;
    frontend: SystemOverviewComponent;
    postgres: SystemOverviewComponent;
    total: SystemOverviewComponent;
  };
};

export type AgentRecentEvent = {
  id: string;
  tick_no: number;
  event_type: EventType;
  actor_agent_id?: string;
  actor_name?: string;
  target_agent_id?: string;
  target_name?: string;
  location_id?: string;
  location_name?: string;
  payload: Record<string, unknown>;
};

export type AgentMemory = {
  id: string;
  memory_type: string;
  memory_category: string;
  summary?: string;
  content: string;
  importance?: number;
  event_importance?: number;
  self_relevance?: number;
  emotional_valence?: number | null;
  streak_count?: number;
  related_agent_id?: string;
  related_agent_name?: string;
  created_at?: string;
};

export type AgentRelationship = {
  other_agent_id: string;
  other_agent_name?: string;
  familiarity: number;
  trust: number;
  affinity: number;
  relation_type: string;
};

export type WorldRulesSummary = {
  available_actions: string[];
  policy_notices: string[];
  blocked_constraints: string[];
  current_risks: string[];
  recent_rule_feedback: string[];
};

export type AgentDetails = {
  run_id: string;
  agent_id: string;
  name: string;
  occupation?: string;
  current_goal?: string;
  status?: Record<string, unknown>;
  config_id?: string; // agent 配置 ID，用于加载自定义 logo
  personality?: Record<string, unknown>;
  profile?: Record<string, unknown>;
  world_rules_summary?: WorldRulesSummary;
  recent_events: AgentRecentEvent[];
  memories: AgentMemory[];
  relationships: AgentRelationship[];
};

export type AgentDetailFilter = {
  event_type?: string;
  event_query?: string;
  include_routine_events?: boolean;
  event_limit?: number;
  memory_type?: string;
  memory_category?: string;
  memory_query?: string;
  min_memory_importance?: number;
  related_agent_id?: string;
  memory_limit?: number;
};
