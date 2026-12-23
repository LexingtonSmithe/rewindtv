// Games (P500), Quickfire (P501), Which came first? (P502) and No Signal (P503), teletext-games R1-R4, R10, R12: against e2e/fixtures/public/games/ at Thursday 1 January
// 2026, 20:10 GMT. Today's question n has its right answer at A, B, C, D in turn (n % 4); the first has an
// explanation and a link, the third no hint.
import type { Page } from '@playwright/test';
import { expectAccessible } from './support/axe';
import { expect, test } from './support/test';

const options = (page: Page) => page.locator('.option');

/** Answers the question showing rightly (by its "Right" or "BBC Two" answer) and moves on. */
async function answerRight(page: Page): Promise<void> {
  await options(page)
    .filter({ hasText: /^.(Right \d+|BBC Two)$/ })
    .click();
  await page.keyboard.press('Enter');
}

async function answerWrong(page: Page): Promise<void> {
  await options(page)
    .filter({ hasNotText: /Right \d+|BBC Two/ })
    .first()
    .click();
  await page.keyboard.press('Enter');
}

test.describe('P500', () => {
  test('lists Quickfire on 501, Which came first? on 502 and No Signal on 503', async ({ page }) => {
    await page.goto('/games.html');
    await expect(page.locator('.game-list li')).toHaveText([
      /501\s*QUICKFIRE/,
      /502\s*WHICH CAME FIRST\?/,
      /503\s*NO SIGNAL/,
    ]);
    await page.getByRole('link', { name: /QUICKFIRE/ }).click();
    await expect(page).toHaveURL(/quiz\.html$/);
    await expect(page.locator('.ttbar .pg')).toHaveText('P501');
  });

  for (const page of ['quiz.html', 'first.html', 'hangman.html']) {
    test(`${page} links back to Games`, async ({ page: tab }) => {
      await tab.goto(`/${page}`);
      await tab.getByRole('link', { name: '◀ GAMES · P500' }).click();
      await expect(tab).toHaveURL(/games\.html$/);
    });
  }

  test('typing 501 goes to Quickfire, and the header counts it as Games', async ({ page }) => {
    await page.goto('/games.html');
    await page.keyboard.type('501');
    await expect(page).toHaveURL(/quiz\.html$/);
    await expect(page.locator('header a[href="games.html"]')).toHaveAttribute('aria-current', 'page');
    await expect(page.locator('#profileMenu')).not.toHaveAttribute('aria-disabled', 'true');
  });
});

test.describe("today's quiz", () => {
  test('plays ten questions to the end, by keys and clicks, with a reveal, a wrong answer and the result', async ({
    page,
  }) => {
    await page.goto('/quiz.html');
    await expect(page.locator('.quiz-card').first()).toContainText("TODAY'S QUIZ · 01/01/2026");
    await page.getByRole('button', { name: 'PLAY TODAY’S QUIZ' }).click();

    // Question 1: four answers on the colour keys, a reveal at half the points, answered with A
    await expect(page.locator('.q-count')).toHaveText('Q1/10');
    await expect(page.locator('.q-text')).toHaveText('Which channel first showed Red Dwarf?');
    await expect(options(page).locator('.letter')).toHaveText(['A', 'B', 'C', 'D']);
    await expect(options(page)).toHaveClass([/key-red/, /key-green/, /key-yellow/, /key-blue/]);
    await expect(page.locator('.q-worth')).toHaveText('For 10 points');
    await page.keyboard.press('r');
    await expect(page.locator('.hint')).toHaveText('HINT: Hint 1');
    await expect(page.locator('.q-worth')).toHaveText('For 5 points');
    await page.keyboard.press('a');
    await expect(page.locator('.verdict-line')).toHaveText('RIGHT!');
    await expect(page.locator('.explanation')).toHaveText('It began on BBC Two in 1988.');
    await expect(page.getByRole('link', { name: 'More in the catalogue' })).toHaveAttribute(
      'href',
      'title.html?t=tvmaze-1',
    );
    await expect(page.locator('.q-score')).toHaveText('SCORE 5');
    await page.keyboard.press('Enter');

    // Question 2: wrong, a life lost
    await expect(page.locator('.q-count')).toHaveText('Q2/10');
    await page.keyboard.press('a');
    await expect(page.locator('.verdict-line')).toHaveText('WRONG. It was B: Right 2');
    await expect(page.locator('.option.right')).toHaveText(/Right 2/);
    await expect(page.locator('.option.wrong')).toHaveText(/Wrong one/);
    await expect(page.locator('.life.lost')).toHaveCount(1);
    await page.keyboard.press('Enter');

    // Question 3 has no hint: no REVEAL
    await expect(page.locator('.q-count')).toHaveText('Q3/10');
    await expect(page.getByRole('button', { name: 'REVEAL' })).toHaveCount(0);
    for (let i = 3; i <= 10; i++) await answerRight(page);

    await expect(page.locator('.quiz-title')).toHaveText("THAT'S THE LOT");
    // 5, then a run of eight: 10 + 20 + ... + 80
    await expect(page.locator('.quiz-score')).toHaveText('You scored 365: 9 right of 10.');
    await expect(page.locator('.result-line')).toHaveText('rewind[teletext] quiz 01/01/2026: 9/10, 2 lives left');

    // One go a day: back again, it shows the result and the answers
    await page.reload();
    await expect(page.locator('.quiz-score')).toHaveText('You scored 365: 9 right of 10.');
    await expect(page.getByRole('button', { name: 'PLAY TODAY’S QUIZ' })).toHaveCount(0);
    await expect(page.getByText('New quiz at midnight.')).toBeVisible();
    await page.getByRole('button', { name: 'YOUR ANSWERS' }).click();
    await expect(page.locator('.quiz-answers li')).toHaveCount(10);
    await expect(page.locator('.quiz-answers li.wrong')).toHaveText([/Question 2\?\s*✗ Wrong one\s*It was Right 2/]);
  });

  test('ends early out of lives, and a game left halfway counts as played', async ({ page }) => {
    await page.goto('/quiz.html');
    await page.getByRole('button', { name: 'PLAY TODAY’S QUIZ' }).click();
    for (let i = 0; i < 3; i++) await answerWrong(page);
    await expect(page.locator('.quiz-title')).toHaveText('GAME OVER');
    await expect(page.locator('.result-line')).toHaveText('rewind[teletext] quiz 01/01/2026: 0/3, out of lives');

    await page.goto('/quiz.html');
    await expect(page.locator('.result-line')).toHaveText('rewind[teletext] quiz 01/01/2026: 0/3, out of lives');
  });
});

