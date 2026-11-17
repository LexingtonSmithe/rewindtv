// Writes the e2e fixtures in public/: each preset's schedules, listings and stats, laid out the way
// tools/rewind/services/schedule.py lays out the profile shape it imagines (see README.md). Run it from web/ after
// changing it, and commit what it writes:
//
//   node e2e/fixtures/make.ts
//
// Every loop must add up to whole days; the script stops if one doesn't.
import { mkdirSync, rmSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import type { PanelInfo } from '../../src/lib/panel.ts';
import type { Chapter, Media, ScheduleFile } from '../../src/lib/schedule.ts';
import type { Preroll, Rating, VhsFilm, Week } from '../../src/lib/tape.ts';
import type { Day, Question } from '../../src/games/quiz/game.ts';
import type { Puzzle, PuzzleDay } from '../../src/games/hangman/game.ts';
import type { Entry } from '../../src/games/first/game.ts';
import { type Episode, type Title, type TitleSummary, nameKey } from '../../src/lib/titles.ts';

const DAY = 86400;
const PUBLIC = join(import.meta.dirname, 'public');
const OUT = join(PUBLIC, 'schedules');

// ---------- what goes on air ----------

const CLOSED = 'This channel has closed down. Transmission resumes shortly.';

const closedown: Media = {
  id: 'closedown',
  closedown: true,
  title: 'Closedown',
  file: '',
  chapters: [],
  timing: 'exact',
  description: CLOSED,
};

/** A break piece cut from a reel: adverts on ITV and Channel 4, continuity on the BBC. */
function reel(id: string, title: string, adverts = true): Media {
  return {
    id,
    file: `${id}.mp4`,
    break: true,
    title: adverts ? 'Advertisements' : 'Continuity',
    timing: 'exact',
    chapters: [{ at: 0, title: adverts ? 'Adverts' : 'Continuity' }],
    description: `From: ${title}`,
  };
}

/** An off-air tape played whole, optionally with the programmes on it as chapters. */
function tape(id: string, title: string, chapters: Chapter[] = [], extra: Partial<Media> = {}): Media {
  return {
    id,
    title,
    file: `${id}.mp4`,
    description: `${title}, recorded off air.`,
    timing: chapters.length ? 'exact' : 'none',
    chapters,
    ...extra,
  };
}

interface EpisodeOf {
  show: string;
  /** Always given: every real show chapter carries the catalogue's season (a soap's is its year). */
  season: number;
  episode: number;
  episodeTitle?: string;
  aired: string;
  rating?: string;
  ratingEstimated?: boolean;
  tags: string[];
  summary?: string;
  /** The upload's own title. Most episodes have none: the scheduler writes `"title": null` and the site names them
   * from their chapter, so only a few fixtures carry one. */
  uploadTitle?: string;
  wikipediaLink?: string;
}

const pad = (n: number) => String(n).padStart(2, '0');
const slug = (s: string) =>
  s
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-|-$/g, '');

/** An episode of a show, with the P301 info the scheduler stamps on its chapter. */
function episode(e: EpisodeOf): Media {
  const code = `${e.season}x${pad(e.episode)}`;
  const id = `e2e-${slug(e.show)}-${slug(code)}`;
  const info: PanelInfo = {
    show: e.show,
    archive: { id },
    kind: 'show',
    season: e.season,
    episode: e.episode,
    ...(e.episodeTitle ? { episodeTitle: e.episodeTitle } : {}),
    ...(e.summary ? { episodeSummary: e.summary } : {}),
    showSummary: `${e.show}, a fixture for the end-to-end tests.`,
    aired: e.aired,
    year: Number(e.aired.slice(0, 4)),
    ...(e.rating ? { rating: e.rating } : {}),
    ...(e.ratingEstimated ? { ratingEstimated: true } : {}),
    tags: e.tags,
    ...(e.wikipediaLink ? { wikipediaLink: e.wikipediaLink } : {}),
  };
  return {
    id,
    title: e.uploadTitle ?? null,
    file: `${e.show} ${code}.mp4`,
    timing: 'exact',
    chapters: [{ at: 0, title: e.show, episode: `${e.show} ${code}`, info }],
  };
}

/** A film; on a commercial channel it's shown in parts (the same media, from different start points). */
function film(name: string, year: number, rating: string, tags: string[], ratingEstimated = false): Media {
  const id = `e2e-${slug(name)}-${year}`;
  return {
    id,
    title: `Film: ${name} (${year})`,
    file: `${id}.mp4`,
    description: `${name}, a film for the end-to-end tests.`,
    timing: 'exact',
    chapters: [
      {
        at: 0,
        title: `${name} (${year})`,
        info: {
          show: name,
          archive: { id },
          kind: 'film',
          year,
          rating,
          ...(ratingEstimated ? { ratingEstimated: true } : {}),
          showSummary: `${name}, a film for the end-to-end tests.`,
          tags,
        },
      },
    ],
  };
}

// ---------- laying a channel out ----------

