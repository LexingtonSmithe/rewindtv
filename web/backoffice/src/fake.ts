// A fake server for the page's tests: canned answers, and a record of every call (what was sent).
import type { Api } from './app';
import type { FormJson, Lookups, PreviewAnswer, PreviewLabels } from './types';

export const LOOKUPS: Lookups = {
  kinds: ['show', 'film', 'event'],
  genres: [
    { name: 'Comedy', subs: ['Stand-up'] },
    { name: 'Sport', subs: ['Football', 'Boxing'] },
  ],
  first_shown_on_channels: ['BBC One', 'ITV', 'Channel 4', 'Sky One', 'Other'],
  countries: ['GB', 'US'],
  ratings: ['U', 'PG', '12', '15', '18'],
  audiences: ['family', 'adult'],
  formats: ['series', 'one-off'],
  seasonal_kinds: ['Christmas'],
};

export const WORKED: PreviewLabels = {
  genres: ['Comedy'],
  subjects: [],
  countries: ['GB'],
  rating: 'PG',
  rating_shown: 'PG*',
  rating_guessed: true,
  audience: 'adult',
  first_shown_on: 'Other',
  format: 'one-off',
  animated: false,
  dayparts: ['evening'],
  year: 2002,
};

export function preview(missing: string[] = [], over: Partial<PreviewAnswer> = {}): PreviewAnswer {
  return {
    title: {
      key: 'event:billy-connolly-live-in-dublin-2002',
      kind: 'event',
      name: 'Billy Connolly: Live in Dublin 2002',
      year: 2002,
      summary: null,
      wikipedia_link: null,
      held: false,
      renown: 10,
    },
    labels: WORKED,
    worked_out: WORKED,
    episodes: [
      { season: 1, number: 1, title: 'Billy Connolly: Live in Dublin 2002', aired: '2002-02-10', special: false },
    ],
    spot: null,
    episode: { title: 'Billy Connolly: Live in Dublin 2002', aired: '2002-02-10' },
    missing,
    channels: [
      { profile: 'preset_0', profile_name: 'Classic', number: 4, name: 'Channel 4', takes: true, why: null },
      { profile: 'preset_0', profile_name: 'Classic', number: 1, name: 'BBC One', takes: false, why: 'first shown on' },
    ],
    suggested_kind: null,
    suggested_why: null,
    ...over,
  };
}

export interface Calls {
  previews: FormJson[];
  saves: FormJson[];
  replaces: { replace: string; form: FormJson; confirm: boolean }[];
}

export function fakeApi(missing: () => string[] = () => []): { api: Api; calls: Calls } {
  const calls: Calls = { previews: [], saves: [], replaces: [] };
  const api: Api = {
    getLookups: async () => LOOKUPS,
    getBackup: async () => ({ latest: '2026-11-08T12:00:00+00:00', saves_since: 0, folder_set: true }),
    getItem: async () => ({
      identifier: '0708-1_202607',
      title: 'Billy Connolly Live: Dublin 2002',
      description: '',
      date: '2002',
      videos: [{ file: '0708(1).ia.mp4', original: '0708(1).mp4', length: 6349, link: 'https://archive.org/x' }],
      selected: '0708(1).ia.mp4',
      why_not_selected: null,
    }),
    getFileChecks: async () => ({ plays: true, language: 'English', mismatch: null, ok: true, why: null }),
    getListings: async () => ({
      candidates: [
        {
          source: 'tmdb-movie',
          id: 24491,
          name: 'Billy Connolly: Live in Dublin 2002',
          years: [2002, 2002],
          country: null,
          exact: true,
          url: 'https://www.themoviedb.org/movie/24491',
          held: null,
          copies: 0,
        },
      ],
    }),
    getEvents: async () => ({ events: [] }),
    postPreview: async (form) => {
      calls.previews.push(form);
      return preview(missing());
    },
    postSave: async (form) => {
      calls.saves.push(form);
      return { title_key: 'event:x', name: 'X', spot: [1, 1], copy_id: 7, outcome: 'added' };
    },
    postReplace: async (replace, form, confirm) => {
      calls.replaces.push({ replace, form, confirm });
      const going = {
        key: replace,
        name: 'Wrong one',
        kind: 'film',
        year: 1999,
        episodes: 0,
        copies: 1,
        genres: [],
        origin: 'requested',
      };
      return confirm
        ? { deleted: going, title_key: 'event:x', name: 'X', spot: [1, 1], copy_id: 8, outcome: 'added' as const }
        : { would_delete: going, deleted: false as const };
    },
  };
  return { api, calls };
}
