import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
const directory = (path: string) =>
  decodeURIComponent(new URL(path, import.meta.url).pathname);
export default defineConfig({
  root: directory("./"),
  plugins: [react()],
  resolve: { dedupe: ["react", "react-dom"] },
  server: {
    host: "127.0.0.1",
    port: 5174,
    strictPort: true,
    fs: {
      strict: true,
      allow: [
        directory("./"),
        directory("../src"),
        directory("../../templates"),
        directory("../node_modules"),
      ],
    },
  },
});
