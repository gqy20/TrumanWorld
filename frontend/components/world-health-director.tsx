"use client";

import { useEffect, useMemo, useState } from "react";
import { createPortal } from "react-dom";
import { AnimatePresence, motion } from "framer-motion";

import { DirectorEventForm } from "@/components/director-event-form";
import { ErrorState } from "@/components/error-state";
import { LoadingState } from "@/components/loading-state";
import { Modal, WorkspaceModalShell } from "@/components/modal";
import { ScrollArea } from "@/components/scroll-area";
import { getWorldAgents } from "@/lib/world-utils";
import {
  getDirectorGovernanceRecordsResult,
  getDirectorMemoriesResult,
  getDirectorObservationResult,
} from "@/lib/api";
import type {
  DirectorGovernanceRecord,
  DirectorMemory,
  DirectorObservation,
  WorldSnapshot,
  AgentSummary,
} from "@/lib/types";

interface DirectorStatsProps {
  stats: {
    total: number;
    executed: number;
    executionRate: number;
  };
  onClick?: () => void;
}

interface DirectorInterventionModalProps {
  world?: WorldSnapshot;
  isOpen: boolean;
  onClose: () => void;
  stats: {
    total: number;
    executed: number;
    executionRate: number;
  };
  runId: string;
  onInjected: () => void;
  maxMemories?: number;
  locations?: Array<{ id: string; name: string; location_type: string }>;
  agentNameMap?: Record<string, string>;
}

type DirectorFilter = "all" | "queued" | "consumed" | "expired";
type DirectorView = "memories" | "governance";
type GovernanceFilter = "all" | "record_only" | "warn" | "block";

export function DirectorStats({ stats, onClick }: DirectorStatsProps) {
  const hasIssue = stats.executionRate < 50 && stats.total > 0;
  const queuedCount = stats.total - stats.executed;

  return (
    <button
      type="button"
      onClick={onClick}
      className="w-full rounded-xl bg-slate-50 p-3 text-left transition hover:bg-slate-100"
    >
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <span className="text-[13px] font-medium text-slate-700">🎬 导演干预</span>
        <span className="flex items-baseline gap-1 text-[11px] text-slate-500">
          <span className="text-[13px] font-semibold text-slate-800">{stats.total}</span>
          计划
        </span>
        <span className="flex items-baseline gap-1 text-[11px] text-slate-500">
          <span className="text-[13px] font-semibold text-emerald-600">{stats.executed}</span>
          已消费
        </span>
        <span className="flex items-baseline gap-1 text-[11px] text-slate-500">
          <span className={`text-[13px] font-semibold ${hasIssue ? "text-amber-600" : "text-slate-600"}`}>
            {queuedCount}
          </span>
          待消费
        </span>
        <span className="ml-auto flex items-center gap-2">
          <span className={`text-[11px] font-medium ${hasIssue ? "text-amber-600" : "text-slate-500"}`}>
            {stats.executionRate}% 消费率
          </span>
          <svg
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="2"
            className="h-4 w-4 text-slate-400"
          >
            <path d="M9 5l7 7-7 7" />
          </svg>
        </span>
      </div>

      {hasIssue && (
        <div className="mt-2 flex items-start gap-1.5 text-xs text-amber-600">
          <span>⚠️</span>
          <span>干预消费率较低，说明较多注入尚未被 tick 消费</span>
        </div>
      )}
    </button>
  );
}

