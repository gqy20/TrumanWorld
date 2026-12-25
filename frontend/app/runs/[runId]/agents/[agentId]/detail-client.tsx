"use client";

import Link from "next/link";
import { useParams, useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";

import { AgentAvatar } from "@/components/agent-avatar";
import { AgentSignalsPanel } from "@/components/agent-signals-panel";
import { ScrollArea } from "@/components/scroll-area";
import {
  inferAgentStatus,
  relationshipTone,
} from "@/lib/agent-utils";
import { getAgentResult, getWorldResult } from "@/lib/api";
import type { AgentDetailFilter } from "@/lib/types";

// 状态中文映射
const STATUS_LABELS: Record<string, string> = {
  talking: "对话中",
  working: "工作中",
  resting: "休息中",
  moving: "移动中",
};

// 人格特质中文映射
const PERSONALITY_LABELS: Record<string, string> = {
  openness: "开放性",
  conscientiousness: "尽责性",
  humor: "幽默",
  empathy: "同理心",
  confidence: "自信",
  optimism: "乐观",
};

// 角色配置中文映射
const PROFILE_LABELS: Record<string, string> = {
  bio: "个人简介",
  world_role: "世界角色",
  workplace: "工作地点",
  work_description: "工作描述",
  home: "居住地",
  occupation: "职业",
  capabilities: "能力",
  model: "模型配置",
  work_schedule: "工作时间",
};

export function AgentDetailClient() {
  const params = useParams<{ runId: string; agentId: string }>();
  const runId = params?.runId ?? "";
  const agentId = params?.agentId ?? "";
  const searchParams = useSearchParams();
  const [fetchResult, setFetchResult] = useState<Awaited<
    ReturnType<typeof getAgentResult>
  > | null>(null);
  const [world, setWorld] = useState<Awaited<ReturnType<typeof getWorldResult>>["data"]>(null);
  const [loading, setLoading] = useState(true);

  const filterKey = searchParams.toString();

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    const initialFilter = buildInitialFilter(new URLSearchParams(filterKey));
    void (async () => {
      const [agentResult, worldResult] = await Promise.all([
        getAgentResult(runId, agentId, initialFilter),
        getWorldResult(runId),
      ]);
      if (cancelled) return;
      setFetchResult(agentResult);
      setWorld(worldResult.data);
      setLoading(false);
    })();
    return () => {
      cancelled = true;
    };
  }, [runId, agentId, filterKey]);

  const agent = fetchResult?.data;

  if (loading && !agent) {
    return (
      <div className="flex h-full flex-1 items-center justify-center bg-[radial-gradient(circle_at_top,#f7f3e8,#eef5f1_48%,#f8fafc)]">
        <p className="text-sm text-slate-500">正在加载角色档案…</p>
      </div>
    );
  }

  if (!agent) {
    return (
      <div className="flex h-full flex-col overflow-hidden bg-[radial-gradient(circle_at_top,#f7f3e8,#eef5f1_48%,#f8fafc)]">
        <div className="border-b border-white/60 bg-white/65 px-8 py-5 backdrop-blur-sm">
          <Link href={`/runs/${runId}/world`} className="group flex items-center gap-1.5 text-sm text-slate-500 hover:text-moss">
            <svg className="h-4 w-4 transition group-hover:-translate-x-0.5" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
              <path d="M15 18l-6-6 6-6" />
            </svg>
            <span>返回世界视图</span>
          </Link>
          <h1 className="mt-3 text-2xl font-semibold text-ink">未找到 Agent</h1>
        </div>
        <div className="flex flex-1 items-center justify-center">
          <p className="text-sm text-slate-500">
            {fetchResult?.error === "network_error"
              ? "后端当前不可达，请确认 API 服务已启动。"
              : "未获取到 agent 数据，可能是 agent 不存在。"}
          </p>
        </div>
      </div>
    );
  }

  const worldData = world;
  const status = inferAgentStatus(agent.agent_id, agent.recent_events);

  return (
    <div className="flex h-full flex-col overflow-hidden bg-[radial-gradient(circle_at_top,#f7f3e8,#eef5f1_48%,#f8fafc)]">
      <div className="border-b border-white/60 bg-white/65 px-8 py-5 backdrop-blur-sm">
        <Link href={`/runs/${runId}/world`} className="group flex items-center gap-1.5 text-sm text-slate-500 hover:text-moss">
          <svg className="h-4 w-4 transition group-hover:-translate-x-0.5" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
            <path d="M15 18l-6-6 6-6" />
          </svg>
          <span>返回世界视图</span>
        </Link>
        <div className="mt-3 flex flex-wrap items-end justify-between gap-4">
          <div className="flex items-center gap-4">
            <AgentAvatar
              agentId={agent.agent_id}
              name={agent.name}
              occupation={agent.occupation}
              status={status}
              size="lg"
              configId={agent.config_id}
            />
            <div>
              <p className="text-xs uppercase tracking-[0.24em] text-slate-400">角色档案</p>
              <h1 className="mt-2 text-3xl font-semibold text-ink">{agent.name}</h1>
              <p className="mt-1 text-sm text-slate-500">
                {agent.occupation ?? "居民"} · 当前目标 {agent.current_goal ?? "暂无公开目标"}
              </p>
            </div>
          </div>
          <div className="rounded-full border border-white/70 bg-white/80 px-4 py-2 text-xs text-slate-600 shadow-xs">
            角色观察面板
          </div>
        </div>
      </div>

      <ScrollArea className="min-h-0 flex-1 overflow-y-auto px-8 py-6 lg:pr-10 lg:pb-8">
        <div className="space-y-6">
          <section className="rounded-[30px] border border-white/70 bg-white/78 p-6 shadow-xs backdrop-blur-sm">
            <div className="flex flex-wrap items-start justify-between gap-4">
              <div>
                <p className="text-xs uppercase tracking-[0.22em] text-moss">角色概览</p>
                <h2 className="mt-2 text-2xl font-semibold text-ink">当前状态</h2>
                <p className="mt-1 max-w-2xl text-sm leading-6 text-slate-500">
                  这里汇总角色近期行为、记忆和关系，适合观察单个居民是如何理解世界并采取行动的。
                </p>
              </div>
              <div className="rounded-3xl border border-slate-200 bg-slate-50/80 px-4 py-3 text-right">
                <p className="text-xs uppercase tracking-[0.22em] text-slate-400">当前状态</p>
                <p className="mt-1 text-sm font-medium text-ink">
                  {STATUS_LABELS[status] ?? status}
                </p>
              </div>
            </div>

            <div className="mt-4 flex flex-wrap items-baseline gap-x-5 gap-y-1 text-sm text-slate-600">
              <span>
                事件 <span className="text-base font-semibold text-ink">{agent.recent_events.length}</span>
              </span>
              <span>
                关系 <span className="text-base font-semibold text-ink">{agent.relationships.length}</span>
              </span>
            </div>
          </section>

          <div className="grid gap-6 xl:grid-cols-[380px_minmax(0,1fr)]">
            <aside className="space-y-4">
              {/* 人设卡片 */}
              {(agent.personality && Object.keys(agent.personality).length > 0) || (agent.profile && Object.keys(agent.profile).length > 0) ? (
                <section className="rounded-[28px] border border-white/70 bg-white/80 p-5 shadow-xs backdrop-blur-sm">
                  <p className="text-xs uppercase tracking-[0.22em] text-slate-400">人设档案</p>
                  <h2 className="mt-2 text-xl font-semibold text-ink">角色设定</h2>

                  {agent.personality && Object.keys(agent.personality).length > 0 && (
                    <div className="mt-4">
                      <p className="text-xs font-medium text-slate-500">人格特质</p>
                      <div className="mt-2 space-y-2">
                        {Object.entries(agent.personality).map(([key, value]) => (
                          <div key={key} className="flex items-center justify-between">
                            <span className="text-sm text-slate-600">{PERSONALITY_LABELS[key] || key}</span>
                            <div className="flex items-center gap-2">
                              <div className="h-2 w-24 overflow-hidden rounded-full bg-slate-100">
                                <div
                                  className="h-full rounded-full bg-moss"
                                  style={{ width: `${(Number(value) || 0) * 100}%` }}
                                />
                              </div>
                              <span className="text-xs text-slate-500">{String(value)}</span>
                            </div>
                          </div>
                        ))}
                      </div>
                    </div>
                  )}

                  {agent.profile && Object.keys(agent.profile).length > 0 && (
                    <div className="mt-4">
                      <p className="text-xs font-medium text-slate-500">角色配置</p>
                      <div className="mt-2 space-y-1.5">
                        {Object.entries(agent.profile)
                          .filter(([key]) => !key.endsWith('_id') && key !== 'root_dir')
                          .map(([key, value]) => (
                          <div key={key} className="flex items-start justify-between text-sm">
                            <span className="text-slate-500">{PROFILE_LABELS[key] || key}</span>
                            <span className="text-right text-slate-700">{typeof value === 'object' ? JSON.stringify(value) : String(value)}</span>
                          </div>
                        ))}
                      </div>
                    </div>
                  )}
                </section>
              ) : null}

              <section className="rounded-[28px] border border-white/70 bg-white/80 p-5 shadow-xs backdrop-blur-sm">
                <p className="text-xs uppercase tracking-[0.22em] text-slate-400">关系网络</p>
                <h2 className="mt-2 text-xl font-semibold text-ink">{agent.relationships.length} 条关系</h2>
                <div className="mt-4 space-y-3">
                  {agent.relationships.length === 0 ? (
                    <p className="rounded-2xl bg-slate-50 px-4 py-4 text-sm text-slate-500">这个角色暂时没有公开关系数据。</p>
                  ) : (
                    agent.relationships.map((relationship) => (
                      <div key={relationship.other_agent_id} className="rounded-[24px] border border-slate-200 bg-white p-4 shadow-xs">
                        <div className="flex items-start justify-between gap-3">
                          <div>
                            <p className="text-sm font-semibold text-ink">
                              {relationship.other_agent_name || relationship.other_agent_id}
                            </p>
                            <p className="mt-1 text-xs uppercase tracking-[0.18em] text-slate-400">
                              {relationship.relation_type}
                            </p>
                          </div>
                          <span className="rounded-full border border-slate-200 bg-slate-50 px-2.5 py-1 text-[11px] text-slate-500">
                            熟悉度 {relationship.familiarity.toFixed(2)}
                          </span>
                        </div>
                        <div className="mt-4 space-y-2">
                          <StatBar label="信任" value={relationship.trust} />
                          <StatBar label="亲近" value={relationship.affinity} />
                          <StatBar label="熟悉" value={relationship.familiarity} />
                        </div>
                      </div>
                    ))
                  )}
                </div>
              </section>

              <section className="rounded-[28px] border border-slate-200 bg-slate-50/80 p-5">
                <p className="text-xs uppercase tracking-[0.22em] text-slate-400">阅读提示</p>
                <div className="mt-4 space-y-3 text-sm leading-6 text-slate-600">
                  <p>近期事件适合看“刚发生了什么”，记忆更适合看角色“是怎么记住这件事的”。</p>
                  <p>如果关系分数突然变化，通常可以回看最近对话或导演注入事件。</p>
                </div>
              </section>
            </aside>

            <AgentSignalsPanel agent={agent} world={worldData} initialFilter={buildInitialFilter(new URLSearchParams(filterKey))} />
          </div>
        </div>
      </ScrollArea>
    </div>
  );
}

