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
    await expect(page.locator('#pickEp')).toHaveText('S05 E03');
    await expect(page.locator('#pickMeta')).toHaveText('Channel 2 · 20:04–20:34 · 30m');
    await page.locator('#pickWatch').click();
    await expect(now(page).channel).toHaveText('Channel 2');
    await expect(page.locator('#tunein')).toBeHidden();
  });

  test('picking something later says so, and close closes it', async ({ page }) => {
    await openTv(page);
    await laneProg(page, 1, 'Brassed Off').click();
    await expect(page.locator('#pickTag')).toHaveText('LATER');
    await expect(page.locator('#pickTitle')).toHaveText('Brassed Off');
    await expect(page.locator('#pickKind')).toBeVisible();
    await expect(page.locator('#pickMore .facts')).toHaveText('1996Rated 15');
    await expect(page.locator('#pickWatch')).toHaveText('go to 1');
    await page.locator('#pickClose').click();
    await expect(page.locator('#pick')).toBeHidden();
  });

  test('picking what is on shows what P301 shows for it', async ({ page }) => {
    await openTv(page);
    await expect(now(page).title).toHaveText('The Bill');
    await laneProg(page, 3, 'The Bill').click();
    const pick = page.locator('#pick');
    await expect(page.locator('#pickTitle')).toHaveText(await page.locator('#nowTitle').innerText());
    await expect(page.locator('#pickEp')).toHaveText(await page.locator('#nowEp').innerText());
    await expect(page.locator('#pickSum')).toHaveText(await page.locator('#nowSum').innerText());
    await expect(pick.locator('.facts')).toHaveText('First aired 11-01-1994Rated 12*');
    await expect(page.locator('#nowAired')).toHaveText('First aired 11-01-1994');
    await expect(page.locator('#nowRating')).toHaveText('Rated 12*');
    await expect(pick.locator('.tags')).toHaveText(await page.locator('#nowTags').innerText());
    await expect(pick.locator('.estimate-note')).toHaveText(await page.locator('#nowEstimateNote').innerText());
    await expect(pick.locator('.about-tape a')).toHaveAttribute(
      'href',
      'https://archive.org/details/e2e-the-bill-10x05',
    );
    await expect(pick.locator('.about-show a')).toHaveAttribute('href', 'https://en.wikipedia.org/wiki/The_Bill');
    await expect(page.locator('#showLink')).toHaveAttribute('href', 'https://en.wikipedia.org/wiki/The_Bill');
    await expect(page.locator('#pickKind')).toBeHidden();
  });

  test('a programme from an off-air tape keeps its label and summary', async ({ page }) => {
    await page.clock.setFixedTime(new Date(Date.UTC(2026, 0, 1, 9)));
    await openTv(page, { channel: 1 });
    await laneProg(page, 1, 'Going for a Song').click();
    await expect(page.locator('#pickEp')).toHaveText('');
    await expect(page.locator('#pickSum')).toHaveText('From: BBC One Daytime (12 March 1996)');
    await expect(page.locator('#pickMore .facts')).toHaveText('');
    await expect(page.locator('#pickMore .about-tape a')).toHaveAttribute(
      'href',
      'https://archive.org/details/e2e-bbc1-daytime-1996',
    );
  });

  test('a channel on its own channel hides the watch link', async ({ page }) => {
    await openTv(page);
    await laneProg(page, 3, 'The Bill').click();
    await expect(page.locator('#pickWatch')).toBeHidden();
  });

  test('a one-film channel shows this showing, not a day of repeats run together', async ({ page }) => {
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

  test("a box's second line and hover title come from its details", async ({ page }) => {
    await page.goto('/guide.html');
    const bergerac = page.locator('#grid .col').nth(0).locator('.prog', { hasText: 'Bergerac' });
    await expect(bergerac.locator('.e')).toHaveText('S09 E02 · Fires in the Fall');
    await expect(bergerac).toHaveAttribute('title', '20:02 Bergerac · S09 E02 · Fires in the Fall · PG');
    const film = page.locator('#grid .col').nth(0).locator('.prog', { hasText: 'Brassed Off' });
    await expect(film.locator('.e')).toHaveText('Film · 1996 · 15');
    const ads = page.locator('#grid .col').nth(2).locator('.prog.brk').first();
    await expect(ads.locator('.e')).toHaveText('');
  });

  test('the details box says what P301 says, on lines of its own', async ({ page }) => {
    await page.goto('/guide.html');
    await page.locator('#grid .col').nth(0).locator('.prog', { hasText: 'Bergerac' }).click();
    await expect(page.locator('#dTitle')).toHaveText('Bergerac');
    await expect(page.locator('#dKind')).toBeHidden();
    await expect(page.locator('#dEp')).toHaveText('S09 E02 · Fires in the Fall');
    await expect(page.locator('#dSum')).toHaveText('Bergerac, a fixture for the end-to-end tests.');
    await expect(page.locator('#dFacts')).toHaveText('First aired 05-01-1991 · Rated PG · Crime · Drama');
    await expect(page.locator('#dNote')).toBeHidden();
    await expect(page.locator('#dLinks a', { hasText: 'Archive.org' })).toHaveAttribute(
      'href',
      'https://archive.org/details/e2e-bergerac-9x02',
    );
  });

  test('an estimated rating brings its note; a film its badge', async ({ page }) => {
    await page.goto('/guide.html');
    await page.locator('#grid .col').nth(1).locator('.prog', { hasText: 'Have I Got News' }).click();
    await expect(page.locator('#dFacts')).toContainText('Rated 12*');
    await expect(page.locator('#dNote')).toContainText('rating estimated');
    await page.locator('#grid .col').nth(1).locator('.prog', { hasText: 'Withnail' }).click();
    await expect(page.locator('#dTitle')).toHaveText('Withnail and I');
    await expect(page.locator('#dKind')).toBeVisible();
    await expect(page.locator('#dFacts')).toHaveText('1987 · Rated 15 · Comedy');
  });

  test('"Also on" lists the next airings, and opens one', async ({ page }) => {
    await page.goto('/guide.html');
    await page.locator('#grid .col').nth(1).locator('.prog', { hasText: 'Red Dwarf' }).last().click();
    await expect(page.locator('#dMeta')).toHaveText('Channel 2 · Thursday 22:38–23:08 · 30m');
    const also = page.locator('#dAlso a');
    await expect(also).toHaveText(['Fri 19:00 on 2', 'Fri 19:32 on 2']);
    await also.first().click();
    await expect(page.locator('#tabs button').nth(1)).toHaveAttribute('aria-selected', 'true');
    await expect(page.locator('#dTag')).toHaveText('LATER');
    await expect(page.locator('#dMeta')).toHaveText('Channel 2 · Friday 19:00–19:30 · 30m');
    await expect(page.locator('#dEp')).toHaveText('S03 E01 · Backwards');
  });

  test('a programme from an off-air tape keeps its label and summary', async ({ page }) => {
    await page.goto('/guide.html');
    await page.locator('#earlier').click();
    await page.locator('#grid .col').nth(0).locator('.prog', { hasText: 'Neighbours' }).click();
    await expect(page.locator('#dSum')).toHaveText('From: BBC One Daytime (12 March 1996)');
    await expect(page.locator('#dFacts')).toBeEmpty();
    await expect(page.locator('#dLinks')).toHaveText('About this tape: Archive.org');
  });

  test('the next day shows day two of a two-day loop', async ({ page }) => {
    await page.goto('/guide.html');
    await expect(page.locator('#grid')).toBeVisible(); // the listings are in (the page opens on today once they are)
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
    await page.addInitScript(() => localStorage.setItem('profile', 'preset_1'));
    await page.goto('/guide.html');
    await page.locator('#earlier').click();
    await expect(page.locator('#grid .col').first().locator('.prog.film')).toHaveCount(9);
  });
});

