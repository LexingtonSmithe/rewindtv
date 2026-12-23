// rewind[VHS] (rewind-video spec): the shop's shelves and boxes, renting, the VCR's deck, Eject and Return, and
// Report Issue from the VCR. Against e2e/fixtures/public/vhs/ at Thursday 1 January 2026, 20:10: the week begun on
// Friday 26 December. Nothing plays: archive.org answers 404, so every file on a tape fails.
import { onLoop } from './support/clock';
import { mockReports } from './support/report';
import { expect, test } from './support/test';
import { HOOK_FILM_AT, hookTape, rentals, shelf, withTapeOut } from './support/video';

test.describe('the header', () => {
  test('reads rewind[VHS] on the shop and the VCR, rewind[teletext] on the guide and rewind[tv] on the TV', async ({
    page,
  }) => {
    for (const path of ['/video.html', '/vhs.html']) {
      await page.goto(path);
      await expect(page.locator('header .logo')).toHaveText('rewind[VHS]');
      await expect(page.locator('header .logo')).toHaveAttribute('href', 'video.html');
    }
    await page.goto('/guide.html');
    await expect(page.locator('header .logo')).toHaveText('rewind[teletext]');
    await page.goto('/index.html');
    await expect(page.locator('header .logo')).toHaveText('rewind[tv]');
  });
});

test.describe('the shop', () => {
  test('has three shelves, U with PG, 12 with 15, and 18, each made up to one row of nine boxes', async ({ page }) => {
    await page.goto('/video.html');
    await expect(page.locator('#shopWeek')).toHaveText("This week's tapes · New films every Friday");
    await expect(page.locator('.shelf-sign')).toHaveText([
      /U\s*PG\s*All the family/,
      /12\s*15\s*Twelve and over/,
      /18\s*Eighteen and over/,
    ]);
    for (const name of ['All the family', 'Twelve and over', 'Eighteen and over'])
      await expect(shelf(page, name).locator('.box')).toHaveCount(9);
    await expect(shelf(page, 'All the family').locator('button.box .box-title')).toHaveText([
      'Toy Story',
      'Babe',
      'Hook',
      'Jumanji',
    ]);
    await expect(shelf(page, 'Twelve and over').locator('button.box .box-title')).toHaveText(['GoldenEye', 'Heat']);
    // The gaps: empty cases, and one snack reminder a shelf, none of them a control
    await expect(shelf(page, 'Eighteen and over').locator('.box.snack')).toHaveCount(1);
    await expect(page.locator('div.box').first()).not.toHaveRole('button');
  });

  test('a box opens its back, with the facts and Rent, and closes again', async ({ page }) => {
    await page.goto('/video.html');
    const box = page.getByRole('button', { name: /Jumanji/ });
    await box.click();
    await expect(box).toHaveAttribute('aria-expanded', 'true');
    const back = shelf(page, 'All the family').locator('.back');
    await expect(back.locator('h2')).toHaveText('Jumanji');
    await expect(back.locator('.facts')).toHaveText('1995 · 90 mins · Rated PG*');
    await expect(back.locator('.estimate-note')).toContainText('estimated');
    await expect(back.getByRole('button', { name: 'Rent' })).toBeVisible();
    await box.click();
    await expect(back).toBeHidden();
  });

  test('a film out of stock can be looked at but not rented', async ({ page }) => {
    await page.goto('/video.html');
    await expect(page.getByRole('button', { name: /Alien/ })).toContainText('OUT OF STOCK');
    await page.getByRole('button', { name: /Alien/ }).click();
    const back = shelf(page, 'Eighteen and over').locator('.back');
    await expect(back.locator('.state')).toHaveText('Out of stock');
    await expect(back.getByRole('button', { name: 'Rent' })).toHaveCount(0);
  });

  test.describe('on Friday', () => {
    test.use({ now: onLoop(0, 0, 1, 1) });
    test('puts the new week’s tapes up', async ({ page }) => {
      await page.goto('/video.html');
      await expect(page.locator('button.box .box-title')).toHaveText(['The Fugitive']);
    });
  });

  test('is shut when there are no shelves', async ({ page }) => {
    await page.route('**/vhs/shelves.json', (route) => route.fulfill({ status: 404, body: '' }));
    await page.goto('/video.html');
    await expect(page.locator('#shopWeek')).toHaveText('The shop is shut. Back soon.');
    await expect(page.locator('.box')).toHaveCount(0);
  });

  test('with a tape out, sends the viewer to the VCR', async ({ page }) => {
    await withTapeOut(page, hookTape());
    await page.goto('/video.html');
    await expect(page).toHaveURL(/\/vhs\.html$/);
  });
});

