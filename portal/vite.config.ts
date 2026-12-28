import { loadEnv } from "vite";
import type { Plugin } from "vite";
import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { overview, pages } from "./src/docs/pages.ts";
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
      const entrance = (path: string, title: string, about?: string) => {
        const named = String(page.source).replace(
          /<title>.*?<\/title>/s,
          `<title>${title}</title>`,
        );
        this.emitFile({
          type: "asset",
          fileName: `${path}/index.html`,
          source: about
            ? named.replace(
                /(name="description"\s+content=")[^"]*/,
                (_, start) => start + about,
              )
            : named,
        });
      };
      for (const name of ["demo", "login", "app"] as const)
        entrance(name, titles[name]);
      entrance("docs", titles.docs, overview.text);
      for (const { slug, title, text } of pages)
        entrance(`docs/${slug}`, `IDP · ${title}`, text);
      const headers = await headersFor(String(page.source), identityServer);
      for (const [fileName, source] of Object.entries(hostFiles(headers)))
        this.emitFile({ type: "asset", fileName, source });
    },
  };
}

/**
 * The guides in docs/ as modules, each in a file of its own. They are read here and not by the page, because the
 * development server must not hand out files from outside of this folder.
 */
function guides(): Plugin {
  const [list, one] = ["virtual:guides", "virtual:guide/"];
  return {
    name: "guides",
    resolveId: (id) =>
      id === list || id.startsWith(one) ? "\0" + id : undefined,
    load(id) {
      if (id === "\0" + list)
        return `export const guides = {${pages
          .map(({ file }) => `${file}: () => import("${one}${file}")`)
          .join(",")}}`;
      const page = pages.find(({ file }) => id === "\0" + one + file);
      if (!page) return;
      const path = fileURLToPath(
        new URL(`../docs/${page.file}.md`, import.meta.url),
      );
      this.addWatchFile(path);
      return `export default ${JSON.stringify(readFileSync(path, "utf8"))}`;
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
    plugins: [react(), guides(), entrances(identityServer)],
    // One test reads this stylesheet. Tests get empty ones otherwise.
    test: { css: { include: [/(plan|layers)\.css/] } },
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
