import { defineConfig, loadEnv } from "vite";
import react from "@vitejs/plugin-react";
import { serverApiOrigin } from "./src/serverApiOrigin.ts";

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), "PORTAL_");
  const localOrigin = serverApiOrigin(
    process.env.PORTAL_API_ORIGIN ?? env.PORTAL_API_ORIGIN,
  );
  const awsOrigin = serverApiOrigin(
    process.env.PORTAL_AWS_API_ORIGIN ??
      env.PORTAL_AWS_API_ORIGIN ??
      localOrigin,
  );
  return {
    plugins: [react()],
    server: {
      host: "127.0.0.1",
      port: 5173,
      strictPort: true,
      proxy: {
        "/api/v1/workspaces": {
          target: awsOrigin,
          rewrite: (p) => p.replace(/^\/api/, ""),
        },
        "/api": {
          target: localOrigin,
          rewrite: (p) => p.replace(/^\/api/, ""),
        },
      },
      fs: { strict: true },
    },
    build: {
      target: "es2022",
      sourcemap: false,
      // The 3D stage is one library in one file. It loads after the page is usable.
      chunkSizeWarningLimit: 640,
    },
  };
});
