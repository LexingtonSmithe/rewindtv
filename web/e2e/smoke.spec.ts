import { expect, test } from './support/test';

test.describe('the harness', () => {
  test('the TV page loads the fixture schedule at the fixed time, with nothing fetched from outside', async ({
    page,
  }) => {
    const schedule = page.waitForResponse('**/schedules/preset_0/preset_0_schedule_3.json');
    await page.goto('/');
    expect((await schedule).ok()).toBe(true);

    await expect(page.locator('#tunein')).toBeVisible();
    await expect(page.locator('.now [data-chan]')).toHaveText('Channel 3');
    // 20:10 on the loop: The Bill (20:03–20:30)
    await expect(page.locator('#nowTitle')).toHaveText('The Bill');
    await expect(page.locator('#nowEp')).toHaveText('S10 E05 · Night Shift');
    await expect(page.locator('#nowMeta')).toHaveText('20:03–20:30');
  });

  test('tuning in asks archive.org for the file on air, and its failure shows the apology card', async ({
    page,
    net,
  }) => {
    await page.goto('/');
    await expect(page.locator('#nowTitle')).toHaveText('The Bill');
    await page.locator('#tunein').click();

    await expect(page.locator('#cardMsg')).toHaveText('We apologise for the break in transmission');
    expect(net.archive).toContain('https://archive.org/download/e2e-the-bill-10x05/The%20Bill%2010x05.mp4');
  });
});
