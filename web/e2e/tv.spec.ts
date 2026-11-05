// The TV page: channels, P301 and the clock, against preset_0 (see fixtures/README.md). No video ever plays: archive.org
// answers 404, so a tuned-in set shows the apology card, and P301 moves on as the clock passes each slot's end.
import { onLoop } from './support/clock';
import { expect, test } from './support/test';
import { now, openTv, recordVideoSources, tuneIn } from './support/tv';

test.describe('channels', () => {
  test('starts on channel 3 behind Tune In, showing what is on now', async ({ page }) => {
    await openTv(page);
    await expect(page.locator('#tunein')).toBeVisible();
    await expect(now(page).channel).toHaveText('Channel 3');
    await expect(now(page).title).toHaveText('The Bill');
  });

  test('?ch= picks the channel', async ({ page }) => {
    await openTv(page, { query: '?ch=2' });
    await expect(now(page).channel).toHaveText('Channel 2');
    await expect(now(page).title).toHaveText('Have I Got News for You');
  });

  test('the first key only tunes in; number keys then change channel', async ({ page }) => {
    await openTv(page);
    await expect(now(page).title).toHaveText('The Bill');
    await page.keyboard.press('1');
    await expect(page.locator('#tunein')).toBeHidden();
    await expect(now(page).channel).toHaveText('Channel 3');

    await page.keyboard.press('1');
    await expect(now(page).channel).toHaveText('Channel 1');
    await expect(now(page).title).toHaveText('Bergerac');
    await expect(page.locator('#osd')).toHaveText('1');

    await page.keyboard.press('4');
    await expect(now(page).title).toHaveText('Father Ted');
  });

  test('C+ and PgUp wrap from 5 to 1; C− and PgDn wrap from 1 to 5', async ({ page }) => {
    await openTv(page, { channel: 5 });
    await expect(now(page).channel).toHaveText('Channel 5');
    await page.locator('#chUp').click();
    await expect(now(page).channel).toHaveText('Channel 1');
    await page.locator('#chDown').click();
    await expect(now(page).channel).toHaveText('Channel 5');
    await page.keyboard.press('PageUp');
    await expect(now(page).channel).toHaveText('Channel 1');
    await page.keyboard.press('PageDown');
    await expect(now(page).channel).toHaveText('Channel 5');
  });

  test('the channel is remembered after a reload', async ({ page }) => {
    await openTv(page);
    await tuneIn(page);
    await page.keyboard.press('2');
    await expect(now(page).channel).toHaveText('Channel 2');
    await page.reload();
    await expect(now(page).channel).toHaveText('Channel 2');
  });
});

test.describe('P301 and the clock', () => {
  test('shows the episode, its times and an estimated rating with its note', async ({ page }) => {
    await openTv(page);
    await expect(now(page).episode).toHaveText('S10 E05 · Night Shift');
    await expect(now(page).meta).toHaveText('20:03–20:30');
    await expect(now(page).rating).toHaveText('Rated 12*');
    await expect(now(page).estimate).toBeVisible();
    await expect(now(page).estimate).toContainText('rating estimated');
  });

  test('a confirmed rating has no star and no note', async ({ page }) => {
    await openTv(page, { channel: 1 });
    await expect(now(page).rating).toHaveText('Rated PG');
    await expect(now(page).estimate).toBeHidden();
  });

  test('moves on to the break, then the film, as the clock passes', async ({ page }) => {
    await openTv(page);
    await tuneIn(page);
    await expect(now(page).title).toHaveText('The Bill');
    await page.clock.fastForward('20:30');
    await expect(now(page).title).toHaveText('Advertisements');
    await page.clock.fastForward('04:00');
    await expect(now(page).title).toHaveText('Zulu');
    await expect(page.locator('#nowKind')).toBeVisible();
  });
});

test.describe('day two of a two-day loop', () => {
  test.use({ now: onLoop(20, 10, 0, 1) });

  test('shows its own programmes', async ({ page }) => {
    await openTv(page, { channel: 4 });
    await expect(now(page).title).toHaveText('Spaced');
  });
});

test.describe('the set', () => {
  test('asks archive.org for the file from where the clock is', async ({ page, net }) => {
    const sources = await recordVideoSources(page);
    await openTv(page);
    await tuneIn(page);
    await expect(page.locator('#cardMsg')).toHaveText('We apologise for the break in transmission');
    expect(net.archive[0]).toBe('https://archive.org/download/e2e-the-bill-10x05/The%20Bill%2010x05.mp4');
    // 7 minutes into The Bill, plus the player's first guess at how long a seek takes (6s)
    const src = (await sources()).find((s) => s.includes('e2e-the-bill'))!;
    const t = Number(/#t=([\d.]+)$/.exec(src)![1]);
    expect(t).toBeGreaterThanOrEqual(426);
    expect(t).toBeLessThan(436);
  });

  test('a closed channel shows when transmission resumes, and asks archive.org for nothing', async ({ page, net }) => {
    await openTv(page, { channel: 5 });
    await expect(now(page).title).toHaveText('Closedown');
    await tuneIn(page);
    await expect(page.locator('#cardMsg')).toHaveText('Transmission resumes at 07:00');
    expect(net.archive).toEqual([]);
  });
});
