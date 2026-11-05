// Stars (favourites): toggled from P302, the full guide, the catalogue and title pages, kept per preset, and
// followed by the TV as they start. Times are on the fixtures' loop (see fixtures/README.md).
import { type Page } from '@playwright/test';
import { onLoop } from './support/clock';
import { readFavs, seedFavs } from './support/stars';
import { expect, test } from './support/test';
import { now, openTv, tuneIn } from './support/tv';

const laneProg = (page: Page, n: number, title: string) =>
  page
    .locator('#lanes .grow')
    .nth(n - 1)
    .locator('.prog', { hasText: title });
const guideProg = (page: Page, n: number, title: string) =>
  page
    .locator('#grid .col')
    .nth(n - 1)
    .locator('.prog', { hasText: title });

test.describe('starring', () => {
  test('a star in P302 favourites that episode, for this preset only', async ({ page }) => {
    await openTv(page);
    const bergerac = laneProg(page, 1, 'Bergerac');
    await bergerac.locator('button.star').click();
    await expect(bergerac.locator('button.star')).toHaveAttribute('aria-pressed', 'true');
    await expect(bergerac).toHaveClass(/\bstarred\b/);
    expect(await readFavs(page, 'preset_0')).toEqual([{ key: 'bergerac', ep: 'bergerac 9x02' }]);

    await page.locator('#profileMenu summary').click();
    await page.getByRole('button', { name: 'Preset 2' }).click();
    await expect(page.locator('#profileMenu summary')).toHaveText('Preset 2');
    expect(await readFavs(page, 'preset_2')).toEqual([]);
    expect(await readFavs(page, 'preset_0')).toHaveLength(1);
  });

  test('a second click takes the star off', async ({ page }) => {
    await openTv(page);
    const star = laneProg(page, 1, 'Bergerac').locator('button.star');
    await star.click();
    await star.click();
    await expect(star).toHaveAttribute('aria-pressed', 'false');
    expect(await readFavs(page, 'preset_0')).toEqual([]);
  });

  test('a star in the full guide shows in P302', async ({ page }) => {
    await page.goto('/guide.html');
    await guideProg(page, 2, 'Have I Got News for You').locator('button.star').click();
    await page.goto('/');
    await expect(laneProg(page, 2, 'Have I Got News for You')).toHaveClass(/\bstarred\b/);
  });

  test('a whole show starred in the catalogue stars every airing of it', async ({ page }) => {
    await page.goto('/catalogue.html');
    await page.locator('#search').fill('red dwarf');
    await page.locator('#rows tr').first().locator('button.star').click();
    expect(await readFavs(page, 'preset_0')).toEqual([{ key: 'red dwarf' }]);
    await page.goto('/guide.html');
    await page.locator('#earlier').click();
    await expect(guideProg(page, 2, 'Red Dwarf')).toHaveCount(3);
    await expect(page.locator('#grid .col').nth(1).locator('.prog.starred')).toHaveCount(3);
  });

  test("a title page's star ticks every episode, and unticks them", async ({ page }) => {
    await page.goto('/title.html?t=tvmaze-e2e-red-dwarf');
    const showStar = page.locator('#title button.title-fav');
    await showStar.click();
    await expect(showStar).toHaveAttribute('aria-pressed', 'true');
    await page.locator('#title details.group summary').first().click();
    await expect(page.locator('#title details.group').first().locator('button.star[aria-pressed="true"]')).toHaveCount(
      6,
    );
    expect(await readFavs(page, 'preset_0')).toHaveLength(8); // the show, and its seven listed episodes
    await showStar.click();
    expect(await readFavs(page, 'preset_0')).toEqual([]);
  });

  test('an episode starred on its title page is starred in the guides', async ({ page }) => {
    // Known bug: the title page keys an episode favourite by its listed title ("polymorph"), the guides by the
    // upload's episode label ("red dwarf 3x03"), so they never meet. Remove this line once they share a key.
    test.fail();
    await page.goto('/title.html?t=tvmaze-e2e-red-dwarf');
    await page.locator('#title details.group summary').first().click();
    await page.getByRole('button', { name: 'Favourite Polymorph' }).click();
    await page.goto('/guide.html');
    await page.locator('#earlier').click();
    await expect(guideProg(page, 2, 'Red Dwarf').nth(2)).toHaveClass(/\bstarred\b/);
  });

  test('a programme already over has no star in the full guide', async ({ page }) => {
    await page.goto('/guide.html');
    await page.locator('#earlier').click();
    await expect(guideProg(page, 1, 'EastEnders')).toHaveClass(/\bpast\b/);
    await expect(guideProg(page, 1, 'EastEnders').locator('button.star')).toHaveCount(0);
  });
});

test.describe('kept per build', () => {
  test('a changed build stamp wipes the preset’s favourites, and the TV stays put', async ({ page }) => {
    await seedFavs(page, 'preset_0', [{ key: 'bergerac' }], '2025-12-01T00:00:00+00:00');
    await openTv(page);
    await expect(now(page).channel).toHaveText('Channel 3');
    await expect.poll(() => readFavs(page, 'preset_0')).toEqual([]);
    await expect(now(page).channel).toHaveText('Channel 3');
  });
});

test.describe('following stars', () => {
  test('on load, the TV moves to a favourite on air now', async ({ page }) => {
    await seedFavs(page, 'preset_0', [{ key: 'bergerac' }]);
    await openTv(page);
    await expect(now(page).channel).toHaveText('Channel 1');
    await expect(now(page).title).toHaveText('Bergerac');
  });

  test('the caption names the favourite it moved to', async ({ page }) => {
    // Known bug: the caption reads the slot's own title, which most episodes don't have ("title": null), so it
    // says "★ Channel 1". Remove this line once it names the programme.
    test.fail();
    await seedFavs(page, 'preset_0', [{ key: 'bergerac' }]);
    await openTv(page);
    await expect(page.locator('#caption')).toHaveText('★ Bergerac');
  });
});

test.describe('following stars while watching', () => {
  test.use({ now: onLoop(20, 58) });

  test('changes to a favourite as it starts on another channel', async ({ page }) => {
    await seedFavs(page, 'preset_0', [{ key: 'brassed off' }]);
    await openTv(page); // channel 3, The Bill's over: Zulu
    await tuneIn(page);
    await expect(now(page).channel).toHaveText('Channel 3');
    await page.clock.fastForward('04:30'); // Brassed Off starts on 1 at 21:02
    await expect(now(page).channel).toHaveText('Channel 1');
    await expect(page.locator('#caption')).toContainText('★');
    await expect(page.locator('#caption')).toContainText('Brassed Off');
  });

  test('leaves a favourite you are watching alone', async ({ page }) => {
    await seedFavs(page, 'preset_0', [{ key: 'zulu' }, { key: 'brassed off' }]);
    await openTv(page);
    await tuneIn(page);
    await expect(now(page).title).toHaveText('Zulu');
    await page.clock.fastForward('04:30');
    await expect(page.locator('#caption')).not.toContainText('Brassed Off');
    await expect(now(page).channel).toHaveText('Channel 3');
  });

  test('changing away from a followed favourite is not undone', async ({ page }) => {
    await seedFavs(page, 'preset_0', [{ key: 'brassed off' }]);
    await openTv(page);
    await tuneIn(page);
    await page.clock.fastForward('04:30');
    await expect(now(page).channel).toHaveText('Channel 1');
    await page.keyboard.press('4');
    await expect(now(page).channel).toHaveText('Channel 4');
    await page.clock.fastForward('01:00');
    await expect(now(page).channel).toHaveText('Channel 4');
  });
});
