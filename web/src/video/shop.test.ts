import { describe, expect, it } from 'vitest';
import type { Rentals } from '../lib/rental';
import type { Tape, VhsFilm } from '../lib/tape';
import { estimateNote, factLine, rentState } from './shop';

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
