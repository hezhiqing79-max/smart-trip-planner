import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// The browser only talks to this origin; /api/* is forwarded to the process-trip
// service, so the backend needs no CORS configuration. 127.0.0.1 (not "localhost")
// avoids Node resolving to IPv6 ::1 where the Docker port may not be bound.
const target = process.env.API_TARGET ?? "http://127.0.0.1:8000";

const proxy = {
  "/api": {
    target,
    changeOrigin: true,
    rewrite: (path: string) => path.replace(/^\/api/, ""),
  },
};

export default defineConfig({
  plugins: [react()],
  server: { port: 5173, proxy },
  preview: { port: 4173, proxy },
});