export function DirectorInterventionModal({
  world,
  isOpen,
  onClose,
  stats,
  runId,
  onInjected,
  maxMemories,
  locations = [],
  agentNameMap = {},
}: DirectorInterventionModalProps) {
  const agents = world ? getWorldAgents(world) : [];
  const tick = world?.tick ?? world?.run.current_tick;
  const [revision, setRevision] = useState(0);
  const latestEvents = world?.recent_events.filter(({event_type}) =>
    ["director_shutdown", "director_power_outage", "director_activity"].includes(event_type)
  ).sort((a, b) => b.tick_no - a.tick_no).slice(0, 3);
  const [selectedView, setSelectedView] = useState<DirectorView>("memories");
  const [selectedFilter, setSelectedFilter] = useState<DirectorFilter>("all");
  const [selectedGovernanceFilter, setSelectedGovernanceFilter] =
    useState<GovernanceFilter>("all");
  const [memories, setMemories] = useState<DirectorMemory[]>([]);
  const [governanceRecords, setGovernanceRecords] = useState<DirectorGovernanceRecord[]>([]);
  const [observation, setObservation] = useState<DirectorObservation | null>(null);
  const [isLoadingObservation, setIsLoadingObservation] = useState(false);
  const [observationError, setObservationError] = useState<string | null>(null);
  const [isLoadingMemories, setIsLoadingMemories] = useState(false);
  const [memoryError, setMemoryError] = useState<string | null>(null);
  const [isLoadingGovernance, setIsLoadingGovernance] = useState(false);
  const [governanceError, setGovernanceError] = useState<string | null>(null);
  const queuedCount = memories.filter((memory) => memory.delivery_status === "queued").length;
  const consumedCount = memories.filter((memory) => memory.was_executed).length;
  const expiredCount = memories.filter((memory) => memory.delivery_status === "expired").length;
  const recordOnlyCount = governanceRecords.filter((record) => record.decision === "record_only").length;
  const warnCount = governanceRecords.filter((record) => record.decision === "warn").length;
  const blockCount = governanceRecords.filter((record) => record.decision === "block").length;
  const hasIssue = stats.executionRate < 50 && stats.total > 0;

  useEffect(() => {
    if (!isOpen) return;

    let cancelled = false;

    async function loadMemories() {
      setIsLoadingMemories(true);
      setMemoryError(null);
      const result = await getDirectorMemoriesResult(runId, maxMemories ?? 100);
      if (cancelled) return;
      if (result.data) {
        setMemories(result.data.memories);
      } else {
        setMemories([]);
        setMemoryError(result.error === "network_error" ? "后端不可达" : "明细加载失败");
      }
      setIsLoadingMemories(false);
    }

    void loadMemories();
    return () => { cancelled = true; };
  }, [isOpen, runId, maxMemories, tick, revision]);

  useEffect(() => {
    if (!isOpen) return;
    let cancelled = false;
    async function loadGovernanceRecords() {
      setIsLoadingGovernance(true);
      setGovernanceError(null);
      const result = await getDirectorGovernanceRecordsResult(runId, {
        limit: maxMemories ?? 100,
      });
      if (cancelled) return;
      if (result.data) {
        setGovernanceRecords(result.data.records);
      } else {
        setGovernanceRecords([]);
        setGovernanceError(result.error === "network_error" ? "后端不可达" : "治理记录加载失败");
      }
      setIsLoadingGovernance(false);
    }

    async function loadObservation() {
      setIsLoadingObservation(true);
      setObservationError(null);
      const result = await getDirectorObservationResult(runId);
      if (cancelled) return;
      if (result.data) {
        setObservation(result.data);
      } else {
        setObservation(null);
        setObservationError(result.error === "network_error" ? "后端不可达" : "观察结果加载失败");
      }
      setIsLoadingObservation(false);
    }

    void loadGovernanceRecords();
    void loadObservation();

    return () => {
      cancelled = true;
    };
  }, [isOpen, runId, maxMemories, revision]);

  const filteredMemories = useMemo(() => {
    if (selectedFilter === "queued") {
      return memories.filter((memory) => memory.delivery_status === "queued");
    }
    if (selectedFilter === "consumed") {
      return memories.filter((memory) => memory.was_executed);
    }
    if (selectedFilter === "expired") {
      return memories.filter((memory) => memory.delivery_status === "expired");
    }
    return memories;
  }, [memories, selectedFilter]);

  const filteredGovernanceRecords = useMemo(() => {
    if (selectedGovernanceFilter === "all") {
      return governanceRecords;
    }
    return governanceRecords.filter((record) => record.decision === selectedGovernanceFilter);
  }, [governanceRecords, selectedGovernanceFilter]);

  const handleInjected = () => {
    onInjected();
    setSelectedView("memories");
    setSelectedFilter("all");
    setRevision(value => value + 1);
  };

  const modal = (
    <AnimatePresence>
      {isOpen && (
        <Modal
          isOpen={isOpen}
          onClose={onClose}
          variant="workspace"
          title="🎬 导演干预控制台"
          subtitle="管理导演注入，并观察其待消费、已消费与过期状态"
        >
          <WorkspaceModalShell
            sidebar={
              <ScrollArea className="min-h-0 overflow-auto">
                <div className="border-b border-slate-100 p-4">
                  <DirectorEventForm
                    runId={runId}
                    onInjected={handleInjected}
                    compact
                    locations={locations}
                    participants={agents.filter(agent => agent.id !== world?.subject_agent_id)}
                  />
                </div>

                <div className="p-4">
                  <div className="mb-2 text-xs font-medium uppercase tracking-wider text-slate-400">
                    运营视图
                  </div>
                  <div className="space-y-1">
                    <NavItem
                      icon="🎬"
                      label="干预明细"
                      count={memories.length}
                      active={selectedView === "memories"}
                      onClick={() => setSelectedView("memories")}
                    />
                    <NavItem
                      icon="🛂"
                      label="治理记录"
                      count={governanceRecords.length}
                      active={selectedView === "governance"}
                      onClick={() => setSelectedView("governance")}
                      tone="amber"
                    />
                  </div>

                  <div className="mt-4 mb-2 text-xs font-medium uppercase tracking-wider text-slate-400">
                    {selectedView === "memories" ? "干预筛选" : "治理筛选"}
                  </div>
                  <div className="space-y-1">
                    {selectedView === "memories" ? (
                      <>
                        <NavItem
                          icon="📋"
                          label="全部"
                          count={memories.length}
                          active={selectedFilter === "all"}
                          onClick={() => setSelectedFilter("all")}
                        />
                        <NavItem
                          icon="✅"
                          label="已消费"
                          count={consumedCount}
                          active={selectedFilter === "consumed"}
                          onClick={() => setSelectedFilter("consumed")}
                          tone="emerald"
                        />
                        <NavItem
                          icon="⏳"
                          label="待消费"
                          count={queuedCount}
                          active={selectedFilter === "queued"}
                          onClick={() => setSelectedFilter("queued")}
                          tone={hasIssue ? "amber" : "slate"}
                        />
                        <NavItem
                          icon="⌛"
                          label="已过期"
                          count={expiredCount}
                          active={selectedFilter === "expired"}
                          onClick={() => setSelectedFilter("expired")}
                          tone="slate"
                        />
                      </>
                    ) : (
                      <>
                        <NavItem
                          icon="📋"
                          label="全部"
                          count={governanceRecords.length}
                          active={selectedGovernanceFilter === "all"}
                          onClick={() => setSelectedGovernanceFilter("all")}
                        />
                        <NavItem
                          icon="📝"
                          label="仅记录"
                          count={recordOnlyCount}
                          active={selectedGovernanceFilter === "record_only"}
                          onClick={() => setSelectedGovernanceFilter("record_only")}
                        />
                        <NavItem
                          icon="⚠️"
                          label="警告"
                          count={warnCount}
                          active={selectedGovernanceFilter === "warn"}
                          onClick={() => setSelectedGovernanceFilter("warn")}
                          tone="amber"
                        />
                        <NavItem
                          icon="⛔"
                          label="阻断"
                          count={blockCount}
                          active={selectedGovernanceFilter === "block"}
                          onClick={() => setSelectedGovernanceFilter("block")}
                          tone="amber"
                        />
                      </>
                    )}
                  </div>
                </div>

                <div className="border-t border-slate-100 p-4">
                  <div className="rounded-2xl bg-white p-4 shadow-xs">
                    <div className="flex items-center justify-between text-sm">
                      <span className="text-slate-500">消费率</span>
                      <span className={`font-bold ${hasIssue ? "text-amber-600" : "text-emerald-600"}`}>
                        {stats.executionRate}%
                      </span>
                    </div>
                    <div className="mt-2.5 h-2 overflow-hidden rounded-full bg-slate-100">
                      <motion.div
                        initial={false}
                        animate={{ width: `${stats.executionRate}%` }}
                        transition={{ duration: 0.2, ease: "easeOut" }}
                        className={`h-full rounded-full ${hasIssue ? "bg-amber-500" : "bg-emerald-500"}`}
                      />
                    </div>
                    {hasIssue && <p className="mt-2.5 text-xs text-amber-600">⚠️ 消费率较低</p>}
                  </div>
                </div>
              </ScrollArea>
            }
          >
            <div className="mb-4">
              <DirectorObservationCard
                observation={observation}
                isLoading={isLoadingObservation}
                error={observationError}
                agentNameMap={agentNameMap}
                onRetry={() => {
                  void (async () => {
                    setIsLoadingObservation(true);
                    setObservationError(null);
                    const result = await getDirectorObservationResult(runId);
                    if (result.data) {
                      setObservation(result.data);
                    } else {
                      setObservation(null);
                      setObservationError(
                        result.error === "network_error" ? "后端不可达" : "观察结果加载失败"
                      );
                    }
                    setIsLoadingObservation(false);
                  })();
                }}
              />
            </div>

            {latestEvents?.length ? (
              <section className="mb-4 space-y-1 rounded-xl bg-slate-50 p-3 text-sm text-slate-600">
                <h3 className="font-medium text-slate-800">最近的世界事件</h3>
                {latestEvents.map(event => (
                  <p key={event.id}>时间步 {event.tick_no} · {event.location_name} · {
                    event.event_type === "director_shutdown" ? "地点关闭" :
                    event.event_type === "director_power_outage" ? "停电" : "活动"
                  } {typeof event.payload.message === "string" && event.payload.message}</p>
                ))}
              </section>
            ) : null}
            <div className="mb-4 flex items-center gap-2">
              <span className="text-lg font-semibold text-ink">
                {selectedView === "memories" && selectedFilter === "all" && "全部干预"}
                {selectedView === "memories" && selectedFilter === "consumed" && "已消费"}
                {selectedView === "memories" && selectedFilter === "queued" && "待消费"}
                {selectedView === "memories" && selectedFilter === "expired" && "已过期"}
                {selectedView === "governance" && selectedGovernanceFilter === "all" && "全部治理记录"}
                {selectedView === "governance" &&
                  selectedGovernanceFilter === "record_only" &&
                  "仅记录"}
                {selectedView === "governance" && selectedGovernanceFilter === "warn" && "警告记录"}
                {selectedView === "governance" && selectedGovernanceFilter === "block" && "阻断记录"}
              </span>
              <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-sm font-medium text-slate-600">
                {selectedView === "memories"
                  ? filteredMemories.length
                  : filteredGovernanceRecords.length}
              </span>
            </div>

            <div className="space-y-3">
              {selectedView === "memories" ? (
                isLoadingMemories && memories.length === 0 ? (
                  <LoadingState message="正在加载导演明细..." size="sm" />
                ) : memoryError ? (
                  <ErrorState
                    message={memoryError}
                    onRetry={() => setRevision(value => value + 1)}
                    size="sm"
                  />
                ) : filteredMemories.length === 0 ? (
                  <div className="rounded-2xl border border-slate-100 bg-slate-50 px-4 py-8 text-center text-sm text-slate-500">
                    暂无{selectedFilter === "all" ? "" : "此类"}干预记录
                  </div>
                ) : (
                  filteredMemories.map((memory) => <DirectorMemoryCard key={memory.id} memory={memory} agents={agents} />)
                )
              ) : isLoadingGovernance ? (
                <LoadingState message="正在加载治理记录..." size="sm" />
              ) : governanceError ? (
                <ErrorState
                  message={governanceError}
                  onRetry={() => {
                    void (async () => {
                      setIsLoadingGovernance(true);
                      setGovernanceError(null);
                      const result = await getDirectorGovernanceRecordsResult(runId, {
                        limit: maxMemories ?? 100,
                      });
                      if (result.data) {
                        setGovernanceRecords(result.data.records);
                      } else {
                        setGovernanceError(
                          result.error === "network_error" ? "后端不可达" : "治理记录加载失败"
                        );
                      }
                      setIsLoadingGovernance(false);
                    })();
                  }}
                  size="sm"
                />
              ) : filteredGovernanceRecords.length === 0 ? (
                <div className="rounded-2xl border border-slate-100 bg-slate-50 px-4 py-8 text-center text-sm text-slate-500">
                  暂无{selectedGovernanceFilter === "all" ? "" : "此类"}治理记录
                </div>
              ) : (
                filteredGovernanceRecords.map((record) => (
                  <GovernanceRecordCard key={record.id} record={record} />
                ))
              )}
            </div>
          </WorkspaceModalShell>
        </Modal>
      )}
    </AnimatePresence>
  );

  if (typeof document === "undefined") return null;
  return createPortal(modal, document.body);
}

