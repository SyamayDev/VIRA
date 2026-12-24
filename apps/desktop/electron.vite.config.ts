import react from "@vitejs/plugin-react";
import { defineConfig } from "electron-vite";
import { resolve } from "node:path";

export default defineConfig({
  main: { build: { rollupOptions: { input: resolve(__dirname, "electron/main.ts") }, outDir: "out/main" } },
  preload: {
    build: {
      rollupOptions: { input: resolve(__dirname, "electron/preload.ts"), output: { format: "cjs", entryFileNames: "preload.cjs" } },
      outDir: "out/preload",
    },
  },
  renderer: {
    root: resolve(__dirname, "src"),
    plugins: [react()],
    build: {
      outDir: resolve(__dirname, "out/renderer"),
      rollupOptions: { input: { companion: resolve(__dirname, "src/companion.html"), settings: resolve(__dirname, "src/settings.html") } },
    },
  },
});
