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

// At 1280x720 the player's size buttons spill over P301 and cover some of the details (see 'the layout' below), so
// the flow itself is tested on a wider screen.
test.use({ viewport: { width: 1600, height: 900 } });

async function report(page: Page, reason: string, detail: string) {
  await button(page).click();
  await reasons(page).filter({ hasText: reason }).click();
  await details(page).filter({ hasText: detail }).click();
}

test.describe('the list', () => {
  test('opens to five reasons; picking one shows its details, picking another swaps them', async ({ page }) => {
    await openTv(page);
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
    // Known bug: parseReport only takes profiles of [a-z0-9-], but every profile is preset_N now, so the live
    // function turns every report away ("bad profile") and the viewer sees "Couldn't send". Remove once fixed.
    test.fail();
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

test.describe('the layout', () => {
  test.use({ viewport: { width: 1280, height: 720 } });

  test("the player's size buttons stay inside the player, clear of the report options", async ({ page }) => {
    // Known bug: at 1280x720 the Standard/Large/Full screen group runs about 175px past the player, over P301, and
    // covers some report details ("Incorrect data: Title" can't be clicked). Remove this line once it fits.
    test.fail();
    await openTv(page);
    const player = (await page.locator('#player').boundingBox())!;
    const sizes = (await page.locator('.sizes').boundingBox())!;
    expect(sizes.x + sizes.width).toBeLessThanOrEqual(player.x + player.width);
  });
});