/** [what, how long, from where in the file] */
type Run = [Media, number, number?];

function channel(number: number, runs: Run[], loudnessTarget: number | null = -29): ScheduleFile {
  const total = runs.reduce((t, [, d]) => t + d, 0);
  if (total % DAY) throw new Error(`channel ${number}: the loop is ${total}s, not whole days`);
  const media: Media[] = [];
  const index = new Map<Media, number>();
  const slots: [number, number, number?][] = runs.map(([m, d, start]) => {
    let i = index.get(m);
    if (i === undefined) {
      i = media.push(m) - 1;
      index.set(m, i);
    }
    return start ? [i, d, start] : [i, d];
  });
  return { channel: `Channel ${number}`, number, loudness_target: loudnessTarget, version: 2, media, slots };
}

/** The same runs over and over, to fill `seconds`. */
function repeat(runs: Run[], times: number): Run[] {
  return Array.from({ length: times }, () => runs).flat();
}

// ---------- listings and stats ----------

interface Listing {
  key: string;
  name: string;
  kind: 'show' | 'news' | 'tape' | 'film' | 'reel';
  year: number | null;
  episodes: number;
}

/** What a channel shows, keyed the way the scheduler keys listings.json. */
function listingsOf(file: ScheduleFile): Listing[] {
  const seen = new Map<string, Listing>();
  const eps = new Map<string, Set<string>>();
  for (const m of file.media ?? []) {
    if (m.closedown) continue;
    const info = m.chapters?.[0]?.info;
    const title = m.title ?? '';
    let l: Listing;
    if (m.break) l = { key: m.id, name: m.description!.replace(/^From: /, ''), kind: 'reel', year: null, episodes: 1 };
    else if (title.startsWith('Film: '))
      l = { key: title, name: info!.show, kind: 'film', year: info!.year ?? null, episodes: 1 };
    else if (info) {
      const kind = info.tags?.includes('News') ? 'news' : 'show';
      l = { key: info.show, name: info.show, kind, year: info.year ?? null, episodes: 0 };
      const set = eps.get(info.show) ?? new Set<string>();
      set.add(m.id);
      eps.set(info.show, set);
    } else l = { key: m.id, name: title, kind: 'tape', year: null, episodes: 1 };
    if (!seen.has(`${l.kind}/${l.key}`)) seen.set(`${l.kind}/${l.key}`, l);
  }
  return [...seen.values()].map((l) => (l.episodes ? l : { ...l, episodes: eps.get(l.key)?.size ?? 0 }));
}

function listingsFile(files: ScheduleFile[]): unknown {
  const channels: Record<string, (Listing & { channels: number[] })[]> = {};
  const merged = new Map<string, Listing & { channels: number[] }>();
  for (const f of files) {
    channels[String(f.number)] = listingsOf(f).map((l) => ({ ...l, channels: [f.number] }));
    for (const l of listingsOf(f)) {
      const m = merged.get(`${l.kind}/${l.key}`) ?? { ...l, channels: [] };
      m.channels = [...new Set([...m.channels, f.number])].sort();
      merged.set(`${l.kind}/${l.key}`, m);
    }
  }
  const entries = [...merged.values()].sort((a, b) => a.name.toLowerCase().localeCompare(b.name.toLowerCase()));
  return { channels, entries };
}

function statsFile(files: ScheduleFile[], built: string, hours: Record<number, [number, number]> = {}): unknown {
  const chans = files.map((f) => {
    const l = listingsOf(f);
    const total = (f.slots ?? []).reduce((t, [, d]) => t + d, 0);
    const shows = l.filter((x) => x.kind === 'show');
    return {
      number: f.number,
      loop_days: total / DAY,
      programmes: shows.length,
      episodes: shows.reduce((t, x) => t + x.episodes, 0),
      episode_hours: 0,
      tapes: l.filter((x) => x.kind === 'tape').length,
      tape_hours: 0,
      films: l.filter((x) => x.kind === 'film').length,
      hours: hours[f.number] ?? [0, 24],
      biggest: shows.slice(0, 2).map((x) => ({ name: x.name, episodes: x.episodes })),
    };
  });
  const sum = (k: 'programmes' | 'episodes' | 'films' | 'tapes') => chans.reduce((t, c) => t + c[k], 0);
  return {
    updated: built.slice(0, 10),
    built,
    hours: 1234,
    episodes: sum('episodes'),
    programmes: sum('programmes'),
    films: sum('films'),
    tapes: sum('tapes'),
    rules: { max_share: 0.06, max_per_day: 4, repeat_gap_hours: 3, film_gap_hours: 16, max_loop_days: 365 },
    channels: chans,
  };
}

/** JSON a person can read in a diff: indented, but each slot (or other short array of numbers) on one line. */
function write(path: string, data: unknown): void {
  mkdirSync(dirname(path), { recursive: true });
  const text = JSON.stringify(data, null, 1).replace(
    /\[\s*(-?[\d.]+(?:,\s*-?[\d.]+)*)\s*\]/g,
    (_, nums: string) => `[${nums.replace(/\s+/g, '')}]`,
  );
  writeFileSync(path, `${text}\n`);
}

