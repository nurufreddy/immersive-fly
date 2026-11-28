// Vite serves the display during development (npm run dev) and builds the files that nginx
// serves in Docker (npm run build). Vitest reads the test settings from here too.

import { defineConfig } from "vitest/config";

export default defineConfig({
  server: { host: "127.0.0.1", port: 5173, strictPort: true },
  preview: { host: "127.0.0.1", port: 4173, strictPort: true },
  test: {
    include: ["tests/**/*.test.ts"],
    environment: "node",
  },
});
