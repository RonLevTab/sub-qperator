/// <reference types="vitest/config" />
import { defineConfig, loadEnv } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig(({ mode }) => {
  const isStatic = loadEnv(mode, ".", "VITE_").VITE_STATIC === "1";
  return {
    plugins: [react()],
    // The static demo is served from any folder, so its asset paths are relative.
    base: isStatic ? "./" : "/",
    // The static demo builds apart from the app's dist; pdf.js is a chunk of its own, loaded when a PDF is opened.
    build: { outDir: isStatic ? "dist-static" : "dist", chunkSizeWarningLimit: 600 },
    server: { proxy: { "/api": "http://127.0.0.1:8000" } },
    test: { environment: "node", include: ["src/**/*.test.{ts,tsx}"] },
  };
});
