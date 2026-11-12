import { describe, expect, it } from 'vitest';
import {
  type AdvertPiece,
  type CartoonPiece,
  type Preroll,
  type TrailerPiece,
  type VhsFilm,
  type Week,
  CARD_LENGTH,
  FEATURE_TEXT,
  WARNING_TEXT,
  chooseAdverts,
  chooseCartoon,
  chooseTrailers,
  clamp,
  currentWeek,
  daysInto,
  fmtCounter,
  jump,
  locate,
  makeTape,
  rewindTime,
  tapeEnd,
  unrewoundChance,
} from './tape';

/** A fixed sequence of "random" numbers, so a choice can be checked. */
const seq =
  (...values: number[]) =>
  () =>
    values.length > 1 ? values.shift()! : values[0]!;
const first = () => 0;

const film = (over: Partial<VhsFilm> = {}): VhsFilm => ({
  key: 'film:hook',
  name: 'Hook',
  year: 1991,
  rating: 'PG',
  copy: { id: 'hook', file: 'hook.mp4', length: 8400, lufs: -20 },
  ...over,
});
const trailer = (film: string, year: number, rating: TrailerPiece['rating']): TrailerPiece => ({
  id: film,
  file: `${film}.mp4`,
  length: 120,
  year,
  rating,
  film,
});
const cartoon = (id: string, rating: CartoonPiece['rating'] = 'U'): CartoonPiece => ({
  id,
  file: 'c.mp4',
  length: 420,
  year: 1950,
  rating,
  show: 'Looney Tunes',
});
const advert = (id: string, year: number, children = true): AdvertPiece => ({
  id,
  file: 'a.mp4',
  length: 30,
  year,
  children,
});
const pool = (over: Partial<Preroll> = {}): Preroll => ({
  loudness_target: -24,
  adverts: [],
  cartoons: [],
  trailers: [],
  ...over,
});

describe('choosing the pre-roll', () => {
  it('takes trailers from the film’s year to five years on, rated no higher than the film (R5.2, R5.3)', () => {
    const all = [
      trailer('early', 1990, 'U'),
      trailer('same', 1991, 'U'),
      trailer('later', 1996, 'PG'),
      trailer('too late', 1997, 'U'),
      trailer('too strong', 1992, '15'),
    ];
    expect(
      chooseTrailers(film(), all, first)
        .map((t) => t.film)
        .sort(),
    ).toEqual(['later', 'same']);
  });

  it('takes three trailers at most, and fewer when fewer suit (R5.4)', () => {
    const many = [1991, 1992, 1993, 1994, 1995].map((y) => trailer(String(y), y, 'U'));
    expect(chooseTrailers(film(), many, Math.random)).toHaveLength(3);
    expect(chooseTrailers(film(), many.slice(0, 1), Math.random)).toHaveLength(1);
  });

  it('gives a cartoon rated no higher than the film, or none (R5.8)', () => {
    expect(chooseCartoon(film({ rating: 'U' }), [cartoon('pg', 'PG'), cartoon('u')], first)?.id).toBe('u');
    expect(chooseCartoon(film({ rating: 'U' }), [cartoon('pg', 'PG')], first)).toBeNull();
  });

  it('takes adverts from the film’s year or a year on, else the nearest year (R5.5)', () => {
    const ads = [advert('a90', 1990), advert('a91', 1991), advert('a92', 1992), advert('a99', 1999)];
    // (the first number decides one advert or two, the rest shuffle)
    expect(
      chooseAdverts(film(), ads, seq(0.9, 0))
        .map((a) => a.id)
        .sort(),
    ).toEqual(['a91', 'a92']);
    expect(chooseAdverts(film({ year: 1975 }), ads, seq(0.9, 0)).map((a) => a.id)).toEqual(['a90']);
  });

  it('only gives a U or PG film adverts suitable for children', () => {
    const ads = [advert('beer', 1991, false), advert('toys', 1991, true)];
    expect(chooseAdverts(film({ rating: 'PG' }), ads, seq(0.9, 0)).map((a) => a.id)).toEqual(['toys']);
    expect(chooseAdverts(film({ rating: '15' }), ads, seq(0.9, 0)).map((a) => a.id)).toHaveLength(2);
  });
});

