// The PC's own programs (owner, 19 Nov 2026): Minefield and Doodle, ours, beside the archive.org games. Each has an
// icon of our own (an SVG drawn here), its keys for the Keys box, and the window's contents.
import { type App, minesApp } from './minesApp';
import { paintApp } from './paintApp';

export interface Program {
  id: string;
  /** The name under its icon and in the Start menu. */
  name: string;
  /** The window's title. */
  title: string;
  /** Its icon, as an image address (an SVG of ours). */
  icon: string;
  keys: string[][];
  keysFrom: string;
  start: () => App;
}

/** An icon of ours, drawn on a 32 by 32 grid. */
export function svg(body: string): string {
  return `data:image/svg+xml,${encodeURIComponent(
    `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32" shape-rendering="crispEdges">${body}</svg>`,
  )}`;
}

/** A sea mine on a raised grey square, with its spikes and a glint. */
const MINES_ICON = svg(
  '<rect x="1" y="1" width="30" height="30" fill="#c0c0c0"/>' +
    '<path d="M1 1h30v2H3v28H1z" fill="#fff"/><path d="M31 31H1v-2h28V1h2z" fill="#808080"/>' +
    '<path d="M16 6v20M6 16h20M9 9l14 14M23 9L9 23" stroke="#202020" stroke-width="2"/>' +
    '<circle cx="16" cy="16" r="7" fill="#202020"/><rect x="13" y="12" width="3" height="3" fill="#fff"/>' +
    '<rect x="22" y="3" width="2" height="7" fill="#202020"/><path d="M24 3h5l-5 3z" fill="#e01010"/>',
);

/** A pad of paper with a red, a yellow and a blue stroke, and a pencil across it. */
const PAINT_ICON = svg(
  '<rect x="4" y="3" width="22" height="26" fill="#fff" stroke="#202020"/>' +
    '<path d="M7 9q5-4 10 0t6 0" stroke="#e01010" stroke-width="2" fill="none"/>' +
    '<path d="M7 15q5-4 10 0t6 0" stroke="#e0c010" stroke-width="2" fill="none"/>' +
    '<path d="M7 21q5-4 10 0t6 0" stroke="#1040d0" stroke-width="2" fill="none"/>' +
    '<path d="M14 30l3-6 12-12 3 3-12 12z" fill="#f0b030" stroke="#202020"/>' +
    '<path d="M14 30l3-6 3 3z" fill="#f5deb3" stroke="#202020"/>',
);

export const PROGRAMS: readonly Program[] = [
  {
    id: 'minefield',
    name: 'Minefield',
    title: 'Minefield',
    icon: MINES_ICON,
    keys: [
      ['Arrows', 'Move'],
      ['Space', 'Open a square, or clear round a number'],
      ['F', 'Plant or lift a flag'],
      ['N', 'New game'],
      ['Right click', 'Plant a flag (or a long press)'],
    ],
    keysFrom: 'Rewind 95',
    start: minesApp,
  },
  {
    id: 'doodle',
    name: 'Doodle',
    title: 'untitled - Doodle',
    icon: PAINT_ICON,
    keys: [
      ['Arrows', 'Move the cursor (Shift: ten)'],
      ['Space', 'Pen down / up; a shape’s corners'],
      ['Escape', 'Drop a shape'],
      ['P B E', 'Pencil, brush, eraser'],
      ['L X O', 'Line, box, ring'],
      ['F', 'Fill'],
      ['[ ]', 'Pen size'],
      [', .', 'Colour'],
      ['Ctrl+Z', 'Undo'],
    ],
    keysFrom: 'Rewind 95',
    start: paintApp,
  },
];
