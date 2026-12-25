import { RunEntryClient } from "./entry-client";

// 静态导出需要一个代表参数；运行时任意 runId 由客户端路由解析
export function generateStaticParams() {
  return [{ runId: "local" }];
}

export default function RunPage() {
  return <RunEntryClient />;
}
