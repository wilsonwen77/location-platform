import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// vite.config 在 Node 執行；此處只宣告型別，避免 tsc --noEmit 需要 @types/node。
declare const process: { env: Record<string, string | undefined> };

export default defineConfig({
  plugins: [react()],
  server: {
    host: "127.0.0.1",
    port: 4173,
    proxy: { "/v1": { target: process.env.API_TARGET ?? "http://127.0.0.1:8000", changeOrigin: false } },
  },
  preview: {
    host: "127.0.0.1",
    port: 4273,
    proxy: { "/v1": { target: process.env.API_TARGET ?? "http://127.0.0.1:8000", changeOrigin: false } },
  },
  build: { sourcemap: true },
});
