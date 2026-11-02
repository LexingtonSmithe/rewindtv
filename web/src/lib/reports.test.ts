import { beforeEach, describe, expect, it } from 'vitest';
import { hasReported, markReported } from './reports';

// A stand-in for the browser's sessionStorage (vitest runs in Node)
const store = new Map<string, string>();
Object.defineProperty(globalThis, 'sessionStorage', {
  value: {
    getItem: (k: string) => store.get(k) ?? null,
    setItem: (k: string, v: string) => void store.set(k, v),
    removeItem: (k: string) => void store.delete(k),
  },
  configurable: true,
});

describe('one report per video per session', () => {
  beforeEach(() => store.clear());

  it('remembers each video reported, by upload and file', () => {
    const a = { id: 'tape', file: 'part1.mp4' };
    const b = { id: 'tape', file: 'part2.mp4' };
    expect(hasReported(a)).toBe(false);
    markReported(a);
    markReported(a);
    expect(hasReported(a)).toBe(true);
    expect(hasReported(b)).toBe(false);
    expect(JSON.parse(store.get('reported')!)).toEqual(['tape/part1.mp4']);
  });

  it('copes with a spoilt entry', () => {
    store.set('reported', '{oops');
    expect(hasReported({ id: 'a', file: 'b' })).toBe(false);
  });
});