function NavItem({
  icon,
  label,
  count,
  active,
  onClick,
  tone = "slate",
}: {
  icon: string;
  label: string;
  count: number;
  active: boolean;
  onClick: () => void;
  tone?: "slate" | "emerald" | "amber";
}) {
  const toneClasses = {
    slate: {
      active: "bg-slate-100 text-slate-900",
      inactive: "text-slate-600 hover:bg-slate-50 hover:text-slate-900",
    },
    emerald: {
      active: "bg-emerald-50 text-emerald-700",
      inactive: "text-slate-600 hover:bg-emerald-50/50 hover:text-emerald-700",
    },
    amber: {
      active: "bg-amber-50 text-amber-700",
      inactive: "text-slate-600 hover:bg-amber-50/50 hover:text-amber-700",
    },
  };

  return (
    <button
      type="button"
      onClick={onClick}
      className={`flex w-full items-center justify-between rounded-xl px-3 py-2.5 text-[13px] transition ${
        active ? toneClasses[tone].active : toneClasses[tone].inactive
      }`}
    >
      <div className="flex items-center gap-2.5">
        <span className="text-[15px]">{icon}</span>
        <span className="font-medium">{label}</span>
      </div>
      <span
        className={`rounded-md px-2 py-0.5 text-xs font-semibold ${
          active
            ? tone === "emerald"
              ? "bg-emerald-100 text-emerald-800"
              : tone === "amber"
                ? "bg-amber-100 text-amber-800"
                : "bg-white text-slate-700 shadow-xs"
            : "bg-slate-100 text-slate-600"
        }`}
      >
        {count}
      </span>
    </button>
  );
}

