// @vitest-environment jsdom
// The Titles page (title-values design 5, task 9): the model's changes, the prompt's lines, N sending nothing,
// clearing a value showing the worked-out one, and the page drawn from it.
import { describe, expect, it } from 'vitest';
import { ApiError } from '../api';
import { LOOKUPS, WORKED } from '../fake';
import type { JobView } from '../types';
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
  seriesLine,
  seriesName,
  seriesOf,
  toBody,
  blankWarnings,
  deleteLines,
  looseCopies,
  type CopyRow,
  type SavedAnswer,
  type TitleAnswer,
  type ValuesBody,
} from './model';
import {
  choicesFrom as itemChoices,
  clashes,
  holdBack,
  move,
  resultLine,
  saveLines,
  setSkip,
  toRows,
  useInstead,
  type ItemPreview,
  type ItemResult,
  type PreviewRow,
} from './item';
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

function copy(id: number, season: number | null, episode: number | null, identifier = `rd-${id}`): CopyRow {
  return {
    id,
    season,
    episode,
    identifier,
    file: `${identifier}.mp4`,
    item_url: `https://archive.org/details/${identifier}`,
    file_url: `https://archive.org/download/${identifier}/${identifier}.mp4`,
    playable: true,
    wrong: null,
    replaced_by: null,
    how: 'numbers',
  };
}

const RED_DWARF: TitleAnswer = {
  title: {
    key: 'tvmaze:368',
    kind: 'show',
    name: 'Red Dwarf',
    year: 1988,
    copies: 3,
    wikipedia_link: 'https://en.wikipedia.org/wiki/Red_Dwarf',
  },
  copies: [copy(1, 1, 1), copy(2, 1, 2), copy(3, 0, null, 'smeg-outs')],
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
    added: null,
    last_copy: null,
    after_watershed: false,
    ...over,
  };
}

const ROWS: ReportRow[] = [
  row('The Bill', { key: 'tvmaze:1', genres: ['Police'], year: 1984, copies: 40, rating: '12' }),
  row('Red Dwarf', { key: 'tvmaze:368', rating: '15', values: ['rating'], year: 1988, copies: 52 }),
  row('Zulu', { key: 'tmdb-film:14433', kind: 'film', rating: 'PG*', first_shown_on: null, genres: ['War'] }),
  row('999', { key: 'tvmaze:9', genres: ['Documentary'], subjects: ['Medicine'], rating: 'U' }),
];

function previewRow(file: string, over: Partial<PreviewRow> = {}): PreviewRow {
  return {
    file,
    length: 1800,
    season: 1,
    episode: 1,
    episode_title: 'The End',
    how: 'numbers',
    action: 'add',
    why: null,
    replaces: null,
    holder: null,
    ...over,
  };
}

const PREVIEW: ItemPreview = {
  identifier: 'rd-series-1',
  title_key: 'tvmaze:368',
  rows: [
    previewRow('e1.mp4'),
    previewRow('e2.mp4', {
      episode: 2,
      episode_title: 'Future Echoes',
      action: 'kept',
      holder: 2,
      why: 'a copy that plays is already there',
    }),
    previewRow('tribute.mp4', {
      season: null,
      episode: null,
      episode_title: null,
      how: 'none',
      action: 'unplaced',
      why: 'no episode found for it',
    }),
  ],
  episodes: [
    { season: 1, episode: 1, title: 'The End' },
    { season: 1, episode: 2, title: 'Future Echoes' },
    { season: 2, episode: 1, title: 'Kryten' },
  ],
};

const RESULT: ItemResult = {
  saved: [{ file: 'e1.mp4', season: 1, episode: 1, copy_id: 11 }],
  left_out: [{ file: 'tribute.mp4', why: "it doesn't play" }],
  marked_wrong: [],
  copies: [copy(11, 1, 1, 'rd-series-1')],
};

const JOB_DONE: JobView = {
  id: 'j1',
  label: 'item',
  name: 'Red Dwarf: new',
  state: 'done',
  position: null,
  lines: ['Done'],
  progress: { what: 'videos', done: 2, total: 2, uploads: 0 },
  seconds: 1,
  result: RESULT as unknown as JobView['result'],
  error: null,
};

