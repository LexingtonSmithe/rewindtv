// The Titles report (title-values R4.2), after the site's catalogue page: every held title loaded once, then
// searched, filtered by kind and chips, sorted by any column, and split into a tab per letter when long. Pure, so the
// page and the tests share it.

/** One held title as GET /api/titles gives it. */
export interface ReportRow {
  key: string;
  name: string;
  kind: string;
  year: number | null;
  copies: number;
  /** As shown: `*` when guessed. */
  rating: string | null;
  first_shown_on: string | null;
  genres: string[];
  subjects: string[];
  /** The fields the owner has set on it. */
  values: string[];
  /** When it was added: requested, else its first copy placed (ISO; null: neither). */
  added: string | null;
  /** When its newest copy was placed (ISO; null: none). */
  last_copy: string | null;
  /** The owner made it for after the watershed: night only. */
  after_watershed: boolean;
}

export type KindFilter = 'all' | 'show' | 'film' | 'event' | 'segment';
export const KIND_FILTERS: [KindFilter, string][] = [
  ['all', 'All'],
  ['show', 'TV shows'],
  ['film', 'Films'],
  ['event', 'Events'],
  ['segment', 'Off-air tapes'],
];

export interface ReportFilters {
  search: string;
  kind: KindFilter;
  /** Only titles with the owner's values. */
  mine: boolean;
  /** Only titles whose rating is a guess (the ones most worth a look). */
  guessed: boolean;
  /** Only titles with no first shown on. */
  noChannel: boolean;
  /** Only titles the owner made for after the watershed. */
  late: boolean;
}

export const NO_FILTERS: ReportFilters = {
  search: '',
  kind: 'all',
  mine: false,
  guessed: false,
  noChannel: false,
  late: false,
};

export type SortKey =
  'name' | 'kind' | 'year' | 'copies' | 'rating' | 'first_shown_on' | 'genres' | 'values' | 'added' | 'last_copy';

/** Sorted by a date, the list isn't split by letter: the newest (or oldest) come first, across the alphabet. */
export const DATE_SORTS: ReadonlySet<SortKey> = new Set(['added', 'last_copy']);

export interface ReportView {
  filters: ReportFilters;
  sort: SortKey;
  desc: boolean;
  letter: string;
}

export const LETTERS = [...'ABCDEFGHIJKLMNOPQRSTUVWXYZ', '0–9'];
/** Longer than this, with no search, and the list is split into a tab per letter (as the catalogue page is). */
export const PER_PAGE = 150;
const KIND_ORDER = ['show', 'film', 'event', 'segment'];
const RATING_ORDER = ['U', 'PG', '12', '15', '18'];

/** Sorting ignores a leading "The" and punctuation: "The Bill" is under B. */
export const sortName = (n: string): string =>
  n
    .toLowerCase()
    .replace(/^the\s+/, '')
    .replace(/[^a-z0-9 ]/g, '')
    .trim();

export const letterOf = (n: string): string => {
  const c = sortName(n)[0]?.toUpperCase() ?? '';
  return c >= 'A' && c <= 'Z' ? c : '0–9';
};

/** Whether a row passes the filters: the search over its name and its genres and subjects. */
export function passes(r: ReportRow, f: ReportFilters): boolean {
  const q = f.search.trim().toLowerCase();
  return (
    (f.kind === 'all' || r.kind === f.kind) &&
    (!q || r.name.toLowerCase().includes(q) || [...r.genres, ...r.subjects].some((g) => g.toLowerCase().includes(q))) &&
    (!f.mine || r.values.length > 0) &&
    (!f.guessed || (r.rating ?? '').endsWith('*')) &&
    (!f.noChannel || !r.first_shown_on) &&
    (!f.late || r.after_watershed)
  );
}

export function compare(a: ReportRow, b: ReportRow, sort: SortKey, desc: boolean): number {
  if (sort === 'added' || sort === 'last_copy') {
    const x = a[sort];
    const y = b[sort];
    if (x !== y && (x === null || y === null)) return x === null ? 1 : -1; // (no date: last, either way)
  }
  const by: Record<SortKey, (r: ReportRow) => string | number> = {
    name: (r) => sortName(r.name),
    kind: (r) => KIND_ORDER.indexOf(r.kind),
    year: (r) => r.year ?? 9999,
    copies: (r) => r.copies,
    rating: (r) => {
      const i = RATING_ORDER.indexOf((r.rating ?? '').replace('*', ''));
      return i < 0 ? 99 : i;
    },
    first_shown_on: (r) => r.first_shown_on ?? '~',
    genres: (r) => r.genres[0] ?? '~',
    values: (r) => -r.values.length,
    added: (r) => r.added ?? '',
    last_copy: (r) => r.last_copy ?? '',
  };
  const x = by[sort](a);
  const y = by[sort](b);
  const c = x < y ? -1 : x > y ? 1 : sortName(a.name).localeCompare(sortName(b.name));
  return desc ? -c : c;
}

export interface Shown {
  /** The rows to draw: filtered, the letter's when tabbed, sorted. */
  rows: ReportRow[];
  matches: number;
  total: number;
  tabbed: boolean;
  /** The letter shown (moved to the first with rows if the chosen one has none). */
  letter: string;
  /** The letters that have rows. */
  have: Set<string>;
  /** Sorted by a date with no search: only the first PER_PAGE are drawn (the newest, or the oldest). */
  limited: boolean;
}

export function shown(all: ReportRow[], v: ReportView): Shown {
  const matches = all.filter((r) => passes(r, v.filters));
  const long = !v.filters.search.trim() && matches.length > PER_PAGE;
  const limited = long && DATE_SORTS.has(v.sort);
  const tabbed = long && !limited;
  const have = new Set(matches.map((r) => letterOf(r.name)));
  const letter = !tabbed || have.has(v.letter) ? v.letter : (LETTERS.find((l) => have.has(l)) ?? 'A');
  const sorted = (tabbed ? matches.filter((r) => letterOf(r.name) === letter) : matches).sort((a, b) =>
    compare(a, b, v.sort, v.desc),
  );
  const rows = limited ? sorted.slice(0, PER_PAGE) : sorted;
  return { rows, matches: matches.length, total: all.length, tabbed, letter, have, limited };
}

/** "312 of 2,568 · showing 41 under B", or sorted by a date, "2,568 of 2,568 · showing the 150 newest" */
export function countLine(s: Shown, desc = false): string {
  const n = (x: number): string => x.toLocaleString('en-GB');
  const more = s.tabbed
    ? ` · showing ${s.rows.length} under ${s.letter}`
    : s.limited
      ? ` · showing the ${s.rows.length} ${desc ? 'newest' : 'oldest'}`
      : '';
  return `${n(s.matches)} of ${n(s.total)}` + more;
}
