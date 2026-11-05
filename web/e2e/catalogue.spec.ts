// The catalogue (P304) and a title's own page (P305), against fixtures/public/catalogue.json and titles/: every title
// any preset shows, Grange Hill and Knightmare (on no preset), and 150 off-air oddities so the list splits by letter.
import { type Page } from '@playwright/test';
import { expect, test } from './support/test';

const TOTAL = 190;
const rows = (page: Page) => page.locator('#rows tr');
const row = (page: Page, name: string) => rows(page).filter({ has: page.getByRole('link', { name, exact: true }) });

test.describe('the catalogue', () => {
  test('a long list is split by letter, starting at A', async ({ page }) => {
    await page.goto('/catalogue.html');
    await expect(page.locator('#count')).toHaveText(`${TOTAL} of ${TOTAL} · showing 1 under A`);
    await expect(page.locator('#letters')).toBeVisible();
    await expect(rows(page)).toHaveCount(1);
    await expect(row(page, 'Absolutely')).toHaveCount(1);
    await expect(page.locator('#letters button', { hasText: 'X' })).toBeDisabled();
  });

  test('a letter shows its titles, "The" ignored', async ({ page }) => {
    await page.goto('/catalogue.html');
    await page.locator('#letters button', { hasText: /^B$/ }).click();
    for (const name of ['Bergerac', 'The Bill', 'Brassed Off', 'Brookside', 'Byker Grove'])
      await expect(row(page, name)).toHaveCount(1);
  });

  test('search drops the letter tabs and finds by name or tag', async ({ page }) => {
    await page.goto('/catalogue.html');
    await page.locator('#search').fill('dwarf');
    await expect(page.locator('#letters')).toBeHidden();
    await expect(page.locator('#count')).toHaveText(`1 of ${TOTAL}`);
    await expect(row(page, 'Red Dwarf')).toHaveCount(1);
    await page.locator('#search').fill('news');
    await expect(row(page, 'BBC Nine O’Clock News')).toHaveCount(1);
  });

  test('the Films chip shows films only, without a Type column', async ({ page }) => {
    await page.goto('/catalogue.html');
    await page.locator('#kinds button', { hasText: 'Films' }).click();
    await expect(page.locator('#count')).toHaveText(`6 of ${TOTAL}`);
    await expect(page.locator('#typeHead')).toBeHidden();
    await expect(row(page, 'Zulu')).toHaveCount(1);
  });

  test('"In this preset" keeps only what this preset shows', async ({ page }) => {
    await page.goto('/catalogue.html');
    await page.locator('#inPreset').click();
    await expect(page.locator('#inPreset')).toHaveAttribute('aria-pressed', 'true');
    await expect(page.locator('#letters')).toBeHidden();
    await expect(row(page, 'Grange Hill')).toHaveCount(0);
    await expect(row(page, 'Red Dwarf')).toHaveCount(1);
    await expect(row(page, 'Desmond’s')).toHaveCount(0); // preset_2's
  });

  test('another preset changes what is "in this preset"', async ({ page }) => {
    await page.addInitScript(() => localStorage.setItem('profile', 'preset_2'));
    await page.goto('/catalogue.html');
    await page.locator('#inPreset').click();
    await expect(page.locator('#count')).toHaveText(`3 of ${TOTAL}`);
    await expect(row(page, 'Desmond’s')).toHaveCount(1);
  });

  test('a title on no preset is greyed with a disabled star; a guess is marked', async ({ page }) => {
    await page.goto('/catalogue.html');
    await page.locator('#search').fill('grange');
    await expect(row(page, 'Grange Hill')).toHaveClass('missing');
    await expect(row(page, 'Grange Hill').locator('button.star')).toBeDisabled();
    await page.locator('#search').fill('knightmare');
    await expect(row(page, 'Knightmare').locator('td.n').nth(1)).toHaveText('12%*');
  });

  test('says when each title is next on', async ({ page }) => {
    await page.goto('/catalogue.html');
    await page.locator('#search').fill('have i got');
    await expect(row(page, 'Have I Got News for You').locator('td.next a')).toHaveText('On now on 2');
    await page.locator('#search').fill('red dwarf');
    const next = row(page, 'Red Dwarf').locator('td.next a');
    await expect(next).toHaveText('Jan 1st, 22:38');
    await expect(next).toHaveAttribute('href', 'index.html?ch=2');
  });

  test("a title's name opens its page", async ({ page }) => {
    await page.goto('/catalogue.html');
    await page.locator('#search').fill('red dwarf');
    await page.getByRole('link', { name: 'Red Dwarf', exact: true }).click();
    await expect(page).toHaveURL(/title\.html\?t=tvmaze-e2e-red-dwarf$/);
    await expect(page.locator('#title h2')).toHaveText('Red Dwarf (1988–1999)');
  });

  test("says so when the catalogue can't be loaded", async ({ page }) => {
    await page.route('**/catalogue.json', (r) => r.fulfill({ status: 404, body: '' }));
    await page.goto('/catalogue.html');
    await expect(page.locator('#count')).toHaveText("The catalogue couldn't be loaded.");
  });
});

