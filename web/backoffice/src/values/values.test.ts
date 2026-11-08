// @vitest-environment jsdom
// The Title values page (title-values design 5, task 9): the model's changes, the prompt's lines, N sending nothing,
// clearing a value showing the worked-out one, and the page drawn from it.
import { describe, expect, it } from 'vitest';
import { ApiError } from '../api';
import { LOOKUPS, WORKED } from '../fake';
import { ValuesApp, type ValuesApi } from './app';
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
import {
  compare,
  countLine,
  letterOf,
  NO_FILTERS,
  passes,
  PER_PAGE,
  shown,
  type ReportRow,
  type SortKey,
} from './report';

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

function row(name: string, over: Partial<ReportRow> = {}): ReportRow {
  return {
    key: `tvmaze:${name}`,
    name,
    kind: 'show',
    year: 1990,
    copies: 1,
    rating: 'PG',
    first_shown_on: 'BBC One',
    genres: ['Sitcom'],
    subjects: [],
    values: [],
    ...over,
  };
}

const ROWS: ReportRow[] = [
  row('The Bill', { key: 'tvmaze:1', genres: ['Police'], year: 1984, copies: 40, rating: '12' }),
  row('Red Dwarf', { key: 'tvmaze:368', rating: '15', values: ['rating'], year: 1988, copies: 52 }),
  row('Zulu', { key: 'tmdb-film:14433', kind: 'film', rating: 'PG*', first_shown_on: null, genres: ['War'] }),
  row('999', { key: 'tvmaze:9', genres: ['Documentary'], subjects: ['Medicine'], rating: 'U' }),
];

function fake(over: Partial<ValuesApi> = {}) {
  const sent: ValuesBody[] = [];
  const api: ValuesApi = {
    getLookups: () => Promise.resolve(LOOKUPS),
    getTitles: () => Promise.resolve({ rows: structuredClone(ROWS) }),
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

describe('the report (after the catalogue page)', () => {
  const view = { filters: NO_FILTERS, sort: 'name' as SortKey, desc: false, letter: 'A' };

  it('searches names, genres and subjects, and filters by kind and the chips', () => {
    const f = (over: object) => ROWS.filter((r) => passes(r, { ...NO_FILTERS, ...over })).map((r) => r.name);
    expect(f({ search: 'dwarf' })).toEqual(['Red Dwarf']);
    expect(f({ search: 'police' })).toEqual(['The Bill']);
    expect(f({ search: 'medicine' })).toEqual(['999']);
    expect(f({ kind: 'film' })).toEqual(['Zulu']);
    expect(f({ mine: true })).toEqual(['Red Dwarf']);
    expect(f({ guessed: true })).toEqual(['Zulu']);
    expect(f({ noChannel: true })).toEqual(['Zulu']);
  });

  it('sorts by name without "The", and by any column either way', () => {
    expect(shown(ROWS, view).rows.map((r) => r.name)).toEqual(['999', 'The Bill', 'Red Dwarf', 'Zulu']);
    expect(letterOf('The Bill')).toBe('B');
    expect(letterOf('999')).toBe('0–9');
    const by = (sort: SortKey, desc = false): string[] =>
      [...ROWS].sort((a, b) => compare(a, b, sort, desc)).map((r) => r.name);
    expect(by('copies', true)).toEqual(['Red Dwarf', 'The Bill', 'Zulu', '999']); // (a tie reversed too, as on the catalogue page)
    expect(by('rating')).toEqual(['999', 'Zulu', 'The Bill', 'Red Dwarf']);
    expect(by('values')[0]).toBe('Red Dwarf');
  });

  it('splits a long list into a tab per letter, unless searching', () => {
    const many = Array.from({ length: PER_PAGE + 1 }, (_, i) => row(`${i % 2 ? 'Alpha' : 'Beta'} ${i}`));
    const s = shown(many, { ...view, letter: 'Q' });
    expect(s.tabbed && s.letter === 'A' && s.rows.every((r) => r.name.startsWith('Alpha'))).toBe(true);
    expect(countLine(s)).toBe(`151 of 151 · showing ${s.rows.length} under A`);
    expect(shown(many, { ...view, filters: { ...NO_FILTERS, search: 'a' } }).tabbed).toBe(false);
    expect(countLine(shown(ROWS, view))).toBe('4 of 4');
  });
});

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
  it('loads every held title, then filters and sorts them in the page', async () => {
    const app = new ValuesApp(fake().api);
    await app.start(null);
    expect(app.view.rows).toHaveLength(4);
    app.filter({ kind: 'film' });
    expect(shown(app.view.rows!, app.view.report).rows.map((r) => r.name)).toEqual(['Zulu']);
    app.filter({ kind: 'all' });
    app.sortBy('copies');
    app.sortBy('copies');
    expect(app.view.report.desc).toBe(true);
  });

  it('Edit opens a title, and Back returns to the report asked again', async () => {
    let asked = 0;
    const { api } = fake({
      getTitles: () => {
        asked += 1;
        return Promise.resolve({ rows: ROWS });
      },
    });
    const app = new ValuesApp(api);
    await app.start(null);
    await app.open('tvmaze:368');
    expect(app.view.state?.answer.title.name).toBe('Red Dwarf');
    app.setField('audience', 'family');
    await app.back();
    expect(app.view.state).toBeNull();
    expect(asked).toBe(2);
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
  it('draws the report with sortable columns and chips, and Edit opens the title', async () => {
    const app = new ValuesApp(fake().api);
    const page = new ValuesPage(app);
    document.body.replaceChildren(page.root);
    app.subscribe((v) => page.update(v));
    await app.start(null);
    const names = (): (string | null)[] =>
      Array.from(document.querySelectorAll('table.report tbody td.name')).map((td) => td.textContent);
    expect(names()).toEqual(['999', 'The Bill', 'Red Dwarf', 'Zulu']);
    expect(document.querySelector('.count')?.textContent).toBe('4 of 4');
    const head = (label: string): HTMLButtonElement =>
      Array.from(document.querySelectorAll<HTMLButtonElement>('table.report th button')).find(
        (b) => b.textContent === label,
      )!;
    head('Copies').click();
    head('Copies').click();
    expect(names()[0]).toBe('Red Dwarf');
    const chip = (label: string): HTMLButtonElement =>
      Array.from(document.querySelectorAll<HTMLButtonElement>('.chips button')).find((b) => b.textContent === label)!;
    chip('Guessed ratings').click();
    expect(names()).toEqual(['Zulu']);
    chip('Guessed ratings').click();
    Array.from(document.querySelectorAll<HTMLButtonElement>('table.report tbody button'))[0]!.click();
    await new Promise((r) => setTimeout(r, 0));
    expect(document.getElementById('step-report')?.hidden).toBe(true);
    expect(document.getElementById('step-values')?.hidden).toBe(false);
  });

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
