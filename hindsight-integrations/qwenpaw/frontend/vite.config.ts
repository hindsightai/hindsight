import { resolve } from "node:path";
import { defineConfig } from "vite";

export default defineConfig({
  // The console provides React; classic JSX compiles to React.createElement on it.
  esbuild: { jsx: "transform" },
  build: {
    lib: {
      entry: resolve(__dirname, "src/index.tsx"),
      formats: ["es"],
      fileName: () => "index.js",
    },
    outDir: resolve(__dirname, "dist"),
    emptyOutDir: true,
  },
});
