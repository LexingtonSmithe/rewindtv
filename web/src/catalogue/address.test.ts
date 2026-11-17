import { describe, expect, it } from 'vitest';
import { DEFAULT_VIEW, fromQuery, toQuery } from './address';

describe("the catalogue's view in its address", () => {
  it('writes nothing for the default view', () => {
    expect(toQuery({ ...DEFAULT_VIEW })).toBe('');
    expect(fromQuery('')).toEqual(DEFAULT_VIEW);
  });

  it('writes only what differs, and reads it back the same', () => {
    const view = {
      ...DEFAULT_VIEW,
      search: ' red dwarf ',
      type: 'show' as const,
      least: 50,
      letter: 'R',
      sort: 'year' as const,
      desc: true,
      inPreset: true,
      favsOnly: true,
    };
    const q = toQuery(view);
    expect(q).toBe('q=red+dwarf&type=show&least=50&letter=R&sort=year&desc=1&in=1&favs=1');
    expect(fromQuery(`?${q}`)).toEqual({ ...view, search: 'red dwarf' });
  });

  it("ignores anything the page doesn't offer", () => {
    expect(fromQuery('?type=sport&least=55&letter=Ж&sort=random&desc=yes&in=true')).toEqual(DEFAULT_VIEW);
  });

  it('keeps the 0–9 tab and a search with odd characters', () => {
    const view = { ...DEFAULT_VIEW, letter: '0–9', search: "'Allo 'Allo! & co" };
    expect(fromQuery(toQuery(view))).toEqual(view);
  });
});
