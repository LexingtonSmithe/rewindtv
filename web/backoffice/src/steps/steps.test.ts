// @vitest-environment jsdom
import { describe, expect, it } from 'vitest';
import { App } from '../app';
import { backupLine } from '../backup';
import { fakeApi, RED_DWARF, SPECIAL, type FakeWorld } from '../fake';
import { length, day, episodeLabel } from '../text';
import { FindStep } from './find';
import type { JobView } from '../types';
import { JobPanel, NO_COPIES, ordinal, progressLine, waitingLine } from './job';
import { LabelsStep } from './labels';
import { checksLine } from './link';
import { PromptView } from './prompt';
import { QueuePanel } from './queue';
import { ReviewStep } from './review';
import { savedLine } from './saved';
import { spotSummary } from './spot';

async function previewed(world: Partial<FakeWorld> = {}) {
  const fake = fakeApi(world);
  const app = new App(fake.api, { searchDelay: 0, previewDelay: 0, pollDelay: 0 });
  await app.start();
  await app.search('Billy Connolly', null);
  await app.pickCandidate(SPECIAL);
  await app.setKind('event');
  await app.loadItem('0708-1_202607');
  await app.refreshPreview();
  return { app, ...fake };
}

describe('the review', () => {
  it('holds Save while anything is missing, each linked to its field', async () => {
    const { app, world } = await previewed({ missing: ['countries', 'rating'] });
    const review = new ReviewStep(app);
    review.update(app.view);
    expect(review.save.disabled).toBe(true);
    const links = [...review.root.querySelectorAll('.missing a')].map((a) => [a.textContent, a.getAttribute('href')]);
    expect(links).toEqual([
      ['Countries', '#field-countries'],
      ['Rating', '#field-rating'],
    ]);
    world.missing = [];
    await app.setLabel('rating', 'PG');
    await app.refreshPreview();
    review.update(app.view);
    expect(review.save.disabled).toBe(false);
    expect(review.root.querySelector('.missing a')).toBeNull();
  });

  it('lists the channels by profile, with why the rest wouldn’t take it', async () => {
    const { app } = await previewed();
    const review = new ReviewStep(app);
    review.update(app.view);
    const items = [...review.root.querySelectorAll('.channels li')].map((li) => li.textContent);
    expect(items).toEqual(['✓ Channel 4', 'BBC One: first shown on']);
    expect(review.root.querySelector('summary')?.textContent).toBe('Classic: 1 of 2 channels');
  });
});

describe('the labels', () => {
  it('shows the genres worked out as pills, takes another from the drop-down and one away with ×', async () => {
    const { app } = await previewed();
    const labels = new LabelsStep(app);
    app.subscribe((v) => labels.update(v));
    const field = labels.root.querySelector('#field-genres')!.closest('.field')!;
    const pills = () => Array.from(field.querySelectorAll('.pill span')).map((s) => s.textContent);
    expect(pills()).toEqual(['Comedy']);
    const add = field.querySelector<HTMLSelectElement>('#field-genres')!;
    add.value = 'Football';
    add.dispatchEvent(new Event('change'));
    expect(app.view.form.values.genres).toEqual(['Comedy', 'Football']);
    expect(pills()).toEqual(['Comedy', 'Sport › Football']);
    expect(field.textContent).toContain('overridden');
    field.querySelector<HTMLButtonElement>('button[aria-label="Remove Comedy"]')!.click();
    expect(app.view.form.values.genres).toEqual(['Football']);
  });
});

