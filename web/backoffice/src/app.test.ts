import { describe, expect, it } from 'vitest';
import { ApiError } from './api';
import { App } from './app';
import { fakeApi, RED_DWARF, SPECIAL, type FakeWorld } from './fake';
import type { JobView } from './types';

function make(world: Partial<FakeWorld> = {}) {
  const fake = fakeApi(world);
  const app = new App(fake.api, { searchDelay: 0, previewDelay: 0, pollDelay: 0 });
  return { app, ...fake };
}

/** A stand-up special found as a TMDB film, made an event, its link given (R7.6). */
async function specialAsEvent(world: Partial<FakeWorld> = {}) {
  const made = make(world);
  await made.app.start();
  await made.app.search('Billy Connolly', null);
  await made.app.pickCandidate(SPECIAL);
  await made.app.setKind('event');
  await made.app.loadItem('https://archive.org/details/0708-1_202607');
  await made.app.refreshPreview();
  return made;
}

describe('find first (R7.1)', () => {
  it('searches TVmaze and TMDB together and lists what it found', async () => {
    const { app } = make();
    await app.search('Red Dwarf', null);
    expect(app.view.find.candidates.map((c) => c.kind)).toEqual(['film', 'show']);
    expect(app.offerManual()).toBe(false);
    expect([...app.openSteps()]).toEqual(['find']);
  });

  it('offers to add manually only when a finished search found nothing', async () => {
    const { app } = make({ find: { candidates: [], held: [], events: [], searched: true } });
    expect(app.offerManual()).toBe(false); // (nothing searched yet)
    await app.search('Crystal Tipps', null);
    expect(app.offerManual()).toBe(true);
    void app.search('Crystal Tipps and', null); // (while a new one runs, the offer goes)
    expect(app.view.find.searching && !app.offerManual()).toBe(true);
  });

  it('a short name searches nothing', async () => {
    const { app } = make();
    await app.search('R', null);
    expect(app.view.find.searched).toBe(false);
  });
});

describe('a listed show or film: save the information, then search for copies (R7.4)', () => {
  it('opens the form with no link step, and the button says what it will do', async () => {
    const { app } = make();
    await app.pickCandidate(RED_DWARF);
    expect(app.view.mode).toBe('form');
    expect([...app.openSteps()]).toEqual(['find', 'kind', 'labels', 'review']);
    expect(app.needsLink()).toBe(false);
    expect(app.canSave()).toBe(true);
    expect(app.buttonText()).toBe('Add TV/Film information to the database and search for copies?');
  });

  it('starts the search with no link, follows it, and reports what it found', async () => {
    const { app, calls } = make();
    await app.pickCandidate(RED_DWARF);
    await app.requestSave();
    expect(calls.requests).toHaveLength(1);
    expect(calls.requests[0]!.link).toBe('');
    expect(calls.requests[0]!.listing).toEqual({ source: 'tvmaze', id: 368 });
    expect(calls.saves).toEqual([]);
    expect(app.view.job?.state).toBe('done');
    expect(app.view.job?.result?.copies_added).toBe(3);
    expect(app.view.attach).toBe(false);
    expect(app.openSteps().has('job')).toBe(true);
  });

  it('when it found nothing, offers the link box and attaches the link to the title (R7.5)', async () => {
    const { app, calls } = make({ copiesAdded: 0 });
    await app.pickCandidate(RED_DWARF);
    await app.requestSave();
    expect(app.view.attach).toBe(true);
    expect(app.openSteps().has('link') && app.openSteps().has('spot')).toBe(true);
    expect(app.buttonText()).toBe('Attach this link');
    await app.loadItem('https://archive.org/details/rd');
    await app.setSpot({ season: 1, episode: 1 });
    await app.requestSave();
    expect(calls.saves).toHaveLength(1);
    expect(calls.saves[0]!.listing).toEqual({ source: 'tvmaze', id: 368 });
    expect(calls.saves[0]!.link).toBe('https://archive.org/details/rd');
    expect(app.view.saved?.copy_id).toBe(7);
  });
});

