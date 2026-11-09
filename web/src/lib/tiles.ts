// The number cards: a preset's totals on Stats (its stats.json `preset`) and the whole catalogue's on the catalogue
// page (catalogue.json `totals`), five cards in the same order on both.
import { el } from './dom';

export interface Totals {
  films: number;
  programmes: number;
  episodes: number;
  /** Events' nights and off-air tapes. */
  specials: number;
  hours: number;
}

const fmt = (n: number) => n.toLocaleString('en-GB');

export function tile(value: string, label: string): HTMLElement {
  const t = el('div', 'tile');
  t.append(el('b', '', value), el('span', '', label));
  return t;
}

export function totalTiles(t: Totals): HTMLElement[] {
  return [
    tile(fmt(t.films), 'films'),
    tile(fmt(t.programmes), 'programmes'),
    tile(fmt(t.episodes), 'episodes'),
    tile(fmt(t.specials), 'specials'),
    tile(fmt(t.hours), 'hours of television'),
  ];
}
