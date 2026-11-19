// @vitest-environment jsdom
import { describe, expect, it } from 'vitest';
import { FLAKES, fall, flakes } from './falling';

describe('the falling shapes', () => {
  it('scatters them the same way every visit, already falling, across the shop', () => {
    const a = flakes('spooktober');
    expect(a).toEqual(flakes('spooktober'));
    expect(a).not.toEqual(flakes('christmas'));
    expect(a).toHaveLength(FLAKES);
    for (const f of a) {
      expect(f.left).toBeGreaterThanOrEqual(0);
      expect(f.left).toBeLessThanOrEqual(100);
      expect(f.delay).toBeLessThanOrEqual(0);
      expect(-f.delay).toBeLessThanOrEqual(f.duration);
    }
  });

  it('draws the season’s shapes, and nothing out of season or with less motion', () => {
    const layer = document.createElement('div');
    fall(layer, 'christmas', false);
    expect(layer.hidden).toBe(false);
    expect(layer.dataset.season).toBe('christmas');
    expect(layer.querySelectorAll('svg.flake')).toHaveLength(FLAKES);
    fall(layer, 'christmas', true);
    expect(layer.hidden).toBe(true);
    expect(layer.children).toHaveLength(0);
    fall(layer, 'spooktober', false, 12);
    expect(layer.querySelectorAll('svg.flake')).toHaveLength(12);
    fall(layer, null, false);
    expect(layer.hidden).toBe(true);
  });
});
