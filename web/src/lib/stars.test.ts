import { describe, expect, it } from 'vitest';
import { type Star, starOnNow } from './stars';

const star = (channel: number, start: number, end: number): Star => ({ channel, start, end, title: `${channel}` });

describe('starOnNow', () => {
  it('is nothing before or after a star', () => {
    const s = [star(2, 100, 200)];
    expect(starOnNow(s, 99)).toBeNull();
    expect(starOnNow(s, 200)).toBeNull();
    expect(starOnNow(s, 100)).toBe(s[0]);
  });
  it('stays with the earlier star while they overlap, then moves on', () => {
    const early = star(1, 100, 300);
    const late = star(4, 200, 400);
    expect(starOnNow([late, early], 250)).toBe(early);
    expect(starOnNow([late, early], 300)).toBe(late);
  });
  it('picks the lower channel when two start together', () => {
    const a = star(3, 100, 200);
    const b = star(1, 100, 200);
    expect(starOnNow([a, b], 150)).toBe(b);
  });
});
