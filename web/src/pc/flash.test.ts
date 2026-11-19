import { describe, expect, it } from 'vitest';
import { frameDoc } from './emulator';
import { FLASH, FOLDER_ICON, kindText, loaded } from './flash';
import { GAMES } from './games';

describe('the Flash folder', () => {
  it('has archive.org identifiers, a name, a year of the era, a kind and a size each', () => {
    expect(FLASH.length).toBeGreaterThan(0);
    for (const f of FLASH) {
      expect(f.id).toMatch(/^[A-Za-z0-9._-]+$/);
      expect(f.name.trim()).toBe(f.name);
      expect(f.name).not.toBe('');
      expect(Number.isInteger(f.year) && f.year >= 1990 && f.year <= 2005).toBe(true);
      expect(['cartoon', 'toy', 'game']).toContain(f.kind);
      expect(f.size).toBeGreaterThan(0);
      expect(f.size).toBeLessThan(10_000_000);
    }
  });

  it("says every item's keys, a key and what it does each, and where they came from", () => {
    for (const f of FLASH) {
      expect(f.keys.length).toBeGreaterThan(0);
      for (const pair of f.keys) {
        expect(pair).toHaveLength(2);
        for (const part of pair) expect(part.trim()).not.toBe('');
      }
      expect(f.keysFrom.trim()).not.toBe('');
    }
  });

  it('lists each item and each name once, none of them a DOS game too', () => {
    expect(new Set(FLASH.map((f) => f.id)).size).toBe(FLASH.length);
    expect(new Set(FLASH.map((f) => f.name)).size).toBe(FLASH.length);
    const games = new Set(GAMES.map((g) => g.id));
    for (const f of FLASH) expect(games.has(f.id)).toBe(false);
  });

  it('says what each is', () => {
    expect(kindText('cartoon')).toBe('Cartoon');
    expect(kindText('toy')).toBe('Toy');
    expect(kindText('game')).toBe('Game');
  });

  it('has an icon of our own', () => {
    expect(FOLDER_ICON).toMatch(/^data:image\/svg\+xml,/);
  });

  it("reads how far the download is from the loader's progress", () => {
    expect(loaded(['Downloading Game File (1 of 1)  1.0MB/2.0MB'])).toBe(0.5);
    expect(loaded(['Downloading game metadata...'])).toBeNull();
    expect(loaded(['Game File  500KB/1.0MB'])).toBe(0.5);
    expect(loaded(['Game File  3.0MB/2.0MB'])).toBe(1);
    expect(loaded(['Game File  0B/0B'])).toBeNull();
  });

  it('draws Flash smooth, and DOS games sharp', () => {
    expect(frameDoc('smooth')).not.toContain('image-rendering:pixelated');
    expect(frameDoc()).toContain('image-rendering:pixelated');
  });
});