const deliveryLabels = {
  queued: "待消费", consumed: "已消费", expired: "已过期", active: "执行中",
  evaluating: "评估中", succeeded: "已成功", failed: "执行失败", cancelled: "已取消",
};

function DirectorMemoryCard({ memory, agents }: { memory: DirectorMemory; agents: AgentSummary[] }) {
  const present = agents.filter(agent => memory.target_agent_ids.includes(agent.id)
    && agent.current_location_id === memory.location_hint);
  const tone = ["consumed", "succeeded"].includes(memory.delivery_status)
    ? "bg-emerald-50 text-emerald-700 border-emerald-100"
    : ["expired", "cancelled", "failed"].includes(memory.delivery_status)
      ? "bg-slate-100 text-slate-700 border-slate-200"
      : "bg-amber-50 text-amber-700 border-amber-100";

  return (
    <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-xs">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <span className={`rounded-full border px-2.5 py-1 text-xs font-medium ${tone}`}>
            {deliveryLabels[memory.delivery_status] ?? memory.delivery_status}
          </span>
          <span className="rounded-full bg-slate-100 px-2.5 py-1 text-xs font-medium text-slate-600">
            时间步 {memory.tick_no}
          </span>
          <span className="rounded-full bg-slate-100 px-2.5 py-1 text-xs font-medium text-slate-600">
            {memory.scene_goal}
          </span>
        </div>
        <span className="text-xs text-slate-400">{new Date(memory.created_at).toLocaleString()}</span>
      </div>

      <div className="mt-3 space-y-2 text-sm text-slate-600">
        {memory.scene_goal === "activity" && memory.location_hint && agents.length > 0 && (
          <p>当前在场 {present.length}/{memory.target_agent_ids.length} {present.map(agent => agent.name).join("、")}</p>
        )}
        {memory.message_hint ? <p><span className="font-medium text-slate-700">内容：</span>{memory.message_hint}</p> : null}
        {memory.reason ? <p><span className="font-medium text-slate-700">原因：</span>{memory.reason}</p> : null}
        {memory.location_name || memory.location_hint ? (
          <p><span className="font-medium text-slate-700">地点：</span>{memory.location_name ?? memory.location_hint}</p>
        ) : null}
        {memory.target_agent_name || memory.target_agent_id ? (
          <p><span className="font-medium text-slate-700">目标：</span>{memory.target_agent_name ?? memory.target_agent_id}</p>
        ) : null}
        {memory.target_agent_names.length > 0 ? (
          <p>
            <span className="font-medium text-slate-700">执行对象：</span>
            {memory.target_agent_names.join("、")}
          </p>
        ) : null}
      </div>
    </div>
  );
}