// Phone width: each guide lists one channel at a time, picked from tabs, a row a programme (no time scale).
const PHONE = { width: 375, height: 800 };
const tab = (page: Page, n: number) => page.locator('.chtabs button').nth(n - 1);
const item = (page: Page, list: string, title: string) => page.locator(`${list} .item`, { hasText: title });

test.describe('P302 at phone width', () => {
  test.use({ viewport: PHONE });

  test('lists the channel watched, with what is on now, and no time scale or breaks', async ({ page }) => {
    await openTv(page);
    await expect(page.locator('.chtabs button')).toHaveCount(5);
    await expect(tab(page, 3)).toHaveAttribute('aria-selected', 'true');
    await expect(tab(page, 3)).toHaveClass(/\bwatching\b/);
    await expect(page.locator('#scale')).toBeHidden();
    await expect(page.locator('#lanes .grow')).toHaveCount(0);
    const bill = item(page, '#lanes', 'The Bill');
    await expect(bill).toHaveClass(/\blive\b/);
    await expect(bill.locator('.s')).toHaveText('Now');
    await expect(page.locator('#lanes .item.brk')).toHaveCount(0);
  });

  test('a tab lists another channel; picking from it and watching follows the channel', async ({ page }) => {
    await openTv(page);
    await tab(page, 1).click();
    await expect(tab(page, 1)).toHaveAttribute('aria-selected', 'true');
    await expect(item(page, '#lanes', 'The Bill')).toHaveCount(0);
    await item(page, '#lanes', 'Bergerac').click();
    await expect(page.locator('#pickTitle')).toHaveText('Bergerac');
    await expect(item(page, '#lanes', 'Bergerac')).toHaveClass(/\bsel\b/);
    await page.locator('#pickWatch').click();
    await expect(now(page).channel).toHaveText('Channel 1');
    await expect(tab(page, 1)).toHaveClass(/\bwatching\b/);
  });
});

