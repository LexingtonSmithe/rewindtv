// Favourites (stars) as lib/stars.ts keeps them: localStorage['favourites:<preset>'] = {stamp, items}.
import { type Page } from '@playwright/test';

export interface Fav {
  key: string;
  ep?: string;
}

/** preset_0's build stamp in the fixtures: favourites stored under it are kept. */
export const PRESET_0_STAMP = '2026-01-01T00:00:00+00:00';

/** Favourites in place before the page loads (once, so a reload keeps what the page did with them). */
export async function seedFavs(page: Page, preset: string, items: Fav[], stamp: string | null = PRESET_0_STAMP) {
  await page.addInitScript(
    ([key, value]) => {
      if (!sessionStorage.getItem('e2e-seeded')) {
        localStorage.setItem(key, value);
        sessionStorage.setItem('e2e-seeded', '1');
      }
    },
    [`favourites:${preset}`, JSON.stringify({ stamp, items })] as const,
  );
}

/** A preset's favourites as the page has stored them. */
export async function readFavs(page: Page, preset: string): Promise<Fav[]> {
  return page.evaluate((key) => {
    const raw = localStorage.getItem(key);
    return raw ? ((JSON.parse(raw) as { items: Fav[] }).items ?? []) : [];
  }, `favourites:${preset}`);
}