test.describe('practice', () => {
  test('runs until the lives are gone, and keeps the best score', async ({ page }) => {
    await page.goto('/quiz.html');
    await page.getByRole('button', { name: 'PRACTISE' }).click();
    await expect(page.locator('.q-count')).toHaveText('Q1');
    await answerRight(page);
    await expect(page.locator('.q-count')).toHaveText('Q2');
    for (let i = 0; i < 3; i++) await answerWrong(page);
    await expect(page.locator('.quiz-title')).toHaveText('GAME OVER');
    await expect(page.locator('.quiz-score')).toHaveText('You scored 10: 1 right of 4.');
    await expect(page.getByText('A new best!')).toBeVisible();

    await page.getByRole('button', { name: 'BACK TO QUICKFIRE' }).click();
    await expect(page.locator('.quiz-card').nth(1)).toContainText('Best score: 10.');
  });

  test('Escape leaves practice', async ({ page }) => {
    await page.goto('/quiz.html');
    await page.getByRole('button', { name: 'PRACTISE' }).click();
    await expect(page.locator('.q-count')).toHaveText('Q1');
    await page.keyboard.press('Escape');
    await expect(page.locator('.quiz-title')).toHaveText('QUICKFIRE');
  });
});

test.describe('accessibility', () => {
  test('a question, and its answer shown, pass axe', async ({ page }) => {
    await page.goto('/quiz.html');
    await page.getByRole('button', { name: 'PLAY TODAY’S QUIZ' }).click();
    await page.keyboard.press('r');
    await expectAccessible(page, { label: 'a question asked' });
    await page.keyboard.press('b');
    await expect(page.locator('.verdict-line')).toHaveText(/^WRONG/);
    await expectAccessible(page, { label: 'an answer shown' });
  });
});

// ---------- No Signal (P503) ----------

const key = (page: Page, letter: string) => page.locator('.hm-key', { hasText: new RegExp(`^${letter}$`) });

