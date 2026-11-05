import { resolve } from 'node:path';
import { defineConfig } from 'vitest/config';

// The pages (TV, guide, catalogue, about, games) share the code in src/. The schedules in public/ are written by tools/catalogue.py.
export default defineConfig({
  server: { port: 8765, strictPort: true },
  preview: { port: 8765, strictPort: true },
  build: {
    rollupOptions: {
      input: {
        tv: resolve(import.meta.dirname, 'index.html'),
        guide: resolve(import.meta.dirname, 'guide.html'),
        about: resolve(import.meta.dirname, 'about.html'),
        catalogue: resolve(import.meta.dirname, 'catalogue.html'),
        title: resolve(import.meta.dirname, 'title.html'),
        games: resolve(import.meta.dirname, 'games.html'),
        stats: resolve(import.meta.dirname, 'stats.html'),
      },
    },
  },
  // (the Pages Function's tests are in tests/, not functions/, which Pages would take for routes)
  test: { include: ['src/**/*.test.ts', 'tests/**/*.test.ts'] },
});
