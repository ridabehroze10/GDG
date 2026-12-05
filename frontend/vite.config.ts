import { copyFileSync, cpSync, existsSync, mkdirSync } from "node:fs";
import { resolve } from "node:path";
import { defineConfig, type Plugin } from "vite";
import react from "@vitejs/plugin-react";

// `vite build` → dist/ (web app served by the gateway).
// `vite build --mode extension` → dist-extension/ (Chrome MV3: popup, side panel, service worker).
const copyManifest = (): Plugin => ({
  name: "te-extension-manifest",
  closeBundle() {
    const out = resolve(__dirname, "dist-extension");
    copyFileSync(resolve(__dirname, "extension/manifest.json"), resolve(out, "manifest.json"));
    if (existsSync(resolve(__dirname, "extension/icons"))) { mkdirSync(resolve(out, "icons"), { recursive: true }); cpSync(resolve(__dirname, "extension/icons"), resolve(out, "icons"), { recursive: true }); }
  },
});

export default defineConfig(({ mode }) => {
  const ext = mode === "extension";
  return {
    base: ext ? "./" : "/",
    plugins: ext ? [react(), copyManifest()] : [react()],
    build: ext ? {
      outDir: "dist-extension",
      emptyOutDir: true,
      modulePreload: false,
      rollupOptions: {
        input: { popup: resolve(__dirname, "popup.html"), sidepanel: resolve(__dirname, "sidepanel.html"), background: resolve(__dirname, "src/entries/background.ts") },
        output: { entryFileNames: (c) => (c.name === "background" ? "background.js" : "assets/[name]-[hash].js") },
      },
    } : { outDir: "dist" },
    server: {
      port: 5173,
      proxy: { "/api": "http://127.0.0.1:8000", "/health": "http://127.0.0.1:8000" },
    },
  };
});