describe('the prompt', () => {
  it('N sends nothing and puts every overridden field back', async () => {
    const { app, calls } = await previewed();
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
    const { app, calls } = await previewed();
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
    const { app } = await previewed();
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

describe('the find step', () => {
  it('offers to add manually only after a search that found nothing', async () => {
    const { api } = fakeApi({ find: { candidates: [], held: [], events: [], searched: true } });
    const app = new App(api, { searchDelay: 0, previewDelay: 0, pollDelay: 0 });
    const find = new FindStep(app);
    find.update(app.view);
    expect((find.root.querySelector('.manual') as HTMLElement).hidden).toBe(true);
    await app.search('Crystal Tipps', null);
    find.update(app.view);
    const manual = find.root.querySelector('.manual') as HTMLElement;
    expect(manual.hidden).toBe(false);
    expect(manual.textContent).toContain('No results for your title, would you like to add manually?');
  });

  it('lists TV and films in two columns, OR between them', async () => {
    const { api } = fakeApi();
    const app = new App(api, { searchDelay: 0, previewDelay: 0, pollDelay: 0 });
    const find = new FindStep(app);
    await app.search('Red Dwarf', null);
    find.update(app.view);
    const columns = [...find.root.querySelectorAll('.columns .column')].map((col) => [
      col.querySelector('h3')!.textContent,
      ...[...col.querySelectorAll('button')].map((b) => b.textContent),
    ]);
    expect(columns).toEqual([
      ['TV', 'Red Dwarf, 1988–2020'],
      ['Film', 'Billy Connolly: Live in Dublin 2002, 2002'],
    ]);
    expect(find.root.querySelector('.columns .or')!.textContent).toBe('OR');
  });

  it('folds the results away once one is picked, and Change opens them again', async () => {
    const { api } = fakeApi();
    const app = new App(api, { searchDelay: 0, previewDelay: 0, pollDelay: 0 });
    const find = new FindStep(app);
    app.subscribe((view) => find.update(view));
    await app.search('Red Dwarf', null);
    find.update(app.view);
    const results = find.root.querySelector('.results') as HTMLElement;
    const picked = find.root.querySelector('.picked-line') as HTMLElement;
    expect(results.hidden).toBe(false);
    (find.root.querySelector('.columns .column button') as HTMLButtonElement).click();
    await Promise.resolve();
    find.update(app.view);
    expect(results.hidden).toBe(true);
    expect(picked.hidden).toBe(false);
    expect(picked.textContent).toContain('TV: Red Dwarf, 1988–2020');
    (picked.querySelector('button') as HTMLButtonElement).click();
    expect(results.hidden).toBe(false);
    expect(picked.hidden).toBe(true);
  });
});

describe('the search job', () => {
  it('shows how far it has got, then what it found', async () => {
    const { api } = fakeApi();
    const app = new App(api, { searchDelay: 0, previewDelay: 0, pollDelay: 0 });
    await app.pickCandidate(RED_DWARF);
    await app.requestSave();
    const panel = new JobPanel();
    panel.update(app.view);
    expect(panel.root.textContent).toContain('Red Dwarf: 3 copies saved.');
    expect(panel.root.textContent).toContain('Series 1: 3 of 6');
    expect(progressLine({ ...app.view.job!, state: 'running' })).toBe('4 of 10 uploads · 10 uploads · 12s');
  });

  it('asks for a link when it found nothing', async () => {
    const { api } = fakeApi({ copiesAdded: 0 });
    const app = new App(api, { searchDelay: 0, previewDelay: 0, pollDelay: 0 });
    await app.pickCandidate(RED_DWARF);
    await app.requestSave();
    const panel = new JobPanel();
    panel.update(app.view);
    expect(panel.root.textContent).toContain(NO_COPIES);
  });
});

describe('the queue (R7.10)', () => {
  it('says where a waiting search is in the queue', () => {
    expect(['1', '2', '3', '4', '11', '12', '13', '21', '22', '103'].map((n) => ordinal(Number(n)))).toEqual([
      '1st',
      '2nd',
      '3rd',
      '4th',
      '11th',
      '12th',
      '13th',
      '21st',
      '22nd',
      '103rd',
    ]);
    const job = { position: 1 } as JobView;
    expect(waitingLine(job)).toBe('Waiting: next in the queue.');
    expect(waitingLine({ ...job, position: 3 })).toBe('Waiting: 3rd in the queue.');
  });

  it('the queue panel notes where a title sent to wait went', async () => {
    const { api } = fakeApi({ queued: true });
    const app = new App(api, { searchDelay: 0, previewDelay: 0, pollDelay: 0 });
    await app.pickCandidate(RED_DWARF);
    const name = app.view.preview!.title.name;
    await app.requestSave();
    const panel = new QueuePanel(app);
    panel.update({ ...app.view, queue: { running: null, waiting: [{ id: '1', name } as JobView] } });
    expect(panel.root.querySelector('p.note')!.textContent).toBe(`${name} added to the queue: next to run.`);
  });

  it('lists the search running and those waiting, each waiting one with Cancel', async () => {
    const job = (id: string, name: string, state: JobView['state']): JobView => ({
      id,
      label: id,
      name,
      state,
      position: state === 'queued' ? 1 : null,
      lines: [],
      progress: { what: 'uploads', done: 1, total: 4, uploads: 4 },
      seconds: 3,
      result: null,
      error: null,
    });
    const { api, calls } = fakeApi({
      queue: [{ job: job('1', 'Red Dwarf', 'running'), queue: [job('2', 'Blackadder', 'queued')] }],
    });
    const app = new App(api, { searchDelay: 0, previewDelay: 0, pollDelay: 0 });
    const panel = new QueuePanel(app);
    panel.update(app.view);
    expect(panel.root.hidden).toBe(true);
    await app.start();
    await new Promise((r) => setTimeout(r, 20));
    panel.update(app.view);
    expect(panel.root.hidden).toBe(true); // (the queue has emptied since)
    app.view = {
      ...app.view,
      queue: { running: job('1', 'Red Dwarf', 'running'), waiting: [job('2', 'Blackadder', 'queued')] },
    };
    panel.update(app.view);
    expect(panel.root.hidden).toBe(false);
    const rows = [...panel.root.querySelectorAll('li')].map((li) => li.textContent);
    expect(rows[0]).toBe('Red Dwarf · searching · 1 of 4 uploads · 4 uploads · 3s');
    expect(rows[1]).toBe('Blackadder · waiting Cancel');
    panel.root.querySelector<HTMLButtonElement>('button[aria-label="Cancel the search for Blackadder"]')!.click();
    await new Promise((r) => setTimeout(r, 0));
    expect(calls.cancels).toEqual(['2']);
  });
});
