import { describe, expect, it } from 'vitest';
import { MAX_LAG, STALL_WINDOW, bufferedAhead, fixFor, isStruggling } from './drift';

const ranges = (...r: [number, number][]) => ({
  length: r.length,
  start: (i: number) => r[i]![0],
  end: (i: number) => r[i]![1],
});

describe('bufferedAhead', () => {
  it('measures to the end of the range the time is in', () => {
    expect(bufferedAhead(ranges([0, 10], [50, 80]), 60)).toBe(20);
    expect(bufferedAhead(ranges([0, 10], [50, 80]), 4)).toBe(6);
  });
  it('is 0 outside every range', () => {
    expect(bufferedAhead(ranges([0, 10], [50, 80]), 30)).toBe(0);
    expect(bufferedAhead(ranges(), 30)).toBe(0);
  });
});

describe('fixFor', () => {
  it('plays at normal speed when near enough', () => {
    expect(fixFor(-0.5, 60, 60, true, false)).toBe('normal');
  });
  it('plays faster only with plenty downloaded ahead', () => {
    expect(fixFor(-3, 25, 22, true, false)).toBe('fast');
    expect(fixFor(-3, 6, 3, true, false)).toBe('normal');
  });
  it('jumps when the clock’s point has downloaded already', () => {
    expect(fixFor(-8, 40, 32, false, true)).toBe('jump');
    expect(fixFor(-40, 50, 10, true, false)).toBe('jump');
  });
  it('seeks when far behind and the point isn’t downloaded', () => {
    expect(fixFor(-40, 2, 0, true, false)).toBe('seek');
    expect(fixFor(-40, 2, 0, false, false)).toBe('normal');
  });
  it('runs late on a struggling connection rather than seeking', () => {
    expect(fixFor(-40, 2, 0, true, true)).toBe('normal');
    expect(fixFor(-(MAX_LAG + 1), 2, 0, true, true)).toBe('seek');
  });
});

describe('isStruggling', () => {
  it('needs two stalls in the window', () => {
    const now = 10 * STALL_WINDOW;
    expect(isStruggling([now - 1000], now)).toBe(false);
    expect(isStruggling([now - 2000, now - 1000], now)).toBe(true);
    expect(isStruggling([now - STALL_WINDOW - 1, now - 1000], now)).toBe(false);
  });
});
