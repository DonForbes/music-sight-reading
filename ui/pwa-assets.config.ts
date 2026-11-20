import { defineConfig, minimal2023Preset } from '@vite-pwa/assets-generator/config'

// Generates the PWA icons in public/ from the logo: `pnpm generate-pwa-assets`.
// The logo's own blue fills the padding, so maskable and Apple icons have no white edges.
export default defineConfig({
  headLinkOptions: { preset: '2023' },
  preset: {
    ...minimal2023Preset,
    maskable: { ...minimal2023Preset.maskable, resizeOptions: { background: '#2a78d6' } },
    apple: { ...minimal2023Preset.apple, padding: 0.1, resizeOptions: { background: '#2a78d6' } },
  },
  images: ['public/logo.svg'],
})
