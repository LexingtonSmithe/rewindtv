// Helpers for Rewind Video: the shop (video.html) and the VCR (vhs.html), against e2e/fixtures/public/vhs/.
import { type Page } from '@playwright/test';
import type { Tape } from '../../src/lib/tape.ts';

/** The rentals' storage key (src/lib/rental.ts). */
export const RENTALS = 'rewind.vhs';

/** Where the film starts on a rented tape of Hook: warning (6s), the cartoon (420s), the advert (30s), the card (6s). */
export const HOOK_FILM_AT = 462;

/** A tape of Hook as renting it from the shop makes one, `position` seconds in. */
export function hookTape(position = 0): Tape {
  const card = (start: number, text: string) => ({ kind: 'card' as const, start, length: 6, text });
  return {
    v: 1,
    film: 'film:e2e-hook',
    position,
    rentedAt: '2026-01-01T20:00:00.000Z',
    pieces: [
      card(0, 'WARNING'),
      { kind: 'cartoon', start: 6, length: 420, id: 'e2e-looney-duck-amuck', file: 'Duck Amuck.mp4' },
      { kind: 'advert', start: 426, length: 30, id: 'e2e-advert-1991', file: 'Advert.mp4' },
      card(456, 'FEATURE PRESENTATION'),
      { kind: 'film', start: HOOK_FILM_AT, length: 5400, id: 'e2e-hook', file: 'Hook.mp4', text: 'Hook' },
    ],
    box: {
      key: 'film:e2e-hook',
      name: 'Hook',
      year: 1991,
      rating: 'PG',
      runtime: 90,
      copy: { id: 'e2e-hook', file: 'Hook.mp4', length: 5400 },
      info: { kind: 'film', show: 'Hook', year: 1991, rating: 'PG', tags: ['Adventure'], archive: { id: 'e2e-hook' } },
    },
  };
}

/** Starts the visit with `tape` out (once: a later page in the same test sees whatever the site kept). */
export async function withTapeOut(page: Page, tape: Tape): Promise<void> {
  await page.addInitScript(
    ([key, value]) => {
      if (sessionStorage.getItem('e2e-rentals-set')) return;
      sessionStorage.setItem('e2e-rentals-set', '1');
      localStorage.setItem(key, value);
    },
    [RENTALS, JSON.stringify({ out: tape, shelf: {} })] as const,
  );
}

/** What the site has kept of the viewer's rentals. */
export async function rentals(page: Page): Promise<{ out: Tape | null; shelf: Record<string, Tape> }> {
  return page.evaluate((key) => JSON.parse(localStorage.getItem(key) ?? '{"out":null,"shelf":{}}'), RENTALS);
}

/** A shelf, by its sign. */
export const shelf = (page: Page, name: string) => page.locator('.shelf', { hasText: name });
