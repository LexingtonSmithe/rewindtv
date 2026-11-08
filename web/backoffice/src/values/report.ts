// The Title values report (title-values R4.2), after the site's catalogue page: every held title loaded once, then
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
}

export const NO_FILTERS: ReportFilters = { search: '', kind: 'all', mine: false, guessed: false, noChannel: false };

export type SortKey = 'name' | 'kind' | 'year' | 'copies' | 'rating' | 'first_shown_on' | 'genres' | 'values';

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
    (!f.noChannel || !r.first_shown_on)
  );
}

export function compare(a: ReportRow, b: ReportRow, sort: SortKey, desc: boolean): number {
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
}

export function shown(all: ReportRow[], v: ReportView): Shown {
  const matches = all.filter((r) => passes(r, v.filters));
  const tabbed = !v.filters.search.trim() && matches.length > PER_PAGE;
  const have = new Set(matches.map((r) => letterOf(r.name)));
  const letter = !tabbed || have.has(v.letter) ? v.letter : (LETTERS.find((l) => have.has(l)) ?? 'A');
  const rows = (tabbed ? matches.filter((r) => letterOf(r.name) === letter) : matches).sort((a, b) =>
    compare(a, b, v.sort, v.desc),
  );
  return { rows, matches: matches.length, total: all.length, tabbed, letter, have };
}

/** "312 of 2,568 · showing 41 under B" */
export function countLine(s: Shown): string {
  const n = (x: number): string => x.toLocaleString('en-GB');
  return `${n(s.matches)} of ${n(s.total)}` + (s.tabbed ? ` · showing ${s.rows.length} under ${s.letter}` : '');
}