/** Everything any preset shows, for the catalogue. */
const shown = new Map<string, Listing>();

function preset(id: string, files: ScheduleFile[], built: string, hours?: Record<number, [number, number]>): void {
  for (const f of files) for (const l of listingsOf(f)) if (l.kind !== 'reel') shown.set(`${l.kind}/${l.key}`, l);
  for (const f of files) write(join(OUT, id, `${id}_schedule_${f.number}.json`), f);
  write(join(OUT, id, `${id}_listings.json`), listingsFile(files));
  write(join(OUT, id, `${id}_stats.json`), statsFile(files, built, hours));
}

// ---------- preset_0: Classic-like, five full channels ----------

function classic(): void {
  const bbc1Junction = reel('e2e-bbc1-junctions-1996', 'BBC One junctions 1996', false);
  const bbc2Junction = reel('e2e-bbc2-junctions-1992', 'BBC Two junctions 1992', false);
  const itvAds = reel('e2e-adverts-1994', '1994 adverts');
  const c4Ads = reel('e2e-c4-adverts-1999', '1999 Channel 4 adverts');
  const cbbcJunction = reel('e2e-cbbc-links-1995', 'CBBC links 1995', false);

  // BBC One: a daytime tape split into programmes (with a filler chapter), soap, news, drama, a film straight through.
  const daytime = tape('e2e-bbc1-daytime-1996', 'BBC One Daytime (12 March 1996)', [
    { at: 0, title: 'Breakfast News' },
    { at: 10800, title: 'Continuity' },
    { at: 10920, title: 'Going for a Song (12 March 1996)' },
    { at: 12720, title: 'Neighbours' },
  ]);
  const ch1 = channel(1, [
    [closedown, 21600],
    [daytime, 43200],
    [
      episode({ show: 'EastEnders', season: 1996, episode: 31, aired: '1996-03-12', rating: 'PG', tags: ['Soap'] }),
      1800,
    ],
    [bbc1Junction, 120],
    [
      episode({
        show: 'BBC Nine O’Clock News',
        season: 1997,
        episode: 51,
        episodeTitle: '12 March 1997',
        aired: '1997-03-12',
        tags: ['News'],
      }),
      1680,
    ],
    [bbc1Junction, 120, 120],
    [episode({ show: 'Casualty', season: 11, episode: 5, aired: '1996-10-05', rating: '12', tags: ['Drama'] }), 3480],
    [bbc1Junction, 120, 240],
    [
      episode({
        show: 'Bergerac',
        season: 9,
        episode: 2,
        episodeTitle: 'Fires in the Fall',
        aired: '1991-01-05',
        rating: 'PG',
        tags: ['Crime', 'Drama'],
      }),
      3480,
    ],
    [bbc1Junction, 120, 360],
    [film('Brassed Off', 1996, '15', ['Comedy', 'Drama']), 7080],
    [closedown, 3600],
  ]);

  // BBC Two: Red Dwarf (the owner's favourite) around a panel show and a film.
  const rd = (e: number, t: string) =>
    episode({
      show: 'Red Dwarf',
      season: 3,
      episode: e,
      episodeTitle: t,
      aired: `1989-11-${pad(13 + e)}`,
      rating: 'PG',
      tags: ['Comedy', 'Sitcom', 'Science Fiction'],
      wikipediaLink: 'https://en.wikipedia.org/wiki/Red_Dwarf',
    });
  const ch2 = channel(2, [
    [closedown, 25200],
    [tape('e2e-bbc2-daytime-1992', 'BBC Two Daytime 1992 (PAL VHS)'), 43200],
    [rd(1, 'Backwards'), 1800],
    [bbc2Junction, 120],
    [rd(2, 'Marooned'), 1800],
    [bbc2Junction, 120, 120],
    [
      episode({
        show: 'Have I Got News for You',
        season: 5,
        episode: 3,
        aired: '1993-05-14',
        rating: '12',
        ratingEstimated: true,
        tags: ['Panel Show'],
      }),
      1800,
    ],
    [bbc2Junction, 120, 240],
    [film('Withnail and I', 1987, '15', ['Comedy']), 7200],
    [bbc2Junction, 120, 360],
    [rd(3, 'Polymorph'), 1800],
    [closedown, 3120],
  ]);

  // ITV: soap, adverts, a police drama with an estimated rating, a film in two parts.
  const zulu = film('Zulu', 1964, 'PG', ['War', 'Action']);
  const ch3 = channel(3, [
    [closedown, 21600],
    [tape('e2e-itv-morning-1994', 'ITV Morning 1994', [], { date: '1994-03-14', region: 'Central', lufs: -24 }), 48600],
    [
      episode({
        show: 'Coronation Street',
        uploadTitle: 'Coronation Street - Episode 3901 (2 October 1995)',
        season: 1995,
        episode: 1,
        aired: '1995-10-02',
        rating: 'PG',
        tags: ['Soap'],
      }),
      1800,
    ],
    [itvAds, 180],
    [
      {
        ...episode({
          show: 'The Bill',
          uploadTitle: 'The Bill: The Bill 10x05',
          wikipediaLink: 'https://en.wikipedia.org/wiki/The_Bill',
          season: 10,
          episode: 5,
          episodeTitle: 'Night Shift',
          summary: 'A quiet night at Sun Hill turns out to be anything but.',
          aired: '1994-01-11',
          rating: '12',
          ratingEstimated: true,
          tags: ['Drama', 'Police'],
        }),
        lufs: -27.5,
      },
      1620,
    ],
    [itvAds, 180, 180],
    [zulu, 3420],
    [itvAds, 180, 360],
    [zulu, 5220, 3420],
    [tape('e2e-itv-late-1997', 'ITV Late Night 1997'), 3600],
  ]);

  // Channel 4: a two-day loop, so day two differs from day one.
  const ted = (e: number, t: string) =>
    episode({
      show: 'Father Ted',
      season: 2,
      episode: e,
      episodeTitle: t,
      aired: `1996-03-${pad(7 + e)}`,
      rating: '12',
      tags: ['Comedy', 'Sitcom'],
    });
  const brookside = (n: number) =>
    episode({ show: 'Brookside', season: 1999, episode: n, aired: '1999-02-01', rating: '12', tags: ['Soap'] });
  const shallowGrave = film('Shallow Grave', 1994, '18', ['Thriller']);
  const ch4 = channel(4, [
    // day one
    [closedown, 21600],
    [tape('e2e-c4-daytime-1999', 'Channel 4 Daytime 1999'), 46800],
    [c4Ads, 180],
    [brookside(21), 1620],
    [c4Ads, 180, 180],
    [ted(1, 'Hell'), 1620],
    [c4Ads, 180, 360],
    [ted(2, 'Think Fast, Father Ted'), 1620],
    [c4Ads, 180, 540],
    [shallowGrave, 3420],
    [c4Ads, 180, 720],
    [shallowGrave, 3420, 3420],
    [closedown, 5400],
    // day two
    [closedown, 21600],
    [tape('e2e-c4-daytime-2001', 'Channel 4 Daytime 2001'), 46800],
    [c4Ads, 180, 900],
    [brookside(22), 1620],
    [c4Ads, 180, 1080],
    [ted(3, 'Tentacles of Doom'), 1620],
    [c4Ads, 180, 1260],
    [
      episode({
        show: 'Spaced',
        season: 1,
        episode: 1,
        episodeTitle: 'Beginnings',
        aired: '1999-09-24',
        rating: '15',
        tags: ['Comedy', 'Sitcom'],
      }),
      1620,
    ],
    [closedown, 12600],
  ]);

  // CBBC: open 07:00–19:00 only, animated film included; closed at 20:10.
  const ch5 = channel(5, [
    [closedown, 25200],
    [
      episode({
        show: 'The Queen’s Nose',
        season: 1,
        episode: 1,
        aired: '1995-11-14',
        rating: 'U',
        tags: ["Children's", 'Fantasy'],
      }),
      1800,
    ],
    [cbbcJunction, 60],
    [
      episode({
        show: 'Byker Grove',
        season: 5,
        episode: 1,
        aired: '1993-01-04',
        rating: 'PG',
        tags: ["Children's", 'Drama'],
      }),
      1740,
    ],
    [tape('e2e-cbbc-1995', 'CBBC 1995'), 32400],
    [
      episode({
        show: 'Byker Grove',
        season: 5,
        episode: 2,
        aired: '1993-01-11',
        rating: 'PG',
        tags: ["Children's", 'Drama'],
      }),
      1800,
    ],
    [film('The Iron Giant', 1999, 'U', ["Children's", 'Animation']), 5400],
    [closedown, 18000],
  ]);

  preset('preset_0', [ch1, ch2, ch3, ch4, ch5], '2026-01-01T00:00:00+00:00', { 5: [7, 19] });
}

