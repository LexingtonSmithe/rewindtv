// The shop's wording and the Rent button's state (rewind-video R2), kept apart from the page so they can be tested.
import { ESTIMATE_NOTE } from '../lib/panel';
import type { Rentals } from '../lib/rental';
import type { Rating, Season, VhsFilm, Week } from '../lib/tape';

/** The shelves and their signs (owner, 12 Nov 2026, kept 19 Nov): U and PG together, 12 and 15 together, 18 on its
 * own. A group with more films than a row holds takes another shelf beneath (12 and 15, at 11 a week, take two). */
export const SHELVES: readonly { ratings: readonly Rating[]; name: string }[] = [
  { ratings: ['U', 'PG'], name: 'All the family' },
  { ratings: ['12', '15'], name: 'Twelve and over' },
  { ratings: ['18'], name: 'Eighteen and over' },
];

/** Boxes on a shelf, films and fillers together (video.css's columns). A group is made up with fillers to whole
 * shelves: one, or more if it has more films than a shelf holds. */
export const SHELF_SIZE = 9;

/** Each season's sign over the shop, and the sticker on the boxes that suit it. */
export const SEASON_SIGNS: Readonly<Record<string, { sign: string; sticker: string }>> = {
  valentines: { sign: "Valentine's at Rewind Video: one for the two of you", sticker: 'LOVE' },
  easter: { sign: 'Easter holidays: something for the family', sticker: 'EASTER' },
  summer: { sign: 'Summer Blockbusters: the big ones are in', sticker: 'BLOCKBUSTER' },
  spooktober: { sign: 'Spooktober: a month of frights', sticker: 'SPOOKY' },
  christmas: { sign: 'Christmas at Rewind Video', sticker: 'XMAS' },
};

/** The season names a preview address may ask for (`video.html?season=spooktober`), with the name the planner uses. */
const SEASON_NAMES: Readonly<Record<string, string>> = {
  valentines: "Valentine's",
  easter: 'Easter',
  summer: 'Summer Blockbusters',
  spooktober: 'Spooktober',
  christmas: 'Christmas',
};

/**
 * A season to preview from the page's address (owner, 19 Nov 2026): `?season=christmas` dresses this week's shop for
 * it (the sign and the falling shapes; this week's films, so no stickers). Anything unknown is ignored.
 */
export function previewSeason(search: string): Season | null {
  const id = new URLSearchParams(search).get('season')?.toLowerCase() ?? '';
  const name = Object.hasOwn(SEASON_NAMES, id) ? SEASON_NAMES[id] : undefined;
  return name ? { id, name } : null;
}

/** The season's sign for the week, or null out of season (or for a season with no sign). */
export function seasonSign(season: Season | undefined): string | null {
  return season ? (SEASON_SIGNS[season.id]?.sign ?? season.name) : null;
}

/** A box's season sticker: the week's, on a film that suits the season, else null. */
export function sticker(week: Week, key: string): string | null {
  if (!week.season || !week.picks?.includes(key)) return null;
  return SEASON_SIGNS[week.season.id]?.sticker ?? week.season.name.toUpperCase();
}

/** The shop's own boxes between the tapes: reminders of what's at the counter. */
export const SNACKS: readonly { name: string; line: string }[] = [
  { name: 'Popcorn', line: 'Sweet or salted. Ask at the counter' },
  { name: "Pick 'n' Mix", line: 'Fill a bag at the till' },
  { name: 'Popcorn', line: 'Fresh from the machine' },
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
  const gaps = Math.max(1, Math.ceil(films.length / SHELF_SIZE)) * SHELF_SIZE - films.length;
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