test.describe('the full TV guide at phone width', () => {
  test.use({ viewport: PHONE });

  test('lists channel 1 from what is on now, in rows that fit their text', async ({ page }) => {
    await page.goto('/guide.html');
    await expect(page.locator('#grid')).toHaveClass(/\bglist\b/);
    await expect(page.locator('#chans')).toBeHidden();
    await expect(page.locator('#grid .col')).toHaveCount(0);
    await expect(tab(page, 1)).toHaveAttribute('aria-selected', 'true');
    const bergerac = item(page, '#grid', 'Bergerac');
    await expect(bergerac).toHaveClass(/\blive\b/);
    await expect(bergerac.locator('.s')).toHaveText('20:02NOW');
    await expect(bergerac.locator('.e')).toHaveText('S09 E02 · Fires in the Fall');
    // Nothing is cut: each row is as tall as its text
    const cut = await page
      .locator('#grid .item')
      .evaluateAll((rows) => rows.filter((r) => r.scrollHeight > r.clientHeight + 1).length);
    expect(cut).toBe(0);
    await expect(page.locator('#grid .item', { hasText: /^Ads|^Continuity/ })).toHaveCount(0);
    await expect(item(page, '#grid', 'EastEnders')).toHaveCount(0);
    await page.locator('#earlier').click();
    await expect(item(page, '#grid', 'EastEnders')).toHaveCount(1);
  });

  test('a tab lists another channel, and ?ch= opens on one', async ({ page }) => {
    await page.goto('/guide.html');
    await tab(page, 2).click();
    await expect(tab(page, 2)).toHaveAttribute('aria-selected', 'true');
    await expect(item(page, '#grid', 'Have I Got News')).toBeVisible();
    await expect(item(page, '#grid', 'Bergerac')).toHaveCount(0);
    await page.goto('/guide.html?ch=3');
    await expect(tab(page, 3)).toHaveAttribute('aria-selected', 'true');
    await expect(item(page, '#grid', 'The Bill')).toBeVisible();
  });

  test('a row opens its details, and "Also on" moves to that day and channel', async ({ page }) => {
    await page.goto('/guide.html');
    await tab(page, 2).click();
    await item(page, '#grid', 'Red Dwarf').last().click();
    await expect(page.locator('#dMeta')).toHaveText('Channel 2 · Thursday 22:38–23:08 · 30m');
    await expect(item(page, '#grid', 'Red Dwarf').last()).toHaveClass(/\bsel\b/);
    await page.locator('#dAlso a').first().click();
    await expect(page.locator('#tabs button').nth(1)).toHaveAttribute('aria-selected', 'true');
    await expect(tab(page, 2)).toHaveAttribute('aria-selected', 'true');
    await expect(page.locator('#dEp')).toHaveText('S03 E01 · Backwards');
  });

  test('widening the window brings back the time grid', async ({ page }) => {
    await page.goto('/guide.html');
    await expect(page.locator('#grid .item').first()).toBeVisible();
    await page.setViewportSize({ width: 1280, height: 800 });
    await expect(page.locator('#grid .col')).toHaveCount(5);
    await expect(page.locator('#chans')).toBeVisible();
    await expect(page.locator('.chtabs')).toBeHidden();
  });
});
