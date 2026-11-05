// Report Issue, at the foot of P301: the reasons and their details, what's sent to POST /api/report, and what the
// viewer is told for each answer. Turnstile is a fake that hands over a token (support/test.ts).
import { type Page } from '@playwright/test';
import { mockReports } from './support/report';
import { TOKEN, expect, test } from './support/test';
import { now, openTv } from './support/tv';

const button = (page: Page) => page.locator('#reportBtn');
const reasons = (page: Page) => page.locator('#reportList button');
const details = (page: Page) => page.locator('#reportDetails button');
const msg = (page: Page) => page.locator('#reportMsg');

async function report(page: Page, reason: string, detail: string) {
  await expect(now(page).title).not.toHaveText('Adjusting the aerial…'); // P301 knows what's on
  await button(page).click();
  await reasons(page).filter({ hasText: reason }).click();
  await details(page).filter({ hasText: detail }).click();
}

test.describe('the list', () => {
  test('opens to five reasons; picking one shows its details, picking another swaps them', async ({ page }) => {
    await openTv(page);
    await expect(now(page).title).toHaveText('The Bill');
    await expect(button(page)).toHaveText('Report Issue');
    await button(page).click();
    await expect(button(page)).toHaveAttribute('aria-expanded', 'true');
    await expect(reasons(page)).toHaveText(['Broken', 'Incorrect data', 'Quality', 'NSFW', 'Site']);
    await expect(page.locator('#reportDetails')).toBeHidden();

    await reasons(page).filter({ hasText: 'Broken' }).click();
    await expect(reasons(page).filter({ hasText: 'Broken' })).toHaveClass(/\bactive\b/);
    await expect(details(page)).toHaveText(['No video', 'No sound', 'Freezes', 'Never loads', 'Errors']);

    await reasons(page).filter({ hasText: 'NSFW' }).click();
    await expect(reasons(page).filter({ hasText: 'Broken' })).not.toHaveClass(/\bactive\b/);
    await expect(details(page)).toHaveText(['Nudity', 'Swearing', 'Gore', 'Horror']);

    await button(page).click();
    await expect(page.locator('#reportList')).toBeHidden();
  });

  test('is not offered during a closedown', async ({ page }) => {
    await openTv(page, { channel: 5 });
    await expect(now(page).title).toHaveText('Closedown');
    await expect(page.locator('#report')).toBeHidden();
  });
});

