/// <reference types="vitest" />
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import { VitePWA } from "vite-plugin-pwa";

// API_PROXY lets the dev server reach the API without CORS (docker: http://api:8000).
const target = process.env.API_PROXY ?? "http://localhost:8000";

export default defineConfig({
  plugins: [
    react(),
    VitePWA({
      registerType: "prompt",
      includeAssets: ["favicon.png", "brand/icon-192.png", "brand/icon-512.png"],
      manifest: {
        name: "KLE Tech Exam Management (ISA)",
        short_name: "KLE Exams",
        description: "Exam management system for KLE Technological University with real-time notifications",
        theme_color: "#C8102E",
        background_color: "#ffffff",
        display: "standalone",
        orientation: "portrait",
        scope: "/",
        start_url: "/",
        icons: [
          {
            src: "/brand/icon-192.png",
            sizes: "192x192",
            type: "image/png",
            purpose: "any maskable"
          },
          {
            src: "/brand/icon-512.png",
            sizes: "512x512",
            type: "image/png",
            purpose: "any maskable"
          }
        ],
        categories: ["education", "productivity"],
        shortcuts: [
          {
            name: "Student Portal",
            short_name: "Student",
            description: "View exam schedule and seat allocation",
            url: "/student",
            icons: [{ src: "/brand/icon-192.png", sizes: "192x192" }]
          },
          {
            name: "Faculty Portal",
            short_name: "Faculty",
            description: "View duty assignments",
            url: "/faculty",
            icons: [{ src: "/brand/icon-192.png", sizes: "192x192" }]
          }
        ],
        screenshots: []
      },
      workbox: {
        globPatterns: ["**/*.{js,css,html,ico,png,svg,woff2}"],
        runtimeCaching: [
          {
            urlPattern: /^https:\/\/fonts\.googleapis\.com\/.*/i,
            handler: "CacheFirst",
            options: {
              cacheName: "google-fonts-cache",
              expiration: { maxEntries: 10, maxAgeSeconds: 60 * 60 * 24 * 365 },
              cacheableResponse: { statuses: [0, 200] }
            }
          },
          {
            urlPattern: /\/api\/.*/i,
            handler: "NetworkFirst",
            options: {
              cacheName: "api-cache",
              expiration: { maxEntries: 100, maxAgeSeconds: 60 * 5 },
              networkTimeoutSeconds: 10
            }
          }
        ],
        // Import our custom service worker for push notifications
        importScripts: ["/sw.js"]
      },
      devOptions: {
        enabled: true,
        type: "module"
      }
    })
  ],
  server: { port: 5173, proxy: { "/api": { target, changeOrigin: true } } },
  test: { environment: "jsdom", globals: true, setupFiles: ["./src/test/setup.ts"], css: false },
});
