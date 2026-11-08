import { resolve } from 'node:path';
import { defineConfig } from 'vite';
import { BACKOFFICE } from './build/pages';

// The back office (back-office design 5): its own page, built into backoffice-dist/ for
// `python -I tools/catalogue.py backoffice` to serve on this machine. Not in dist/ or public/, so never deployed.
export default defineConfig({
  root: resolve(import.meta.dirname, BACKOFFICE.root),
  base: './',
  build: {
    outDir: resolve(import.meta.dirname, BACKOFFICE.outDir),
    emptyOutDir: true,
    rollupOptions: {
      input: Object.fromEntries(
        Object.entries(BACKOFFICE.pages).map(([name, file]) => [
          name,
          resolve(import.meta.dirname, BACKOFFICE.root, file),
        ]),
      ),
    },
  },
});
