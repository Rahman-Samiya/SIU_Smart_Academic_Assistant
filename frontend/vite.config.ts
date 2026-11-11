import { fileURLToPath, URL } from "node:url";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) },
  },
  server: {
    port: 5173,
    // Dev: forward API calls to FastAPI so the browser sees one origin.
    proxy: { "/api": "http://localhost:8000" },
  },
  build: {
    rollupOptions: {
      // Libraries change less often than app code: a separate chunk stays cached between releases.
      output: {
        manualChunks: {
          react: ["react", "react-dom", "react-router-dom"],
          data: ["@tanstack/react-query", "axios", "zustand"],
          icons: ["lucide-react"],
        },
      },
    },
  },
});
