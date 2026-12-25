import type { ReactNode } from "react";
import { WorldProvider } from "@/components/world-context";
import { SleepAnimationWrapper } from "@/components/sleep-animation-wrapper";

// 静态导出需要一个代表参数；运行时任意 runId 由客户端路由解析
export function generateStaticParams() {
  return [{ runId: "local" }];
}

export default function RunLayout({ children }: { children: ReactNode }) {
  return (
    <WorldProvider>
      <SleepAnimationWrapper>{children}</SleepAnimationWrapper>
    </WorldProvider>
  );
}
