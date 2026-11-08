// How the back office words things: plain, short, teletext style, British English.
import type { Candidate, Channel } from './types';

const SOURCE_NAMES: Record<string, string> = { tvmaze: 'TVmaze', 'tmdb-movie': 'TMDB', 'tmdb-tv': 'TMDB' };
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

/** A video's length: "28:45", or "1:52:30" from an hour. */
export function length(seconds: number): string {
  const s = Math.round(seconds);
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const sec = String(s % 60).padStart(2, '0');
  return h ? `${h}:${String(m).padStart(2, '0')}:${sec}` : `${m}:${sec}`;
}

/** "15 Feb 1988" from "1988-02-15" (or the text as it is, if it isn't a full date). */
export function day(date: string | null | undefined): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(date ?? '');
  return m ? `${Number(m[3])} ${MONTHS[Number(m[2]) - 1]} ${m[1]}` : (date ?? '');
}

/** "45s", "1m 25s", "1h 1m": how long a job has run. */
export function clockText(seconds: number): string {
  const s = Math.floor(seconds);
  if (s < 60) return `${s}s`;
  if (s < 3600) return `${Math.floor(s / 60)}m ${String(s % 60).padStart(2, '0')}s`;
  return `${Math.floor(s / 3600)}h ${Math.floor((s % 3600) / 60)}m`;
}

export function years(from: number | null, to: number | null): string {
  if (from === null) return '';
  return to === null ? `${from}–` : to === from ? String(from) : `${from}–${to}`;
}

/** One candidate as the listing step shows it: "Red Dwarf (1988–2020) GB · TVmaze". */
export function candidateLine(c: Candidate): string {
  const y = years(c.years[0], c.years[1]);
  return [c.name + (y ? ` (${y})` : ''), c.country, SOURCE_NAMES[c.source] ?? c.source].filter(Boolean).join(' · ');
}

export function heldNote(c: Candidate): string {
  return c.held ? `held, ${c.copies} ${c.copies === 1 ? 'copy' : 'copies'}` : '';
}

/** "S1 E2 · The End · 15 Feb 1988", or "Special 3 · …". */
export function episodeLabel(e: {
  season: number;
  number: number;
  title: string | null;
  aired: string | null;
}): string {
  const at = e.season ? `S${e.season} E${e.number}` : `Special ${e.number}`;
  return [at, e.title, day(e.aired)].filter(Boolean).join(' · ');
}

/** The schedulability check's fields as the review lists them. */
export const FIELD_NAMES: Record<string, string> = {
  kind: 'Kind',
  genres: 'Genres',
  first_shown_on: 'First shown on',
  countries: 'Countries',
  year: 'Year',
  rating: 'Rating',
  audience: 'Audience',
  format: 'Format',
  copy: 'A playable copy',
  link: 'Link',
  file: 'File',
  listing: 'Listing',
  title: 'Title',
  season: 'Series',
  episode: 'Episode',
  who: 'Who played',
  date: 'Date',
  spot: 'Episode',
  save: 'Save',
  corrections: 'corrections/titles.json',
  replace: 'Replace',
  wikipedia: 'Wikipedia',
};

export function fieldName(field: string): string {
  return FIELD_NAMES[field] ?? field;
}

/** The channels by profile: [[profile name, channels]], in the order given. */
export function byProfile(channels: Channel[]): [string, Channel[]][] {
  const out = new Map<string, Channel[]>();
  for (const c of channels) out.set(c.profile_name, [...(out.get(c.profile_name) ?? []), c]);
  return [...out.entries()];
}
