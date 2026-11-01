import { describe, expect, it } from 'vitest';
import { levellingGain, nextTen } from './volume';

describe('nextTen', () => {
  it('goes to the nearest 10% in that direction', () => {
    expect(nextTen(0.43, 1)).toBe(0.5);
    expect(nextTen(0.43, -1)).toBe(0.4);
  });
  it('moves a whole step from a multiple of 10', () => {
    expect(nextTen(0.4, 1)).toBe(0.5);
    expect(nextTen(0.4, -1)).toBe(0.3);
  });
  it('stops at 0 and 100', () => {
    expect(nextTen(1, 1)).toBe(1);
    expect(nextTen(0.95, 1)).toBe(1);
    expect(nextTen(0, -1)).toBe(0);
    expect(nextTen(0.05, -1)).toBe(0);
  });
});

describe('levellingGain', () => {
  it('brings each video to the target', () => {
    expect(levellingGain(-20, -26)).toBeCloseTo(0.5, 2);
    expect(levellingGain(undefined, -26)).toBe(0.5);
    expect(levellingGain(-20, null)).toBe(1);
  });
});
