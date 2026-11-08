// @vitest-environment jsdom
// The Title values page (title-values design 5, task 9): the model's changes, the prompt's lines, N sending nothing,
// clearing a value showing the worked-out one, and the page drawn from it.
import { describe, expect, it } from 'vitest';
import { ApiError } from '../api';
import { LOOKUPS, WORKED } from '../fake';
import type { FindAnswer } from '../types';
import { heldIn, ValuesApp, type ValuesApi } from './app';
import {
  changeLines,
  clearField,
  current,
  fromAnswer,
  hasChanges,
  setField,
  setNote,
  setSeasonRating,
  setSpecial,
  toBody,
  type SavedAnswer,
  type TitleAnswer,
  type ValuesBody,
} from './model';
import { ownerLine, ValuesPage } from './page';

const RED_DWARF: TitleAnswer = {
  title: { key: 'tvmaze:368', kind: 'show', name: 'Red Dwarf', year: 1988, copies: 52 },
  labels: { ...WORKED, rating: '15', rating_shown: '15', rating_guessed: false },
  worked_out: { ...WORKED, rating: 'PG' },
  values: {
    rating: {
      value: '15',
      source: 'hand',
      set_at: '2026-11-08T12:00:00+00:00',
      note: 'the uncut tapes',
      from_request: false,
    },
    'genres+': {
      value: ['Satire'],
      source: 'hand',
      set_at: '2026-11-08T12:00:00+00:00',
      note: null,
      from_request: false,
    },
  },
  episodes: [
    { season: 1, number: 1, title: 'The End', aired: '1988-02-15', special: false, rating: 'PG' },
    { season: 1, number: 2, title: 'Future Echoes', aired: '1988-02-22', special: false, rating: 'PG' },
    { season: 2, number: 1, title: 'Kryten', aired: '1988-09-06', special: false, rating: 'PG' },
  ],
};

const FOUND: FindAnswer = {
  candidates: [
    {
      source: 'tvmaze',
      id: 368,
      name: 'Red Dwarf',
      years: [1988, 2020],
      country: 'GB',
      exact: true,
      url: '',
      held: 'tvmaze:368',
      copies: 52,
      kind: 'show',
    },
    {
      source: 'tmdb-movie',
      id: 1,
      name: 'Red Dwarf Film',
      years: [1999, 1999],
      country: null,
      exact: false,
      url: '',
      held: null,
      copies: 0,
      kind: 'film',
    },
  ],
  held: [{ key: 'name:red-dwarf-fan', name: 'Red Dwarf Fan Edit', kind: 'show', copies: 1 }],
  events: [{ key: 'event:red-dwarf-live', name: 'Red Dwarf Live', year: 2000, episodes: 1 }],
  searched: true,
};

function fake(over: Partial<ValuesApi> = {}) {
  const sent: ValuesBody[] = [];
  const api: ValuesApi = {
    getLookups: () => Promise.resolve(LOOKUPS),
    getFind: () => Promise.resolve(FOUND),
    getTitle: () => Promise.resolve(structuredClone(RED_DWARF)),
    postTitleValues: (body) => {
      sent.push(body);
      const saved: SavedAnswer = {
        labels: { ...RED_DWARF.labels, audience: 'family' },
        values: { audience: { value: 'family', source: 'hand', set_at: 'now', note: null, from_request: false } },
        episodes: RED_DWARF.episodes,
      };
      return Promise.resolve(saved);
    },
    ...over,
  };
  return { api, sent };
}

describe('the model', () => {
  it('starts with no changes, the owner’s values over the worked-out ones', () => {
    const s = fromAnswer(RED_DWARF);
    expect(hasChanges(s)).toBe(false);
    expect(current(s, 'rating')).toEqual({ value: '15', owner: true });
    expect(current(s, 'audience')).toEqual({ value: 'adult', owner: false });
  });

  it('clearing a value shows the worked-out one, and is listed as going back to it', () => {
    const s = clearField(fromAnswer(RED_DWARF), 'rating');
    expect(current(s, 'rating')).toEqual({ value: 'PG', owner: false });
    expect(toBody(s)).toEqual({ key: 'tvmaze:368', set: {}, clear: ['rating'], notes: {} });
    expect(changeLines(s)).toEqual(['Rating: cleared, back to PG as worked out.']);
  });

  it('setting the value already held, or nothing where nothing is held, is no change', () => {
    expect(hasChanges(setField(fromAnswer(RED_DWARF), 'rating', '15'))).toBe(false);
    expect(hasChanges(setField(fromAnswer(RED_DWARF), 'audience', ''))).toBe(false);
    const back = setField(setField(fromAnswer(RED_DWARF), 'audience', 'family'), 'audience', null);
    expect(hasChanges(back)).toBe(false);
  });

  it('lists each change for the prompt (R4.3)', () => {
    let s = setField(fromAnswer(RED_DWARF), 'audience', 'family');
    s = setField(s, 'countries', ['GB', 'US']);
    s = clearField(s, 'genres+');
    s = setNote(s, 'rating', 'the cut tapes');
    s = setSeasonRating(s, 2, '12');
    s = setSpecial(s, 1, 2, true);
    expect(changeLines(s)).toEqual([
      'Countries: GB, US, worked out as GB.',
      'Rating note: “the cut tapes”.',
      'Audience: family, worked out as adult.',
      'Genres added: cleared.',
      'Series ratings: series 2 12.',
      'Specials: 1x2 special.',
    ]);
    expect(toBody(s)).toEqual({
      key: 'tvmaze:368',
      set: {
        audience: 'family',
        countries: ['GB', 'US'],
        seasons: { '2': { rating: '12' } },
        special: { '1x2': true },
      },
      clear: ['genres+'],
      notes: { rating: 'the cut tapes' },
    });
  });

  it('a series rating or special taken off again is no change', () => {
    const s = setSpecial(setSeasonRating(setSeasonRating(fromAnswer(RED_DWARF), 1, '15'), 1, null), 1, 1, null);
    expect(hasChanges(s)).toBe(false);
  });

  it('a note set back to the held one is no change', () => {
    expect(hasChanges(setNote(fromAnswer(RED_DWARF), 'rating', ' the uncut tapes '))).toBe(false);
  });
});

