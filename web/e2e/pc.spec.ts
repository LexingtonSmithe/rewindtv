// Rewind PC (pc-tab): the boot, the desktop, a game's window and its Keys box, maximise, the Start menu, Shut Down
// and the power. No game actually runs: archive.org (and its emulator's hosts) answer 404, so a game's window says its
// emulator didn't load.
import type { Page } from '@playwright/test';
import { expect, test } from './support/test';

/** Opens the PC and lets its boot run to the desktop (the page's clock is Playwright's). */
async function toDesktop(page: Page): Promise<void> {
  await page.goto('/pc.html');
  await page.clock.runFor(4000);
  await expect(page.locator('#boot')).toBeHidden();
}

test.describe('the tab', () => {
  test('reads REWIND PC, marks its tab and keeps the preset menu off', async ({ page }) => {
    await page.goto('/pc.html');
    await expect(page.locator('header .logo')).toHaveText('REWIND PC');
    await expect(page.locator('header .logo')).toHaveAttribute('href', 'pc.html');
    await expect(page.locator('nav a[href="pc.html"]')).toHaveAttribute('aria-current', 'page');
    await expect(page.locator('#profileMenu')).toHaveAttribute('aria-disabled', 'true');
  });
});

test.describe('the boot', () => {
  test('shows the BIOS, then Windows starting, then the desktop, once a tab', async ({ page }) => {
    await page.goto('/pc.html');
    await expect(page.locator('#biosFoot')).toHaveText('Press DEL to enter SETUP');
    await page.clock.runFor(1200);
    await expect(page.locator('#biosText')).toContainText('Memory Testing : 16384K OK');
    await page.clock.runFor(700);
    await expect(page.locator('#startingText')).toHaveText('Starting Windows 95...');
    await page.clock.runFor(2000);
    await expect(page.locator('#boot')).toBeHidden();
    await expect(page.locator('.icon')).toHaveCount(17);
    // a second visit in the same tab goes straight to the desktop
    await page.reload();
    await expect(page.locator('#boot')).toBeHidden();
  });

  test('a key skips it', async ({ page }) => {
    await page.goto('/pc.html');
    await expect(page.locator('#boot')).toBeVisible();
    await page.keyboard.press('Space');
    await expect(page.locator('#boot')).toBeHidden();
  });
});

test.describe('a game', () => {
  test("opens in a window from its icon, says where it runs, and says when the emulator didn't load", async ({
    page,
    net,
  }) => {
    await toDesktop(page);
    await page.getByRole('button', { name: 'Doom', exact: true }).dblclick();
    await expect(page.locator('#gameWindow')).toBeVisible();
    await expect(page.locator('#gameTitle')).toHaveText('Doom - MS-DOS Prompt');
    await expect(page.locator('#gameFoot a')).toHaveAttribute('href', 'https://archive.org/details/The_Ultimate_Doom');
    await expect(page.locator('#gameArea iframe')).toHaveCount(1);
    await expect(page.locator('.dos-slow')).toContainText("ARCHIVE.ORG'S EMULATOR DIDN'T LOAD");
    expect(net.archive.some((u) => u.startsWith('https://emularity-config.ux-b.archive.org/loader.js'))).toBe(true);
    // the taskbar shows it; closing ends it
    await expect(page.locator('#tasks .task')).toHaveText('Doom');
    await page.getByRole('button', { name: 'Close' }).first().click();
    await expect(page.locator('#gameWindow')).toBeHidden();
    await expect(page.locator('#gameArea iframe')).toHaveCount(0);
    await expect(page.locator('#tasks .task')).toHaveCount(0);
  });

  test('its ? opens its keys, and Escape closes them', async ({ page }) => {
    await toDesktop(page);
    await page.getByRole('button', { name: 'Prince of Persia', exact: true }).dblclick();
    await page.getByRole('button', { name: 'Keys' }).click();
    const box = page.getByRole('dialog', { name: 'Keys - Prince of Persia' });
    await expect(box).toBeVisible();
    await expect(box.locator('tr').filter({ hasText: 'Enter' })).toContainText('Grab a ledge');
    await expect(box.locator('#keysFrom')).toContainText('readme');
    await page.keyboard.press('Escape');
    await expect(box).toBeHidden();
  });

  test('maximises and restores', async ({ page }) => {
    await toDesktop(page);
    await page.getByRole('button', { name: 'Lemmings', exact: true }).dblclick();
    await page.getByRole('button', { name: 'Maximise' }).click();
    await expect(page.locator('#gameWindow')).toHaveClass(/\bmax\b/);
    await page.getByRole('button', { name: 'Restore' }).click();
    await expect(page.locator('#gameWindow')).not.toHaveClass(/\bmax\b/);
  });
});

test.describe('the speakers', () => {
  test('the knob turns with the keys, mute toggles, and both are remembered', async ({ page }) => {
    await toDesktop(page);
    const knob = page.getByRole('slider', { name: 'Volume' });
    const mute = page.getByRole('button', { name: 'Mute' });
    await expect(knob).toHaveAttribute('aria-valuenow', '60');
    await knob.focus();
    await page.keyboard.press('ArrowUp');
    await page.keyboard.press('ArrowUp');
    await expect(knob).toHaveAttribute('aria-valuenow', '70');
    await page.keyboard.press('Home');
    await expect(knob).toHaveAttribute('aria-valuenow', '0');
    await page.keyboard.press('PageUp');
    await expect(knob).toHaveAttribute('aria-valuenow', '20');
    await mute.click();
    await expect(mute).toHaveAttribute('aria-pressed', 'true');
    await expect(knob).toHaveAttribute('aria-valuetext', '20%, muted');
    await page.reload();
    await expect(knob).toHaveAttribute('aria-valuenow', '20');
    await expect(mute).toHaveAttribute('aria-pressed', 'true');
    // M on the desktop unmutes
    await page.keyboard.press('m');
    await expect(mute).toHaveAttribute('aria-pressed', 'false');
  });
});

test.describe('the Start menu and the power', () => {
  test('Start lists the games, and Shut Down leaves it safe to turn off', async ({ page }) => {
    await toDesktop(page);
    await page.getByRole('button', { name: 'Start' }).click();
    const menu = page.getByRole('menu', { name: 'Start' });
    await expect(menu.getByRole('menuitem')).toHaveCount(18);
    await expect(menu.getByRole('menuitem', { name: 'Fire King' })).toBeVisible();
    await menu.getByRole('menuitem', { name: 'Shut Down...' }).click();
    await expect(page.locator('#safeScreen')).toContainText("It's now safe to turn off");
    await page.getByRole('button', { name: 'Power' }).click();
    await expect(page.locator('#pc')).toHaveClass(/\boff\b/);
    await expect(page.getByRole('button', { name: 'Power' })).toHaveAttribute('aria-pressed', 'false');
  });

  test('power on boots again, to the desktop', async ({ page }) => {
    await toDesktop(page);
    const power = page.getByRole('button', { name: 'Power' });
    await power.click();
    await power.click();
    await expect(page.locator('#boot')).toBeVisible();
    await page.clock.runFor(4000);
    await expect(page.locator('#boot')).toBeHidden();
    await expect(page.locator('.icon').first()).toBeVisible();
  });
});
