import { resolve } from 'node:path';
import { mergeConfig } from 'vite';
import base from './vite.config.ts';

// The site as the end-to-end tests see it: the same pages and code, but serving the small checked-in fixtures in
// e2e/fixtures/public/ instead of the generated (and gitignored) public/. Its own port, so `npm run dev` can run too.
export default mergeConfig(base, {
  publicDir: resolve(import.meta.dirname, 'e2e/fixtures/public'),
  // The player warns about every failed tape, and archive.org always fails here: keep the run's output quiet.
  server: { port: 8766, strictPort: true, forwardConsole: false },
});
