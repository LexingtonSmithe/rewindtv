// Accessibility: every page passes axe's WCAG 2.2 A and AA rules in the default theme, with its data drawn and
// with the header's menus open.
import { expectAccessible, PAGES } from './support/axe';
import { expect, test } from './support/test';

test.describe('accessibility', () => {
  for (const { name, path, ready } of PAGES) {
    test(`${name} passes WCAG 2.2 AA`, async ({ page }) => {
      await page.goto(path);
      await expect(page.locator(ready).first()).toBeVisible();
      await expectAccessible(page);
    });
  }

  test('the Teletext and preset menus pass when open', async ({ page }) => {
    await page.goto('/stats.html');
    await expect(page.locator('#channels tr').first()).toBeVisible();
    await page.locator('details.menu', { hasText: 'Teletext' }).locator('summary').click();
    await page.locator('#profileMenu summary').click();
    await expectAccessible(page);
  });

  test('the TV passes once tuned in, with the apology card up', async ({ page }) => {
    await page.goto('/');
    await page.locator('#tunein').click();
    await expect(page.locator('#cardMsg')).toBeVisible();
    await expectAccessible(page);
  });

  test('every Customise control has a name a screen reader can say', async ({ page }) => {
    await page.goto('/customise.html');
    await expect(page.getByRole('checkbox', { name: 'Site sounds' })).toBeVisible();
    await expect(page.getByRole('slider', { name: 'Site sounds volume' })).toBeVisible();
    await expect(page.getByRole('slider', { name: 'Strength' })).toBeVisible();
    await expect(page.getByRole('group', { name: 'Theme' }).getByRole('radio')).toHaveCount(9);
    await expect(page.getByRole('radio', { name: 'Theme 1' })).toBeChecked();
  });

  test('the theme radios can be worked from the keyboard', async ({ page }) => {
    await page.goto('/customise.html');
    await page.getByRole('radio', { name: 'Theme 1' }).focus();
    await page.keyboard.press('ArrowRight');
    await expect(page.getByRole('radio', { name: 'Theme 2' })).toBeChecked();
    await expect(page.locator('html')).toHaveAttribute('data-theme', 'theme_2');
  });
});
