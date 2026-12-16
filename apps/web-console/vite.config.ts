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
    proxy: { "/v1": { target: process.env.API_TARGET ?? "http://127.0.0.1:8000", changeOrigin: false } },
  },
  preview: {
    host: "127.0.0.1",
    port: 4273,
    proxy: { "/v1": { target: process.env.API_TARGET ?? "http://127.0.0.1:8000", changeOrigin: false } },
  },
  build: { sourcemap: true },
});
