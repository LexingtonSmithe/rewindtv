// The catalogue's view in its address (owner, 17 Nov 2026): the search, type, completeness floor, letter, sort and
// the two toggles, so Back from a title's page returns to the same list and a filtered list can be linked to. Only
// what differs from the defaults is written; anything unknown in an address is ignored, never trusted.
import type { Filter } from './filters';

export type SortKey = 'name' | 'type' | 'tags' | 'year' | 'completeness' | 'favourite' | 'next';

export interface View {
  search: string;
  type: Filter;
  /** Anything less complete than this (per cent) is left out; 0: nothing is */
  least: number;
  letter: string;
  sort: SortKey;
  desc: boolean;
  /** Show only titles this preset schedules (has channels) */
  inPreset: boolean;
  /** Show only favourited titles */
  favsOnly: boolean;
}

export const DEFAULT_VIEW: Readonly<View> = {
  search: '',
  type: 'all',
  least: 0,
  letter: 'A',
  sort: 'name',
  desc: false,
  inPreset: false,
  favsOnly: false,
};

export const FILTER_KEYS: readonly Filter[] = ['all', 'show', 'film', 'event', 'segment'];
export const SORT_KEYS: readonly SortKey[] = ['name', 'type', 'tags', 'year', 'completeness', 'favourite', 'next'];
export const LETTERS: readonly string[] = [...'ABCDEFGHIJKLMNOPQRSTUVWXYZ', '0–9'];
/** "Exclude below X% completeness": X (no limit), then 10% to 90% */
export const LEAST: readonly number[] = [0, 10, 20, 30, 40, 50, 60, 70, 80, 90];

/** The view as a query string (no "?"), only what differs from the defaults: "" for the default view. */
export function toQuery(v: View): string {
  const q = new URLSearchParams();
  if (v.search.trim()) q.set('q', v.search.trim());
  if (v.type !== DEFAULT_VIEW.type) q.set('type', v.type);
  if (v.least !== DEFAULT_VIEW.least) q.set('least', String(v.least));
  if (v.letter !== DEFAULT_VIEW.letter) q.set('letter', v.letter);
  if (v.sort !== DEFAULT_VIEW.sort) q.set('sort', v.sort);
  if (v.desc) q.set('desc', '1');
  if (v.inPreset) q.set('in', '1');
  if (v.favsOnly) q.set('favs', '1');
  return q.toString();
}

const oneOf = <T>(value: string | null, allowed: readonly T[]): T | undefined =>
  allowed.find((a) => String(a) === value);

/** The view an address asks for, from the defaults: each value kept only if it's one the page offers. */
export function fromQuery(search: string): View {
  const q = new URLSearchParams(search);
  return {
    search: q.get('q') ?? DEFAULT_VIEW.search,
    type: oneOf(q.get('type'), FILTER_KEYS) ?? DEFAULT_VIEW.type,
    least: oneOf(q.get('least'), LEAST.map(String)) !== undefined ? Number(q.get('least')) : DEFAULT_VIEW.least,
    letter: oneOf(q.get('letter'), LETTERS) ?? DEFAULT_VIEW.letter,
    sort: oneOf(q.get('sort'), SORT_KEYS) ?? DEFAULT_VIEW.sort,
    desc: q.get('desc') === '1',
    inPreset: q.get('in') === '1',
    favsOnly: q.get('favs') === '1',
  };
}
