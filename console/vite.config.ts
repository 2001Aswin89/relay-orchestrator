import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// Served by the API at /console. In dev, API calls proxy to localhost:8080.
const api = ["/workflows", "/runs", "/approvals", "/health", "/hooks"];

export default defineConfig({
  base: "/console/",
  plugins: [react()],
  server: {
    proxy: Object.fromEntries(api.map((p) => [p, "http://localhost:8080"])),
  },
});
