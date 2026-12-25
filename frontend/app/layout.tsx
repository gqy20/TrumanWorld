import "./globals.css";
import type { Metadata } from "next";
import { ReactNode } from "react";
import { AppShell } from "@/components/app-shell";
import { DemoAccessProvider } from "@/components/demo-access-provider";
import { RunsProvider } from "@/components/runs-provider";

export const metadata: Metadata = {
  title: "楚门世界",
  description: "观察、记录、注入事件，管理一个可持续运行的 AI 社会模拟世界",
  icons: {
    icon: "/icon.svg",
  },
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="zh-CN">
      <body className="min-h-screen overflow-x-hidden lg:h-screen lg:overflow-hidden">
        <DemoAccessProvider>
          <RunsProvider>
            <AppShell>{children}</AppShell>
          </RunsProvider>
        </DemoAccessProvider>
      </body>
    </html>
  );
}
