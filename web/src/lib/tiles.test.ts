// @vitest-environment jsdom
import { describe, expect, it } from 'vitest';
import { totalTiles } from './tiles';

describe('totalTiles', () => {
  it('shows films, programmes, episodes, specials and hours, in that order', () => {
    const tiles = totalTiles({ films: 108, programmes: 354, episodes: 12345, specials: 152, hours: 6789 });
    expect(tiles.map((t) => t.textContent)).toEqual([
      '108films',
      '354programmes',
      '12,345episodes',
      '152specials',
      '6,789hours of television',
    ]);
  });
});
