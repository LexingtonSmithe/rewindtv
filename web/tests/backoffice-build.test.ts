import { describe, expect, it } from 'vitest';
import { BACKOFFICE, SITE_PAGES } from '../build/pages';

// back-office design 5, R1.4: `npm run deploy` uploads dist/, built from the site's pages only, so the back office
// must never be one of them, and its own build must never land in dist/ or public/.
describe('the back office build is kept out of the deploy', () => {
  it('takes none of the site build inputs from the back office', () => {
    for (const file of Object.values(SITE_PAGES)) {
      expect(file.startsWith(`${BACKOFFICE.root}/`)).toBe(false);
      expect(file.startsWith(BACKOFFICE.outDir)).toBe(false);
    }
  });

  it('builds outside dist and public', () => {
    const out = BACKOFFICE.outDir.replace(/\\/g, '/');
    expect(out).not.toBe('dist');
    expect(out.startsWith('dist/')).toBe(false);
    expect(out === 'public' || out.startsWith('public/')).toBe(false);
    expect(out).not.toBe(BACKOFFICE.root);
  });

  it('builds each of its pages', () => {
    expect(Object.values(BACKOFFICE.pages)).toEqual([
      'index.html',
      'titles.html',
      'excluded.html',
      'reports.html',
      'quiz.html',
    ]);
  });
});
