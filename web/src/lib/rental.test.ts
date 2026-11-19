import { describe, expect, it } from 'vitest';
import type { Store } from './storage';
import {
  KEY,
  type Rentals,
  collectOverdue,
  dueBack,
  forgetLate,
  lateFee,
  load,
  rent,
  returnTape,
  save,
  setPosition,
} from './rental';
import type { Tape, Week } from './tape';

const tape = (film: string, position = 0): Tape => ({
  v: 1,
  film,
  pieces: [{ kind: 'film', start: 0, length: 5400, id: film, file: 'f.mp4' }],
  position,
  rentedAt: '2026-11-13T20:00:00.000Z',
});

function memory(initial?: string): Store & { data: Map<string, string> } {
  const data = new Map<string, string>(initial === undefined ? [] : [[KEY, initial]]);
  return { data, getItem: (k) => data.get(k) ?? null, setItem: (k, v) => void data.set(k, v) };
}
const none: Rentals = { out: null, shelf: {} };

describe('rentals', () => {
  it('rents one tape at a time (R2.5)', () => {
    const first = rent(none, 'hook', () => tape('hook'));
    expect(first.ok && first.rentals.out?.film).toBe('hook');
    if (!first.ok) return;
    expect(rent(first.rentals, 'jaws', () => tape('jaws'))).toEqual({ ok: false, reason: 'other-out', out: 'hook' });
    expect(rent(first.rentals, 'hook', () => tape('hook', 99))).toEqual({ ok: true, rentals: first.rentals });
  });

  it('keeps an unrewound tape’s place, and starts a rewound one afresh (R4.2–R4.4)', () => {
    const watched: Rentals = { out: tape('hook', 1200), shelf: {} };
    const back = returnTape(watched, false);
    expect(back).toEqual({ out: null, shelf: { hook: tape('hook', 1200) } });
    const again = rent(back, 'hook', () => tape('hook'));
    expect(again.ok && again.rentals).toEqual({ out: tape('hook', 1200), shelf: {} });
    expect(returnTape(watched, true)).toEqual(none);
    expect(returnTape({ out: tape('hook', 0), shelf: {} }, false)).toEqual(none);
  });

  it('moves the tape out, kept on the tape', () => {
    expect(setPosition({ out: tape('hook'), shelf: {} }, 600).out?.position).toBe(600);
    expect(setPosition({ out: tape('hook'), shelf: {} }, 1e9).out?.position).toBe(5400);
    expect(setPosition(none, 600)).toBe(none);
    // Once the viewer moves it, a tape left at the credits by the last renter is theirs
    const inherited = { out: { ...tape('hook', 5000), leftUnrewound: true }, shelf: {} };
    expect(setPosition(inherited, 5000).out?.leftUnrewound).toBe(true);
    expect(setPosition(inherited, 5010).out?.leftUnrewound).toBeUndefined();
  });

  it('is kept in storage, and anything that isn’t a tape is dropped (R4.1)', () => {
    const store = memory();
    const kept: Rentals = { out: tape('hook', 30), shelf: { jaws: tape('jaws', 60) } };
    save(kept, store);
    expect(load(store)).toEqual(kept);
    expect(load(memory('{"out": {"film": 1}, "shelf": {"jaws": {"v": 1}, "x": 5}}'))).toEqual(none);
    expect(load(memory('not json'))).toEqual(none);
  });

  it('works without storage (R4.6)', () => {
    expect(load(null)).toEqual(none);
    const broken: Store = {
      getItem: () => {
        throw new Error('blocked');
      },
      setItem: () => {
        throw new Error('blocked');
      },
    };
    expect(load(broken)).toEqual(none);
    expect(() => save(none, broken)).not.toThrow();
  });
});

describe('a tape kept past its week (open question 2)', () => {
  // The tape was rented on Friday 13 Nov at 20:00 (UTC); new shelves on the 13th (00:00) and the 20th (00:00)
  const week = (start: string): Week => ({ start, films: {}, out_of_stock: [] });
  const weeks = [week('2026-11-13T00:00:00Z'), week('2026-11-20T00:00:00Z'), week('2026-11-27T00:00:00Z')];
  const at = (iso: string) => Date.parse(iso);
  const boxed = (film: string, position = 0): Tape => ({
    ...tape(film, position),
    box: { key: film, name: 'Hook' } as Tape['box'],
  });

  it('is due back when the next shelves go out, not before', () => {
    expect(dueBack(weeks, '2026-11-13T20:00:00.000Z', at('2026-11-19T23:59:00Z'))).toBeNull();
    expect(dueBack(weeks, '2026-11-13T20:00:00.000Z', at('2026-11-20T00:00:00Z'))).toBe(at('2026-11-20T00:00:00Z'));
    expect(dueBack(weeks, '2026-11-13T20:00:00.000Z', at('2026-11-28T09:00:00Z'))).toBe(at('2026-11-20T00:00:00Z'));
    expect(dueBack(weeks, 'not a date', at('2026-11-28T09:00:00Z'))).toBeNull();
  });

  it('stays out in its own week', () => {
    const r: Rentals = { out: boxed('hook', 600), shelf: {} };
    expect(collectOverdue(r, weeks, at('2026-11-19T23:00:00Z'))).toBe(r);
    expect(collectOverdue(none, weeks, at('2026-12-01T00:00:00Z'))).toBe(none);
  });

  it('is taken back once the shelves change, its kept place too, with a notice to tell', () => {
    const r: Rentals = { out: boxed('hook', 600), shelf: { hook: boxed('hook', 300), jaws: tape('jaws', 50) } };
    const back = collectOverdue(r, weeks, at('2026-11-22T10:00:00Z'));
    expect(back).toEqual({ out: null, shelf: { jaws: tape('jaws', 50) }, late: { name: 'Hook', days: 3 } });
    expect(collectOverdue(r, weeks, at('2026-11-20T00:00:01Z')).late?.days).toBe(1); // (a day, however short)
  });

  it('is told once: the notice is kept, then forgotten', () => {
    const store = memory();
    const back = collectOverdue({ out: tape('hook', 600), shelf: {} }, weeks, at('2026-11-21T00:00:00Z'));
    save(back, store);
    expect(load(store).late).toEqual({ name: 'Your tape', days: 1 });
    save(forgetLate(load(store)), store);
    expect(load(store)).toEqual(none);
  });

  it('charges a joke fee a day, in pounds', () => {
    expect(lateFee(1)).toBe('£1.50');
    expect(lateFee(3)).toBe('£4.50');
  });
});
