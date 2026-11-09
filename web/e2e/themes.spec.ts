// The themes (P400): each is picked, saved and carried to every page, and each keeps every page readable
// (axe's colour-contrast rule, WCAG AA) with its data drawn.
import { THEMES } from '../src/lib/customise';
import { expectAccessible, PAGES } from './support/axe';
import { expect, test } from './support/test';

/** Opens a page with a theme already saved, as a viewer who picked it earlier would. */
async function withTheme(page: import('@playwright/test').Page, theme: string) {
  await page.addInitScript((t) => localStorage.setItem('customise', JSON.stringify({ theme: t })), theme);
}

test.describe('choosing a theme', () => {
  test('Customise offers every theme, the default ticked', async ({ page }) => {
    await page.goto('/customise.html');
    const radios = page.getByRole('group', { name: 'Theme' }).getByRole('radio');
    await expect(radios).toHaveCount(THEMES.length);
    await expect(page.getByRole('radio', { name: 'Theme 1' })).toBeChecked();
    await expect(page.locator('html')).not.toHaveAttribute('data-theme');
  });

  test('picking one shows it at once, saves it, and every page opens in it', async ({ page }) => {
    await page.goto('/customise.html');
    await page.getByText('Theme 4').click();
    await expect(page.locator('html')).toHaveAttribute('data-theme', 'theme_4');
    const saved = await page.evaluate(
      () => JSON.parse(localStorage.getItem('customise') ?? '{}') as { theme?: string },
    );
    expect(saved.theme).toBe('theme_4');

    for (const { path } of PAGES) {
      await page.goto(path);
      await expect(page.locator('html'), path).toHaveAttribute('data-theme', 'theme_4');
    }
  });

  test('"Put it all back" returns to the default theme', async ({ page }) => {
    await withTheme(page, 'theme_8');
    await page.goto('/customise.html');
    await expect(page.getByRole('radio', { name: 'Theme 8' })).toBeChecked();
    await page.getByRole('button', { name: 'Put it all back' }).click();
    await expect(page.getByRole('radio', { name: 'Theme 1' })).toBeChecked();
    await expect(page.locator('html')).not.toHaveAttribute('data-theme');
  });

  test('a theme that no longer exists falls back to the default', async ({ page }) => {
    await withTheme(page, 'theme_99');
    await page.goto('/customise.html');
    await expect(page.getByRole('radio', { name: 'Theme 1' })).toBeChecked();
    await expect(page.locator('html')).not.toHaveAttribute('data-theme');
  });
});

test.describe('every theme', () => {
  // Theme 1 is the :root values; the others each set the role tokens over it.
  const baseline = async (page: import('@playwright/test').Page) =>
    page.evaluate(() => {
      const s = getComputedStyle(document.documentElement);
      return ['--bg', '--text', '--header-bg', '--button-bg', '--panel-bg'].map((v) => s.getPropertyValue(v).trim());
    });

  for (const [i, { id }] of THEMES.entries()) {
    test.describe(`Theme ${i + 1}`, () => {
      test.beforeEach(async ({ page }) => withTheme(page, id));

      if (i > 0) {
        test('has its own colours, not the default', async ({ page }) => {
          await page.goto('/customise.html');
          await expect(page.locator('html')).toHaveAttribute('data-theme', id);
          const own = await baseline(page);
          await page.evaluate(() => delete document.documentElement.dataset.theme);
          const def = await baseline(page);
          expect(own).not.toEqual(def);
          expect(
            own.every((v) => v !== ''),
            'every role token set',
          ).toBe(true);
        });
      }

      test('the header menus are readable open', async ({ page }) => {
        await page.goto('/stats.html');
        await expect(page.locator('#channels tr').first()).toBeVisible();
        await page.locator('details.menu', { hasText: 'Teletext' }).locator('summary').click();
        await page.locator('#profileMenu summary').click();
        await expectAccessible(page, { rules: ['color-contrast'], label: `${id} with the menus open` });
      });

      for (const { name, path, ready } of PAGES) {
        test(`${name} is readable`, async ({ page }) => {
          await page.goto(path);
          await expect(page.locator(ready).first()).toBeVisible();
          await expectAccessible(page, { rules: ['color-contrast', 'link-in-text-block'], label: `${id} on ${name}` });
        });
      }
    });
  }
});
