// The field rules (back-office design 4, R2.3): what each kind needs, real dates, years in range. The same as
// tools/rewind/backoffice/forms.py's `rules`, field for field and word for word; rules-cases.json is the shared list
// both test suites run, so the two can't drift. The page shows each problem beside its field; the server checks again.
import type { FormJson, Kind, Problem } from './types';

export const KINDS: readonly Kind[] = ['show', 'film', 'event'];
export const YEARS = [1900, 2030] as const;

const REQUIRED: Record<Kind, readonly string[]> = {
  show: ['season', 'episode'],
  film: [],
  event: [],
};
// A show or film needs a listing, or (added by hand: back-office R7.7) its title.
const UNLISTED_EVENT = ['title', 'who', 'date'] as const;
const WORDS: Record<string, string> = {
  listing: 'choose a listing',
  title: "give the event's title (the tournament, the tour)",
  season: 'choose the series',
  episode: 'choose the episode',
  who: 'say who played',
  date: 'give the date',
};

const IDENTIFIER = /^[A-Za-z0-9][A-Za-z0-9._-]*$/;
const ARCHIVE_HOSTS = new Set(['archive.org', 'www.archive.org']);

export function blank(v: unknown): boolean {
  return v === null || v === undefined || (typeof v === 'string' && v.trim() === '');
}

/** A whole number from the form ("3" or 3), else null. */
export function wholeNumber(v: unknown): number | null {
  if (typeof v === 'number') return Number.isInteger(v) ? v : null;
  if (typeof v === 'string' && /^-?\d+$/.test(v.trim())) return Number(v.trim());
  return null;
}

/** Whether `text` is a real date written YYYY-MM-DD. */
export function realDate(text: unknown): boolean {
  if (typeof text !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(text)) return false;
  const d = new Date(`${text}T00:00:00Z`);
  return !Number.isNaN(d.getTime()) && d.toISOString().slice(0, 10) === text;
}

/** [identifier, file] for an archive.org link (details, download or metadata, or a bare identifier). */
export function parseLink(text: string): [string, string | null] {
  let t = text.trim();
  if (IDENTIFIER.test(t) && !t.toLowerCase().includes('archive.org')) return [t, null];
  if (!/^https?:\/\//i.test(t)) t = `https://${t}`;
  let url: URL;
  try {
    url = new URL(t);
  } catch {
    throw new Error('not an archive.org link');
  }
  if (!ARCHIVE_HOSTS.has(url.hostname)) throw new Error('not an archive.org link');
  const path = url.pathname.split('/').filter((p) => p !== '');
  if (path.length < 2 || !['details', 'download', 'metadata'].includes(path[0]!)) {
    throw new Error('not an archive.org link');
  }
  const identifier = decodeURIComponent(path[1]!);
  if (!IDENTIFIER.test(identifier)) throw new Error('not an archive.org link');
  const rest = path.slice(2).map(decodeURIComponent).join('/');
  return [identifier, rest !== '' && path[0] !== 'metadata' ? rest : null];
}

/** The field rules: every problem, each naming its field. */
export function rules(form: Partial<FormJson> | null | undefined): Problem[] {
  const f = form ?? {};
  const out: Problem[] = [];
  if (blank(f.link)) {
    out.push({ field: 'link', message: 'paste an archive.org link' });
  } else {
    try {
      parseLink(f.link!);
    } catch (e) {
      out.push({ field: 'link', message: (e as Error).message });
    }
  }
  const kind = f.kind;
  if (!kind || !KINDS.includes(kind)) return [...out, { field: 'kind', message: 'choose TV show, film or event' }];
  const listing = f.listing ?? null;
  const spot = f.spot ?? {};
  if (listing !== null && (blank(listing.source) || wholeNumber(listing.id) === null)) {
    out.push({ field: 'listing', message: 'choose a listing' });
  }
  const have: Record<string, boolean> = {
    listing: listing !== null,
    title: !blank(f.title),
    season: !blank(spot.season),
    episode: !blank(spot.episode),
    who: !blank(spot.who),
    date: !blank(spot.date),
  };
  const needed = [
    ...(kind !== 'event' && listing === null && !have['title'] ? ['listing'] : []),
    ...REQUIRED[kind],
    ...(kind === 'event' && listing === null ? UNLISTED_EVENT : []),
  ];
  for (const field of needed) if (!have[field]) out.push({ field, message: WORDS[field]! });
  for (const field of ['season', 'episode'] as const) {
    if (!blank(spot[field]) && wholeNumber(spot[field]) === null) {
      out.push({ field, message: `the ${field === 'season' ? 'series' : field} should be a number` });
    }
  }
  if (have['date'] && !realDate(spot.date)) {
    out.push({ field: 'date', message: 'the date should be a real date, as 1998-06-30' });
  }
  const year = f.labels?.year;
  const n = wholeNumber(year);
  if (!blank(year) && !(n !== null && n >= YEARS[0] && n <= YEARS[1])) {
    out.push({ field: 'year', message: `the year should be from ${YEARS[0]} to ${YEARS[1]}` });
  }
  return out;
}
