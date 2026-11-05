// The guides: P302 on the TV page (the next three hours) and the full TV guide (a column per channel, a day at a
// time). Times are on the fixtures' loop, starting 20:10 on Thursday 1 January (see fixtures/README.md).
import { type Page } from '@playwright/test';
import { expect, test } from './support/test';
import { now, openTv } from './support/tv';

const PRESETS = ['preset_0', 'preset_1', 'preset_2', 'preset_3', 'preset_4', 'preset_5'];

/** A programme in P302's lane for channel n, by its title. */
const lane = (page: Page, n: number) => page.locator('#lanes .grow').nth(n - 1);
const laneProg = (page: Page, n: number, title: string) => lane(page, n).locator('.prog', { hasText: title });

test.describe('P302, the mini guide', () => {
  test('has a lane per channel, the one watched marked', async ({ page }) => {
    await openTv(page);
    await expect(page.locator('#lanes .grow')).toHaveCount(5);
    await expect(lane(page, 3)).toHaveClass(/\bon\b/);
    await expect(laneProg(page, 3, 'The Bill')).toBeVisible();
    await expect(laneProg(page, 1, 'Bergerac')).toBeVisible();
  });

  test('picking what is on now shows it, and watch changes channel', async ({ page }) => {
    await openTv(page);
    await laneProg(page, 2, 'Have I Got News for You').click();
    await expect(page.locator('#pick')).toBeVisible();
    await expect(page.locator('#pickTag')).toHaveText('NOW');
    await expect(page.locator('#pickTitle')).toHaveText('Have I Got News for You');
    await expect(page.locator('#pickEp')).toHaveText('5x03');
    await expect(page.locator('#pickMeta')).toHaveText('Channel 2 · 20:04–20:34 · 30m');
    await page.locator('#pickWatch').click();
    await expect(now(page).channel).toHaveText('Channel 2');
    await expect(page.locator('#tunein')).toBeHidden();
  });

  test('picking something later says so, and close closes it', async ({ page }) => {
    await openTv(page);
    await laneProg(page, 1, 'Brassed Off').click();
    await expect(page.locator('#pickTag')).toHaveText('LATER');
    await expect(page.locator('#pickTitle')).toHaveText('Brassed Off (1996)');
    await expect(page.locator('#pickWatch')).toHaveText('go to 1');
    await page.locator('#pickClose').click();
    await expect(page.locator('#pick')).toBeHidden();
  });

  test('a channel on its own channel hides the watch link', async ({ page }) => {
    await openTv(page);
    await laneProg(page, 3, 'The Bill').click();
    await expect(page.locator('#pickWatch')).toBeHidden();
  });

  test('a one-film channel shows this showing, not a day of repeats run together', async ({ page }) => {
    // Known bug: blocks.programmeBlocks joins back-to-back showings of one film into a single block (see
    // filmSpan in profiles.spec.ts). Remove this line once it's fixed.
    test.fail();
    await openTv(page, { preset: 'preset_1', channel: 1 });
    await expect(laneProg(page, 1, 'Zulu')).toHaveAttribute('title', '20:03 · Zulu (1964) (2h 27m)');
  });
});

test.describe('the full TV guide', () => {
  test('has tabs for today and the six days after, and a link per channel', async ({ page }) => {
    await page.goto('/guide.html');
    await expect(page.locator('#tabs button')).toHaveCount(7);
    const today = page.locator('#tabs button').first();
    await expect(today).toHaveText('Thu1 Jan');
    await expect(today).toHaveAttribute('aria-selected', 'true');
    await expect(page.locator('#chans a')).toHaveCount(5);
    await expect(page.locator('#chans a').first()).toHaveAttribute('href', 'index.html?ch=1');
  });

  test('today starts at what is on now; earlier programmes fold out', async ({ page }) => {
    await page.goto('/guide.html');
    const ch1 = page.locator('#grid .col').first();
    await expect(ch1.locator('.prog', { hasText: 'Bergerac' })).toBeVisible();
    await expect(ch1.locator('.prog', { hasText: 'EastEnders' })).toHaveCount(0);
    await page.locator('#earlier').click();
    await expect(ch1.locator('.prog', { hasText: 'EastEnders' })).toHaveCount(1);
    await expect(page.locator('#earlier')).toHaveText('▼ Hide earlier programmes');
  });

  test('breaks show as Ads on ITV and Continuity on the BBC', async ({ page }) => {
    await page.goto('/guide.html');
    await expect(page.locator('#grid .col').nth(2).locator('.prog.brk').first()).toContainText('Ads');
    await expect(page.locator('#grid .col').nth(0).locator('.prog.brk').first()).toContainText('Continuity');
  });

  test("a programme's details, and Watch takes you to its channel", async ({ page }) => {
    await page.goto('/guide.html');
    await page.locator('#grid .col').first().locator('.prog', { hasText: 'Bergerac' }).click();
    await expect(page.locator('#detail')).toBeVisible();
    await expect(page.locator('#dTag')).toHaveText('NOW');
    await expect(page.locator('#dTitle')).toHaveText('Bergerac');
    await expect(page.locator('#dMeta')).toHaveText('Channel 1 · Thursday 20:02–21:00 · 58m');
    await expect(page.locator('#dWatch')).toHaveText('Watch now on 1');
    await page.locator('#dWatch').click();
    await expect(page).toHaveURL(/index\.html\?ch=1$/);
    await expect(now(page).channel).toHaveText('Channel 1');
  });

  test('the next day shows day two of a two-day loop', async ({ page }) => {
    await page.goto('/guide.html');
    await page.locator('#tabs button').nth(1).click();
    await expect(page.locator('#grid .col').nth(3).locator('.prog', { hasText: 'Spaced' })).toHaveCount(1);
    await expect(page.locator('#earlier')).toBeHidden();
  });

  for (const preset of PRESETS)
    test(`${preset} lays out every channel without errors`, async ({ page }) => {
      const errors: string[] = [];
      page.on('console', (m) => m.type() === 'error' && errors.push(m.text()));
      await page.addInitScript((p) => localStorage.setItem('profile', p), preset);
      await page.goto('/guide.html');
      await expect(page.locator('#grid')).toBeVisible();
      await expect(page.locator('#grid .col')).toHaveCount(5);
      expect(errors.filter((e) => !e.includes('404'))).toEqual([]);
    });

  test('a one-film channel lists each showing', async ({ page }) => {
    // Known bug: programmeBlocks joins back-to-back showings of one film into one block. Remove once fixed.
    test.fail();
    await page.addInitScript(() => localStorage.setItem('profile', 'preset_1'));
    await page.goto('/guide.html');
    await page.locator('#earlier').click();
    await expect(page.locator('#grid .col').first().locator('.prog.film')).toHaveCount(9);
  });
});