test.describe('renting', () => {
  test('Rent puts the tape in the VCR: the opener, warning, the cartoon, an advert, the feature card, the film', async ({
    page,
  }) => {
    await page.addInitScript(() => (Math.random = () => 0.99)); // (the last renter rewound it)
    await page.goto('/video.html');
    await page.getByRole('button', { name: /Hook/ }).click();
    await shelf(page, 'All the family').getByRole('button', { name: 'Rent' }).click();
    await expect(page).toHaveURL(/\/vhs\.html$/);
    await expect(page.locator('#nowMeta')).toHaveText('Hook (1991)');
    await expect(page.locator('#returnBtn')).toBeDisabled();
    const out = (await rentals(page)).out!;
    expect(out.film).toBe('film:e2e-hook');
    expect(out.pieces.map((p) => p.kind)).toEqual(['opener', 'card', 'cartoon', 'advert', 'card', 'film']);
    expect(out.pieces[0]).toMatchObject({ id: 'piac_psa', file: 'piracy.ia.mp4' });
    expect(out.position).toBe(0);
  });
});

test.describe('a tape the last renter didn’t rewind', () => {
  test('late in the week, a new rental can start at the credits, and says so', async ({ page }) => {
    await page.addInitScript(() => (Math.random = () => 0)); // (Thursday: a 60% chance, and this roll loses it)
    await page.goto('/video.html');
    await page.getByRole('button', { name: /Hook/ }).click();
    await shelf(page, 'All the family').getByRole('button', { name: 'Rent' }).click();
    await expect(page).toHaveURL(/\/vhs\.html$/);
    await expect(page.locator('#counter')).toHaveText('1:38:25'); // 5 seconds before the end of the film
    await expect(page.locator('#deckOsd')).toHaveText('NOT REWOUND!');
  });
});

test.describe('the VCR', () => {
  test('with no tape, says so and points to the shop', async ({ page }) => {
    await page.goto('/vhs.html');
    await expect(page.locator('#noTape')).toBeVisible();
    await expect(page.getByRole('link', { name: 'Rent one from rewind[VHS]' })).toBeVisible();
    await expect(page.locator('#deckButtons button')).toHaveCount(7);
    for (const b of await page.locator('#deckButtons button').all()) await expect(b).toBeDisabled();
    await expect(page.getByRole('button', { name: 'Large', exact: true })).toBeEnabled(); // (with or without a tape)
    await expect(page.locator('#returnBtn')).toBeDisabled();
    await expect(page.locator('#returnHint')).toHaveText('No tape out');
  });

  test('plays the tape on: the warning card, then each file in turn; a film that won’t play is chewed', async ({
    page,
    net,
  }) => {
    await withTapeOut(page, hookTape());
    await page.goto('/vhs.html');
    await page.locator('#insert').click();
    await expect(page.locator('#tapeCardText')).toHaveText('WARNING');
    await expect(page.locator('#deckOsd')).toHaveText('PLAY ▶');
    await page.clock.runFor(20_000);
    await expect(page.locator('#cardMsg')).toHaveText('This tape is chewed');
    // Each in turn: the cartoon and the advert fail and are skipped; the film fails and stops the tape
    expect([...new Set(net.archive)]).toEqual([
      'https://archive.org/download/e2e-looney-duck-amuck/Duck%20Amuck.mp4',
      'https://archive.org/download/e2e-advert-1991/Advert.mp4',
      'https://archive.org/download/e2e-hook/Hook.mp4',
    ]);
  });

  test('jumps add up behind the scan, and stop at the start', async ({ page }) => {
    await withTapeOut(page, hookTape(600));
    await page.goto('/vhs.html');
    await expect(page.locator('#counter')).toHaveText('0:10:00');
    await page.locator('#insert').click();
    await page.clock.runFor(500);
    await page.getByRole('button', { name: 'Forward 5 minutes' }).click();
    await page.getByRole('button', { name: 'Forward 30 seconds' }).click();
    await expect(page.locator('#scan')).toBeVisible();
    await expect(page.locator('#scanSign')).toHaveText('▶▶ FF');
    await page.clock.runFor(300);
    await expect(page.locator('#counter')).toHaveText('0:15:30');
    await page.clock.runFor(3000);
    await page.keyboard.press('Shift+ArrowLeft');
    await page.keyboard.press('Shift+ArrowLeft');
    await page.keyboard.press('Shift+ArrowLeft');
    await page.keyboard.press('Shift+ArrowLeft');
    await expect(page.locator('#scanSign')).toHaveText('◀◀ REW');
    await page.clock.runFor(300);
    await expect(page.locator('#counter')).toHaveText('0:00:00');
  });

  test('Rewind runs the counter back to the start and waits there', async ({ page }) => {
    await withTapeOut(page, hookTape(2400));
    await page.goto('/vhs.html');
    await page.getByRole('button', { name: 'Rewind to the start' }).click();
    await expect(page.locator('#scanSign')).toHaveText('◀◀ REW');
    await page.clock.runFor(4000);
    await expect(page.locator('#counter')).toHaveText('0:00:00');
    await expect(page.locator('#deckOsd')).toHaveText('PAUSE ❚❚');
    await expect(page.locator('#tapeCardText')).toHaveText('WARNING');
  });
});

