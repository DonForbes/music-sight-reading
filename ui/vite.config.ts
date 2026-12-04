import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'
import { VitePWA } from 'vite-plugin-pwa'

// In development the API runs separately (uvicorn on :8000); proxy /api to it.
export default defineConfig({
  plugins: [
    react(),
    VitePWA({
      // The app asks before reloading into a new version, so a deploy never interrupts a test.
      registerType: 'prompt',
      includeAssets: ['apple-touch-icon-180x180.png', 'logo.svg', 'stave-g-major.svg'],
      manifest: {
        name: 'Sight Reading',
        short_name: 'Sight Reading',
        description: 'Practise reading notes on the stave.',
        start_url: '/',
        scope: '/',
        display: 'standalone',
        theme_color: '#2a78d6',
        background_color: '#f9f9f7',
        icons: [
          { src: 'pwa-192x192.png', sizes: '192x192', type: 'image/png' },
          { src: 'pwa-512x512.png', sizes: '512x512', type: 'image/png' },
          { src: 'maskable-icon-512x512.png', sizes: '512x512', type: 'image/png', purpose: 'maskable' },
        ],
      },
      workbox: {
        globPatterns: ['**/*.{js,css,html,svg,png}'],
        // Verovio's engraver (about 8 MB) is only needed for sight reading, so it isn't part of
        // every install: it is cached the first time a piece is shown instead.
        globIgnores: ['**/verovio-module-*.js'],
        runtimeCaching: [
          {
            urlPattern: /\/assets\/verovio-module-[\w-]+\.js$/,
            handler: 'CacheFirst',
            options: { cacheName: 'verovio', expiration: { maxEntries: 2 } },
          },
          // The piano samples (about 700 KB, public/piano) aren't precached either: they are cached
          // the first time a piece is played.
          {
            urlPattern: /\/piano\/[\w-]+\.mp3$/,
            handler: 'CacheFirst',
            options: { cacheName: 'piano', expiration: { maxEntries: 20 } },
          },
        ],
        // Only the app shell is cached. API responses are per user and must always be fresh, and
        // /api navigations (Google sign-in and its callback) must reach the server, not index.html.
        navigateFallbackDenylist: [/^\/api\//],
      },
    }),
  ],
  server: {
    proxy: {
      '/api': process.env.API_URL ?? 'http://localhost:8000',
    },
  },
})
