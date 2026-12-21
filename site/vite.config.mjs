import { defineConfig } from "vite";
import { readFileSync } from "node:fs";
import react from "@vitejs/plugin-react";

export default defineConfig(({ mode }) => ({
  base: "./",
  build: {
    outDir: mode === "indexable" ? "dist/indexable" : "dist/client",
  },
  optimizeDeps: {
    include: ["react", "react-dom/client"],
  },
  server: {
    host: "127.0.0.1",
    warmup: {
      clientFiles: ["./src/main.jsx"],
    },
  },
  plugins: [
    react(),
    {
      name: "butdidit-indexing",
      apply: "build",
      generateBundle() {
        this.emitFile({type: "asset", fileName: "social.png",
          source: readFileSync(new URL("./src/assets/social.png", import.meta.url))});
      },
      transformIndexHtml(html) {
        if (mode !== "indexable") return html;
        // The separate, opt-in build never changes the preview or offline HTML.
        const guard = '<meta name="robots" content="noindex,nofollow" />';
        if (!html.includes(guard)) throw new Error("Missing private preview guard");
        return html.replace(guard, "");
      },
    },
  ],
}));