test.describe('No Signal', () => {
  test("solves one by keys, loses one by taps, and a reload shows the day's result", async ({ page }) => {
    await page.goto('/hangman.html');
    await expect(page.locator('.quiz-card').first()).toContainText("TODAY'S PUZZLES · 01/01/2026");
    await page.getByRole('button', { name: 'PLAY TODAY’S PUZZLES' }).click();

    // Red Dwarf: a clue at half, a wrong letter, then found by keys
    await expect(page.locator('.hm-kind')).toHaveText('TV SHOW');
    await expect(page.locator('.hm-ch.hidden')).toHaveCount(8);
    await expect(page.locator('.q-worth')).toHaveText('For 70 points');
    await page.keyboard.press('?');
    await expect(page.locator('.hint')).toHaveText('CLUE: BBC Two · Sitcom · 1988');
    await page.keyboard.press('z');
    await expect(key(page, 'Z')).toHaveClass(/wrong/);
    await expect(page.locator('.tc-band.snow')).toHaveCount(1);
    await expect(page.locator('.hm-left')).toHaveText('6 WRONG LEFT');
    await page.keyboard.press('r');
    await expect(key(page, 'R')).toHaveClass(/right/);
    await expect(page.locator('.hm-ch.hidden')).toHaveCount(6);
    for (const l of 'edwaf') await page.keyboard.press(l);
    await expect(page.locator('.verdict-line')).toHaveText('FOUND IT! 30 POINTS');
    await expect(page.getByRole('link', { name: 'More in the catalogue' })).toHaveAttribute(
      'href',
      'title.html?t=tvmaze-1',
    );
    await page.keyboard.press('Enter');

    // Heat: lost by taps on the keyboard
    await expect(page.locator('.q-count')).toHaveText('2/5');
    for (const l of 'QWYUIOP') await key(page, l).click();
    await expect(page.locator('.test-card')).toHaveAttribute('aria-label', 'No signal');
    await expect(page.locator('.tc-nosignal')).toHaveText('NO SIGNAL');
    await expect(page.locator('.verdict-line')).toHaveText('NO SIGNAL. It was Heat.');

    // Left halfway: it counts as played
    await page.goto('/hangman.html');
    await expect(page.locator('.result-line')).toHaveText('rewind[teletext] No Signal 01/01/2026: 1/5, 30 points');
    await page.getByRole('button', { name: 'THE ANSWERS' }).click();
    await expect(page.locator('.quiz-answers li')).toHaveText([
      /TV SHOW\s*✓ Red Dwarf/,
      /FILM\s*✗ Heat/,
      /FILM\s*- Zulu/,
      /FILM\s*- Jaws/,
      /ACTOR\s*- Craig Charles/,
    ]);
  });

  test('plays all five to the end', async ({ page }) => {
    await page.goto('/hangman.html');
    await page.getByRole('button', { name: 'PLAY TODAY’S PUZZLES' }).click();
    for (const word of ['REDWAF', 'HEAT', 'ZAUL', 'JAWS', 'CRAIGHLES']) {
      for (const l of word) await page.keyboard.press(l.toLowerCase());
      await expect(page.locator('.verdict')).toBeVisible();
      await page.keyboard.press('Enter');
    }
    await expect(page.locator('.quiz-title')).toHaveText("THAT'S THE LOT");
    await expect(page.locator('.result-line')).toHaveText('rewind[teletext] No Signal 01/01/2026: 5/5, 340 points');
  });

  test('practice runs until three are lost', async ({ page }) => {
    await page.goto('/hangman.html');
    await page.getByRole('button', { name: 'PRACTISE' }).click();
    await expect(page.locator('.hm-kind')).toHaveText('TV SHOW'); // (the pool is loaded: the first puzzle is up)
    for (const l of 'heat') await page.keyboard.press(l);
    await expect(page.locator('.verdict-line')).toHaveText('FOUND IT! 70 POINTS');
    await page.keyboard.press('Enter');
    for (let i = 0; i < 3; i++) {
      await expect(page.locator('.hm-key[disabled]')).toHaveCount(0);
      for (const l of 'qwyuiop') await page.keyboard.press(l);
      await expect(page.locator('.verdict-line')).toHaveText(/^NO SIGNAL/);
      await page.keyboard.press('Enter');
    }
    await expect(page.locator('.quiz-score')).toHaveText('You scored 70: 1 found.');
    await expect(page.getByText('A new best!')).toBeVisible();
  });

  test('a puzzle, and one lost, pass axe', async ({ page }) => {
    await page.goto('/hangman.html');
    await page.getByRole('button', { name: 'PLAY TODAY’S PUZZLES' }).click();
    await page.keyboard.press('r');
    await page.keyboard.press('z');
    await expectAccessible(page, { label: 'a puzzle' });
    for (const l of 'qwyuiop') await page.keyboard.press(l);
    await expect(page.locator('.verdict-line')).toHaveText(/^NO SIGNAL/);
    await expectAccessible(page, { label: 'a puzzle lost' });
  });
});

// ---------- Which came first? (P502) ----------

test.describe('Which came first?', () => {
  test('a round: right picks keep the run going, a wrong one ends it', async ({ page }) => {
    await page.emulateMedia({ reducedMotion: 'reduce' }); // (NEXT moves on, nothing on a timer)
    await page.goto('/first.html');
    await page.getByRole('button', { name: 'PLAY' }).click();
    await expect(page.locator('.fc-pick')).toHaveCount(2);
    const years: Record<string, number> = { 'Red Dwarf': 1988, Bergerac: 1981, Zulu: 1964, Heat: 1995 };
    const names = async () => page.locator('.fc-name').allTextContents();

    const [a, b] = await names();
    const right = years[a!]! < years[b!]! ? 'a' : 'b';
    await page.keyboard.press(right);
    await expect(page.locator('.verdict-line')).toHaveText(/^RIGHT! \d{4} · \d{4}$/);
    await expect(page.locator('.q-count')).toHaveText('RUN 1');
    await page.keyboard.press('Enter');

    const [c, d] = await names();
    expect(c).not.toEqual(d);
    const wrong = years[c!]! < years[d!]! ? 'ArrowRight' : 'ArrowLeft';
    await page.keyboard.press(wrong);
    await expect(page.locator('.quiz-title')).toHaveText('GAME OVER');
    await expect(page.locator('.quiz-score')).toHaveText('Your run: 1.');
    await expect(page.getByText('A new best!')).toBeVisible();
    await expectAccessible(page, { label: 'game over' });
  });
});
