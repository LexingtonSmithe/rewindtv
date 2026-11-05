import { describe, expect, it } from 'vitest';
import { type Airing, favouriteOnAir, followWhileWatching } from './follow';

const now = 1000;
const prev = 999;
const airing = (channel: number, start: number, fav: boolean): Airing => ({ channel, start, fav });

describe('followWhileWatching (R3.1)', () => {
  it('switches when the current programme is not a favourite and a favourite begins elsewhere', () => {
    const onNow = [airing(3, 500, false), airing(1, now, true)];
    expect(followWhileWatching(3, onNow, now, prev)).toBe(1);
  });

  it('stays when the current programme is a favourite, even if another favourite begins', () => {
    const onNow = [airing(3, 500, true), airing(1, now, true)];
    expect(followWhileWatching(3, onNow, now, prev)).toBeNull();
  });

  it('stays when no favourite has just begun elsewhere', () => {
    // A favourite is on channel 1 but it started long ago, not in this tick's window
    const onNow = [airing(3, 500, false), airing(1, 200, true)];
    expect(followWhileWatching(3, onNow, now, prev)).toBeNull();
  });

  it('does not pull back to a favourite the viewer has already moved away from', () => {
    // Viewer is on 1 (the favourite), which began earlier; nothing new begins -> stay
    const onNow = [airing(1, 200, true), airing(3, 500, false)];
    expect(followWhileWatching(1, onNow, now, prev)).toBeNull();
  });

  it('picks the lowest channel when two favourites begin together', () => {
    const onNow = [airing(2, now, false), airing(4, now, true), airing(1, now, true)];
    expect(followWhileWatching(2, onNow, now, prev)).toBe(1);
  });
});

describe('favouriteOnAir (R3.2)', () => {
  it('returns the lowest channel with a favourite on air', () => {
    const onNow = [airing(1, 0, false), airing(4, 0, true), airing(2, 0, true)];
    expect(favouriteOnAir(onNow)).toBe(2);
  });

  it('returns null when nothing on air is a favourite', () => {
    expect(favouriteOnAir([airing(1, 0, false), airing(2, 0, false)])).toBeNull();
  });
});
