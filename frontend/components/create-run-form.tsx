"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState, useTransition } from "react";

import { createRunResult, listScenariosResult } from "@/lib/api";
import type { ScenarioSummary } from "@/lib/types";
import { useRuns } from "@/components/runs-provider";
import { WorldOpeningAnimation } from "@/components/world-opening-animation";

export function CreateRunForm() {
  const router = useRouter();
  const { refreshRuns } = useRuns();
  const [name, setName] = useState("demo-run");
  const [scenarioType, setScenarioType] = useState("");
  const [scenarios, setScenarios] = useState<ScenarioSummary[]>([]);
  const [ordinary, setOrdinary] = useState(0);
  const [tickMinutes, setTickMinutes] = useState(5);
  const [message, setMessage] = useState<string>("");
  const [enteringRunName, setEnteringRunName] = useState<string | null>(null);
  const [isPending, startTransition] = useTransition();
  const suggestions = ["demo-run", "town-morning", "story-lab", "night-shift"];

  useEffect(() => {
    let cancelled = false;

    void (async () => {
      const result = await listScenariosResult();
      const availableScenarios = result.data;
      if (cancelled || !availableScenarios || availableScenarios.length === 0) {
        if (!cancelled) {
          setScenarios([]);
          setScenarioType("");
        }
        return;
      }
      setScenarios(availableScenarios);
      setScenarioType((current) =>
        availableScenarios.some((scenario) => scenario.id === current)
          ? current
          : availableScenarios[0].id,
      );
    })();

    return () => {
      cancelled = true;
    };
  }, []);

  return (
    <>
      {enteringRunName ? <WorldOpeningAnimation runName={enteringRunName} /> : null}
      <form
      className="space-y-3"
      onSubmit={(event) => {
        event.preventDefault();
        if (!scenarioType) {
          setMessage("暂无可用场景，请稍后重试");
          return;
        }
        startTransition(async () => {
          const result = await createRunResult(name, scenarioType, true, tickMinutes, scenarioType === "narrative_world" ? ordinary : 0);
          const createdRun = result.data;
          if (createdRun) {
            setEnteringRunName(createdRun.name);
            router.push(`/runs/${createdRun.id}/world`);
            void refreshRuns();
          } else {
            setMessage(
              result.error === "network_error"
                ? "创建失败，后端当前不可达"
                : "创建失败，请稍后重试",
            );
          }
        });
      }}
    >
      {/* 第一行：名称输入 + 创建按钮（主操作），窄屏按钮独占一行 */}
      <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
        <input
          value={name}
          onChange={(event) => setName(event.target.value)}
          className="w-full flex-1 rounded-xl border border-slate-200 bg-white px-4 py-2.5 text-base text-ink placeholder:text-slate-400 outline-hidden transition focus:border-moss focus:ring-2 focus:ring-moss/20"
          placeholder="输入模拟运行名称"
        />
        <button
          type="submit"
          disabled={isPending || !scenarioType}
          className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-moss px-5 py-2.5 text-sm font-semibold text-white shadow-xs transition hover:bg-moss/90 disabled:opacity-60 whitespace-nowrap sm:w-auto"
        >
          {isPending ? (
            <>
              <span className="inline-block h-4 w-4 animate-spin rounded-full border-2 border-white/30 border-t-white" />
              创建中...
            </>
          ) : (
            <>
              <svg className="h-4 w-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                <path strokeLinecap="round" strokeLinejoin="round" d="M12 4v16m8-8H4" />
              </svg>
              创建运行
            </>
          )}
        </button>
      </div>

      {/* 第二行：场景 + 时间速度 + 推荐命名（次级配置） */}
      <div className="flex flex-wrap items-center gap-3">
        {scenarioType === "narrative_world" && (
          <label className="text-xs text-slate-600">
            常住人口
            <select value={ordinary} onChange={(e) => setOrdinary(Number(e.target.value))}
              className="ml-2 rounded-lg border border-slate-200 bg-white p-1">
              <option value={0}>6 人 · 核心居民</option>
              <option value={6}>12 人 · 含 6 名普通居民</option>
              <option value={24}>30 人 · 含 24 名普通居民</option>
            </select>
          </label>
        )}
        {/* 场景选择器 */}
        <div className="flex items-center gap-1.5">
          <span className="shrink-0 whitespace-nowrap text-[10px] font-medium text-slate-400">场景</span>
          <div className="flex flex-wrap items-center gap-0.5 rounded-xl border border-slate-200 bg-slate-50 p-1">
            {scenarios.length > 0 ? (
              scenarios.map((scenario) => (
                <button
                  key={scenario.id}
                  type="button"
                  onClick={() => setScenarioType(scenario.id)}
                  className={`rounded-lg px-3 py-1 text-xs font-medium transition whitespace-nowrap ${
                    scenarioType === scenario.id
                      ? "bg-moss text-white shadow-xs"
                      : "text-slate-500 hover:bg-white hover:text-slate-700"
                  }`}
                >
                  {scenario.name}
                </button>
              ))
            ) : (
              <span className="px-3 py-1 text-xs text-slate-400">暂无可用场景</span>
            )}
          </div>
        </div>

        {/* 分隔线 */}
        <div className="hidden h-4 w-px bg-slate-200 sm:block" />

        {/* 时间速度选择器 */}
        <div className="flex items-center gap-1.5">
          <span className="shrink-0 whitespace-nowrap text-[10px] font-medium text-slate-400">步长</span>
          <div className="flex items-center gap-0.5 rounded-xl border border-slate-200 bg-slate-50 p-1">
            {([5, 15, 30, 60] as const).map((min) => (
              <button
                key={min}
                type="button"
                onClick={() => setTickMinutes(min)}
                className={`rounded-lg px-2.5 py-1 text-xs font-medium transition whitespace-nowrap ${
                  tickMinutes === min
                    ? "bg-white text-slate-700 shadow-xs"
                    : "text-slate-400 hover:bg-white/60 hover:text-slate-600"
                }`}
              >
                {min}m
              </button>
            ))}
          </div>
        </div>

        {/* 分隔线 */}
        <div className="hidden h-4 w-px bg-slate-200 sm:block" />

        {/* 推荐命名 */}
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="shrink-0 whitespace-nowrap text-[10px] text-slate-400">推荐</span>
          {suggestions.map((suggestion) => (
            <button
              key={suggestion}
              type="button"
              onClick={() => setName(suggestion)}
              className="rounded-full border border-slate-200 bg-transparent px-2.5 py-0.5 text-xs text-slate-500 transition hover:border-moss hover:text-moss"
            >
              {suggestion}
            </button>
          ))}
        </div>
      </div>

      {message && (
        <p
          className={`rounded-xl border px-4 py-3 text-sm ${
            message.includes("失败")
              ? "border-red-200 bg-red-50 text-red-700"
              : "border-emerald-200 bg-emerald-50 text-emerald-700"
          }`}
        >
          {message}
        </p>
      )}
      </form>
    </>
  );
}