// ---------- preset_1: one film, includes only, every genre excluded ----------

function oneFilm(): void {
  // Films only, one film included: it plays back-to-back (a break before it and between its parts), nine times,
  // then the scheduler fills the rest of the day with half-hour closedowns.
  const zulu = film('Zulu', 1964, 'PG', ['War', 'Action']);
  const ads = reel('e2e-adverts-1994', '1994 adverts');
  const showing: Run[] = [
    [ads, 180],
    [zulu, 3420],
    [ads, 180, 180],
    [zulu, 5220, 3420],
  ];
  const ch1 = channel(1, [...repeat(showing, 9), [closedown, 1800], [closedown, 1800], [closedown, 1800]]);
  // Channels 2–4 select nothing: a whole loop of closedown. Channel 5 is never written.
  const empty = (n: number) => channel(n, [[closedown, DAY]], null);
  preset('preset_1', [ch1, empty(2), empty(3), empty(4)], '2026-01-01T01:00:00+00:00');
}

// ---------- preset_2: a short year range ----------

function shortYears(): void {
  // One show of three episodes, all from 1993: nothing else qualifies, so it plays back-to-back all day (the
  // max_per_day and repeat_gap rules only rank what's available, they never leave the channel empty).
  const desmonds = [1, 2, 3].map((e) =>
    episode({
      show: 'Desmond’s',
      season: 4,
      episode: e,
      aired: `1993-01-${pad(e * 7)}`,
      rating: 'PG',
      tags: ['Sitcom'],
    }),
  );
  const ch1 = channel(
    1,
    Array.from({ length: 48 }, (_, i): Run => [desmonds[i % 3]!, 1800]),
  );
  // Two short shows, two episodes each, taking turns.
  const a = [1, 2].map((e) =>
    episode({
      show: 'Drop the Dead Donkey',
      season: 3,
      episode: e,
      aired: '1993-09-01',
      rating: '15',
      tags: ['Sitcom'],
    }),
  );
  const b = [1, 2].map((e) =>
    episode({ show: 'Absolutely', season: 4, episode: e, aired: '1993-04-01', tags: ['Sketch Show'] }),
  );
  const order = [a[0]!, b[0]!, a[1]!, b[1]!];
  const ch2 = channel(
    2,
    Array.from({ length: 48 }, (_, i): Run => [order[i % 4]!, 1800]),
  );
  // Channels 3–5 are never written.
  preset('preset_2', [ch1, ch2], '2026-01-01T02:00:00+00:00');
}