test.describe('Eject and Return', () => {
  test('Eject asks to be kind; ejected as it is, the tape keeps its place for next time', async ({ page }) => {
    await withTapeOut(page, hookTape(600));
    await page.goto('/vhs.html');
    await page.getByRole('button', { name: 'Eject' }).click();
    const dialog = page.getByRole('dialog', { name: 'Be kind, rewind!' });
    await expect(dialog).toBeVisible();
    await dialog.getByRole('button', { name: 'Eject as it is' }).click();

    await expect(page.locator('#tapeCardText')).toHaveText('TAPE EJECTED');
    await expect(page.getByRole('button', { name: 'Play' })).toBeDisabled();
    await expect(page.locator('#returnHint')).toHaveText('Not rewound: it keeps your place');
    await page.getByRole('button', { name: 'Return tape to store' }).click();

    await expect(page).toHaveURL(/\/video\.html$/);
    const kept = await rentals(page);
    expect(kept.out).toBeNull();
    expect(kept.shelf['film:e2e-hook']?.position).toBe(600);

    // Renting it again picks up where it was left
    await page.getByRole('button', { name: /Hook/ }).click();
    await shelf(page, 'All the family').getByRole('button', { name: 'Rent' }).click();
    await expect(page).toHaveURL(/\/vhs\.html$/);
    await expect(page.locator('#counter')).toHaveText('0:10:00');
  });

  test('rewound first, the tape goes back afresh', async ({ page }) => {
    await withTapeOut(page, hookTape(600));
    await page.goto('/vhs.html');
    await page.getByRole('button', { name: 'Eject' }).click();
    await page.getByRole('dialog').getByRole('button', { name: 'Rewind' }).click();
    await page.clock.runFor(3000);
    await expect(page.locator('#tapeCardText')).toHaveText('TAPE EJECTED');
    await expect(page.locator('#returnHint')).toHaveText('Rewound. Thank you!');
    await page.getByRole('button', { name: 'Return tape to store' }).click();
    await expect(page).toHaveURL(/\/video\.html$/);
    expect(await rentals(page)).toEqual({ out: null, shelf: {} });
  });

  test('an ejected tape can go back in, and Keep watching leaves it in', async ({ page }) => {
    await withTapeOut(page, hookTape(600));
    await page.goto('/vhs.html');
    await page.getByRole('button', { name: 'Eject' }).click();
    await page.getByRole('dialog').getByRole('button', { name: 'Keep watching' }).click();
    await expect(page.locator('#returnBtn')).toBeDisabled();

    await page.getByRole('button', { name: 'Eject' }).click();
    await page.getByRole('dialog').getByRole('button', { name: 'Eject as it is' }).click();
    await page.getByRole('button', { name: 'Put the tape back in' }).click();
    await expect(page.locator('#returnBtn')).toBeDisabled();
    await expect(page.getByRole('button', { name: 'Play' })).toBeEnabled();
    await expect(page.locator('#counter')).toHaveText('0:10:00');
  });

  test('a rewound tape ejects without asking', async ({ page }) => {
    await withTapeOut(page, hookTape(0));
    await page.goto('/vhs.html');
    await page.keyboard.press('e');
    await expect(page.getByRole('dialog')).toBeHidden();
    await expect(page.locator('#returnBtn')).toBeEnabled();
  });
});

