// @vitest-environment jsdom
import { beforeEach, describe, expect, it } from 'vitest';
import {
  DEFAULTS,
  THEMES,
  applyCustomise,
  loadCustomise,
  parseCustomise,
  saveCustomise,
  soundLevel,
} from './customise';

beforeEach(() => localStorage.clear());

describe('parseCustomise', () => {
  it('gives the defaults for nothing stored or junk', () => {
    expect(parseCustomise(null)).toEqual(DEFAULTS);
    expect(parseCustomise('x')).toEqual(DEFAULTS);
    expect(parseCustomise({ sounds: 'yes', soundVolume: 'loud', crt: NaN, theme: 'theme_10', seasonal: 1 })).toEqual(
      DEFAULTS,
    );
  });

  it('keeps sound values and clamps percentages', () => {
    expect(parseCustomise({ sounds: false, soundVolume: 140, crt: -5, theme: 'theme_4', seasonal: false })).toEqual({
      sounds: false,
      soundVolume: 100,
      crt: 0,
      theme: 'theme_4',
      seasonal: false,
    });
  });
});

describe('storage', () => {
  it('round-trips', () => {
    const c = { sounds: false, soundVolume: 20, crt: 35, theme: 'theme_9' as const, seasonal: false };
    saveCustomise(c);
    expect(loadCustomise()).toEqual(c);
  });
});

describe('soundLevel', () => {
  it('is 1 at 50%, 0 when off', () => {
    expect(soundLevel(DEFAULTS)).toBe(1);
    expect(soundLevel({ ...DEFAULTS, soundVolume: 100 })).toBe(2);
    expect(soundLevel({ ...DEFAULTS, sounds: false })).toBe(0);
  });
});

describe('applyCustomise', () => {
  it('sets the theme, leaving the default unmarked, and the CRT strength', () => {
    const root = document.createElement('html');
    applyCustomise({ ...DEFAULTS, theme: 'theme_3', crt: 40 }, root);
    expect(root.dataset.theme).toBe('theme_3');
    expect(root.style.getPropertyValue('--crt')).toBe('0.4');
    applyCustomise(DEFAULTS, root);
    expect(root.dataset.theme).toBeUndefined();
  });

  it('has nine themes', () => {
    expect(THEMES.map((t) => t.id)).toEqual([1, 2, 3, 4, 5, 6, 7, 8, 9].map((n) => `theme_${n}`));
  });
});
