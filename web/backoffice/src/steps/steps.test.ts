// @vitest-environment jsdom
import { describe, expect, it } from 'vitest';
import { App } from '../app';
import { backupLine } from '../backup';
import { fakeApi } from '../fake';
import { length, day, episodeLabel } from '../text';
import { checksLine } from './link';
import { PromptView } from './prompt';
import { ReviewStep } from './review';
import { savedLine } from './saved';
import { spotSummary } from './spot';

async function previewed(missing: () => string[]) {
  const { api, calls } = fakeApi(missing);
  const app = new App(api, { searchDelay: 0, previewDelay: 0 });
  await app.start();
  await app.loadItem('0708-1_202607');
  await app.setKind('event');
  await app.search('Billy Connolly', null);
  await app.pickListing(app.view.candidates[0]!);
  await app.refreshPreview();
  return { app, calls };
}

describe('the review', () => {
  it('holds Save while anything is missing, each linked to its field', async () => {
    let missing = ['countries', 'rating'];
    const { app } = await previewed(() => missing);
    const review = new ReviewStep(app);
    review.update(app.view);
    expect(review.save.disabled).toBe(true);
    const links = [...review.root.querySelectorAll('.missing a')].map((a) => [a.textContent, a.getAttribute('href')]);
    expect(links).toEqual([
      ['Countries', '#field-countries'],
      ['Rating', '#field-rating'],
    ]);
    missing = [];
    await app.setLabel('rating', 'PG');
    await app.refreshPreview();
    review.update(app.view);
    expect(review.save.disabled).toBe(false);
    expect(review.root.querySelector('.missing a')).toBeNull();
  });

  it('lists the channels by profile, with why the rest wouldn’t take it', async () => {
    const { app } = await previewed(() => []);
    const review = new ReviewStep(app);
    review.update(app.view);
    const items = [...review.root.querySelectorAll('.channels li')].map((li) => li.textContent);
    expect(items).toEqual(['✓ Channel 4', 'BBC One: first shown on']);
    expect(review.root.querySelector('summary')?.textContent).toBe('Classic: 1 of 2 channels');
  });
});

describe('the prompt', () => {
  it('N sends nothing and puts every overridden field back', async () => {
    const { app, calls } = await previewed(() => []);
    const prompt = new PromptView(app);
    document.body.append(prompt.root);
    app.subscribe((v) => prompt.update(v));
    await app.setLabel('rating', '18');
    await app.requestSave();
    expect(prompt.root.hidden).toBe(false);
    expect(prompt.root.textContent).toContain('Rating has been overridden: 18, worked out as PG.');
    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'n' }));
    await new Promise((r) => setTimeout(r, 0));
    expect(calls.saves).toEqual([]);
    expect(prompt.root.hidden).toBe(true);
    expect(app.view.form.overridden.size).toBe(0);
    expect(app.view.form.values.rating).toBe('PG');
  });

  it('Escape counts as N, and Y saves', async () => {
    const { app, calls } = await previewed(() => []);
    const prompt = new PromptView(app);
    app.subscribe((v) => prompt.update(v));
    await app.requestSave(); // (the kind is overridden: event on a film listing)
    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }));
    await new Promise((r) => setTimeout(r, 0));
    expect(calls.saves).toEqual([]);
    await app.setKind('event');
    await app.requestSave();
    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'y' }));
    await new Promise((r) => setTimeout(r, 0));
    expect(calls.saves).toHaveLength(1);
  });
});

describe('how things are worded', () => {
  it('lengths and dates', () => {
    expect([length(1725), length(6750), length(59)]).toEqual(['28:45', '1:52:30', '0:59']);
    expect([day('1988-02-15'), day('2002'), day(null)]).toEqual(['15 Feb 1988', '2002', '']);
    expect(episodeLabel({ season: 1, number: 2, title: 'Future Echoes', aired: '1988-02-22' })).toBe(
      'S1 E2 · Future Echoes · 22 Feb 1988',
    );
    expect(episodeLabel({ season: 0, number: 3, title: 'Smeg Ups', aired: null })).toBe('Special 3 · Smeg Ups');
  });

  it('the checks, the spot, what was saved and the backup', async () => {
    const { app } = await previewed(() => []);
    expect(checksLine(app.view)).toBe('Plays: yes · Language: English');
    expect(spotSummary(app.view)).toBe('This copy is Billy Connolly: Live in Dublin 2002, 10 Feb 2002.');
    expect(backupLine(app.view)).toBe('Last backup 8 Nov 2026');
    await app.setKind('event');
    await app.requestSave();
    await app.answerPrompt(true);
    expect(savedLine(app.view)).toBe('X · series 1, episode 1. Saved copy 7.');
    expect(
      backupLine({ ...app.view, backup: { latest: '2026-11-01T00:00:00+00:00', saves_since: 2, folder_set: true } }),
    ).toBe('Last backup 1 Nov 2026 · 2 saves since: run python -I tools/catalogue.py backup');
    expect(backupLine({ ...app.view, backup: { latest: null, saves_since: 0, folder_set: false } })).toContain(
      'REWIND_BACKUP_DIR',
    );
  });
});