describe('the controller', () => {
  it('finds held titles only, each once: listed, unlisted and events', () => {
    expect(heldIn(FOUND).map((f) => f.key)).toEqual(['tvmaze:368', 'name:red-dwarf-fan', 'event:red-dwarf-live']);
  });

  it('opens the title named in the address', async () => {
    const app = new ValuesApp(fake().api);
    await app.start('tvmaze:368');
    expect(app.view.state?.answer.title.name).toBe('Red Dwarf');
    expect(app.view.choices?.ratings.map((r) => r.value)).toContain('15');
  });

  it('asks before saving, and N sends nothing and puts every change back', async () => {
    const { api, sent } = fake();
    const app = new ValuesApp(api);
    await app.start('tvmaze:368');
    app.setField('audience', 'family');
    app.save();
    expect(app.view.prompt).toEqual(['Audience: family, worked out as adult.']);
    await app.answerPrompt(false);
    expect(sent).toEqual([]);
    expect(app.view.prompt).toBeNull();
    expect(hasChanges(app.view.state!)).toBe(false);
  });

  it('Y sends the changes and shows the title tagged again', async () => {
    const { api, sent } = fake();
    const app = new ValuesApp(api);
    await app.start('tvmaze:368');
    app.setField('audience', 'family');
    app.save();
    await app.answerPrompt(true);
    expect(sent).toEqual([{ key: 'tvmaze:368', set: { audience: 'family' }, clear: [], notes: {} }]);
    expect(app.view.state?.answer.labels.audience).toBe('family');
    expect(hasChanges(app.view.state!)).toBe(false);
    expect(app.view.message).toBe('Saved: Red Dwarf tagged again.');
  });

  it('with nothing changed, nothing is asked', async () => {
    const app = new ValuesApp(fake().api);
    await app.start('tvmaze:368');
    app.save();
    expect(app.view.prompt).toBeNull();
    expect(app.view.message).toBe('Nothing has changed.');
  });

  it('a refusal keeps the changes and shows its problems', async () => {
    const refuse = () => Promise.reject(new ApiError(422, 'bad', [{ field: 'rating', message: 'no such rating' }]));
    const app = new ValuesApp(fake({ postTitleValues: refuse }).api);
    await app.start('tvmaze:368');
    app.setField('audience', 'family');
    app.save();
    await app.answerPrompt(true);
    expect(app.view.problems).toEqual([{ field: 'rating', message: 'no such rating' }]);
    expect(hasChanges(app.view.state!)).toBe(true);
  });
});

describe('the page', () => {
  it('draws each label with what the rules give, the owner’s value, and Clear', async () => {
    const app = new ValuesApp(fake().api);
    const page = new ValuesPage(app);
    document.body.replaceChildren(page.root);
    app.subscribe((v) => page.update(v));
    await app.start('tvmaze:368');
    const rating = document.getElementById('field-rating') as HTMLSelectElement;
    expect(rating.value).toBe('15');
    const row = rating.closest('.field')!;
    expect(row.textContent).toContain('rules give: PG');
    expect(row.textContent).toContain('set by you · 2026-11-08');
    Array.from(row.querySelectorAll('button'))
      .find((b) => b.textContent === 'Clear')!
      .click();
    expect(rating.value).toBe('PG');
    expect(ownerLine(app.view.state!, 'rating')).toBe('to be cleared');
    expect(document.getElementById('field-genres+')).toBeNull(); // (shown, never set: no control)
    expect(document.body.textContent).toContain('Genres added');
  });
});
