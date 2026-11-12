// The shop's wording and the Rent button's state (rewind-video R2), kept apart from the page so they can be tested.
import { ESTIMATE_NOTE } from '../lib/panel';
import type { Rentals } from '../lib/rental';
import type { Rating, VhsFilm } from '../lib/tape';

/** The shelves and their signs (owner, 12 Nov 2026): U and PG together, 12 and 15 together, 18 on its own. */
export const SHELVES: readonly { ratings: readonly Rating[]; name: string }[] = [
  { ratings: ['U', 'PG'], name: 'All the family' },
  { ratings: ['12', '15'], name: 'Twelve and over' },
  { ratings: ['18'], name: 'Eighteen and over' },
];

/** Boxes on a shelf, films and fillers together: one row (video.css's columns). A shelf with fewer films is made up
 * with fillers. */
export const SHELF_SIZE = 9;

/** The shop's own boxes between the tapes: reminders of what's at the counter. */
export const SNACKS: readonly { name: string; line: string }[] = [
  { name: 'Popcorn', line: 'Sweet or salted. Ask at the counter' },
  { name: "Pick 'n' Mix", line: 'Fill a bag at the till' },
  { name: 'Ice Cream', line: 'Tubs in the freezer by the door' },
  { name: 'Crisps & Pop', line: 'Two for a pound' },
  { name: 'Chocolate', line: 'Big bars for a big film' },
];

/** A box that isn't a film: an empty case (rented, or out of stock) or a snack reminder. */
export type Filler = { kind: 'rented' } | { kind: 'empty' } | { kind: 'snack'; name: string; line: string };

/** A small seeded random, so a week's shelves look the same on every visit. */
export function seeded(seed: string): () => number {
  let h = 2166136261;
  for (const c of seed) h = Math.imul(h ^ c.charCodeAt(0), 16777619);
  return () => {
    h = Math.imul(h ^ (h >>> 15), 2246822507);
    h = Math.imul(h ^ (h >>> 13), 3266489909);
    h ^= h >>> 16;
    return (h >>> 0) / 4294967296;
  };
}

/**
 * A shelf's boxes in order: its films, with fillers scattered between them to make SHELF_SIZE. At most one snack
 * a shelf (and only with two or more gaps); the other gaps are empty cases marked rented or out of stock.
 */
export function stockShelf<T>(films: readonly T[], seed: string): ({ film: T } | { filler: Filler })[] {
  const rng = seeded(seed);
  const gaps = Math.max(0, SHELF_SIZE - films.length);
  const fillers: Filler[] = [];
  if (gaps >= 2) fillers.push({ kind: 'snack', ...SNACKS[Math.floor(rng() * SNACKS.length)]! });
  while (fillers.length < gaps) fillers.push(rng() < 0.6 ? { kind: 'rented' } : { kind: 'empty' });
  const out: ({ film: T } | { filler: Filler })[] = films.map((film) => ({ film }));
  for (const filler of fillers) out.splice(Math.floor(rng() * (out.length + 1)), 0, { filler });
  return out;
}

export type RentState =
  { kind: 'rent' } | { kind: 'out-of-stock' } | { kind: 'yours' } | { kind: 'other-out'; film: string };

/** What a box's back offers (R2.5, R1.5): Rent, "Rented by you", "Return <title> first", or "Out of stock". */
export function rentState(film: VhsFilm, outOfStock: boolean, rentals: Rentals): RentState {
  if (rentals.out?.film === film.key) return { kind: 'yours' };
  if (outOfStock || !film.copy) return { kind: 'out-of-stock' };
  if (rentals.out) return { kind: 'other-out', film: rentals.out.box?.name ?? 'your tape' };
  return { kind: 'rent' };
}

/** The rating as the box shows it: "PG", or "PG*" when it was guessed. */
export const ratingText = (film: VhsFilm): string =>
  film.rating ? `${film.rating}${film.ratingEstimated ? '*' : ''}` : '';

/** The back's line of facts: "1991 · 142 mins · Rated PG". */
export function factLine(film: VhsFilm): string {
  return [
    film.year ? String(film.year) : '',
    film.runtime ? `${film.runtime} mins` : '',
    film.rating ? `Rated ${ratingText(film)}` : '',
  ]
    .filter(Boolean)
    .join(' · ');
}

/** The note under a guessed rating, else "". */
export const estimateNote = (film: VhsFilm): string => (film.rating && film.ratingEstimated ? ESTIMATE_NOTE : '');

/** When the next shelf goes up, for the shop's sign: always a Friday. */
export const NEXT_SHELF = 'New films every Friday';
