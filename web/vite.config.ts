import { defineConfig } from "vite";
import vue from "@vitejs/plugin-vue";
const target = process.env.FULFILLMENT_API || "http://127.0.0.1:8000";
export default defineConfig({
  plugins: [vue()],
  server: {
    host: "127.0.0.1",
    strictPort: true,
    proxy: {
      "/api": target,
      "/health": target,
    },
  },
});
