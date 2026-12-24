import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import { VitePWA } from "vite-plugin-pwa";

export const pwaOptions = {
  registerType: "prompt" as const,
  includeAssets: [
    "icons/icon-192.png",
    "icons/icon-512.png",
    "icons/icon-maskable-512.png",
  ],
  manifest: {
    name: "MSME Payment Collector",
    short_name: "PayCollect",
    start_url: "/",
    display: "standalone" as const,
    theme_color: "#1d4ed8",
    background_color: "#f8fafc",
    icons: [
      {
        src: "/icons/icon-192.png",
        sizes: "192x192",
        type: "image/png",
      },
      {
        src: "/icons/icon-512.png",
        sizes: "512x512",
        type: "image/png",
      },
      {
        src: "/icons/icon-maskable-512.png",
        sizes: "512x512",
        type: "image/png",
        purpose: "maskable",
      },
    ],
  },
  workbox: {
    // Precache built static assets ONLY; never precache API paths
    globPatterns: ["**/*.{js,css,html,ico,png,svg,webmanifest}"],
    navigateFallbackDenylist: [
      /^\/accept\//,
      /^\/unsubscribe\//,
      /^\/auth\//,
      /^\/businesses\//,
      /^\/public\//,
    ],
    runtimeCaching: [
      {
        urlPattern: ({ url, sameOrigin }: { url: URL; sameOrigin: boolean }) =>
          !sameOrigin ||
          url.pathname.startsWith("/auth/") ||
          url.pathname.startsWith("/businesses/") ||
          url.pathname.startsWith("/public/") ||
          url.pathname === "/me" ||
          url.pathname === "/notifications" ||
          url.pathname.startsWith("/notifications/") ||
          url.pathname.startsWith("/reminders/"),
        handler: "NetworkOnly" as const,
      },
    ],
  },
};

export default defineConfig({
  plugins: [react(), tailwindcss(), VitePWA(pwaOptions)],
  server: {
    host: "127.0.0.1",
    port: 5173,
    strictPort: true,
  },
  preview: {
    host: "127.0.0.1",
    port: 5173,
    strictPort: true,
  },
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: ["./src/test/setup.ts"],
    css: false,
  },
});