test.describe('sending', () => {
  test('sends what is on, where in the file, and the check token', async ({ page }) => {
    const sent = await mockReports(page, 204, { check: false });
    await openTv(page);
    await report(page, 'Broken', 'Freezes');
    await expect(msg(page)).toHaveText('Thank you');
    expect(sent).toHaveLength(1);
    const body = sent[0]!.body;
    expect(body).toMatchObject({
      id: 'e2e-the-bill-10x05',
      file: 'The Bill 10x05.mp4',
      profile: 'preset_0',
      channel: 3,
      report: 'broken:freezes',
      token: TOKEN,
    });
    // 20:10 is 7 minutes into The Bill (20:03), give or take the seconds the test takes
    expect(body.video_timestamp).toBeGreaterThanOrEqual(420);
    expect(body.video_timestamp).toBeLessThan(430);
  });

  test("passes the report function's own checks", async ({ page }) => {
    const sent = await mockReports(page);
    await openTv(page);
    await report(page, 'Quality', 'Sound');
    await expect(msg(page)).toHaveText('Thank you');
    expect(sent[0]!.refused).toBeNull();
  });

  test('once sent, the button says so, and still does after a reload in the same tab', async ({ page }) => {
    await mockReports(page, 204, { check: false });
    await openTv(page);
    await report(page, 'Site', 'Player');
    await expect(button(page)).toHaveText('Reported :)');
    await expect(button(page)).toBeDisabled();
    await expect(page.locator('#reportList')).toBeHidden();
    await page.reload();
    await expect(now(page).title).toHaveText('The Bill');
    await expect(button(page)).toHaveText('Reported :)');
  });

  test('another programme can still be reported', async ({ page }) => {
    await mockReports(page, 204, { check: false });
    await openTv(page);
    await report(page, 'Site', 'Player');
    await expect(button(page)).toHaveText('Reported :)');
    await page.keyboard.press('1'); // tunes in
    await page.keyboard.press('1');
    await expect(now(page).title).toHaveText('Bergerac');
    await expect(button(page)).toHaveText('Report Issue');
    await expect(button(page)).toBeEnabled();
  });

  test('a report the server already has (409) counts as sent', async ({ page }) => {
    await mockReports(page, 409, { check: false });
    await openTv(page);
    await report(page, 'NSFW', 'Gore');
    await expect(msg(page)).toHaveText('Thank you');
    await expect(button(page)).toHaveText('Reported :)');
  });

  test('too many reports (429) says to try later', async ({ page }) => {
    await mockReports(page, 429, { check: false });
    await openTv(page);
    await report(page, 'Incorrect data', 'Title');
    await expect(msg(page)).toHaveText('Too many reports. Try later');
    await expect(button(page)).toHaveText('Report Issue');
  });

  test('a server error says to try again, with the list open again', async ({ page }) => {
    await mockReports(page, 500, { check: false });
    await openTv(page);
    await report(page, 'Broken', 'No sound');
    await expect(msg(page)).toHaveText("Couldn't send. Try again");
    await expect(page.locator('#reportList')).toBeVisible();
    await expect(button(page)).toBeEnabled();
  });
});

test.describe('when Turnstile does not load', () => {
  test.use({ turnstile: 'fail' });

  test('nothing is sent, and the viewer is told to try again', async ({ page }) => {
    const sent = await mockReports(page, 204, { check: false });
    await openTv(page);
    await report(page, 'Broken', 'Errors');
    // With no Turnstile there's no token: the page waits out its 30s for one before giving up.
    await expect(msg(page)).toHaveText('Sending…');
    // (the wait starts once the script has failed to load, so move the clock on until it has)
    await expect(async () => {
      await page.clock.fastForward('00:31');
      await expect(msg(page)).toHaveText("Couldn't send. Try again", { timeout: 500 });
    }).toPass();
    expect(sent).toEqual([]);
  });
});

/** Every control in the player's row lies within the player's width. */
async function controlsFit(page: Page, label: string) {
  const player = (await page.locator('#player').boundingBox())!;
  for (const control of await page.locator('.controls > *').all()) {
    const box = await control.boundingBox();
    if (!box) continue; // hidden at this size
    expect(box.x + box.width, label).toBeLessThanOrEqual(player.x + player.width + 0.5);
    expect(box.x, label).toBeGreaterThanOrEqual(player.x - 0.5);
  }
}

test.describe('the layout', () => {
  // Common desktop screens, and the narrow layout just either side of its 1100px switch
  const SCREENS = [
    [1280, 720],
    [1366, 768],
    [1440, 900],
    [1920, 1080],
    [1101, 700],
    [1024, 768],
  ] as const;

  for (const size of ['Standard', 'Large'] as const)
    test(`the player's controls stay inside the player at ${size} size`, async ({ page }) => {
      await openTv(page);
      if (size === 'Large') await page.getByRole('button', { name: 'Large' }).click();
      for (const [width, height] of SCREENS) {
        await page.setViewportSize({ width, height });
        await controlsFit(page, `${size} at ${width}x${height}`);
      }
    });

  test("on a phone, the player's controls stay inside the player", async ({ page }) => {
    // Known bug: at 375px wide the Standard / Large / Full screen buttons need about 360px and the player is 311px,
    // so Full screen runs off its right edge. Remove this line once they fit.
    test.fail();
    await page.setViewportSize({ width: 375, height: 812 });
    await openTv(page);
    await controlsFit(page, '375x812');
  });
});
