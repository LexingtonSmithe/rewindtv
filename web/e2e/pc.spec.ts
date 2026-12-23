// rewind[pc] (pc-tab): the boot, the desktop, a game's window and its Keys box, maximise, the speakers, our own
// programs (Minefield and Doodle), the Flash folder, the Start menu, Shut Down and the power. No game actually runs: archive.org (and its emulator's hosts) answer 404, so a game's window says its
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
  test('reads rewind[pc], marks its tab and keeps the preset menu off', async ({ page }) => {
    await page.goto('/pc.html');
    await expect(page.locator('header .logo')).toHaveText('rewind[pc]');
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
    await expect(page.locator('.icon')).toHaveCount(20);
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

test.describe('our own programs', () => {
  test('Minefield opens, a square opens with the keys, F flags, N starts again', async ({ page }) => {
    await toDesktop(page);
    await page.getByRole('button', { name: 'Minefield', exact: true }).dblclick();
    await expect(page.locator('#gameTitle')).toHaveText('Minefield');
    await expect(page.locator('#gameArea iframe')).toHaveCount(0);
    const grid = page.getByRole('grid', { name: 'Minefield' });
    await expect(grid.getByRole('gridcell')).toHaveCount(81);
    // the first square opened is never a mine, nor next to one: it opens a patch
    await grid.getByRole('gridcell', { name: 'row 5, column 5: hidden' }).click();
    await expect(grid.locator('.sq.open').first()).toBeVisible();
    expect(await grid.locator('.sq.open').count()).toBeGreaterThan(1);
    await expect(page.locator('.mines')).not.toHaveClass(/\blost\b/);
    // a flag on a hidden corner, if it's still hidden
    const corner = grid.getByRole('gridcell', { name: /^row 1, column 1: / });
    if ((await corner.getAttribute('aria-label'))?.endsWith('hidden')) {
      await corner.click({ button: 'right' });
      await expect(corner).toHaveAttribute('aria-label', 'row 1, column 1: flagged');
      await expect(page.locator('.lcd').first()).toHaveText('009');
    }
    await page.keyboard.press('n');
    await expect(grid.locator('.sq.open')).toHaveCount(0);
    await expect(page.locator('.lcd').first()).toHaveText('010');
    // its keys
    await page.getByRole('button', { name: 'Keys' }).click();
    await expect(page.getByRole('dialog', { name: 'Keys - Minefield' })).toContainText('Plant or lift a flag');
  });

  test('Minefield changes level', async ({ page }) => {
    await toDesktop(page);
    await page.getByRole('button', { name: 'Minefield', exact: true }).dblclick();
    await page.getByRole('combobox', { name: 'Level' }).selectOption({ index: 2 });
    await expect(page.getByRole('gridcell')).toHaveCount(480);
    await expect(page.locator('.lcd').first()).toHaveText('099');
  });

  test('Doodle opens, draws with the keys, and undoes', async ({ page }) => {
    await toDesktop(page);
    await page.getByRole('button', { name: 'Doodle', exact: true }).dblclick();
    await expect(page.locator('#gameTitle')).toHaveText('untitled - Doodle');
    const undo = page.getByRole('button', { name: 'Undo' });
    await expect(undo).toBeDisabled();
    await expect(page.getByRole('button', { name: 'Pencil' })).toHaveAttribute('aria-pressed', 'true');
    // a line across the middle with the keyboard's cursor
    const canvas = page.locator('.paint-canvas');
    await canvas.focus();
    await page.keyboard.press('Space');
    for (let i = 0; i < 5; i++) await page.keyboard.press('Shift+ArrowRight');
    await page.keyboard.press('Space');
    await page.clock.runFor(100);
    const middle = () =>
      canvas.evaluate((c: HTMLCanvasElement) => [...(c.getContext('2d')?.getImageData(170, 100, 1, 1).data ?? [])]);
    expect(await middle()).toEqual([0, 0, 0, 255]);
    await expect(undo).toBeEnabled();
    await undo.click();
    await page.clock.runFor(100);
    expect(await middle()).toEqual([255, 255, 255, 255]);
    // a tool by its letter
    await page.keyboard.press('o');
    await expect(page.getByRole('button', { name: 'Ring' })).toHaveAttribute('aria-pressed', 'true');
  });
});

test.describe('the Flash folder', () => {
  test('opens a window of its items, and one opens in the plug-in box, saying when the loader is missing', async ({
    page,
    net,
  }) => {
    await toDesktop(page);
    await page.getByRole('button', { name: 'Flash', exact: true }).dblclick();
    await expect(page.locator('#gameTitle')).toHaveText('Flash');
    const folder = page.getByRole('list', { name: 'Flash' });
    await expect(folder.locator('.icon')).toHaveCount(9);
    await folder.getByRole('button', { name: 'Alien Hominid', exact: true }).dblclick();
    await expect(page.locator('#gameTitle')).toHaveText('Alien Hominid - Flash');
    await expect(page.locator('#gameArea iframe')).toHaveCount(1);
    await expect(page.locator('.plug')).toContainText("archive.org's emulator didn't load");
    await expect(page.locator('#gameFoot a')).toHaveAttribute('href', 'https://archive.org/details/59593-alien-booya');
    expect(net.archive.some((u) => u.startsWith('https://emularity-config.ux-b.archive.org/loader.js'))).toBe(true);
    await page.getByRole('button', { name: 'Keys' }).click();
    await expect(page.getByRole('dialog', { name: 'Keys - Alien Hominid' })).toContainText('Freak attack');
  });
});

test.describe('the Start menu and the power', () => {
  test('Start lists the games, and Shut Down leaves it safe to turn off', async ({ page }) => {
    await toDesktop(page);
    await page.getByRole('button', { name: 'Start' }).click();
    const menu = page.getByRole('menu', { name: 'Start' });
    await expect(menu.getByRole('menuitem')).toHaveCount(21);
    await expect(menu.getByRole('menuitem', { name: 'Minefield' })).toBeVisible();
    await expect(menu.getByRole('menuitem', { name: 'Flash' })).toBeVisible();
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