test.describe('Report Issue on the VCR', () => {
  test('reports the file on screen as profile vhs, channel 0', async ({ page }) => {
    const sent = await mockReports(page);
    await withTapeOut(page, hookTape(HOOK_FILM_AT + 100));
    await page.goto('/vhs.html');
    await page.locator('#insert').click();
    await expect(page.locator('#report')).toBeVisible();
    await page.locator('#reportBtn').click();
    await page.locator('#reportList button', { hasText: 'Broken' }).click();
    await page.locator('#reportDetails button', { hasText: 'Never loads' }).click();
    await expect(page.locator('#reportMsg')).toHaveText('Thank you');
    expect(sent).toHaveLength(1);
    expect(sent[0]!.refused).toBeNull();
    expect(sent[0]!.body).toMatchObject({ id: 'e2e-hook', file: 'Hook.mp4', profile: 'vhs', channel: 0 });
  });
});

test.describe('the VCR’s sounds', () => {
  /** Records each sound the page plays (by file), without needing real audio. */
  async function listen(page: import('@playwright/test').Page): Promise<() => Promise<string[]>> {
    await page.addInitScript(() => {
      const played: string[] = [];
      (window as unknown as { played: string[] }).played = played;
      HTMLMediaElement.prototype.play = function (this: HTMLMediaElement) {
        if (this instanceof HTMLAudioElement) played.push(this.src.replace(/^.*\/([a-z-]+)[^/]*\.mp3$/, '$1'));
        return Promise.resolve();
      };
    });
    return () => page.evaluate(() => (window as unknown as { played: string[] }).played);
  }

  test('a new rental clunks in the first time it plays, and not again', async ({ page }) => {
    const played = await listen(page);
    await withTapeOut(page, hookTape());
    await page.goto('/vhs.html');
    await page.locator('#insert').click();
    expect(await played()).toEqual(['vhs-insert']);
    await page.reload();
    await page.locator('#insert').click();
    expect(await played()).toEqual([]);
  });

  test('Eject clunks out, and Rewind whirrs', async ({ page }) => {
    const played = await listen(page);
    await withTapeOut(page, hookTape(600));
    await page.goto('/vhs.html');
    await page.getByRole('button', { name: 'Rewind to the start' }).click();
    await page.clock.runFor(3000);
    await page.getByRole('button', { name: 'Eject' }).click();
    expect(await played()).toEqual(['vhs-rewind', 'vhs-eject']);
  });

  test('stay quiet with the site sounds off', async ({ page }) => {
    const played = await listen(page);
    await page.addInitScript(() => localStorage.setItem('customise', JSON.stringify({ sounds: false })));
    await withTapeOut(page, hookTape());
    await page.goto('/vhs.html');
    await page.locator('#insert').click();
    expect(await played()).toEqual([]);
  });
});

test.describe('the VCR’s second row', () => {
  test('has the TV’s sizes: Standard, Large and Full screen', async ({ page }) => {
    await page.goto('/vhs.html');
    const large = page.getByRole('button', { name: 'Large', exact: true });
    await large.click();
    await expect(page.locator('body')).toHaveAttribute('data-size', 'large');
    await expect(large).toHaveAttribute('aria-pressed', 'true');
    await page.getByRole('button', { name: 'Standard', exact: true }).click();
    await expect(page.locator('body')).toHaveAttribute('data-size', 'standard');
    await page.getByRole('button', { name: 'Full screen' }).click();
    await expect
      .poll(() =>
        page.evaluate(
          () => !!document.fullscreenElement || document.getElementById('player')!.classList.contains('fill'),
        ),
      )
      .toBe(true);
  });

  test('V+ and V− step the volume by tens, and the deck’s buttons sit on a row of their own', async ({ page }) => {
    await page.addInitScript(() => localStorage.setItem('volume', JSON.stringify({ vol: 0.43, muted: false })));
    await page.goto('/vhs.html');
    await page.getByRole('button', { name: 'Volume up' }).click();
    await expect(page.locator('#volPct')).toHaveText('50%');
    await page.getByRole('button', { name: 'Volume down' }).click();
    await expect(page.locator('#volPct')).toHaveText('40%');
    const deck = await page.locator('#deckButtons').boundingBox();
    const volume = await page.locator('#volume').boundingBox();
    expect(volume!.y).toBeGreaterThan(deck!.y + deck!.height - 1);
  });
});
