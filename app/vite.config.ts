import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// Local only: the dev and preview servers bind to 127.0.0.1, so the app is reachable from this computer alone.
// Nothing in the app calls a network service.
export default defineConfig({
  plugins: [react()],
  // Relative asset paths, so the built app works from any folder it is served from. It must be served, not opened
  // as a file: browsers do not load its module scripts and module worker from a file:// page. Serve the build with
  // `corepack pnpm preview` (127.0.0.1 only, below).
  base: "./",
  worker: { format: "es" },
  server: { host: "127.0.0.1", port: 5173, strictPort: true },
  preview: { host: "127.0.0.1", port: 5173, strictPort: true },
  test: {
    environment: "node",
    testTimeout: 120_000
  }
});
