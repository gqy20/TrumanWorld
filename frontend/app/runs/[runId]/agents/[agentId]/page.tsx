import { Suspense } from "react";

import { AgentDetailClient } from "./detail-client";

// 静态导出需要代表参数；运行时任意 id 由客户端路由解析
export function generateStaticParams() {
  return [{ runId: "local", agentId: "local" }];
}

export default function AgentPage() {
  return (
    // useSearchParams 在静态导出下必须包裹 Suspense
    <Suspense fallback={null}>
      <AgentDetailClient />
    </Suspense>
  );
}