function buildInitialFilter(searchParams: URLSearchParams): AgentDetailFilter {
  const eventLimit = Number(searchParams.get("event_limit"));
  const memoryLimit = Number(searchParams.get("memory_limit"));
  const minMemoryImportance = Number(searchParams.get("min_memory_importance"));

  return {
    event_type: searchParams.get("event_type") || undefined,
    event_query: searchParams.get("event_query") || undefined,
    include_routine_events:
      searchParams.get("include_routine_events") === "false" ? false : undefined,
    event_limit: Number.isFinite(eventLimit) && eventLimit > 0 ? eventLimit : undefined,
    memory_type: searchParams.get("memory_type") || undefined,
    memory_category: searchParams.get("memory_category") || undefined,
    memory_query: searchParams.get("memory_query") || undefined,
    min_memory_importance:
      Number.isFinite(minMemoryImportance) ? minMemoryImportance : undefined,
    related_agent_id: searchParams.get("related_agent_id") || undefined,
    memory_limit: Number.isFinite(memoryLimit) && memoryLimit > 0 ? memoryLimit : undefined,
  };
}

function StatBar({ label, value }: { label: string; value: number }) {
  const percentage = Math.max(0, Math.min(100, value * 100));

  return (
    <div>
      <div className="mb-1 flex items-center justify-between text-xs text-slate-500">
        <span>{label}</span>
        <span>{value.toFixed(2)}</span>
      </div>
      <div className="h-2 rounded-full bg-slate-100">
        <div
          className={`h-2 rounded-full ${relationshipTone(value)}`}
          style={{ width: `${percentage}%` }}
        />
      </div>
    </div>
  );
}
