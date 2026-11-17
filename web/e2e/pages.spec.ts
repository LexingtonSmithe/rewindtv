// The Teletext menu, and the simple pages it reaches.
import { expect, test } from './support/test';
import { openTv } from './support/tv';

test.describe('the Teletext menu', () => {
  for (const [name, path] of [
    ['TV Guide', '/guide.html'],
    ['Catalogue', '/catalogue.html'],
    ['Games', '/games.html'],
    ['Stats', '/stats.html'],
    ['Customise', '/customise.html'],
    ['About', '/about.html'],
  ] as const) {
    test(`reaches ${name}`, async ({ page }) => {
      await openTv(page);
      await page.locator('details.menu', { hasText: 'Teletext' }).locator('summary').click();
      await page.getByRole('link', { name, exact: true }).first().click();
      await expect(page).toHaveURL(new RegExp(`${path}$`));
    });
  }

  test('lists About last', async ({ page }) => {
    await openTv(page);
    await expect(page.locator('details.menu', { hasText: 'Teletext' }).locator('.menu-items a')).toHaveText([
      'TV Guide',
      'Catalogue',
      'Games',
      'Stats',
      'Customise',
      'About',
    ]);
    await expect(page.locator('.nav > a')).toHaveText(['TV', 'Video', 'PC']);
  });

  test('closes on a click elsewhere', async ({ page }) => {
    await openTv(page);
    const menu = page.locator('details.menu', { hasText: 'Teletext' });
    await menu.locator('summary').click();
    await expect(menu).toHaveAttribute('open', '');
    await page.locator('footer').click();
    await expect(menu).not.toHaveAttribute('open');
  });
});

test.describe('Stats', () => {
  test("shows the current preset's numbers", async ({ page }) => {
    await page.goto('/stats.html');
    await expect(page.locator('#tiles')).toContainText('1,234hours of television');
    await expect(page.locator('#tiles')).toContainText('18episodes');
    await expect(page.locator('#channels tr')).toHaveCount(6);
    await expect(page.locator('#channels')).toContainText('07:00–19:00');
    await expect(page.locator('#channels')).toContainText('2 days');
    await expect(page.locator('#updated')).toHaveText('updated 1 Jan 2026');
  });

  test('a preset that was never built has no statistics', async ({ page }) => {
    await page.addInitScript(() => localStorage.setItem('profile', 'preset_5'));
    await page.goto('/stats.html');
    await expect(page.locator('#tiles')).toContainText('statistics unavailable');
  });

  test('changing preset there stays on Stats, with the new numbers', async ({ page }) => {
    await page.goto('/stats.html');
    await expect(page.locator('#channels tr')).toHaveCount(6);
    await page.locator('#profileMenu summary').click();
    await page.getByRole('button', { name: 'Preset 4' }).click();
    await expect(page).toHaveURL(/\/stats\.html$/);
    await expect(page.locator('#profileMenu summary')).toHaveText('Preset 4');
    await expect(page.locator('#channels tr')).toHaveCount(2);
    await expect(page.locator('#channels')).toContainText('18:00–02:00');
  });
});

test.describe('About and Games', () => {
  test('About loads its schedule rules', async ({ page }) => {
    await page.goto('/about.html');
    await expect(page.locator('#rDay')).toHaveText('4');
  });

  test('Games loads', async ({ page }) => {
    await page.goto('/games.html');
    await expect(page.getByText('P500')).toBeVisible();
  });
});
