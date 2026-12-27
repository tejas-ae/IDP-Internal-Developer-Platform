import { loadEnv } from "vite";
import type { Plugin } from "vite";
import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";
import { headersFor, hostFiles } from "./src/headers.ts";
import { serverApiOrigin } from "./src/serverApiOrigin.ts";
import { titles } from "./src/titles.ts";

/**
 * A plain file server knows no routes. So every entrance gets a file of its own, and any web host will do.
 * Next to them is what the host has to say with every page, in the words of the usual hosts.
 */
function entrances(identityServer?: string): Plugin {
  return {
    name: "entrances",
    enforce: "post",
    async generateBundle(_, bundle) {
      const page = bundle["index.html"];
      if (page?.type !== "asset") this.error("The build has no index.html");
      for (const name of ["demo", "login", "app"] as const)
        this.emitFile({
          type: "asset",
          fileName: `${name}/index.html`,
          source: String(page.source).replace(
            /<title>.*?<\/title>/s,
            `<title>${titles[name]}</title>`,
          ),
        });
      const headers = await headersFor(String(page.source), identityServer);
      for (const [fileName, source] of Object.entries(hostFiles(headers)))
        this.emitFile({ type: "asset", fileName, source });
    },
  };
}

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
  const identityServer = loadEnv(mode, process.cwd(), "VITE_").VITE_OIDC_URL;
  return {
    plugins: [react(), entrances(identityServer)],
    // One test reads this stylesheet. Tests get empty ones otherwise.
    test: { css: { include: [/plan\.css/] } },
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
      // The descriptions of the templates are shared with the API.
      fs: { strict: true, allow: [".", "../templates"] },
    },
    build: { target: "es2022", sourcemap: false },
  };
});
