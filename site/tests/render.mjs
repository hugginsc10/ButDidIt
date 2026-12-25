// Renders the real page components to HTML with Vite's server transforms. No browser or port is used.
import {fileURLToPath} from "node:url";
import {createElement} from "react";
import {renderToStaticMarkup} from "react-dom/server";
import {createServer} from "vite";

export async function openPages() {
  const server = await createServer({
    configFile: false,
    root: fileURLToPath(new URL("../", import.meta.url)),
    appType: "custom",
    logLevel: "error",
    esbuild: {jsx: "automatic"},
    optimizeDeps: {noDiscovery: true, include: []},
    server: {middlewareMode: true, hmr: false, ws: false, watch: null},
  });
  return {
    async load(file, name) {
      const component = (await server.ssrLoadModule("/src/" + file))[name];
      return props => {
        // Download links look for the standalone file's embedded copies on window.
        globalThis.window = {};
        try {
          return renderToStaticMarkup(createElement(component, props));
        } finally {
          delete globalThis.window;
        }
      };
    },
    close: () => server.close(),
  };
}

export const text = html => html.replace(/<[^>]*>/g, " ").replace(/&#x27;/g, "'").replace(/&quot;/g, '"')
  .replace(/&amp;/g, "&").replace(/\s+/g, " ").replace(/ ([.,])/g, "$1").trim();
