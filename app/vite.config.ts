import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// Local only: the dev and preview servers bind to 127.0.0.1, so the app is reachable from this computer alone.
// Nothing in the app calls a network service.
export default defineConfig({
  plugins: [react()],
  // Relative asset paths, so the built app also opens from a folder or a file:// page.
  base: "./",
  worker: { format: "es" },
  server: { host: "127.0.0.1", port: 5173, strictPort: true },
  preview: { host: "127.0.0.1", port: 5173, strictPort: true },
  test: {
    environment: "node",
    testTimeout: 120_000
  }
});