describe('a tape', () => {
  it('runs warning, trailers, adverts, the feature card and the film, end to end (R5.1)', () => {
    const tape = makeTape(
      film(),
      pool({ trailers: [trailer('Jaws', 1992, 'PG')], adverts: [advert('a', 1991)] }),
      first,
    );
    expect(tape.pieces.map((p) => p.kind)).toEqual(['card', 'trailer', 'advert', 'card', 'film']);
    expect(tape.pieces[0]!.text).toBe(WARNING_TEXT);
    expect(tape.pieces[3]!.text).toBe(FEATURE_TEXT);
    expect(tape.pieces.map((p) => p.start)).toEqual([
      0,
      CARD_LENGTH,
      CARD_LENGTH + 120,
      CARD_LENGTH + 150,
      2 * CARD_LENGTH + 150,
    ]);
    expect(tape.pieces[4]).toMatchObject({ id: 'hook', file: 'hook.mp4', lufs: -20, text: 'Hook' });
    expect(tapeEnd(tape)).toBe(2 * CARD_LENGTH + 150 + 8400);
    expect(tape.position).toBe(0);
  });

  it('gets a cartoon when no trailer suits, and none when there are trailers (R5.8)', () => {
    const cartoons = [cartoon('1')];
    expect(makeTape(film(), pool({ cartoons }), first).pieces.map((p) => p.kind)).toEqual([
      'card',
      'cartoon',
      'card',
      'film',
    ]);
    // Named by its show, never the upload's own title
    expect(makeTape(film(), pool({ cartoons }), first).pieces[1]!.text).toBe('Pre-show cartoon: Looney Tunes');
    const withTrailer = makeTape(film(), pool({ cartoons, trailers: [trailer('Jaws', 1992, 'U')] }), first);
    expect(withTrailer.pieces.some((p) => p.kind === 'cartoon')).toBe(false);
  });

  it('opens with the opener, before the warning and everything else', () => {
    const opener = { id: 'piac_psa', file: 'piracy.ia.mp4', length: 47.86, name: "You Wouldn't Steal a Car" };
    const tape = makeTape(film(), pool({ opener, cartoons: [cartoon('1')] }), first);
    expect(tape.pieces.map((p) => p.kind)).toEqual(['opener', 'card', 'cartoon', 'card', 'film']);
    expect(tape.pieces[0]).toMatchObject({ start: 0, id: 'piac_psa', text: "You Wouldn't Steal a Car" });
    expect(tape.pieces[1]!.start).toBe(47.86);
  });

  it('refuses a film that is out of stock', () => {
    expect(() => makeTape(film({ copy: null }), pool())).toThrow('out of stock');
  });

  it('finds a place on the tape, and keeps a jump on it (R3.3)', () => {
    const tape = makeTape(film(), pool({ cartoons: [cartoon('1')] }), first);
    expect(locate(tape, 0)).toMatchObject({ index: 0, offset: 0 });
    expect(locate(tape, CARD_LENGTH + 10)).toMatchObject({ index: 1, offset: 10 });
    expect(locate(tape, 1e9).index).toBe(tape.pieces.length - 1);
    expect(jump(tape, 20, -300)).toBe(0);
    expect(jump(tape, tapeEnd(tape) - 10, 300)).toBe(tapeEnd(tape));
    expect(clamp(Number.NaN, tape)).toBe(0);
  });
});

describe('the VCR', () => {
  it('shows the counter as H:MM:SS (R3.5)', () => {
    expect(fmtCounter(0)).toBe('0:00:00');
    expect(fmtCounter(3725.9)).toBe('1:02:05');
  });

  it('rewinds longer the further in, about five seconds at most (R3.4)', () => {
    expect(rewindTime(0)).toBe(1);
    expect(rewindTime(2400)).toBe(3);
    expect(rewindTime(99999)).toBe(5);
  });
});

describe('the shelves', () => {
  const weeks: Week[] = [
    { start: '2026-11-06T00:00:00Z', films: {}, out_of_stock: [] },
    { start: '2026-11-13T00:00:00Z', films: {}, out_of_stock: [] },
  ];
  it('shows the latest week begun (R1.2)', () => {
    expect(currentWeek(weeks, Date.parse('2026-11-12T23:59:00Z'))?.start).toBe('2026-11-06T00:00:00Z');
    expect(currentWeek(weeks, Date.parse('2026-11-13T00:00:00Z'))?.start).toBe('2026-11-13T00:00:00Z');
    expect(currentWeek(weeks, Date.parse('2026-01-01T00:00:00Z'))).toBeNull();
  });
});

describe('a tape the last renter didn’t rewind', () => {
  it('is more likely the further into the week: none on Friday, 10% a day, 60% at most', () => {
    expect(unrewoundChance(0)).toBe(0);
    expect(unrewoundChance(0.9)).toBe(0);
    expect(unrewoundChance(1)).toBeCloseTo(0.1);
    expect(unrewoundChance(3.5)).toBeCloseTo(0.3);
    expect(unrewoundChance(6.8)).toBeCloseTo(0.6);
    expect(unrewoundChance(20)).toBeCloseTo(0.6);
  });

  it('starts in the film’s last three minutes, the credits', () => {
    const left = makeTape(film(), pool(), seq(0, 0, 0, 0), new Date(), 6); // (every roll: unrewound, 5s from the end)
    const filmAt = left.pieces[left.pieces.length - 1]!;
    expect(left.leftUnrewound).toBe(true);
    expect(left.position).toBe(filmAt.start + filmAt.length - 5);
    const late = makeTape(film(), pool(), seq(0, 0, 0, 0, 0, 0.999), new Date(), 6);
    expect(late.position).toBeGreaterThanOrEqual(filmAt.start + filmAt.length - 180);
  });

  it('comes rewound on Friday, or when the roll says so', () => {
    expect(makeTape(film(), pool(), first, new Date(), 0)).toMatchObject({ position: 0 });
    expect(makeTape(film(), pool(), () => 0.99, new Date(), 6).leftUnrewound).toBeUndefined();
  });

  it('counts days from the week’s start', () => {
    const week: Week = { start: '2025-12-26T00:00:00Z', films: {}, out_of_stock: [] };
    expect(daysInto(week, Date.parse('2026-01-01T20:10:00Z'))).toBeCloseTo(6.84, 2);
    expect(daysInto(week, Date.parse('2025-12-25T00:00:00Z'))).toBe(0);
  });
});
