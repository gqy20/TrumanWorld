"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { getRunResult } from "@/lib/api";

export function RunEntryClient() {
  const params = useParams<{ runId: string }>();
  const runId = params?.runId ?? "";
  const router = useRouter();
  const [error, setError] = useState<string | null>(null);
  const [notFound, setNotFound] = useState(false);

  useEffect(() => {
    let cancelled = false;
    void (async () => {
      const runResult = await getRunResult(runId);
      if (cancelled) return;
      if (!runResult.data) {
        setError(
          runResult.error === "network_error"
            ? "后端当前不可达，请确认 API 服务已启动。"
            : "这个运行不存在，或者已经被删除。",
        );
        setNotFound(runResult.error === "not_found");
        return;
      }
      router.replace(`/runs/${runId}/world`);
    })();
    return () => {
      cancelled = true;
    };
  }, [runId, router]);

  const title = notFound ? "未找到运行" : "运行加载失败";
  const detail = error ?? "正在加载…";

  return (
    <div className="flex h-full flex-col overflow-hidden bg-[radial-gradient(circle_at_top_left,rgba(247,243,232,0.9),rgba(238,245,241,0.94)_38%,rgba(248,250,252,1))]">
      <div className="flex flex-1 items-center justify-center px-6">
        <div className="max-w-md rounded-2xl border border-amber-200 bg-white/80 p-6 text-center shadow-xs">
          {error ? (
            <>
              <h1 className="text-xl font-semibold text-ink">{title}</h1>
              <p className="mt-2 text-sm text-slate-600">{detail}</p>
              <Link
                href="/"
                className="mt-4 inline-block text-sm text-moss underline-offset-2 hover:underline"
              >
                返回首页
              </Link>
            </>
          ) : (
            <p className="text-sm text-slate-500">{detail}</p>
          )}
        </div>
      </div>
    </div>
  );
}