function fake(over: Partial<ValuesApi> = {}) {
  const sent: ValuesBody[] = [];
  const calls: unknown[][] = [];
  const api: ValuesApi = {
    getItem: (link) =>
      Promise.resolve({
        identifier: 'new',
        title: 'New',
        description: '',
        date: null,
        videos: link.includes('two')
          ? [
              { file: 'a.mp4', original: 'a.mp4', length: 1800, link: '' },
              { file: 'b.mp4', original: 'b.mp4', length: 1700, link: '' },
            ]
          : [{ file: 'a.mp4', original: 'a.mp4', length: 1800, link: '' }],
        selected: link.includes('two') ? null : 'a.mp4',
        why_not_selected: null,
      }),
    postCopyWrong: (key, copyId) => {
      calls.push(['wrong', key, copyId]);
      return Promise.resolve({
        copies: RED_DWARF.copies.map((c) =>
          c.id === copyId ? { ...c, wrong: 'hand: deleted on the Titles page' } : c,
        ),
      });
    },
    getExcludeCopies: (identifier) => {
      calls.push(['exclude-copies', identifier]);
      return Promise.resolve({
        copies: [
          {
            id: 2,
            title_key: 'tvmaze:368',
            title_name: 'Red Dwarf',
            kind: 'show',
            season: 1,
            episode: 2,
            episode_title: 'Future Echoes',
            file_name: 'a.mp4',
          },
          {
            id: 40,
            title_key: 'name:fan-tape',
            title_name: 'Fan tape',
            kind: 'segment',
            season: null,
            episode: null,
            episode_title: null,
            file_name: 'a.mp4',
          },
        ],
      });
    },
    postExclude: (link, reason) => {
      calls.push(['exclude', link, reason]);
      return Promise.resolve({ marked: [2, 40], revived: [] });
    },
    getItemPreview: (key, link) => {
      calls.push(['preview', key, link]);
      return Promise.resolve(structuredClone(PREVIEW));
    },
    postItemSave: (key, link, rows) => {
      calls.push(['item-save', key, link, rows]);
      return Promise.resolve({ job: 'j1' });
    },
    getJob: (id) => {
      calls.push(['job', id]);
      return Promise.resolve({ job: { ...JOB_DONE, id } });
    },
    postCopyAdd: (key, season, episode, link, file) => {
      calls.push(['add', key, season, episode, link, file]);
      return Promise.resolve({ copy_id: 10, copies: [...RED_DWARF.copies, copy(10, 2, 1, 'added')] });
    },
    postCopyReplace: (key, copyId, link, file) => {
      calls.push(['replace', key, copyId, link, file]);
      return Promise.resolve({ copy_id: 9, copies: [...RED_DWARF.copies, copy(9, 1, 2, 'new')] });
    },
    getLookups: () => Promise.resolve(LOOKUPS),
    getTitles: () => Promise.resolve({ rows: structuredClone(ROWS) }),
    getTitle: () => Promise.resolve(structuredClone(RED_DWARF)),
    postTitleValues: (body) => {
      sent.push(body);
      const saved: SavedAnswer = {
        labels: { ...RED_DWARF.labels, audience: 'family' },
        values: { audience: { value: 'family', source: 'hand', set_at: 'now', note: null, from_request: false } },
        episodes: RED_DWARF.episodes,
        copies: RED_DWARF.copies,
        wikipedia_link: (body.set.wikipedia_link as string | undefined) ?? RED_DWARF.title.wikipedia_link,
      };
      return Promise.resolve(saved);
    },
    ...over,
  };
  return { api, sent, calls };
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
    const late = [...ROWS, row('Shameless', { after_watershed: true })];
    expect(late.filter((r) => passes(r, { ...NO_FILTERS, late: true })).map((r) => r.name)).toEqual(['Shameless']);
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

  it('sorts by when a title was added or its newest copy placed, undated last either way', () => {
    const dated = [
      row('Alpha', { added: '2026-11-04T10:00:00+00:00', last_copy: '2026-11-09T10:00:00+00:00' }),
      row('Beta', { added: '2026-11-10T08:00:00+00:00' }),
      row('Gamma'),
      row('Delta', { added: '2026-11-08T12:00:00+00:00', last_copy: '2026-11-08T12:00:00+00:00' }),
    ];
    const by = (sort: SortKey, desc: boolean): string[] =>
      [...dated].sort((a, b) => compare(a, b, sort, desc)).map((r) => r.name);
    expect(by('added', true)).toEqual(['Beta', 'Delta', 'Alpha', 'Gamma']);
    expect(by('added', false)).toEqual(['Alpha', 'Delta', 'Beta', 'Gamma']);
    expect(by('last_copy', true)).toEqual(['Alpha', 'Delta', 'Gamma', 'Beta']); // (a tie reversed, as elsewhere)
  });

  it('sorted by a date, a long list shows the newest across every letter, not a tab', () => {
    const many = Array.from({ length: PER_PAGE + 10 }, (_, i) =>
      row(`${['Alpha', 'Beta', 'Zed'][i % 3]} ${i}`, { added: `2026-11-${String((i % 28) + 1).padStart(2, '0')}` }),
    );
    const s = shown(many, { ...view, sort: 'added', desc: true });
    expect([s.tabbed, s.limited, s.rows.length]).toEqual([false, true, PER_PAGE]);
    expect(new Set(s.rows.map((r) => letterOf(r.name))).size).toBe(3);
    expect(s.rows[0]!.added).toBe('2026-11-28');
    expect(countLine(s, true)).toBe(`160 of 160 · showing the ${PER_PAGE} newest`);
  });

  it('a date column starts newest first', async () => {
    const app = new ValuesApp(fake().api);
    await app.start(null);
    app.sortBy('added');
    expect([app.view.report.sort, app.view.report.desc]).toEqual(['added', true]);
    app.sortBy('added');
    expect(app.view.report.desc).toBe(false);
    app.sortBy('year');
    expect(app.view.report.desc).toBe(false);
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

describe('the episodes, by series', () => {
  it('groups them by series in order, specials last', () => {
    const eps = [
      { season: 0, number: 1, title: 'Smeg Ups', aired: '1994-12-23', special: true, rating: 'PG' },
      ...RED_DWARF.episodes,
    ];
    const series = seriesOf(eps);
    expect(series.map((x) => seriesName(x.season))).toEqual(['Series 1', 'Series 2', 'Specials']);
    expect(series[0]!.episodes.map((e) => e.number)).toEqual([1, 2]);
  });

  it('sums a series up for its heading, with what the owner changed', () => {
    let s = fromAnswer(RED_DWARF);
    const one = (): string => seriesLine(s, seriesOf(s.answer.episodes)[0]!);
    expect(one()).toBe('2 episodes · rated PG');
    s = setSpecial(setSeasonRating(s, 1, '15'), 1, 2, true);
    expect(one()).toBe('2 episodes · rated 15 by you · 1 special · 1 marked by you');
  });
});

describe('links', () => {
  it('a Wikipedia link left empty is a change, listed, and warned of', () => {
    const s = setField(fromAnswer(RED_DWARF), 'wikipedia_link', '');
    expect(toBody(s).set).toEqual({ wikipedia_link: '' });
    expect(changeLines(s)).toEqual(['Wikipedia link: none (left empty).']);
    expect(blankWarnings(s)).toEqual(['⚠ Wikipedia link will be blank.']);
    expect(blankWarnings(fromAnswer(RED_DWARF))).toEqual([]);
  });

  it('any field left blank is warned of at the prompt', () => {
    const blank = { ...RED_DWARF, worked_out: { ...WORKED, rating: null } };
    const s = clearField(fromAnswer(blank), 'rating');
    expect(blankWarnings(s)).toEqual(['⚠ Rating will be blank.']);
  });

  it('the stored link is what enrich found until the owner sets one', () => {
    const s = fromAnswer(RED_DWARF);
    expect(current(s, 'wikipedia_link')).toEqual({ value: 'https://en.wikipedia.org/wiki/Red_Dwarf', owner: false });
    const none = { ...RED_DWARF, title: { ...RED_DWARF.title, wikipedia_link: null } };
    expect(hasChanges(setField(fromAnswer(none), 'wikipedia_link', ''))).toBe(false); // (nothing there: nothing to empty)
  });

  it('deleting a spot’s last copy that plays is warned of; copies on no episode are listed apart', () => {
    const s = fromAnswer(RED_DWARF);
    expect(deleteLines(s, 2).warnings).toEqual(['⚠ 1x2 will have no copy to play.']);
    expect(deleteLines(s, 2).lines[0]).toBe('Delete the copy of 1x2: rd-2 / rd-2.mp4?');
    expect(looseCopies(s).map((c) => c.id)).toEqual([3]);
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

  it('deletes a copy after asking, keeping unsaved changes', async () => {
    const { api, calls } = fake();
    const app = new ValuesApp(api);
    await app.start('tvmaze:368');
    app.setField('audience', 'family');
    app.askDelete(2);
    expect(app.view.prompt?.warnings).toEqual(['⚠ 1x2 will have no copy to play.']);
    await app.answerPrompt(true);
    expect(calls).toEqual([['wrong', 'tvmaze:368', 2]]);
    expect(app.view.state!.answer.copies.find((c) => c.id === 2)?.wrong).toBe('hand: deleted on the Titles page');
    expect(toBody(app.view.state!).set).toEqual({ audience: 'family' });
  });

  it('Delete can exclude the upload for good: its other copies listed, why required, then saved', async () => {
    const { api, calls } = fake();
    const app = new ValuesApp(api);
    await app.start('tvmaze:368');
    app.askDelete(2);
    expect(app.view.prompt?.exclude).toMatchObject({ identifier: 'rd-2', on: false });
    await app.setExcludeOn(true);
    expect(app.view.prompt?.exclude?.others).toEqual(['Fan tape']);
    await app.answerPrompt(true);
    expect(app.view.prompt?.exclude?.problem).toBe('Say why it’s never to be used.');
    expect(calls).toEqual([['exclude-copies', 'rd-2']]);
    app.setExcludeReason(' a fan edit ');
    await app.answerPrompt(true);
    expect(calls).toEqual([
      ['exclude-copies', 'rd-2'],
      ['exclude', 'rd-2', 'a fan edit'],
    ]);
    expect(app.view.prompt).toBeNull();
    expect(app.view.message).toBe('Upload excluded: 2 copies marked wrong. Searches won’t find it again.');
  });

  it('N on a delete does nothing', async () => {
    const { api, calls } = fake();
    const app = new ValuesApp(api);
    await app.start('tvmaze:368');
    app.askDelete(2);
    await app.answerPrompt(false);
    expect(calls).toEqual([]);
  });

  it('replaces a copy with a link, the file chosen when the item has several videos', async () => {
    const { api, calls } = fake();
    const app = new ValuesApp(api);
    await app.start('tvmaze:368');
    app.startReplace(2);
    await app.setReplaceLink('https://archive.org/details/two');
    expect(app.view.replacing?.videos?.length).toBe(2);
    app.setReplaceFile('b.mp4');
    await app.submitReplace();
    expect(calls).toEqual([['replace', 'tvmaze:368', 2, 'https://archive.org/details/two', 'b.mp4']]);
    expect(app.view.replacing).toBeNull();
    expect(app.view.state!.answer.copies.map((c) => c.id)).toContain(9);
  });

  it('adds a link to an episode with no copy', async () => {
    const { api, calls } = fake();
    const app = new ValuesApp(api);
    await app.start('tvmaze:368');
    app.startAdd(2, 1);
    await app.setReplaceLink('https://archive.org/details/one');
    await app.submitReplace();
    expect(calls).toEqual([['add', 'tvmaze:368', 2, 1, 'https://archive.org/details/one', 'a.mp4']]);
    expect(app.view.message).toBe('Copy added: copy 10.');
  });

  it('a refused replace keeps the form with its reason', async () => {
    const refuse = () => Promise.reject(new ApiError(422, 'no', [{ field: 'save', message: "it doesn't play" }]));
    const app = new ValuesApp(fake({ postCopyReplace: refuse }).api);
    await app.start('tvmaze:368');
    app.startReplace(2);
    await app.setReplaceLink('https://archive.org/details/one');
    await app.submitReplace();
    expect(app.view.replacing?.problems).toEqual([{ field: 'save', message: "it doesn't play" }]);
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
    expect(app.view.prompt).toEqual({ kind: 'save', lines: ['Audience: family, worked out as adult.'], warnings: [] });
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
  it('after the watershed is a tickbox the owner sets, off by the rules', async () => {
    const { api, sent } = fake();
    const app = new ValuesApp(api);
    const page = new ValuesPage(app);
    document.body.replaceChildren(page.root);
    app.subscribe((v) => page.update(v));
    await app.start('tvmaze:368');
    const box = document.getElementById('field-after_watershed') as HTMLInputElement;
    expect(box.type).toBe('checkbox');
    expect(box.checked).toBe(false);
    box.checked = true;
    box.dispatchEvent(new Event('change'));
    expect(toBody(app.view.state!).set).toEqual({ after_watershed: true });
    app.save();
    expect(app.view.prompt?.lines.join(' ')).toContain('After the watershed (night only)');
    await app.answerPrompt(true);
    expect(sent[0]?.set).toEqual({ after_watershed: true });
  });

  it('the Delete prompt’s exclude box takes typing (Y and N included) and Enter saves', async () => {
    const { api, calls } = fake();
    const app = new ValuesApp(api);
    const page = new ValuesPage(app);
    document.body.replaceChildren(page.root);
    app.subscribe((v) => page.update(v));
    await app.start('tvmaze:368');
    app.askDelete(2);
    const tick = document.getElementById('exclude-on') as HTMLInputElement;
    const why = document.getElementById('exclude-reason') as HTMLInputElement;
    expect(why.hidden).toBe(true);
    tick.checked = true;
    tick.dispatchEvent(new Event('change'));
    await new Promise((r) => setTimeout(r, 0));
    expect(why.hidden).toBe(false);
    expect(document.querySelector('.exclude')?.textContent).toContain('Also marked wrong: Fan tape.');
    why.focus();
    why.value = 'nay';
    why.dispatchEvent(new Event('input'));
    for (const key of ['n', 'y']) why.dispatchEvent(new KeyboardEvent('keydown', { key, bubbles: true }));
    expect(app.view.prompt?.exclude?.reason).toBe('nay');
    expect(document.activeElement).toBe(why); // (not pulled back to Yes as the view redraws)
    why.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true }));
    await new Promise((r) => setTimeout(r, 0));
    expect(calls).toContainEqual(['exclude', 'rd-2', 'nay']);
  });

  it('shows each episode’s copies with Delete and Replace, and the Wikipedia link', async () => {
    const app = new ValuesApp(fake().api);
    const page = new ValuesPage(app);
    document.body.replaceChildren(page.root);
    app.subscribe((v) => page.update(v));
    await app.start('tvmaze:368');
    expect((document.getElementById('field-wikipedia_link') as HTMLInputElement).value).toBe(
      'https://en.wikipedia.org/wiki/Red_Dwarf',
    );
    const details = document.querySelector<HTMLDetailsElement>('details.series')!;
    details.open = true;
    details.dispatchEvent(new Event('toggle'));
    const cell = details.querySelectorAll('tbody tr')[1]!.querySelector('td.copy-cell')!;
    expect(cell.querySelector('a')?.getAttribute('href')).toBe('https://archive.org/details/rd-2');
    expect(Array.from(cell.querySelectorAll('button')).map((b) => b.textContent)).toEqual(['Delete', 'Replace']);
    expect(document.querySelector('.copies')?.textContent).toContain('smeg-outs.mp4'); // (on no episode)
    const second = document.querySelectorAll<HTMLDetailsElement>('details.series')[1]!;
    second.open = true;
    second.dispatchEvent(new Event('toggle'));
    const kryten = second.querySelector('tbody tr td.copy-cell')!;
    expect(Array.from(kryten.querySelectorAll('button')).map((b) => b.textContent)).toEqual(['Add a link']);
  });

  it('shows a label of several values as pills: one added from the drop-down, one taken away with ×', async () => {
    const app = new ValuesApp(fake().api);
    const page = new ValuesPage(app);
    document.body.replaceChildren(page.root);
    app.subscribe((v) => page.update(v));
    await app.start('tvmaze:368');
    const field = document.getElementById('field-genres')!.closest('.field')!;
    const pills = () => Array.from(field.querySelectorAll('.pill span')).map((s) => s.textContent);
    const before = pills();
    expect(before.length).toBeGreaterThan(0);
    const add = document.getElementById('field-genres') as HTMLSelectElement;
    add.value = 'Boxing';
    add.dispatchEvent(new Event('change'));
    expect(pills()).toEqual([...before, 'Sport › Boxing']);
    field.querySelector<HTMLButtonElement>('button[aria-label="Remove Sport › Boxing"]')!.click();
    expect(pills()).toEqual(before);
  });

  it('opens a series to rate it and mark each episode special or regular', async () => {
    const app = new ValuesApp(fake().api);
    const page = new ValuesPage(app);
    document.body.replaceChildren(page.root);
    app.subscribe((v) => page.update(v));
    await app.start('tvmaze:368');
    const series = (): HTMLDetailsElement[] =>
      Array.from(document.querySelectorAll<HTMLDetailsElement>('details.series'));
    expect(series().map((d) => d.querySelector('summary strong')?.textContent)).toEqual(['Series 1', 'Series 2']);
    expect(series()[0]!.querySelector('table')).toBeNull(); // (drawn only when opened)
    series()[0]!.open = true;
    series()[0]!.dispatchEvent(new Event('toggle'));
    const rows = series()[0]!.querySelectorAll('tbody tr');
    expect(Array.from(rows).map((r) => r.querySelector('td.name')?.textContent)).toEqual(['The End', 'Future Echoes']);
    const mark = rows[1]!.querySelector('select')!;
    mark.value = 'true';
    mark.dispatchEvent(new Event('change'));
    expect(toBody(app.view.state!).set).toEqual({ special: { '1x2': true } });
    expect(series()[0]!.open).toBe(true); // (still open after the redraw)
    const rate = series()[0]!.querySelector<HTMLSelectElement>('.series-rating select')!;
    rate.value = '12';
    rate.dispatchEvent(new Event('change'));
    expect(toBody(app.view.state!).set).toEqual({ special: { '1x2': true }, seasons: { '1': { rating: '12' } } });
  });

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

describe('a whole item (item-links)', () => {
  it('saves what would be added; kept and unplaced rows start skipped', () => {
    const c = itemChoices(PREVIEW);
    expect(c.map((x) => x.skip)).toEqual([false, true, true]);
    expect(toRows(c)).toEqual([
      { file: 'e1.mp4', season: 1, episode: 1, how: 'numbers', replaces: null, instead: null },
    ]);
  });

  it('a moved row is the owner’s placing, and two on one episode clash', () => {
    let c = move(itemChoices(PREVIEW), 'tribute.mp4', 1, 1);
    expect(c[2]).toMatchObject({ season: 1, episode: 1, how: 'hand-link', skip: false });
    expect([...clashes(c)]).toEqual(['1x1']);
    expect(holdBack(c, 'show')).toBe('Two videos are going to 1x1: skip or move one.');
    c = move(c, 'tribute.mp4', 2, 1);
    expect(holdBack(c, 'show')).toBeNull();
  });

  it('use this instead stands a kept row in for the copy there, with a warning', () => {
    const c = useInstead(itemChoices(PREVIEW), 'e2.mp4');
    expect(toRows(c)[1]).toEqual({
      file: 'e2.mp4',
      season: 1,
      episode: 2,
      how: 'numbers',
      replaces: null,
      instead: 2,
    });
    expect(saveLines(c)).toEqual({
      lines: ['Save 2 videos as copies, each checked first (plays, in English).', '1 video is skipped.'],
      warnings: ['⚠ The copy on 1x2 will be marked wrong, in favour of e2.mp4.'],
    });
  });

  it('nothing chosen, or a chosen row with no episode, holds the save back', () => {
    const none = setSkip(itemChoices(PREVIEW), 'e1.mp4', true);
    expect(holdBack(none, 'show')).toBe('Choose at least one video.');
    const loose = setSkip(itemChoices(PREVIEW), 'tribute.mp4', false);
    expect(holdBack(loose, 'show')).toBe('Each chosen video needs an episode: choose one, or skip it.');
    expect(resultLine(RESULT)).toBe('Saved 1 · left out 1');
  });

  it('previews, asks, saves as a job and shows the title’s copies after', async () => {
    const { api, calls } = fake();
    const app = new ValuesApp(api, { pollDelay: 0 });
    await app.start('tvmaze:368');
    app.openItem();
    await app.previewItem('https://archive.org/details/rd-series-1');
    expect(app.view.item?.choices).toHaveLength(3);
    app.askItemSave();
    expect(app.view.prompt?.kind).toBe('item');
    await app.answerPrompt(true);
    expect(calls).toContainEqual([
      'item-save',
      'tvmaze:368',
      'https://archive.org/details/rd-series-1',
      [{ file: 'e1.mp4', season: 1, episode: 1, how: 'numbers', replaces: null, instead: null }],
    ]);
    expect(app.view.item?.result?.saved).toHaveLength(1);
    expect(app.view.state!.answer.copies.map((c) => c.id)).toEqual([11]);
  });

  it('N at the prompt saves nothing and keeps the choices', async () => {
    const { api, calls } = fake();
    const app = new ValuesApp(api, { pollDelay: 0 });
    await app.start('tvmaze:368');
    app.openItem();
    await app.previewItem('https://archive.org/details/rd-series-1');
    app.askItemSave();
    await app.answerPrompt(false);
    expect(calls.filter((c) => c[0] === 'item-save')).toEqual([]);
    expect(app.view.item?.choices).toHaveLength(3);
  });

  it('a failed job shows its reason', async () => {
    const failed = { ...JOB_DONE, state: 'failed' as const, result: null, error: 'no video nope.mp4' };
    const app = new ValuesApp(fake({ getJob: () => Promise.resolve({ job: failed }) }).api, { pollDelay: 0 });
    await app.start('tvmaze:368');
    app.openItem();
    await app.previewItem('https://archive.org/details/rd-series-1');
    app.askItemSave();
    await app.answerPrompt(true);
    expect(app.view.item?.problems).toEqual([{ field: 'save', message: 'no video nope.mp4' }]);
  });

  it('a save that waits its turn in the queue is followed until it runs and ends (R7.10)', async () => {
    const answers: JobView[] = [
      { ...JOB_DONE, state: 'queued', position: 2, result: null },
      { ...JOB_DONE, state: 'running', result: null },
      JOB_DONE,
    ];
    const app = new ValuesApp(fake({ getJob: () => Promise.resolve({ job: answers.shift() ?? JOB_DONE }) }).api, {
      pollDelay: 0,
    });
    await app.start('tvmaze:368');
    app.openItem();
    await app.previewItem('https://archive.org/details/rd-series-1');
    app.askItemSave();
    await app.answerPrompt(true);
    expect(answers).toEqual([]);
    expect(app.view.item?.result).toEqual(RESULT);
  });

  it('a save taken out of the queue says so', async () => {
    const cancelled = { ...JOB_DONE, state: 'cancelled' as const, result: null };
    const app = new ValuesApp(fake({ getJob: () => Promise.resolve({ job: cancelled }) }).api, { pollDelay: 0 });
    await app.start('tvmaze:368');
    app.openItem();
    await app.previewItem('https://archive.org/details/rd-series-1');
    app.askItemSave();
    await app.answerPrompt(true);
    expect(app.view.item?.problems).toEqual([{ field: 'save', message: 'taken out of the queue' }]);
  });

  it('the page draws the preview with its choices', async () => {
    const app = new ValuesApp(fake().api, { pollDelay: 0 });
    const page = new ValuesPage(app);
    document.body.replaceChildren(page.root);
    app.subscribe((v) => page.update(v));
    await app.start('tvmaze:368');
    document.querySelector<HTMLButtonElement>('.item-block button')!.click();
    await app.previewItem('https://archive.org/details/rd-series-1');
    const rows = Array.from(document.querySelectorAll('table.item tbody tr'));
    expect(rows.map((r) => r.querySelector('td.name')?.textContent)).toEqual(['e1.mp4', 'e2.mp4', 'tribute.mp4']);
    expect(Array.from(rows[1]!.querySelectorAll('button')).map((b) => b.textContent)).toEqual([
      'Include',
      'Use this instead',
    ]);
    const save = Array.from(document.querySelectorAll<HTMLButtonElement>('.item-block button')).find(
      (b) => b.textContent === 'Save these copies',
    )!;
    expect(save.disabled).toBe(false);
  });
});
