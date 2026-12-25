import type { NextConfig } from "next";
import path from "path";

// 单机打包用：EXPORT_STATIC=1 next build 产出纯静态站点（out/），由 FastAPI 同端口托管
const isStaticExport = process.env.EXPORT_STATIC === "1";

const railwayInternalApiBaseUrl = process.env.RAILWAY_SERVICE_BACKEND_URL
  ? `https://${process.env.RAILWAY_SERVICE_BACKEND_URL.replace(/\/$/, "")}/api`
  : undefined;
const internalApiBaseUrl =
  process.env.INTERNAL_API_BASE_URL?.replace(/\/$/, "") ??
  railwayInternalApiBaseUrl ??
  "http://127.0.0.1:18080/api";
const extraAllowedDevOrigins =
  process.env.NEXT_ALLOWED_DEV_ORIGINS?.split(",")
    .map((origin) => origin.trim())
    .filter(Boolean) ?? [];

const nextConfig: NextConfig = {
  reactStrictMode: true,
  outputFileTracingRoot: path.join(__dirname, ".."),
  ...(isStaticExport
    ? {
        output: "export" as const,
        images: { unoptimized: true },
      }
    : {
        async rewrites() {
          return [
            {
              source: "/api/:path*",
              destination: `${internalApiBaseUrl}/:path*`,
            },
          ];
        },
      }),
  allowedDevOrigins: [
    "127.0.0.1",
    "localhost",
    "*.local",
    "10.*",
    "172.*",
    "192.168.*",
    "10.10.11.153",
    "100.79.129.46",
    ...extraAllowedDevOrigins,
  ],
};

export default nextConfig;