// ---------- preset_3: nothing but ads ----------

function onlyAds(): void {
  // Includes only reels of adverts (segments): each reel plays whole as a tape, and a commercial channel still puts
  // a break (cut from the same reels) between them.
  const reels = [1991, 1994, 1998, 2003].map((y) =>
    tape(`e2e-advert-reel-${y}`, `${y} ITV Advert Compilation`, [{ at: 0, title: 'Adverts' }]),
  );
  const piece = reel('e2e-advert-reel-1994', '1994 ITV Advert Compilation');
  const ch1 = channel(
    1,
    Array.from({ length: 144 }, (_, i): Run[] => [
      [reels[i % 4]!, 480],
      [piece, 120, (i % 4) * 120],
    ]).flat(),
  );
  // A non-commercial channel of continuity reels only: no breaks, just the reels back to back.
  const links = [1990, 1995].map((y) => tape(`e2e-bbc-continuity-${y}`, `BBC One Continuity ${y}`));
  const ch2 = channel(
    2,
    Array.from({ length: 96 }, (_, i): Run => [links[i % 2]!, 900]),
  );
  preset('preset_3', [ch1, ch2], '2026-01-01T03:00:00+00:00');
}

// ---------- preset_4: limited hours and the watershed ----------

function lateNight(): void {
  // Open 18:00–02:00; an 18-rated film only after 21:00; adverts before everything.
  const ads = reel('e2e-adverts-1993', '1993 adverts');
  const word = (e: number) =>
    episode({ show: 'The Word', season: 3, episode: e, aired: '1993-10-01', rating: '15', tags: ['Entertainment'] });
  const gladiators = (e: number) =>
    episode({ show: 'Gladiators', season: 2, episode: e, aired: '1993-09-04', rating: 'PG', tags: ['Game Show'] });
  const hellraiser = film('Hellraiser', 1987, '18', ['Horror']);
  const ch1 = channel(1, [
    [word(1), 3600],
    [ads, 180],
    [
      episode({ show: 'Eurotrash', season: 1, episode: 1, aired: '1993-09-24', rating: '18', tags: ['Entertainment'] }),
      3420,
    ],
    [closedown, 57600],
    [ads, 180, 180],
    [gladiators(1), 3420],
    [ads, 180, 360],
    [gladiators(2), 3420],
    [ads, 180, 540],
    [gladiators(3), 3420],
    [ads, 180, 720],
    [hellraiser, 3420],
    [ads, 180, 900],
    [hellraiser, 3420, 3420],
    [ads, 180, 1080],
    [word(2), 3420],
  ]);
  preset('preset_4', [ch1], '2026-01-01T04:00:00+00:00', { 1: [18, 2] });
}

// preset_5 is never built: no folder at all.

// ---------- the catalogue: catalogue.json and a few titles/<slug>.json ----------

const ESTIMATE_NOTE =
  'Any data with this symbol is not guaranteed to reflect actual value, viewer discretion is advised.';

