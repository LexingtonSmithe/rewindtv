import { describe, expect, it } from 'vitest';
import type { Rentals } from '../lib/rental';
import type { Tape, VhsFilm, Week } from '../lib/tape';
import { SHAPES } from '../lib/falling';
import {
  SEASON_SIGNS,
  SHELF_SIZE,
  SHELVES,
  estimateNote,
  factLine,
  previewSeason,
  rentState,
  seasonSign,
  sticker,
  stockShelf,
} from './shop';

const film = (over: Partial<VhsFilm> = {}): VhsFilm => ({
  key: 'film:hook',
  name: 'Hook',
  year: 1991,
  rating: 'PG',
  runtime: 142,
  copy: { id: 'hook', file: 'hook.mp4', length: 8520 },
  ...over,
});
const out = (key: string, name: string): Tape => ({
  v: 1,
  film: key,
  pieces: [],
  position: 0,
  rentedAt: '2026-11-13T20:00:00.000Z',
  box: film({ key, name }),
});
const none: Rentals = { out: null, shelf: {} };

describe('the Rent button', () => {
  it('rents a film in stock when no tape is out', () => {
    expect(rentState(film(), false, none)).toEqual({ kind: 'rent' });
  });

  it('says out of stock for a film with no copy left (R1.5)', () => {
    expect(rentState(film(), true, none)).toEqual({ kind: 'out-of-stock' });
    expect(rentState(film({ copy: null }), false, none)).toEqual({ kind: 'out-of-stock' });
  });

  it('marks the tape that’s out, and asks for it back before another (R2.5)', () => {
    expect(rentState(film(), false, { out: out('film:hook', 'Hook'), shelf: {} })).toEqual({ kind: 'yours' });
    expect(rentState(film(), false, { out: out('film:jaws', 'Jaws'), shelf: {} })).toEqual({
      kind: 'other-out',
      film: 'Jaws',
    });
  });
});

describe('the back of the box', () => {
  it('lists the year, running time and rating, a guessed rating marked (R2.3)', () => {
    expect(factLine(film())).toBe('1991 · 142 mins · Rated PG');
    expect(factLine(film({ ratingEstimated: true, runtime: undefined }))).toBe('1991 · Rated PG*');
    expect(estimateNote(film({ ratingEstimated: true }))).toContain('estimated');
    expect(estimateNote(film())).toBe('');
  });
});

describe('the shelves', () => {
  it('puts U with PG and 12 with 15, and 18 on its own (owner, 12 Nov 2026)', () => {
    expect(SHELVES.map((s) => s.ratings)).toEqual([['U', 'PG'], ['12', '15'], ['18']]);
  });

  it('makes a shelf up with fillers, the films kept in their order', () => {
    const films = ['a', 'b', 'c'];
    const boxes = stockShelf(films, '2026-11-13T00:00:00Z:2');
    expect(boxes).toHaveLength(SHELF_SIZE);
    expect(boxes.flatMap((b) => ('film' in b ? [b.film] : []))).toEqual(films);
  });

  it('has one snack a shelf at most, the other gaps empty cases', () => {
    const fillers = stockShelf(['a'], 'week').flatMap((b) => ('filler' in b ? [b.filler.kind] : []));
    expect(fillers.filter((k) => k === 'snack')).toHaveLength(1);
    expect(fillers.every((k) => ['snack', 'rented', 'empty'].includes(k))).toBe(true);
    // A shelf one short gets an empty case, not a snack; a full one gets nothing
    expect(
      stockShelf(Array.from({ length: SHELF_SIZE - 1 }, String), 'week').some(
        (b) => 'filler' in b && b.filler.kind === 'snack',
      ),
    ).toBe(false);
    // More films than a shelf holds: made up to two whole shelves
    expect(stockShelf(Array.from({ length: SHELF_SIZE + 2 }, String), 'week')).toHaveLength(SHELF_SIZE * 2);
    expect(stockShelf(Array.from({ length: SHELF_SIZE }, String), 'week')).toHaveLength(SHELF_SIZE);
  });

  it('looks the same all week, and different another week', () => {
    const shape = (seed: string) =>
      stockShelf(['a', 'b', 'c'], seed).map((b) => ('film' in b ? b.film : b.filler.kind));
    expect(shape('2026-11-13T00:00:00Z:0')).toEqual(shape('2026-11-13T00:00:00Z:0'));
    const weeks = ['2026-11-13', '2026-11-20', '2026-11-27', '2026-12-04'].map((w) => shape(`${w}:0`).join());
    expect(new Set(weeks).size).toBeGreaterThan(1);
  });
});

describe('the seasons', () => {
  const week = (over: Partial<Week> = {}): Week => ({
    start: '2027-10-01T00:00:00Z',
    films: {},
    out_of_stock: [],
    ...over,
  });

  it('puts up the season’s sign, and none out of season', () => {
    expect(seasonSign({ id: 'spooktober', name: 'Spooktober' })).toBe('Spooktober: a month of frights');
    expect(seasonSign({ id: 'new-one', name: 'Something New' })).toBe('Something New');
    expect(seasonSign(undefined)).toBeNull();
  });

  it('stickers only the films that suit the season', () => {
    const october = week({ season: { id: 'spooktober', name: 'Spooktober' }, picks: ['film:it'] });
    expect(sticker(october, 'film:it')).toBe('SPOOKY');
    expect(sticker(october, 'film:babe')).toBeNull();
    expect(sticker(week({ picks: ['film:it'] }), 'film:it')).toBeNull();
  });
});

describe('the falling shapes', () => {
  it('has a shape for every season with a sign', () => {
    expect(Object.keys(SHAPES).sort()).toEqual(Object.keys(SEASON_SIGNS).sort());
  });
});

describe('previewing a season', () => {
  it('takes a known season from the address, any case, and ignores anything else', () => {
    expect(previewSeason('?season=spooktober')).toEqual({ id: 'spooktober', name: 'Spooktober' });
    expect(previewSeason('?season=Christmas')).toEqual({ id: 'christmas', name: 'Christmas' });
    expect(previewSeason('?season=toString')).toBeNull();
    expect(previewSeason('?season=')).toBeNull();
    expect(previewSeason('')).toBeNull();
  });
});
