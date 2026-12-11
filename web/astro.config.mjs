import { defineConfig } from "astro/config";
import tailwindcss from "@tailwindcss/vite";

// Static site: the FastAPI server serves web/dist in production (one origin).
// In dev, /api is proxied to the API on :8000.
export default defineConfig({
  output: "static",
  trailingSlash: "ignore",
  build: { format: "directory" },
  vite: {
    plugins: [tailwindcss()],
    server: { proxy: { "/api": { target: "http://127.0.0.1:8000", changeOrigin: false } } },
  },
});