describe('an event: the link is part of the form (R7.6)', () => {
  it('a film listing made an event asks for the link, and the kind is an override', async () => {
    const { app } = await specialAsEvent();
    expect(app.needsLink()).toBe(true);
    expect(app.openSteps().has('link')).toBe(true);
    expect(app.view.form.overridden.has('kind')).toBe(true);
    expect(app.buttonText()).toBe('Add to the database');
  });

  it('Save stays off until its link is checked', async () => {
    const { app } = make();
    await app.pickCandidate(SPECIAL);
    await app.setKind('event');
    expect(app.missing()).toContain('link');
    expect(app.canSave()).toBe(false);
  });

  it('with overrides, asks first; N sends nothing and puts every overridden field back', async () => {
    const { app, calls } = await specialAsEvent();
    await app.setLabel('rating', '15');
    await app.requestSave();
    expect(app.view.prompt?.lines).toEqual([
      'Kind has been overridden: event, worked out as film.',
      'Rating has been overridden: 15, worked out as PG.',
    ]);
    await app.answerPrompt(false);
    expect(calls.saves).toEqual([]);
    expect(calls.requests).toEqual([]);
    expect([app.view.form.kind, app.view.form.values.rating, app.view.form.overridden.size]).toEqual(['film', 'PG', 0]);
  });

  it('Y saves it with its link and the overrides', async () => {
    const { app, calls } = await specialAsEvent();
    await app.requestSave();
    await app.answerPrompt(true);
    expect(calls.saves).toHaveLength(1);
    expect(calls.saves[0]!.kind).toBe('event');
    expect(calls.saves[0]!.overrides).toEqual({ kind: { worked_out: 'film', owner: 'event' } });
    expect(app.view.saved?.copy_id).toBe(7);
  });

  it('a held event adds another episode, titled as it is', () => {
    const { app } = make();
    app.pickEvent({ key: 'event:1998-fifa-world-cup', name: '1998 FIFA World Cup', year: 1998, episodes: 2 });
    expect([app.view.form.kind, app.view.form.title, app.view.noListing]).toEqual([
      'event',
      '1998 FIFA World Cup',
      true,
    ]);
  });
});

describe('added by hand (R7.7)', () => {
  it('opens the manual form titled as searched, with the guesses and the link', async () => {
    const { app, calls } = make({ find: { candidates: [], held: [], events: [], searched: true } });
    await app.search('Crystal Tipps and Alistair', null);
    app.addManually();
    expect([app.view.mode, app.view.form.title, app.view.noListing]).toEqual([
      'form',
      'Crystal Tipps and Alistair',
      true,
    ]);
    expect(app.view.form.values.countries).toEqual(['GB']);
    await app.setKind('show');
    expect(app.openSteps().has('link') && app.openSteps().has('spot')).toBe(true);
    await app.setSpot({ season: 1, episode: 3 });
    await app.loadItem('https://archive.org/details/ct');
    await app.setLabel('genres', ['Comedy']);
    expect(app.canSave()).toBe(true);
    await app.requestSave();
    expect(calls.saves[0]!.listing).toBeNull();
    expect(calls.saves[0]!.title).toBe('Crystal Tipps and Alistair');
    expect(calls.saves[0]!.spot).toEqual({ season: 1, episode: 3 });
  });
});

describe('a held title (R7.8)', () => {
  const held = { ...RED_DWARF, held: 'tvmaze:368', copies: 4 };

  it('opens its held view, and searches for more copies', async () => {
    const { app, calls } = make({ find: { candidates: [held], held: [], events: [], searched: true } });
    await app.pickCandidate(held);
    expect(app.view.mode).toBe('held');
    expect([...app.openSteps()]).toEqual(['find', 'held']);
    await app.searchHeld();
    expect(calls.rechecks).toEqual(['tvmaze:368']);
    expect(app.view.job?.state).toBe('done');
  });

  it('nothing new found offers the link box for it', async () => {
    const { app } = make({ copiesAdded: 0 });
    await app.pickCandidate(held);
    await app.searchHeld();
    expect([app.view.mode, app.view.attach]).toEqual(['form', true]);
    expect(app.view.form.listing).toEqual({ source: 'tvmaze', id: 368 });
  });

  it('a held title with no listing doesn’t offer one (links are managed on their own page)', async () => {
    const { app } = make({ copiesAdded: 0 });
    app.pickHeld({ key: 'name:crystal tipps', name: 'Crystal Tipps', kind: 'show', copies: 1 });
    await app.searchHeld();
    expect([app.view.mode, app.view.attach]).toEqual(['held', false]);
  });

  it('"Wrong title?" goes back to find, and the right one is saved in its place with its link', async () => {
    const { app, calls } = make();
    await app.pickCandidate(held);
    app.markWrong(held);
    expect(app.view.mode).toBe('find');
    await app.pickCandidate(SPECIAL);
    expect(app.needsLink()).toBe(true); // (a replace saves through the link-request service)
    await app.loadItem('https://archive.org/details/x');
    await app.refreshPreview();
    expect(app.buttonText()).toBe('Replace and save');
    await app.requestSave();
    expect(app.view.prompt?.kind).toBe('replace');
    await app.answerPrompt(true);
    expect(calls.replaces.map((r) => r.confirm)).toEqual([false, true]);
  });
});

