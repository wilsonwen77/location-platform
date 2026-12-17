import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// vite.config 在 Node 執行；此處只宣告型別，避免 tsc --noEmit 需要 @types/node。
declare const process: { env: Record<string, string | undefined> };

export default defineConfig({
  plugins: [react()],
  server: {
    // host: "0.0.0.0" 讓 vite 同時聽 IPv4 + IPv6；cloudflared 從本機連 http://localhost:5281
    // 無論 Windows DNS 先解到 127.0.0.1 或 ::1 都能接到。
    host: "0.0.0.0",
    port: Number(process.env.VITE_PORT ?? 5281),
    strictPort: false,
    allowedHosts: [".trycloudflare.com", ".360port.top", "localhost", "127.0.0.1"],
    proxy: {
      "/v1": { target: process.env.API_TARGET ?? "http://127.0.0.1:8000", changeOrigin: false },
      // OpenSky Network 公益航空追蹤（擋 CORS、走 vite dev proxy）
      "/api/opensky": {
        target: "https://opensky-network.org",
        changeOrigin: true,
        rewrite: (p: string) => p.replace(/^\/api\/opensky/, "/api"),
      },
    },
  },
  preview: {
    host: "127.0.0.1",
    port: 4273,
    proxy: {
      "/v1": { target: process.env.API_TARGET ?? "http://127.0.0.1:8000", changeOrigin: false },
      "/api/opensky": {
        target: "https://opensky-network.org",
        changeOrigin: true,
        rewrite: (p: string) => p.replace(/^\/api\/opensky/, "/api"),
      },
    },
  },
  build: {
    sourcemap: true,
    // 2026-12-17 Wilson: code-split 降低初次互動時間
    rollupOptions: {
      output: {
        manualChunks: (id: string) => {
          if (id.includes("node_modules/maplibre-gl")) return "maplibre";
          if (id.includes("node_modules/pmtiles")) return "pmtiles";
          if (
            id.includes("node_modules/react/") ||
            id.includes("node_modules/react-dom/") ||
            id.includes("node_modules/scheduler/")
          ) return "react-vendor";
        },
      },
    },
  },
});
