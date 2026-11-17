import { describe, expect, it } from 'vitest';
import { type Entry, RECENT, draw, earlier, newRound, next, pick, pickedRight, what } from './game';

const e = (name: string, year: number, kind: 'show' | 'film' = 'show'): Entry => ({
  name,
  kind,
  year,
  first_shown_on: kind === 'show' ? 'BBC Two' : null,
});
const POOL = [
  e('Red Dwarf', 1988),
  e('Bergerac', 1981),
  e('Zulu', 1964, 'film'),
  e('Hook', 1991, 'film'),
  e('Heat', 1995, 'film'),
];
const first = () => 0;

describe('Which came first?', () => {
  it('starts with two titles of different years', () => {
    const r = newRound(POOL, first)!;
    expect(r.pair[0].year).not.toBe(r.pair[1].year);
    expect(r.run).toBe(0);
  });

  it('never pairs two titles of the same year', () => {
    const pool = [e('A', 1990), e('B', 1990), e('C', 1990), e('D', 1991)];
    for (let i = 0; i < 20; i++) {
      const r = newRound(pool, Math.random)!;
      expect(r.pair[0].year).not.toBe(r.pair[1].year);
    }
    expect(newRound([e('A', 1990), e('B', 1990)], first)).toBeNull();
  });

  it('a right pick adds to the run and keeps the earlier title against a new challenger', () => {
    let r = newRound(POOL, first)!;
    const right = earlier(r);
    const kept = r.pair[right];
    r = pick(r, right);
    expect(pickedRight(r) && r.run === 1 && !r.over).toBe(true);
    expect(pick(r, right)).toBe(r); // (picked once)
    r = next(r, POOL, first);
    expect(r.picked).toBeNull();
    expect(r.pair[right]).toEqual(kept);
    expect(r.pair[1 - right]!.year).not.toBe(kept.year);
  });

  it('a wrong pick ends the game', () => {
    const r = newRound(POOL, first)!;
    const wrong = pick(r, earlier(r) === 0 ? 1 : 0);
    expect(wrong.over && !pickedRight(wrong) && wrong.run === 0).toBe(true);
    expect(next(wrong, POOL)).toBe(wrong);
  });

  it(`doesn't draw a title again until ${RECENT} others have been`, () => {
    const pool = Array.from({ length: 120 }, (_, i) => e(`T${i}`, 1900 + i));
    const drawn: string[] = [];
    let r = newRound(pool, Math.random)!;
    drawn.push(...r.recent);
    for (let i = 0; i < 60; i++) {
      // always the right pick, so the run goes on
      r = next(pick(r, earlier(r)), pool, Math.random);
      drawn.push(r.recent.at(-1)!); // (the challenger, the newest drawn)
    }
    for (let i = 0; i < drawn.length; i++) {
      const again = drawn.indexOf(drawn[i]!, i + 1);
      if (again >= 0) expect(again - i).toBeGreaterThanOrEqual(RECENT - 1);
    }
  });

  it('draws nothing of a year already on screen', () => {
    expect(draw([e('A', 1990)], [e('B', 1990)], [], first)).toBeNull();
  });

  it('says what a title is', () => {
    expect(what(e('Red Dwarf', 1988))).toBe('BBC Two · TV show');
    expect(what(e('Zulu', 1964, 'film'))).toBe('Film');
  });
});