test.describe("a title's page", () => {
  test('a show: facts, summary, and its episodes a series at a time', async ({ page }) => {
    await page.goto('/title.html?t=tvmaze-e2e-red-dwarf');
    await expect(page.locator('#svc')).toHaveText('Show');
    const facts = page.locator('#title dl.facts');
    await expect(facts).toContainText('First shown onBBC Two');
    await expect(facts).toContainText('Episodes4 of 7 to watch');
    await expect(page.locator('#title .summary a')).toHaveText('Wikipedia');

    const series3 = page.locator('#title details.group').first();
    await expect(series3.locator('summary')).toContainText('Series 3 · 3/6 episodes');
    await series3.locator('summary').click();
    await expect(series3.locator('tbody tr')).toHaveCount(6);
    await expect(series3.locator('tbody tr.missing')).toHaveCount(3);
    await expect(series3.locator('tbody tr').first().locator('a', { hasText: '✓' })).toHaveAttribute(
      'href',
      'https://archive.org/details/e2e-red-dwarf-3x01',
    );
    await expect(page.locator('#title')).toContainText('And 2 copies we couldn’t put to an episode.');
  });

  test('an estimated rating carries a star and the note', async ({ page }) => {
    await page.goto('/title.html?t=tvmaze-e2e-the-bill');
    await expect(page.locator('#title .rating')).toHaveText('12*');
    await expect(page.locator('#title .note.estimate')).toContainText('* Any data with this symbol');
    await expect(page.locator('#title')).toContainText('No episode list for this one');
  });

  test("a soap's episodes go by year, with seasonal ones marked", async ({ page }) => {
    await page.goto('/title.html?t=tvmaze-e2e-coronation-street');
    await expect(page.locator('#title h3')).toHaveText('Episodes by year');
    await page.locator('#title details.group summary').click();
    await expect(page.locator('#title .seasonal')).toHaveText('Christmas');
  });

  test('a film lists its copies', async ({ page }) => {
    await page.goto('/title.html?t=tmdb-film-e2e-zulu');
    await expect(page.locator('#svc')).toHaveText('Film');
    await expect(page.locator('#title ul.copies li')).toHaveCount(2);
    await expect(page.locator('#title ul.copies li').nth(1)).toContainText('didn’t play when last checked');
  });

  for (const slug of ['no-such-title', '..%2Fcatalogue'])
    test(`an unknown or odd slug (${slug}) says it can't be found`, async ({ page }) => {
      await page.goto(`/title.html?t=${slug}`);
      await expect(page.locator('#title')).toHaveText("That title couldn't be found in the catalogue.");
    });
});
