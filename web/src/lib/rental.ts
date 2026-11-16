// The viewer's rentals (rewind-video R4, design 7): the tape in the player, and the tapes returned without being
// rewound, which keep their place for next time. Kept in this browser only (localStorage); nothing is sent anywhere.
// Without storage it all still works for the visit: the tape just doesn't keep its place (R4.6).
import { type Tape, type Week, clamp } from './tape';

export const KEY = 'rewind.vhs';

/** The joke late fee a day, in pounds (open question 2, owner 16 Nov 2026: nothing is charged). */
export const LATE_FEE_A_DAY = 1.5;

/** A tape kept past its week, taken back: told once, then forgotten. */
export interface LateNotice {
  name: string;
  /** Whole days since it was due back, at least 1. */
  days: number;
}

export interface Rentals {
  /** The tape out: the one in the VCR. */
  out: Tape | null;
  /** Tapes returned unrewound, by film key: renting the film again picks up where it was left (R4.3). */
  shelf: Record<string, Tape>;
  /** A tape taken back because it was still out when the shelves changed, not yet told to the viewer. */
  late?: LateNotice;
}

/** Storage as the page has it; a test passes its own. */
export interface Store {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
}

/** The browser's storage, or null where it can't be used (private windows, blocked storage). */
export function browserStore(): Store | null {
  try {
    return typeof localStorage === 'undefined' ? null : localStorage;
  } catch {
    return null;
  }
}

const empty = (): Rentals => ({ out: null, shelf: {} });

const isTape = (t: unknown): t is Tape =>
  typeof t === 'object' &&
  t !== null &&
  (t as Tape).v === 1 &&
  typeof (t as Tape).film === 'string' &&
  Array.isArray((t as Tape).pieces) &&
  typeof (t as Tape).position === 'number';

/** What's kept, checked: anything that isn't a tape is dropped rather than trusted. */
export function load(store: Store | null = browserStore()): Rentals {
  try {
    const raw: unknown = JSON.parse(store?.getItem(KEY) ?? 'null');
    if (typeof raw !== 'object' || raw === null) return empty();
    const r = raw as Partial<Rentals>;
    const shelf: Record<string, Tape> = {};
    for (const [k, t] of Object.entries(r.shelf ?? {})) if (isTape(t) && t.film === k) shelf[k] = t;
    const late = r.late;
    const kept: Rentals = { out: isTape(r.out) ? r.out : null, shelf };
    if (late && typeof late.name === 'string' && typeof late.days === 'number' && late.days >= 1) kept.late = late;
    return kept;
  } catch {
    return empty();
  }
}

export function save(rentals: Rentals, store: Store | null = browserStore()): void {
  try {
    store?.setItem(KEY, JSON.stringify(rentals));
  } catch {
    /* not kept: the tape won't keep its place, that's all */
  }
}

export type RentResult = { ok: true; rentals: Rentals } | { ok: false; reason: 'other-out'; out: string };

/**
 * Rent a film (R2.5): one tape out at a time. Renting the film already out is fine. A tape returned unrewound comes
 * back off the shelf where it was left; otherwise `make` makes a new one.
 */
export function rent(rentals: Rentals, film: string, make: () => Tape): RentResult {
  if (rentals.out && rentals.out.film !== film) return { ok: false, reason: 'other-out', out: rentals.out.film };
  if (rentals.out) return { ok: true, rentals };
  const { [film]: kept, ...rest } = rentals.shelf;
  return { ok: true, rentals: { out: kept ?? make(), shelf: rest } };
}

/**
 * Return the tape out (R4.2–R4.4). Rewound (or never played), it's dropped and the next rental is a new tape;
 * otherwise it goes back on the shelf with its place kept.
 */
export function returnTape(rentals: Rentals, rewound: boolean): Rentals {
  const out = rentals.out;
  if (!out) return rentals;
  const shelf = Object.fromEntries(Object.entries(rentals.shelf).filter(([film]) => film !== out.film));
  if (!rewound && out.position > 0) shelf[out.film] = out;
  return { out: null, shelf };
}

const DAY = 86_400_000;

/** When a tape rented at `rentedAt` was due back: the first new shelf after it, or null if none has begun by `now`. */
export function dueBack(weeks: readonly Week[], rentedAt: string, now: number): number | null {
  const rented = Date.parse(rentedAt);
  if (Number.isNaN(rented)) return null;
  const starts = weeks.map((w) => Date.parse(w.start)).filter((s) => s > rented && s <= now);
  return starts.length ? Math.min(...starts) : null;
}

/**
 * A tape still out when the shelves changed is taken back (open question 2, owner 16 Nov 2026): it's no longer the
 * viewer's, kept place or not, and they're told once, with a joke late fee. Anything else is left as it is (the same
 * object, so a caller can tell nothing changed).
 */
export function collectOverdue(rentals: Rentals, weeks: readonly Week[], now: number): Rentals {
  const out = rentals.out;
  const due = out ? dueBack(weeks, out.rentedAt, now) : null;
  if (!out || due === null) return rentals;
  const shelf = Object.fromEntries(Object.entries(rentals.shelf).filter(([film]) => film !== out.film));
  const days = Math.max(1, Math.ceil((now - due) / DAY));
  return { out: null, shelf, late: { name: out.box?.name ?? 'Your tape', days } };
}

/** The late fee, in pounds and pence: "£4.50". */
export const lateFee = (days: number): string => `£${(days * LATE_FEE_A_DAY).toFixed(2)}`;

/** The notice told: it isn't shown again. */
export function forgetLate(rentals: Rentals): Rentals {
  const rest = { ...rentals };
  delete rest.late;
  return rest;
}

/** The tape out, moved to `position` (kept on the tape). Once it moves, where it is is the viewer's doing. */
export function setPosition(rentals: Rentals, position: number): Rentals {
  const out = rentals.out;
  if (!out) return rentals;
  const at = clamp(position, out);
  if (at === out.position) return rentals;
  const moved = { ...out, position: at };
  delete moved.leftUnrewound;
  return { ...rentals, out: moved };
}