describe('refusals and starting again', () => {
  it('Save stays off while anything is missing', async () => {
    const { app, world } = make({ missing: ['countries'] });
    await app.pickCandidate(RED_DWARF);
    expect(app.canSave()).toBe(false);
    world.missing = [];
    await app.setLabel('countries', ['GB']);
    expect(app.canSave()).toBe(true);
  });

  it('a refused search keeps the form and shows why', async () => {
    const { api } = fakeApi();
    const app = new App(
      {
        ...api,
        postRequest: async (): Promise<never> => {
          throw new ApiError(409, 'a search is already running');
        },
      },
      { searchDelay: 0, previewDelay: 0, pollDelay: 0 },
    );
    await app.pickCandidate(RED_DWARF);
    await app.requestSave();
    expect(app.view.problems).toEqual([{ field: 'save', message: 'a search is already running' }]);
    expect(app.view.form.listing).not.toBeNull();
  });

  it('starting again clears everything but the lookups', async () => {
    const { app } = await specialAsEvent();
    app.addAnother();
    expect([app.view.mode, app.view.form.kind, app.view.find.name, app.view.choices !== null]).toEqual([
      'find',
      '',
      '',
      true,
    ]);
  });
});

describe('the queue (R7.10)', () => {
  const view = (id: string, name: string, state: JobView['state'], position: number | null = null): JobView => ({
    id,
    label: `show tvmaze ${id}`,
    name,
    state,
    position,
    lines: [],
    progress: { what: 'uploads', done: 1, total: 4, uploads: 4 },
    seconds: 3,
    result: null,
    error: null,
  });
  const settle = () => new Promise((r) => setTimeout(r, 20));

  it('a search sent to wait resets the page for the next title, noting where it went', async () => {
    const { app, calls } = make({ queued: true });
    await app.pickCandidate(RED_DWARF);
    const name = app.view.preview!.title.name;
    await app.requestSave();
    expect(calls.requestNames).toEqual([name]);
    expect([app.view.mode, app.view.form.kind, app.view.find.name, app.view.job]).toEqual(['find', '', '', null]);
    expect(app.view.queued).toBe(`${name} added to the queue: next to run.`);
    expect(calls.polls).toBe(0);
  });

  it('a search that starts at once is followed here until it ends', async () => {
    const { app } = make();
    await app.pickCandidate(RED_DWARF);
    await app.requestSave();
    expect([app.view.mode, app.view.job?.state, app.view.queued]).toEqual(['form', 'done', null]);
  });

  it('a held title sent to wait names itself in the note', async () => {
    const { app, calls } = make({ queued: true });
    app.view = {
      ...app.view,
      mode: 'held',
      held: { key: 'show:red-dwarf', name: 'Red Dwarf', kind: 'show', copies: 3, listing: null, candidate: null },
    };
    await app.searchHeld();
    expect(calls.rechecks).toEqual(['show:red-dwarf']);
    expect([app.view.mode, app.view.queued]).toEqual(['find', 'Red Dwarf added to the queue: 2nd to run.']);
  });

  it('asks after the searches under way until there are none', async () => {
    const running = view('1', 'Red Dwarf', 'running');
    const waiting = view('2', 'Blackadder', 'queued', 1);
    const { app, calls } = make({
      queue: [
        { job: running, queue: [waiting] },
        { job: null, queue: [] },
      ],
    });
    const shown: number[] = [];
    app.subscribe((v) => shown.push((v.queue.running ? 1 : 0) + v.queue.waiting.length));
    await app.start();
    await settle();
    expect(calls.queuePolls).toBe(2);
    expect(shown).toContain(2);
    expect(app.view.queue).toEqual({ running: null, waiting: [] });
  });

  it('Cancel takes a waiting search out of the queue', async () => {
    const running = view('1', 'Red Dwarf', 'running');
    const waiting = view('2', 'Blackadder', 'queued', 1);
    const { app, calls } = make();
    app.view = { ...app.view, queue: { running, waiting: [waiting] } };
    await app.cancelJob('2');
    expect(calls.cancels).toEqual(['2']);
    expect(app.view.queue.waiting).toEqual([]);
  });
});