function GovernanceRecordCard({ record }: { record: DirectorGovernanceRecord }) {
  const statusMeta =
    record.decision === "block"
      ? {
          label: "阻断",
          tone: "bg-rose-50 text-rose-700 border-rose-100",
        }
      : record.decision === "warn"
        ? {
            label: "警告",
            tone: "bg-amber-50 text-amber-700 border-amber-100",
          }
        : record.decision === "record_only"
          ? {
              label: "仅记录",
              tone: "bg-sky-50 text-sky-700 border-sky-100",
            }
          : {
              label: record.decision,
              tone: "bg-slate-100 text-slate-700 border-slate-200",
            };

  const matchedSignals = Array.isArray(record.metadata.matched_signals)
    ? record.metadata.matched_signals.filter((item): item is string => typeof item === "string")
    : [];

  return (
    <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-xs">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <span className={`rounded-full border px-2.5 py-1 text-xs font-medium ${statusMeta.tone}`}>
            {statusMeta.label}
          </span>
          <span className="rounded-full bg-slate-100 px-2.5 py-1 text-xs font-medium text-slate-600">
            时间步 {record.tick_no}
          </span>
          <span className="rounded-full bg-slate-100 px-2.5 py-1 text-xs font-medium text-slate-600">
            {record.action_type}
          </span>
        </div>
      </div>

      <div className="mt-3 grid gap-3 md:grid-cols-2">
        <ObservationMetric
          label="观察分"
          value={record.observation_score.toFixed(2)}
          tone={record.observation_score >= 0.7 ? "text-amber-700" : "text-slate-900"}
        />
        <ObservationMetric
          label="干预分"
          value={record.intervention_score.toFixed(2)}
          tone={record.intervention_score >= 0.8 ? "text-rose-700" : "text-slate-900"}
        />
      </div>

      <div className="mt-3 space-y-2 text-sm text-slate-600">
        <p><span className="font-medium text-slate-700">对象：</span>{record.agent_name ?? record.agent_id}</p>
        {record.location_name || record.location_id ? (
          <p><span className="font-medium text-slate-700">地点：</span>{record.location_name ?? record.location_id}</p>
        ) : null}
        <p><span className="font-medium text-slate-700">被观察：</span>{record.observed ? "是" : "否"}</p>
        {record.reason ? <p><span className="font-medium text-slate-700">原因：</span>{record.reason}</p> : null}
        {matchedSignals.length > 0 ? (
          <p><span className="font-medium text-slate-700">信号：</span>{matchedSignals.join("、")}</p>
        ) : null}
      </div>
    </div>
  );
}