/** Every title any preset shows, a few no preset shows, and enough filler for the list to be split by letter. */
function catalogue(): void {
  const titles: TitleSummary[] = [];
  let id = 90000;
  const summary = (s: Omit<TitleSummary, 'slug' | 'join' | 'copies' | 'unplaced'> & Partial<TitleSummary>) => {
    const slug =
      s.slug ?? (s.type === 'film' ? `tmdb-film-${id++}` : s.type === 'segment' ? 'segment-x' : `tvmaze-${id++}`);
    const t: TitleSummary = {
      join: { names: s.type === 'segment' ? [] : [nameKey(s.name)], ids: [] },
      copies: s.playable ? 1 : 0,
      unplaced: 0,
      ...s,
      slug,
    };
    titles.push(t);
    return t;
  };

  for (const l of shown.values()) {
    const year = l.year;
    if (l.kind === 'tape')
      summary({
        slug: `segment-${l.key}`,
        name: l.name,
        type: 'segment',
        year,
        tags: ['Entertainment & Variety'],
        join: { names: [], ids: [l.key] },
        completeness: 100,
        estimated: false,
        playable: true,
        listed: false,
      });
    else
      summary({
        name: l.name,
        type: l.kind === 'film' ? 'film' : 'show',
        year,
        tags: l.kind === 'news' ? ['News'] : ['Comedy › Sitcom'],
        completeness: l.kind === 'film' ? 100 : 40,
        estimated: false,
        playable: true,
        listed: l.kind !== 'film',
      });
  }
  // On no preset: nothing to watch (greyed, star disabled), and a guessed completeness.
  summary({
    name: 'Grange Hill',
    type: 'show',
    year: 1978,
    tags: ["Children's › Drama"],
    completeness: 0,
    estimated: false,
    playable: false,
    listed: true,
  });
  summary({
    name: 'Knightmare',
    type: 'show',
    year: 1987,
    tags: ["Children's › Game Show"],
    completeness: 12,
    estimated: true,
    playable: true,
    listed: false,
  });
  // Filler: more than 150 titles in all, so the list is split into a tab per letter.
  for (let n = 1; n <= 150; n++)
    summary({
      name: `Off-Air Oddity ${String(n).padStart(3, '0')}`,
      type: 'segment',
      slug: `segment-e2e-oddity-${n}`,
      year: 1990 + (n % 16),
      tags: ['Entertainment & Variety'],
      join: { names: [], ids: [`e2e-oddity-${n}`] },
      completeness: 100,
      estimated: false,
      playable: true,
      listed: false,
    });
  titles.sort((a, b) => a.name.localeCompare(b.name));
  write(join(PUBLIC, 'catalogue.json'), { titles });

  // Title pages. The slugs the tests open are fixed here.
  const page = (name: string, extra: Partial<Title>) => {
    const s = titles.find((t) => t.name === name)!;
    s.slug = extra.slug ?? s.slug;
    const t: Title = {
      slug: s.slug,
      name,
      type: s.type,
      year: s.year,
      years: s.year ? [s.year, s.year] : null,
      genres: s.tags,
      subjects: [],
      rating: 'PG',
      rating_estimated: false,
      estimate_note: ESTIMATE_NOTE,
      first_shown_on: null,
      countries: ['GB'],
      format: null,
      audience: null,
      animated: false,
      language: 'English',
      summary: null,
      summary_source: null,
      summary_link: null,
      links: [],
      join: s.join,
      listed: null,
      available: null,
      completeness: s.completeness,
      completeness_estimated: s.estimated,
      ...extra,
    };
    write(join(PUBLIC, 'titles', `${t.slug}.json`), t);
  };
  const ep = (season: number, number: number, title: string | null, available: boolean): Episode => ({
    season,
    number,
    title,
    aired: `1989-11-${pad(13 + number)}`,
    seasonal: [],
    available,
    watch: available ? `https://archive.org/details/e2e-red-dwarf-${season}x${pad(number)}` : null,
  });
  page('Red Dwarf', {
    slug: 'tvmaze-e2e-red-dwarf',
    years: [1988, 1999],
    genres: ['Comedy › Sitcom', 'Science Fiction'],
    first_shown_on: 'BBC Two',
    format: 'series',
    summary: 'The last human alive drifts through deep space with a hologram, a cat and a robot.',
    summary_source: 'Wikipedia',
    summary_link: 'https://en.wikipedia.org/wiki/Red_Dwarf',
    links: [{ name: 'Wikipedia', url: 'https://en.wikipedia.org/wiki/Red_Dwarf' }],
    listed: 7,
    available: 4,
    groups: [
      {
        label: 'Series 3',
        available: 3,
        total: 6,
        episodes: [
          ep(3, 1, 'Backwards', true),
          ep(3, 2, 'Marooned', true),
          ep(3, 3, 'Polymorph', true),
          ep(3, 4, 'Bodyswap', false),
          ep(3, 5, 'Timeslides', false),
          ep(3, 6, 'The Last Day', false),
        ],
      },
      { label: 'Specials', available: 1, total: 1, episodes: [{ ...ep(0, 1, 'Smeg Ups', true), seasonal: [] }] },
    ],
    unplaced: 2,
  });
  page('The Bill', {
    slug: 'tvmaze-e2e-the-bill',
    rating: '12*',
    rating_estimated: true,
    listed: 0,
    available: 0,
    groups: [],
  });
  page('Coronation Street', {
    slug: 'tvmaze-e2e-coronation-street',
    years: [1960, 2026],
    listed: 2,
    available: 1,
    groups: [
      {
        label: '1995',
        available: 1,
        total: 2,
        episodes: [
          { season: 1995, number: 1, title: null, aired: '1995-10-02', seasonal: [], available: true, watch: null },
          {
            season: 1995,
            number: 2,
            title: null,
            aired: '1995-12-25',
            seasonal: ['Christmas'],
            available: false,
            watch: null,
          },
        ],
      },
    ],
  });
  page('Zulu', {
    slug: 'tmdb-film-e2e-zulu',
    genres: ['War', 'Action & Adventure'],
    copies: [
      { link: 'https://archive.org/details/e2e-zulu-1964', playable: true, checked: '2026-01-01' },
      { link: 'https://archive.org/details/e2e-zulu-old', playable: false, checked: '2026-01-01' },
    ],
  });
  page('Grange Hill', { slug: 'tvmaze-e2e-grange-hill', listed: 0, available: 0, groups: [] });
  // The catalogue's slugs for these follow their pages.
  write(join(PUBLIC, 'catalogue.json'), { titles });
}

