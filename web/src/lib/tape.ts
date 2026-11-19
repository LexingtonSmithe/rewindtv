// Rewind Video's tapes (rewind-video spec, design 7): what `vhs-schedule` writes to public/vhs/, a rented tape's
// pre-roll chosen from it, and finding a place on the tape. Pure, so it can be tested without a page.
import type { PanelInfo } from './panel';

export const RATINGS = ['U', 'PG', '12', '15', '18'] as const;
export type Rating = (typeof RATINGS)[number];

/** A playable file: an upload, the file in it, its length (s) and its measured loudness. */
export interface VhsCopy {
  id: string;
  file: string;
  length: number;
  lufs?: number;
}

/** A film's box (films.json): the front and the back, and its copy (null: out of stock). */
export interface VhsFilm {
  key: string;
  name: string;
  year?: number;
  rating?: Rating;
  ratingEstimated?: boolean;
  summary?: string;
  genres?: string[];
  countries?: string[];
  runtime?: number;
  copy: VhsCopy | null;
  info?: PanelInfo;
}

/** A time of year the shop dresses for (vhs.SEASONS): Valentine's, Easter, summer, Spooktober, Christmas. */
export interface Season {
  id: string;
  name: string;
}

/** A week's shelves (shelves.json): when it starts (UTC), each rating's films in shelf order, and those out of stock;
 * in season, the season and the films on the shelves that suit it (`picks`). */
export interface Week {
  start: string;
  films: Partial<Record<Rating, string[]>>;
  out_of_stock: string[];
  season?: Season;
  picks?: string[];
}

export interface AdvertPiece extends VhsCopy {
  year: number;
  children: boolean;
}
export interface CartoonPiece extends VhsCopy {
  year: number;
  rating: Rating;
  show: string;
}
export interface TrailerPiece extends VhsCopy {
  year: number;
  rating: Rating;
  film: string;
}

/** What opens every tape (owner, 12 Nov 2026): the anti-piracy advert. */
export interface OpenerPiece extends VhsCopy {
  name: string;
}

/** What a tape's pre-roll is chosen from (preroll.json). */
export interface Preroll {
  loudness_target: number | null;
  /** First on every tape, before the warning, trailers and adverts (absent in data written before it). */
  opener?: OpenerPiece;
  adverts: AdvertPiece[];
  cartoons: CartoonPiece[];
  trailers: TrailerPiece[];
}

export type PieceKind = 'opener' | 'card' | 'trailer' | 'cartoon' | 'advert' | 'film';

/** One thing on a tape, and where on the tape it starts (s). A card is drawn, not played: it has text, no file. */
export interface Piece {
  kind: PieceKind;
  start: number;
  length: number;
  id?: string;
  file?: string;
  lufs?: number;
  /** A card's words, or what a trailer, cartoon or advert is, for the panel. */
  text?: string;
}

/** A rented tape: the film, everything on it in order, and how far in it is (s, through the whole tape). */
export interface Tape {
  v: 1;
  film: string;
  pieces: Piece[];
  position: number;
  rentedAt: string;
  /** The film's box as it was when rented, so the VCR can show it after the shelf has changed. */
  box?: VhsFilm;
  /** The last renter didn't rewind it: it came out of the shop at the credits. */
  leftUnrewound?: boolean;
  /** It has been in the VCR: the sound of the tape going in plays only the first time. */
  inserted?: boolean;
}

export const WARNING_TEXT =
  'WARNING. This tape is for home viewing only. Be kind: rewind it before you bring it back to Rewind Video.';
export const FEATURE_TEXT = 'FEATURE PRESENTATION';
export const CARD_LENGTH = 6;
export const MAX_TRAILERS = 3;
export const TRAILER_YEARS = 5;
/** Without a year a film is taken to be from the middle of the shop's era. */
const NO_YEAR = 1995;

const rank = (r: Rating | undefined): number => (r ? RATINGS.indexOf(r) : RATINGS.length - 1);

/** Whether a piece rated `piece` may go before a film rated `film`: never above it (R5.3). */
export const fitsRating = (piece: Rating, film: Rating | undefined): boolean => rank(piece) <= rank(film);

function shuffled<T>(items: readonly T[], rng: () => number): T[] {
  const out = [...items];
  for (let i = out.length - 1; i > 0; i--) {
    const j = Math.floor(rng() * (i + 1));
    [out[i], out[j]] = [out[j]!, out[i]!];
  }
  return out;
}

/** Trailers for films from the film's year to five years on, rated no higher than it, up to three (R5.2–R5.4). */
export function chooseTrailers(film: VhsFilm, pool: readonly TrailerPiece[], rng: () => number): TrailerPiece[] {
  const year = film.year ?? NO_YEAR;
  const fit = pool.filter((t) => t.year >= year && t.year <= year + TRAILER_YEARS && fitsRating(t.rating, film.rating));
  return shuffled(fit, rng).slice(0, MAX_TRAILERS);
}

/** What the box panel calls a cartoon: by its show alone, not the upload's own rough name (owner, 12 Nov 2026). */
export const cartoonText = (c: CartoonPiece): string => `Pre-show cartoon: ${c.show}`;

/** A cartoon in the trailers' place, rated no higher than the film (R5.8), or none. */
export function chooseCartoon(film: VhsFilm, pool: readonly CartoonPiece[], rng: () => number): CartoonPiece | null {
  const fit = pool.filter((c) => fitsRating(c.rating, film.rating));
  return fit.length ? fit[Math.floor(rng() * fit.length)]! : null;
}

/**
 * One or two adverts (R5.5): from the film's year to a year on if there are any, else the nearest year that has some.
 * A U or PG film takes only adverts suitable for children.
 */
