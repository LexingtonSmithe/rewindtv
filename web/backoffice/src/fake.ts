// A fake server for the page's tests: canned answers, and a record of every call (what was sent).
import type { Api } from './app';
import type { FindAnswer, FormJson, FoundCandidate, JobView, Lookups, PreviewAnswer, PreviewLabels } from './types';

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
  requests: FormJson[];
  /** The title's name each request carried, for the queue. */
  requestNames: (string | null)[];
  rechecks: string[];
  polls: number;
  queuePolls: number;
  cancels: string[];
}

/** What the fake server knows: the find's answer, how many copies a search adds, whether a search waits its turn
 * first, and the queue's answers in turn (then an empty queue). */
export interface FakeWorld {
  missing: string[];
  find: FindAnswer;
  copiesAdded: number;
  queued: boolean;
  queue: { job: JobView | null; queue: JobView[] }[];
}

export const SPECIAL: FoundCandidate = {
  source: 'tmdb-movie',
  id: 24491,
  name: 'Billy Connolly: Live in Dublin 2002',
  years: [2002, 2002],
  country: null,
  exact: true,
  url: 'https://www.themoviedb.org/movie/24491',
  held: null,
  copies: 0,
  kind: 'film',
};

export const RED_DWARF: FoundCandidate = {
  source: 'tvmaze',
  id: 368,
  name: 'Red Dwarf',
  years: [1988, 2020],
  country: 'GB',
  exact: true,
  url: 'https://www.tvmaze.com/shows/368',
  held: null,
  copies: 0,
  kind: 'show',
};

export function fakeApi(world: Partial<FakeWorld> = {}): { api: Api; calls: Calls; world: FakeWorld } {
  const w: FakeWorld = {
    missing: [],
    find: { candidates: [SPECIAL, RED_DWARF], held: [], events: [], searched: true },
    copiesAdded: 3,
    queued: false,
    queue: [],
    ...world,
  };
  const calls: Calls = {
    previews: [],
    saves: [],
    replaces: [],
    requests: [],
    requestNames: [],
    rechecks: [],
    polls: 0,
    queuePolls: 0,
    cancels: [],
  };
  // (asked once queued when the world says so, then once running, then done)
  const step = () => (w.queued ? calls.polls - 1 : calls.polls);
  const job = (id: string, kind: string): JobView => ({
    id,
    label: 'job',
    name: 'Red Dwarf',
    state: step() < 1 ? 'queued' : step() < 2 ? 'running' : 'done',
    position: step() < 1 ? 1 : null,
    lines: ['Getting the listing', 'Saving and searching archive.org for its copies'],
    progress: { what: 'uploads', done: 4, total: 10, uploads: 10 },
    seconds: 12,
    result:
      step() < 2
        ? null
        : {
            status: w.copiesAdded ? 'found' : 'resolved',
            title_key: 'tvmaze:368',
            name: 'Red Dwarf',
            kind,
            copies_added: w.copiesAdded,
            coverage: {
              kind: 'show',
              copies: w.copiesAdded,
              listed: 6,
              with_copy: w.copiesAdded,
              by_series: [{ series: 1, listed: 6, with_copy: w.copiesAdded }],
            },
          },
    error: null,
  });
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
    getFind: async () => w.find,
    getEvents: async () => ({ events: [] }),
    postPreview: async (form) => {
      calls.previews.push(form);
      return preview(w.missing);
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
    postRequest: async (form, name) => {
      calls.requests.push(form);
      calls.requestNames.push(name ?? null);
      calls.polls = 0;
      return { job: '1', position: w.queued ? 1 : null };
    },
    postRecheck: async (key) => {
      calls.rechecks.push(key);
      calls.polls = 0;
      return { job: '2', position: w.queued ? 2 : null };
    },
    getJob: async (id) => {
      calls.polls += 1;
      return { job: job(id, 'show') };
    },
    getQueue: async () => {
      calls.queuePolls += 1;
      const queue = w.queue.splice(0, 1)[0] ?? { job: null, queue: [] };
      return queue;
    },
    postJobCancel: async (id) => {
      calls.cancels.push(id);
      return { job: { ...job(id, 'show'), state: 'cancelled', position: null, result: null } };
    },
  };
  return { api, calls, world: w };
}
