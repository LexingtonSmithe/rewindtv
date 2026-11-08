import { describe, expect, it } from 'vitest';
import { ApiError } from './api';
import { App } from './app';
import { fakeApi } from './fake';

/** The page with a stand-up special's link checked, kind event, its TMDB film listing picked and previewed. */
async function specialPicked(missing: () => string[] = () => []) {
  const { api, calls } = fakeApi(missing);
  const app = new App(api, { searchDelay: 0, previewDelay: 0 });
  await app.start();
  await app.loadItem('https://archive.org/details/0708-1_202607');
  await app.setKind('event');
  await app.search('Billy Connolly', null);
  await app.pickListing(app.view.candidates[0]!);
  await app.refreshPreview();
  return { app, calls };
}

describe('the steps open one after another', () => {
  it('opens each step when the one above is settled', async () => {
    const { api } = fakeApi();
    const app = new App(api, { searchDelay: 0, previewDelay: 0 });
    await app.start();
    expect([...app.openSteps()]).toEqual(['link']);
    await app.loadItem('0708-1_202607');
    expect(app.view.form.file).toBe('0708(1).ia.mp4'); // the one video, chosen
    expect([...app.openSteps()]).toEqual(['link', 'kind']);
    await app.setKind('film');
    expect([...app.openSteps()]).toEqual(['link', 'kind', 'listing']);
    await app.search('Billy Connolly', null);
    await app.pickListing(app.view.candidates[0]!);
    await app.refreshPreview();
    expect([...app.openSteps()]).toEqual(['link', 'kind', 'listing', 'labels', 'spot', 'review']);
  });

  it('an event with no listing opens its fields with the guesses set', async () => {
    const { api } = fakeApi();
    const app = new App(api, { searchDelay: 0, previewDelay: 0 });
    await app.loadItem('holyfield-lewis-i');
    await app.setKind('event');
    app.chooseNoListing();
    expect(app.openSteps().has('labels')).toBe(true);
    expect([app.view.form.values.countries, app.view.form.values.rating, app.view.form.values.audience]).toEqual([
      ['GB'],
      'U',
      'family',
    ]);
    expect(app.view.form.overridden.size).toBe(0);
  });
});

describe('the kind and the listing', () => {
  it('an event on a TMDB film listing is an override of the kind', async () => {
    const { app } = await specialPicked();
    expect(app.view.form.kind).toBe('event');
    expect(app.view.form.workedOut.kind).toBe('film');
    expect(app.view.form.overridden.has('kind')).toBe(true);
  });

  it('fills the labels from the preview, and the special as the event’s episode', async () => {
    const { app } = await specialPicked();
    expect(app.view.form.values.rating).toBe('PG');
    expect(app.view.form.spot).toEqual({ who: 'Billy Connolly: Live in Dublin 2002', date: '2002-02-10' });
  });
});

describe('Save and the prompt', () => {
  it('Save stays off while anything is missing', async () => {
    let missing = ['countries'];
    const { app } = await specialPicked(() => missing);
    expect(app.canSave()).toBe(false);
    expect(app.missing()).toContain('countries');
    missing = [];
    await app.setLabel('countries', ['GB']);
    await app.refreshPreview();
    expect(app.canSave()).toBe(true);
  });

  it('with overrides, asks first; N sends nothing and puts every overridden field back', async () => {
    const { app, calls } = await specialPicked();
    await app.setLabel('rating', '15');
    await app.setLabel('first_shown_on', 'Channel 4');
    await app.requestSave();
    expect(app.view.prompt?.lines).toEqual([
      'Kind has been overridden: event, worked out as film.',
      'First shown on has been overridden: Channel 4, worked out as Other.',
      'Rating has been overridden: 15, worked out as PG.',
    ]);
    await app.answerPrompt(false);
    expect(calls.saves).toEqual([]);
    expect(app.view.prompt).toBeNull();
    expect(app.view.form.overridden.size).toBe(0);
    expect([app.view.form.kind, app.view.form.values.rating, app.view.form.values.first_shown_on]).toEqual([
      'film',
      'PG',
      'Other',
    ]);
  });

  it('Y saves, sending the overrides with the labels changed', async () => {
    const { app, calls } = await specialPicked();
    await app.setLabel('first_shown_on', 'Channel 4');
    await app.requestSave();
    await app.answerPrompt(true);
    expect(calls.saves).toHaveLength(1);
    expect(calls.saves[0]!.kind).toBe('event');
    expect(calls.saves[0]!.labels).toEqual({ first_shown_on: 'Channel 4' });
    expect(calls.saves[0]!.overrides).toEqual({
      kind: { worked_out: 'film', owner: 'event' },
      first_shown_on: { worked_out: 'Other', owner: 'Channel 4' },
    });
    expect(app.view.saved?.copy_id).toBe(7);
  });

  it('with no overrides, saves straight away', async () => {
    const { api, calls } = fakeApi();
    const app = new App(api, { searchDelay: 0, previewDelay: 0 });
    await app.loadItem('0708-1_202607');
    await app.setKind('film');
    await app.search('Billy Connolly', null);
    await app.pickListing(app.view.candidates[0]!);
    await app.refreshPreview();
    await app.requestSave();
    expect(app.view.prompt).toBeNull();
    expect(calls.saves).toHaveLength(1);
  });

  it('a wrong title shows what would go, and only Y deletes and saves', async () => {
    const { app, calls } = await specialPicked();
    await app.setKind('film'); // (no overrides left)
    app.markWrong({ ...app.view.candidates[0]!, held: 'tmdb-film:1', copies: 1, name: 'Wrong one' });
    await app.requestSave();
    expect(calls.replaces.map((r) => r.confirm)).toEqual([false]);
    expect(app.view.prompt?.kind).toBe('replace');
    expect(app.view.prompt?.lines[0]).toBe('Wrong one will be deleted: 0 episodes and 1 copies (their files stay).');
    await app.answerPrompt(false);
    expect(calls.replaces.map((r) => r.confirm)).toEqual([false]);
    await app.requestSave();
    await app.answerPrompt(true);
    expect(calls.replaces.map((r) => r.confirm)).toEqual([false, false, true]);
    expect(app.view.saved?.copy_id).toBe(8);
  });

  it('a refusal keeps the form and shows the problems', async () => {
    const { api } = fakeApi();
    const refusing = {
      ...api,
      postSave: async (): Promise<never> => {
        throw new ApiError(409, 'The database is being written by `schedule`');
      },
    };
    const app = new App(refusing, { searchDelay: 0, previewDelay: 0 });
    await app.loadItem('0708-1_202607');
    await app.setKind('film');
    await app.search('Billy Connolly', null);
    await app.pickListing(app.view.candidates[0]!);
    await app.requestSave();
    expect(app.view.saved).toBeNull();
    expect(app.view.problems).toEqual([{ field: 'save', message: 'The database is being written by `schedule`' }]);
    expect(app.view.form.listing).not.toBeNull();
  });

  it('"Add another link" clears the form but keeps the kind', async () => {
    const { app } = await specialPicked();
    await app.setKind('film');
    await app.requestSave();
    app.addAnother();
    expect([app.view.form.kind, app.view.form.link, app.view.saved, app.view.choices !== null]).toEqual([
      'film',
      '',
      null,
      true,
    ]);
  });
});
