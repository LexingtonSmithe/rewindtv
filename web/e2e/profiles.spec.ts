// The profile menu, and how the TV copes with each awkward profile shape (see fixtures/README.md).
import { expect, test } from './support/test';
import { now, openTv, tuneIn } from './support/tv';

test.describe('the profile menu', () => {
  test('shows Classic, and lists every preset with Classic ticked', async ({ page }) => {
    await openTv(page);
    const menu = page.locator('#profileMenu');
    await expect(menu.locator('summary')).toHaveText('Classic');
    await menu.locator('summary').click();
    await expect(menu.locator('.menu-items button')).toHaveText([
      'Classic',
      'Preset 1',
      'Preset 2',
      'Preset 3',
      'Preset 4',
      'Preset 5',
    ]);
    await expect(menu.locator('.menu-items button[aria-current]')).toHaveText('Classic');
    const tick = (name: string) =>
      menu.getByRole('button', { name, exact: false }).evaluate((b) => getComputedStyle(b, '::before').content);
    expect(await tick('Classic')).toBe('"✓"');
    expect(await tick('Preset 1')).toBe('""');
  });

  test('choosing the preset on now just closes the menu', async ({ page }) => {
    await openTv(page);
    const menu = page.locator('#profileMenu');
    await menu.locator('summary').click();
    const reloads: string[] = [];
    page.on('framenavigated', (f) => reloads.push(f.url()));
    await menu.locator('.menu-items button[aria-current]').click();
    await expect(menu).not.toHaveAttribute('open');
    expect(reloads).toEqual([]);
  });

  test('after a change, the new preset is the one ticked', async ({ page }) => {
    await openTv(page, { preset: 'preset_2' });
    await page.locator('#profileMenu summary').click();
    await expect(page.locator('#profileMenu .menu-items button[aria-current]')).toHaveText('Preset 2');
  });

  test('picking a preset reloads with its schedules, and the choice holds on other pages', async ({ page }) => {
    await openTv(page);
    await expect(now(page).title).toHaveText('The Bill');
    const preset2 = page.waitForRequest('**/schedules/preset_2/preset_2_schedule_3.json');
    await page.locator('#profileMenu summary').click();
    await page.getByRole('button', { name: 'Preset 2' }).click();
    await expect(page.locator('#profileMenu summary')).toHaveText('Preset 2');
    // channel 3 is remembered; preset_2 never wrote one
    await expect(now(page).title).toHaveText('No signal');
    await preset2;

    await page.goto('/stats.html');
    await expect(page.locator('#profileMenu summary')).toHaveText('Preset 2');
  });

  test('closes on a click elsewhere', async ({ page }) => {
    await openTv(page);
    await page.locator('#profileMenu summary').click();
    await expect(page.locator('#profileMenu')).toHaveAttribute('open', '');
    await page.locator('footer').click();
    await expect(page.locator('#profileMenu')).not.toHaveAttribute('open');
  });
});

test.describe('preset_1: one film, includes only, every genre excluded', () => {
  test('channel 1 is the film, and P301 times this showing, not the whole day of repeats', async ({ page }) => {
    await openTv(page, { preset: 'preset_1', channel: 1 });
    await expect(now(page).title).toHaveText('Zulu');
    // the ninth showing: a break at 20:00, the film 20:03–22:30 with a break inside it
    await expect(now(page).meta).toHaveText('20:03–22:30');
  });

  test('a channel that selects nothing is a whole day of closedown', async ({ page }) => {
    await openTv(page, { preset: 'preset_1', channel: 2 });
    await expect(now(page).title).toHaveText('Closedown');
    await expect(page.locator('#report')).toBeHidden();
    await tuneIn(page);
    await expect(page.locator('#cardMsg')).toHaveText('Transmission resumes at 00:00');
  });

  test('a channel never written shows No signal', async ({ page }) => {
    await openTv(page, { preset: 'preset_1', channel: 5 });
    await expect(now(page).channel).toHaveText('Channel 5');
    await expect(now(page).title).toHaveText('No signal');
  });
});

test.describe('preset_2: a short year range', () => {
  test('one show of three episodes plays back-to-back, moving to the next episode on the half-hour', async ({
    page,
  }) => {
    await openTv(page, { preset: 'preset_2', channel: 1 });
    await expect(now(page).title).toHaveText('Desmond’s');
    await expect(now(page).episode).toHaveText('S04 E02');
    await expect(now(page).meta).toHaveText('20:00–20:30');
    await tuneIn(page);
    await page.clock.fastForward('20:00');
    await expect(now(page).episode).toHaveText('S04 E03');
    await expect(now(page).meta).toHaveText('20:30–21:00');
  });

  test('two short shows take turns', async ({ page }) => {
    await openTv(page, { preset: 'preset_2', channel: 2 });
    await expect(now(page).title).toHaveText('Drop the Dead Donkey');
    await tuneIn(page);
    await page.clock.fastForward('20:00');
    await expect(now(page).title).toHaveText('Absolutely');
  });
});

test.describe('preset_3: nothing but ads', () => {
  test('an advert reel shows as itself, with no programme details', async ({ page }) => {
    await openTv(page, { preset: 'preset_3', channel: 1 });
    await expect(now(page).title).toHaveText('1994 ITV Advert Compilation');
    await expect(now(page).episode).toHaveText('');
    await expect(now(page).rating).toHaveText('');
  });

  test('a continuity-only channel shows its reel', async ({ page }) => {
    await openTv(page, { preset: 'preset_3', channel: 2 });
    await expect(now(page).title).toHaveText('BBC One Continuity 1990');
  });
});

test.describe('preset_4: limited hours and the watershed', () => {
  test('open in the evening', async ({ page }) => {
    await openTv(page, { preset: 'preset_4', channel: 1 });
    await expect(now(page).title).toHaveText('Gladiators');
  });
});

test.describe('preset_4 in the afternoon', () => {
  test.use({ now: new Date(Date.UTC(2026, 0, 1, 15)) });

  test('closed until 18:00', async ({ page }) => {
    await openTv(page, { preset: 'preset_4', channel: 1 });
    await tuneIn(page);
    await expect(page.locator('#cardMsg')).toHaveText('Transmission resumes at 18:00');
  });
});

test.describe('preset_5: never built', () => {
  test('every channel shows No signal', async ({ page }) => {
    await openTv(page, { preset: 'preset_5' });
    for (const n of [1, 2, 3, 4, 5]) {
      await page.keyboard.press(String(n));
      if (n === 1) await page.keyboard.press('1'); // the first key only tunes in
      await expect(now(page).channel).toHaveText(`Channel ${n}`);
      await expect(now(page).title).toHaveText('No signal');
    }
  });
});
