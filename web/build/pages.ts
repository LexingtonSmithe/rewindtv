// What each Vite build takes in and writes out, as plain data, so a unit test can check the two never meet: the site's
// pages (built by `npm run build` into dist/, which `npm run deploy` uploads) and the back office (built by
// `npm run build:backoffice` into backoffice-dist/, served on the owner's machine and never deployed).

/** The site's pages: vite.config.ts's inputs. */
export const SITE_PAGES = {
  tv: 'index.html',
  guide: 'guide.html',
  about: 'about.html',
  catalogue: 'catalogue.html',
  title: 'title.html',
  games: 'games.html',
  stats: 'stats.html',
} as const;

/** The back office: its own root and its own output, outside dist/ and public/ (back-office R1.4). */
export const BACKOFFICE = {
  root: 'backoffice',
  outDir: 'backoffice-dist',
  /** Its pages, relative to its root: adding a title, and a held title's values (title-values R4.2). */
  pages: { add: 'index.html', values: 'values.html' },
} as const;
