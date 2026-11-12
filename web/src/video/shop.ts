// The shop's wording and the Rent button's state (rewind-video R2), kept apart from the page so they can be tested.
import { ESTIMATE_NOTE } from '../lib/panel';
import type { Rentals } from '../lib/rental';
import type { Rating, VhsFilm } from '../lib/tape';

/** Each shelf's sign. */
export const SHELF_NAMES: Record<Rating, string> = {
  U: 'Universal',
  PG: 'Parental Guidance',
  '12': 'Twelve and over',
  '15': 'Fifteen and over',
  '18': 'Eighteen and over',
};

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