// ---------- Rewind Video: vhs/shelves.json, films.json and preroll.json ----------
// Two weeks, either side of the tests' clock (Thursday 1 January 2026, 20:10): the week begun on Friday 26 December,
// and the next from Friday 2 January. Nothing ever plays: archive.org answers 404.

function vhsFilm(slug: string, name: string, year: number, rating: Rating, extra: Partial<VhsFilm> = {}): VhsFilm {
  const key = `film:e2e-${slug}`;
  const copy = { id: `e2e-${slug}`, file: `${name}.mp4`, length: 5400, lufs: -23 };
  const info: PanelInfo = {
    kind: 'film',
    show: name,
    year,
    rating,
    tags: extra.genres ?? [],
    archive: { id: copy.id },
    ...(extra.ratingEstimated ? { ratingEstimated: true } : {}),
  };
  return { key, name, year, rating, runtime: 90, summary: `${name}, on tape.`, copy, info, ...extra };
}

function videoShop(): void {
  const films = [
    vhsFilm('toy-story', 'Toy Story', 1995, 'U', { genres: ['Animation', 'Family'], countries: ['US'] }),
    vhsFilm('babe', 'Babe', 1995, 'U'),
    vhsFilm('hook', 'Hook', 1991, 'PG', { genres: ['Adventure'] }),
    vhsFilm('jumanji', 'Jumanji', 1995, 'PG', { ratingEstimated: true }),
    vhsFilm('goldeneye', 'GoldenEye', 1995, '12'),
    vhsFilm('heat', 'Heat', 1995, '15'),
    vhsFilm('alien', 'Alien', 1979, '18', { copy: null, info: undefined }),
    vhsFilm('the-fugitive', 'The Fugitive', 1993, '12'),
  ];
  const weeks: Week[] = [
    {
      start: '2025-12-26T00:00:00Z',
      films: {
        U: ['film:e2e-toy-story', 'film:e2e-babe'],
        PG: ['film:e2e-hook', 'film:e2e-jumanji'],
        '12': ['film:e2e-goldeneye'],
        '15': ['film:e2e-heat'],
        '18': ['film:e2e-alien'],
      },
      out_of_stock: ['film:e2e-alien'],
    },
    { start: '2026-01-02T00:00:00Z', films: { '12': ['film:e2e-the-fugitive'] }, out_of_stock: [] },
  ];
  const preroll: Preroll = {
    loudness_target: -29,
    opener: { id: 'piac_psa', file: 'piracy.ia.mp4', length: 48, name: "You Wouldn't Steal a Car" },
    adverts: [{ id: 'e2e-advert-1991', file: 'Advert.mp4', length: 30, year: 1991, children: true }],
    cartoons: [
      {
        id: 'e2e-looney-duck-amuck',
        file: 'Duck Amuck.mp4',
        length: 420,
        year: 1953,
        rating: 'U',
        show: 'Looney Tunes',
      },
    ],
    trailers: [],
  };
  write(join(PUBLIC, 'vhs', 'shelves.json'), { version: 1, weeks });
  write(join(PUBLIC, 'vhs', 'films.json'), { version: 1, films });
  write(join(PUBLIC, 'vhs', 'preroll.json'), { version: 1, ...preroll });
}

// ---------- Quickfire: games/quiz_days.json and the practice pool ----------
// Three days around the tests' clock (Thursday 1 January 2026, GMT): yesterday, today and tomorrow. Today's ten
// questions have the right answer at A, B, C, D in turn, so a test can play them by their index; the third has no
// hint and the first a link and an explanation.

function quizQuestion(id: string, n: number, extra: Partial<Question> = {}): Question {
  const right = n % 4;
  const answers = ['Wrong one', 'Wrong two', 'Wrong three'];
  answers.splice(right, 0, `Right ${n + 1}`);
  return {
    id,
    source: n % 2 ? 'trivia' : 'catalogue',
    text: `Question ${n + 1}?`,
    answers,
    right,
    hint: `Hint ${n + 1}`,
    ...extra,
  };
}