export function chooseAdverts(film: VhsFilm, pool: readonly AdvertPiece[], rng: () => number): AdvertPiece[] {
  const year = film.year ?? NO_YEAR;
  const forChildren = film.rating === 'U' || film.rating === 'PG';
  const ok = pool.filter((a) => !forChildren || a.children);
  if (!ok.length) return [];
  const count = rng() < 0.5 ? 1 : 2;
  let fit = ok.filter((a) => a.year >= year && a.year <= year + 1);
  if (!fit.length) {
    const nearest = Math.min(...ok.map((a) => Math.abs(a.year - year)));
    fit = ok.filter((a) => Math.abs(a.year - year) === nearest);
  }
  return shuffled(fit, rng).slice(0, count);
}

/** The chance a tape comes back unrewound from the last renter, a day into the week: none on Friday. */
export const UNREWOUND_PER_DAY = 0.1;
export const UNREWOUND_MOST = 0.6;
/** A tape left unrewound stops somewhere in the film's last three minutes: the credits. */
export const CREDITS = 180;
const CREDITS_FROM_END = 5;

/**
 * The chance the last renter didn't rewind a tape (owner, 12 Nov 2026): the further into the week, the more people
 * have had it, so 10% a day after Friday's new shelf, 60% at most.
 */
export function unrewoundChance(daysIn: number): number {
  return Math.min(UNREWOUND_MOST, Math.max(0, Math.floor(daysIn)) * UNREWOUND_PER_DAY);
}

/**
 * A new tape for a film: the opener (the anti-piracy advert), warning, trailers (or a cartoon), adverts, the feature
 * card, the film (R5.1). `daysIn` is
 * how far into the week it's rented: with `unrewoundChance` of it, the last renter left it at the credits.
 */
export function makeTape(
  film: VhsFilm,
  pool: Preroll,
  rng: () => number = Math.random,
  now = new Date(),
  daysIn = 0,
): Tape {
  if (!film.copy) throw new Error(`${film.name} is out of stock`);
  const pieces: Piece[] = [];
  let at = 0;
  const add = (p: Omit<Piece, 'start'>) => {
    pieces.push({ ...p, start: at });
    at += p.length;
  };
  const play = (kind: PieceKind, c: VhsCopy, text: string) =>
    add({ kind, id: c.id, file: c.file, length: c.length, text, ...(c.lufs === undefined ? {} : { lufs: c.lufs }) });

  if (pool.opener) play('opener', pool.opener, pool.opener.name);
  add({ kind: 'card', length: CARD_LENGTH, text: WARNING_TEXT });
  const trailers = chooseTrailers(film, pool.trailers, rng);
  for (const t of trailers) play('trailer', t, `Trailer: ${t.film}`);
  if (!trailers.length) {
    const cartoon = chooseCartoon(film, pool.cartoons, rng);
    if (cartoon) play('cartoon', cartoon, cartoonText(cartoon));
  }
  for (const a of chooseAdverts(film, pool.adverts, rng)) play('advert', a, 'Advertisement');
  add({ kind: 'card', length: CARD_LENGTH, text: FEATURE_TEXT });
  play('film', film.copy, film.name);
  const tape: Tape = { v: 1, film: film.key, pieces, position: 0, rentedAt: now.toISOString(), box: film };
  if (rng() < unrewoundChance(daysIn)) {
    const filmAt = pieces[pieces.length - 1]!;
    const back = CREDITS_FROM_END + rng() * (CREDITS - CREDITS_FROM_END);
    tape.position = filmAt.start + Math.max(0, filmAt.length - back);
    tape.leftUnrewound = true;
  }
  return tape;
}

/** How long the whole tape runs (s). */
export function tapeEnd(tape: Tape): number {
  const last = tape.pieces[tape.pieces.length - 1];
  return last ? last.start + last.length : 0;
}

/** Where a position on the tape is: the piece, its index, and how far into it (s). At the very end, the last piece. */
export function locate(tape: Tape, position: number): { piece: Piece; index: number; offset: number } {
  const at = clamp(position, tape);
  let index = tape.pieces.findIndex((p) => at < p.start + p.length);
  if (index < 0) index = tape.pieces.length - 1;
  const piece = tape.pieces[index]!;
  return { piece, index, offset: Math.max(0, at - piece.start) };
}

/** A position kept on the tape: never before the start or past the end. */
export function clamp(position: number, tape: Tape): number {
  return Math.max(0, Math.min(tapeEnd(tape), Number.isFinite(position) ? position : 0));
}

/** Where a jump of `by` seconds from `position` lands (R3.3): stopped at the start and the end. */
export const jump = (tape: Tape, position: number, by: number): number => clamp(position + by, tape);

/** The VCR's counter: "0:00:00" (R3.5). */
export function fmtCounter(seconds: number): string {
  const s = Math.max(0, Math.floor(seconds));
  return `${Math.floor(s / 3600)}:${String(Math.floor(s / 60) % 60).padStart(2, '0')}:${String(s % 60).padStart(2, '0')}`;
}

/** How long rewinding to the start takes (s, R3.4): longer the further in, about 5 at most. */
export const rewindTime = (position: number): number => Math.min(5, 1 + Math.max(0, position) / 1200);

/** How many days into its week `now` (ms) is: 0 on Friday. */
export const daysInto = (week: Week, now: number): number => Math.max(0, (now - Date.parse(week.start)) / 86_400_000);

/** The week on the shelves at `now` (ms): the latest begun, or null if none has (R1.2). */
export function currentWeek(weeks: readonly Week[], now: number): Week | null {
  let found: Week | null = null;
  for (const w of weeks) if (Date.parse(w.start) <= now && (!found || w.start > found.start)) found = w;
  return found;
}
