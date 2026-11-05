// Helpers for the TV page (index.html).
import { type Page, expect } from '@playwright/test';

export const now = (page: Page) => ({
  channel: page.locator('.now [data-chan]'),
  title: page.locator('#nowTitle'),
  episode: page.locator('#nowEp'),
  meta: page.locator('#nowMeta'),
  rating: page.locator('#nowRating'),
  estimate: page.locator('#nowEstimateNote'),
});

/** Opens the TV with a preset chosen (as if picked from the menu before) and, optionally, a channel. */
export async function openTv(page: Page, opts: { preset?: string; channel?: number; query?: string } = {}) {
  await page.addInitScript(
    ([preset, channel]) => {
      if (preset) localStorage.setItem('profile', preset);
      if (channel) localStorage.setItem('channel', String(channel));
    },
    [opts.preset ?? '', opts.channel ?? 0] as const,
  );
  await page.goto(`/${opts.query ?? ''}`);
}

/** Tunes in (as a viewer's first click does), then waits for the set to be on. */
export async function tuneIn(page: Page) {
  await page.locator('#tunein').click();
  await expect(page.locator('#tunein')).toBeHidden();
}

/**
 * Records every address given to the two <video> elements, fragment and all (the player clears a failed one, and
 * the request itself carries no fragment). Call before the page loads.
 */
export async function recordVideoSources(page: Page) {
  await page.addInitScript(() => {
    const seen: string[] = [];
    (window as unknown as { videoSources: string[] }).videoSources = seen;
    const desc = Object.getOwnPropertyDescriptor(HTMLMediaElement.prototype, 'src')!;
    Object.defineProperty(HTMLMediaElement.prototype, 'src', {
      ...desc,
      set(this: HTMLMediaElement, v: string) {
        seen.push(v);
        desc.set!.call(this, v);
      },
    });
  });
  return () => page.evaluate(() => (window as unknown as { videoSources: string[] }).videoSources);
}