function quiz(): void {
  const day = (iso: string, prefix: string): Day => {
    const starts = new Date(`${iso}T00:00:00Z`);
    return {
      day: iso,
      starts: starts.toISOString().replace('.000', ''),
      ends: new Date(starts.getTime() + DAY * 1000).toISOString().replace('.000', ''),
      questions: Array.from({ length: 10 }, (_, n) => quizQuestion(`${prefix}:${n}`, n)),
    };
  };
  const today = day('2026-01-01', 'cat:today');
  today.questions[0] = quizQuestion('cat:today:0', 0, {
    text: 'Which channel first showed Red Dwarf?',
    answers: ['BBC Two', 'BBC One', 'ITV', 'Channel 4'],
    explanation: 'It began on BBC Two in 1988.',
    link: 'title.html?t=tvmaze-1',
  });
  delete today.questions[2]!.hint;
  write(join(PUBLIC, 'games', 'quiz_days.json'), {
    version: 1,
    days: [day('2025-12-31', 'cat:yesterday'), today, day('2026-01-02', 'cat:tomorrow')],
  });
  const pool = Array.from({ length: 30 }, (_, n) => quizQuestion(`tta:practice-${n}`, n));
  write(join(PUBLIC, 'games', 'quiz_pool_0.json'), pool);
  write(join(PUBLIC, 'games', 'quiz_pool.json'), { version: 1, files: ['quiz_pool_0.json'], questions: pool.length });
}

// ---------- No Signal: games/hangman_days.json and its pool; Which came first?: games/first_pool.json ----------
// Today's five (Thursday 1 January 2026): Red Dwarf (a show with a clue and a link), Heat, Zulu, Jaws and an actor.

function noSignal(): void {
  const puzzle = (id: string, kind: Puzzle['kind'], answer: string, clue?: string): Puzzle => ({
    id,
    kind,
    answer,
    ...(clue ? { clue } : {}),
    ...(kind === 'actor' ? {} : { link: `title.html?t=${id.split(':').slice(2).join('-')}` }),
  });
  const day = (iso: string, puzzles: Puzzle[]): PuzzleDay => {
    const starts = new Date(`${iso}T00:00:00Z`);
    return {
      day: iso,
      starts: starts.toISOString().replace('.000', ''),
      ends: new Date(starts.getTime() + DAY * 1000).toISOString().replace('.000', ''),
      puzzles,
    };
  };
  const today = [
    puzzle('hm:show:tvmaze:1', 'show', 'Red Dwarf', 'BBC Two · Sitcom · 1988'),
    puzzle('hm:film:tmdb-film:4', 'film', 'Heat', 'Crime · 1995'),
    puzzle('hm:film:tmdb-film:1', 'film', 'Zulu', 'War · 1964'),
    puzzle('hm:film:tmdb-film:3', 'film', 'Jaws', 'Thriller · 1975'),
    puzzle('hm:actor:craig-charles', 'actor', 'Craig Charles', 'In Red Dwarf'),
  ];
  write(join(PUBLIC, 'games', 'hangman_days.json'), {
    version: 1,
    days: [
      day('2025-12-31', [puzzle('hm:show:tvmaze:9', 'show', 'Bergerac')]),
      day('2026-01-01', today),
      day('2026-01-02', [puzzle('hm:show:tvmaze:8', 'show', 'Brookside')]),
    ],
  });
  const pool = Array.from({ length: 20 }, (_, n) => puzzle(`hm:show:tvmaze:${100 + n}`, 'show', 'Heat', 'Practice'));
  write(join(PUBLIC, 'games', 'hangman_pool_0.json'), pool);
  write(join(PUBLIC, 'games', 'hangman_pool.json'), {
    version: 1,
    files: ['hangman_pool_0.json'],
    puzzles: pool.length,
  });

  const first: Entry[] = [
    { name: 'Red Dwarf', kind: 'show', year: 1988, first_shown_on: 'BBC Two', link: 'title.html?t=tvmaze-1' },
    { name: 'Bergerac', kind: 'show', year: 1981, first_shown_on: 'BBC One', link: 'title.html?t=tvmaze-2' },
    { name: 'Zulu', kind: 'film', year: 1964, first_shown_on: null, link: 'title.html?t=tmdb-film-1' },
    { name: 'Heat', kind: 'film', year: 1995, first_shown_on: null, link: 'title.html?t=tmdb-film-4' },
  ];
  write(join(PUBLIC, 'games', 'first_pool.json'), first);
}

rmSync(OUT, { recursive: true, force: true });
rmSync(join(PUBLIC, 'titles'), { recursive: true, force: true });
rmSync(join(PUBLIC, 'vhs'), { recursive: true, force: true });
rmSync(join(PUBLIC, 'games'), { recursive: true, force: true });
classic();
oneFilm();
shortYears();
onlyAds();
lateNight();
catalogue();
videoShop();
quiz();
noSignal();
console.log(`Fixtures written to ${PUBLIC}`);
