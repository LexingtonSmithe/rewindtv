// The `test` every spec uses: Playwright's, with the network fenced off and the clock fixed before the page loads.
//
// - Only the local e2e server is reached. archive.org (and its subdomains: the PC's emulator loader and files) is
//   answered with a 404 (so a tuned-in TV shows the apology card, and a PC game says its emulator didn't load), Google Fonts with nothing, and Turnstile's script with a fake (fakeTurnstile below). Any other request
//   outside fails the test, naming it.
// - The clock starts at `now` (default: 20:10 on the loop's first day), so every viewer-facing time is known.
// - An uncaught error in the page fails the test.
import { type Page, type Route, test as base, expect } from '@playwright/test';
import { onLoop } from './clock';

/** How the fake Turnstile behaves: hands over a token, or its script fails to load. */
export type TurnstileMode = 'pass' | 'fail';

export interface Net {
  /** Every archive.org address the page asked for, in order. */
  archive: string[];
}

interface Options {
  now: Date;
  turnstile: TurnstileMode;
}

/** The token the fake Turnstile hands over. */
export const TOKEN = 'e2e-token';

/** A stand-in for Cloudflare's api.js: renders nothing and hands the callback a token straight away. */
const fakeTurnstile = `window.turnstile = {
  render(el, options) { setTimeout(() => options.callback && options.callback(${JSON.stringify(TOKEN)}), 0); return 'e2e-widget'; },
  reset() {},
};`;

async function fence(page: Page, origin: string, turnstile: TurnstileMode, net: Net, strays: string[]): Promise<void> {
  await page.context().route('**/*', (route: Route) => {
    const url = new URL(route.request().url());
    if (url.origin === origin) return route.continue();
    if (url.hostname.endsWith('.archive.org')) {
      net.archive.push(url.href);
      return route.fulfill({ status: 404, body: '' });
    }
    switch (url.hostname) {
      case 'archive.org':
        net.archive.push(url.href);
        return route.fulfill({ status: 404, body: '' });
      case 'fonts.googleapis.com':
        return route.fulfill({ status: 200, contentType: 'text/css', body: '' });
      case 'fonts.gstatic.com':
        return route.abort();
      case 'challenges.cloudflare.com':
        return turnstile === 'pass'
          ? route.fulfill({ status: 200, contentType: 'text/javascript', body: fakeTurnstile })
          : route.abort();
      default:
        strays.push(url.href);
        return route.abort();
    }
  });
}

export const test = base.extend<Options & { net: Net }>({
  now: [onLoop(20, 10), { option: true }],
  turnstile: ['pass', { option: true }],
  // Playwright reads a fixture's dependencies from this pattern, so it must be one, even when empty.
  // eslint-disable-next-line no-empty-pattern
  net: async ({}, use) => {
    await use({ archive: [] });
  },
  page: async ({ page, now, turnstile, net, baseURL }, use) => {
    const strays: string[] = [];
    const errors: string[] = [];
    await fence(page, new URL(baseURL!).origin, turnstile, net, strays);
    await page.clock.install({ time: now });
    page.on('pageerror', (e) => errors.push(e.message));
    await use(page);
    expect(strays, 'requests outside the e2e server').toEqual([]);
    expect(errors, 'uncaught errors in the page').toEqual([]);
  },
});

export { expect };
