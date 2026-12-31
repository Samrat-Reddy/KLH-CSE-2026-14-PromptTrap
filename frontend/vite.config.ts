import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

export default defineConfig({
  plugins: [react()],
  // The backend's CORS_ORIGINS lists this port, so fail rather than pick another one.
  server: { port: 5173, strictPort: true },
  test: { environment: "jsdom", globals: true, setupFiles: "src/test-setup.ts" },
});
