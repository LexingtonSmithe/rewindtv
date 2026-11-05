// @vitest-environment jsdom
import { beforeEach, describe, expect, it } from 'vitest';
import {
  chapterEpKey,
  epKey,
  favsFor,
  isFav,
  reconcileStamp,
  setShowFav,
  setStamp,
  storedStamp,
  toggleEpisodeFav,
  toggleTitleFav,
} from './stars';

const A = 'preset_0';
const B = 'preset_1';

beforeEach(() => localStorage.clear());

describe('epKey', () => {
  it('normalises labels and treats empty as show-level', () => {
    expect(epKey('  The Pilot  ')).toBe('the pilot');
    expect(epKey('')).toBeUndefined();
    expect(epKey('   ')).toBeUndefined();
    expect(epKey(undefined)).toBeUndefined();
    expect(epKey(null)).toBeUndefined();
  });
});

describe('chapterEpKey', () => {
  it("keys an airing by the catalogue's season and episode, as the title page does", () => {
    const info = { show: 'Red Dwarf', archive: { id: 'x' }, season: 3, episode: 3 };
    expect(chapterEpKey({ at: 0, title: 'Red Dwarf', episode: 'Red Dwarf 3x03', info })).toBe('3x3');
    expect(chapterEpKey({ at: 0, title: 'Smeg Ups', info: { ...info, season: 0, episode: 1 } })).toBe('0x1');
  });

  it('falls back to the episode label, then to the whole show', () => {
    expect(chapterEpKey({ at: 0, title: 'X', episode: 'The Pilot' })).toBe('the pilot');
    expect(chapterEpKey({ at: 0, title: 'Zulu (1964)', info: { show: 'Zulu', archive: { id: 'z' } } })).toBe(undefined);
  });
});

describe('show and episode favourites', () => {
  it('favouriting a show ticks all its episodes', () => {
    setShowFav(A, 'sharpe', true, ['sharpes eagle', 'sharpes company']);
    expect(isFav(A, 'sharpe')).toBe(true); // the show itself
    expect(isFav(A, 'sharpe', 'sharpes eagle')).toBe(true);
    expect(isFav(A, 'sharpe', 'sharpes company')).toBe(true);
    // A show favourite matches any episode, listed or not (present and future)
    expect(isFav(A, 'sharpe', 'some later episode')).toBe(true);
  });

  it('unfavouriting the show clears every episode of it', () => {
    setShowFav(A, 'sharpe', true, ['sharpes eagle']);
    setShowFav(A, 'sharpe', false);
    expect(isFav(A, 'sharpe')).toBe(false);
    expect(isFav(A, 'sharpe', 'sharpes eagle')).toBe(false);
    expect(favsFor(A)).toHaveLength(0);
  });

  it('an episode favourite does not favourite the show', () => {
    toggleEpisodeFav(A, 'bread', 'episode 7');
    expect(isFav(A, 'bread', 'episode 7')).toBe(true);
    expect(isFav(A, 'bread')).toBe(false); // the show (no ep) isn't favourited
    expect(isFav(A, 'bread', 'episode 8')).toBe(false); // another episode isn't
  });

  it('toggles return the new state', () => {
    expect(toggleTitleFav(A, 'countdown')).toBe(true);
    expect(toggleTitleFav(A, 'countdown')).toBe(false);
    expect(toggleEpisodeFav(A, 'countdown', 'x')).toBe(true);
    expect(toggleEpisodeFav(A, 'countdown', 'x')).toBe(false);
  });
});

describe('per-preset siloing', () => {
  it('a preset only sees its own favourites and restores on switching back', () => {
    toggleTitleFav(A, 'only-fools');
    expect(isFav(A, 'only-fools')).toBe(true);
    // Preset B sees nothing of A's
    expect(isFav(B, 'only-fools')).toBe(false);
    toggleTitleFav(B, 'blackadder');
    // Switching back to A, its favourite is still there and B's isn't leaked in
    expect(isFav(A, 'only-fools')).toBe(true);
    expect(isFav(A, 'blackadder')).toBe(false);
    expect(isFav(B, 'blackadder')).toBe(true);
  });
});

describe('build-stamp reconcile (R6)', () => {
  it('wipes a preset’s favourites when the stamp changes', () => {
    toggleTitleFav(A, 'sharpe');
    setStamp(A, '2026-01-01T00:00:00Z');
    const wiped = reconcileStamp(A, '2026-02-01T00:00:00Z');
    expect(wiped).toBe(true);
    expect(isFav(A, 'sharpe')).toBe(false);
    expect(storedStamp(A)).toBe('2026-02-01T00:00:00Z');
  });

  it('keeps favourites when the stamp matches', () => {
    toggleTitleFav(A, 'sharpe');
    setStamp(A, 'same-stamp');
    expect(reconcileStamp(A, 'same-stamp')).toBe(false);
    expect(isFav(A, 'sharpe')).toBe(true);
  });

  it('adopts the stamp for favourites made before one existed, keeping them', () => {
    toggleTitleFav(A, 'sharpe'); // made with stamp null
    expect(storedStamp(A)).toBeNull();
    expect(reconcileStamp(A, 'first-stamp')).toBe(false);
    expect(isFav(A, 'sharpe')).toBe(true);
    expect(storedStamp(A)).toBe('first-stamp');
    // A later rebuild now wipes them
    expect(reconcileStamp(A, 'second-stamp')).toBe(true);
    expect(isFav(A, 'sharpe')).toBe(false);
  });

  it('does nothing when the schedule carries no stamp', () => {
    toggleTitleFav(A, 'sharpe');
    expect(reconcileStamp(A, null)).toBe(false);
    expect(isFav(A, 'sharpe')).toBe(true);
  });
});