function DirectorObservationCard({
  observation,
  isLoading,
  error,
  onRetry,
  agentNameMap = {},
}: {
  observation: DirectorObservation | null;
  isLoading: boolean;
  error: string | null;
  onRetry: () => void;
  agentNameMap?: Record<string, string>;
}) {
  if (isLoading) {
    return (
      <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-xs">
        <LoadingState message="正在加载导演观察..." size="sm" />
      </div>
    );
  }

  if (error) {
    return (
      <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-xs">
        <ErrorState message={error} onRetry={onRetry} size="sm" />
      </div>
    );
  }

  if (!observation) {
    return (
      <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-xs text-sm text-slate-500">
        暂无导演观察结果
      </div>
    );
  }

  const alertTone = observation.subject_alert_tracking_enabled
    ? "bg-amber-50 text-amber-700 border-amber-100"
    : "bg-slate-100 text-slate-700 border-slate-200";

  return (
    <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-xs">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="text-xs font-medium uppercase tracking-wider text-slate-400">导演观察</div>
          <div className="mt-1 text-[15px] font-semibold text-slate-900">当前世界信号</div>
        </div>
        <span className={`rounded-full border px-2.5 py-1 text-xs font-medium ${alertTone}`}>
          {observation.subject_alert_tracking_enabled ? "主体告警已启用" : "主体告警未启用"}
        </span>
      </div>

      <div className="mt-3 grid gap-3 md:grid-cols-3">
        <ObservationMetric
          label="连续性风险"
          value={observation.continuity_risk}
          tone="text-slate-900"
        />
        <ObservationMetric
          label="怀疑级别"
          value={observation.suspicion_level}
          tone={observation.subject_alert_tracking_enabled ? "text-amber-700" : "text-slate-500"}
        />
        <ObservationMetric
          label="主体告警"
          value={
            observation.subject_alert_tracking_enabled && observation.subject_alert_score != null
              ? observation.subject_alert_score.toFixed(2)
              : "N/A"
          }
          tone={observation.subject_alert_tracking_enabled ? "text-amber-700" : "text-slate-500"}
        />
      </div>

      {observation.focus_agent_ids.length > 0 ? (
        <div className="mt-3 text-sm text-slate-600">
          <span className="font-medium text-slate-700">关注对象：</span>
          {observation.focus_agent_ids.map((id) => agentNameMap[id] ?? id).join("、")}
        </div>
      ) : null}

      {observation.notes.length > 0 ? (
        <div className="mt-3 rounded-xl bg-slate-50 px-3 py-2 text-sm text-slate-600">
          {observation.notes[0]}
        </div>
      ) : null}
    </div>
  );
}

function ObservationMetric({
  label,
  value,
  tone,
}: {
  label: string;
  value: string;
  tone: string;
}) {
  return (
    <div className="rounded-xl bg-slate-50 px-3 py-2">
      <div className="text-[11px] font-medium uppercase tracking-wider text-slate-400">{label}</div>
      <div className={`mt-1 text-sm font-semibold ${tone}`}>{value}</div>
    </div>
  );
}
