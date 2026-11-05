import { describe, expect, it } from 'vitest';
import { type Entry, passesFilters } from './filters';

function entry(over: Partial<Entry> = {}): Entry {
  return {
    slug: 'x',
    name: 'Sharpe',
    type: 'show',
    year: 1993,
    tags: ['Drama'],
    join: { names: [], ids: [] },
    completeness: 80,
    estimated: false,
    playable: true,
    listed: true,
    copies: 1,
    unplaced: 0,
    channels: [3],
    keys: ['Sharpe'],
    ...over,
  };
}

const base = { type: 'all' as const, least: 0, search: '', inPreset: false, favsOnly: false };
const none = () => false;

describe('catalogue filters', () => {
  it('"in this preset" keeps only titles with channels', () => {
    expect(passesFilters(entry({ channels: [3] }), { ...base, inPreset: true }, none)).toBe(true);
    expect(passesFilters(entry({ channels: [] }), { ...base, inPreset: true }, none)).toBe(false);
  });

  it('"favourites only" keeps only favourited titles', () => {
    const fav = (key: string) => key === 'sharpe'; // the key is nameKey(name)
    expect(passesFilters(entry({ name: 'Sharpe' }), { ...base, favsOnly: true }, fav)).toBe(true);
    expect(passesFilters(entry({ name: 'Bread' }), { ...base, favsOnly: true }, fav)).toBe(false);
  });

  it('combines with type, completeness and search', () => {
    const e = entry({ type: 'film', completeness: 40, name: 'Zulu', tags: ['War'] });
    expect(passesFilters(e, { ...base, type: 'film' }, none)).toBe(true);
    expect(passesFilters(e, { ...base, type: 'show' }, none)).toBe(false);
    expect(passesFilters(e, { ...base, least: 50 }, none)).toBe(false);
    expect(passesFilters(e, { ...base, search: 'zulu' }, none)).toBe(true);
    expect(passesFilters(e, { ...base, search: 'sharpe' }, none)).toBe(false);
    expect(passesFilters(e, { ...base, search: 'war' }, none)).toBe(true); // matches a tag
  });

  it('a title with no channels can still be favourited and shown (disabled toggle) but fails "in this preset"', () => {
    const e = entry({ channels: [], name: 'Ghosts' });
    const fav = (key: string) => key === 'ghosts';
    // favourites-only shows it (it is a favourite) even though it isn't in the preset
    expect(passesFilters(e, { ...base, favsOnly: true }, fav)).toBe(true);
    // but "in this preset" excludes it
    expect(passesFilters(e, { ...base, inPreset: true, favsOnly: true }, fav)).toBe(false);
  });
});
