import { describe, expect, it } from 'vitest';
import {
  COLOURS,
  History,
  TOOLS,
  WHITE,
  blank,
  box,
  copy,
  cssColour,
  fill,
  get,
  line,
  linePoints,
  nudge,
  pixelAt,
  rgba,
  ring,
  shape,
  stamp,
  stroke,
} from './paint';

const RED = 0xff0000;
const BLUE = 0x0000ff;

/** The picture as rows of '.' (white) and '#' (anything else), to read in a test. */
function rows(p: ReturnType<typeof blank>): string[] {
  const out: string[] = [];
  for (let y = 0; y < p.h; y++) {
    let s = '';
    for (let x = 0; x < p.w; x++) s += get(p, x, y) === WHITE ? '.' : '#';
    out.push(s);
  }
  return out;
}

describe('Doodle', () => {
  it('has sixteen colours, and a key of its own for each tool', () => {
    expect(COLOURS).toHaveLength(16);
    expect(new Set(COLOURS).size).toBe(16);
    expect(new Set(TOOLS.map((t) => t.key)).size).toBe(TOOLS.length);
  });

  it('draws a straight line end to end, either way round', () => {
    expect(linePoints(0, 0, 3, 0)).toEqual([
      [0, 0],
      [1, 0],
      [2, 0],
      [3, 0],
    ]);
    expect(linePoints(2, 2, 0, 0)).toEqual([
      [2, 2],
      [1, 1],
      [0, 0],
    ]);
    const steep = linePoints(0, 0, 2, 6);
    expect(steep[0]).toEqual([0, 0]);
    expect(steep.at(-1)).toEqual([2, 6]);
    expect(steep).toHaveLength(7);
  });

  it('stamps a square pen, and a round one without its corners', () => {
    const p = blank(5, 5);
    stamp(p, 2, 2, 3, RED);
    expect(rows(p)).toEqual(['.....', '.###.', '.###.', '.###.', '.....']);
    const q = blank(6, 6);
    stamp(q, 2, 2, 5, RED, true);
    expect(get(q, 0, 0)).toBe(WHITE);
    expect(get(q, 2, 2)).toBe(RED);
    expect(get(q, 2, 0)).toBe(RED);
  });

  it('keeps marks inside the picture', () => {
    const p = blank(3, 3);
    line(p, -5, 1, 10, 1, 1, RED);
    expect(rows(p)).toEqual(['...', '###', '...']);
  });

  it('draws a box’s outline', () => {
    const p = blank(5, 4);
    box(p, 0, 0, 4, 3, 1, RED);
    expect(rows(p)).toEqual(['#####', '#...#', '#...#', '#####']);
  });

  it('draws a ring inside its box, leaving the middle', () => {
    const p = blank(21, 11);
    ring(p, 0, 0, 20, 10, 1, RED);
    expect(get(p, 10, 0)).toBe(RED);
    expect(get(p, 0, 5)).toBe(RED);
    expect(get(p, 20, 5)).toBe(RED);
    expect(get(p, 10, 5)).toBe(WHITE);
    expect(get(p, 0, 0)).toBe(WHITE);
  });

  it('fills a patch up to its edges, not through corners, and nothing when the colour is the same', () => {
    const p = blank(5, 5);
    box(p, 0, 0, 4, 4, 1, RED);
    expect(fill(p, 2, 2, BLUE)).toBe(9);
    expect(get(p, 1, 1)).toBe(BLUE);
    expect(get(p, 0, 0)).toBe(RED);
    expect(fill(p, 2, 2, BLUE)).toBe(0);
    expect(fill(p, 9, 9, BLUE)).toBe(0);
    // a diagonal wall holds
    const q = blank(3, 3);
    line(q, 0, 2, 2, 0, 1, RED);
    fill(q, 0, 0, BLUE);
    expect(get(q, 2, 2)).toBe(WHITE);
  });

  it('draws shapes and strokes by tool, the eraser in white', () => {
    const p = blank(10, 10, 0);
    stroke(p, 'eraser', [5, 5], [5, 5], 1, RED);
    expect(get(p, 5, 5)).toBe(WHITE);
    shape(p, 'line', [0, 0], [9, 0], 1, RED);
    expect(get(p, 9, 0)).toBe(RED);
    shape(p, 'fill', [0, 0], [9, 9], 1, BLUE); // not a shape: nothing
    expect(get(p, 9, 9)).toBe(0);
  });

  it('undoes changes newest first, up to its limit', () => {
    const p = blank(2, 1);
    const history = new History(2);
    for (const c of [RED, BLUE, 0]) {
      history.keep(p);
      plotAll(p, c);
    }
    expect(history.size).toBe(2);
    expect(history.undo(p)).toBe(true);
    expect(get(p, 0, 0)).toBe(BLUE);
    expect(history.undo(p)).toBe(true);
    expect(get(p, 0, 0)).toBe(RED);
    expect(history.undo(p)).toBe(false);
    history.keep(p);
    history.drop();
    expect(history.size).toBe(0);
  });

  it('copies a picture without sharing its pixels', () => {
    const p = blank(2, 2);
    const q = copy(p);
    plotAll(q, RED);
    expect(get(p, 0, 0)).toBe(WHITE);
  });

  it('turns a picture into a canvas’s bytes', () => {
    const p = blank(1, 1, 0x123456);
    expect([...rgba(p)]).toEqual([0x12, 0x34, 0x56, 255]);
    expect(cssColour(0xc0)).toBe('#0000c0');
  });

  it('finds the pixel under a pointer on the scaled canvas, kept inside it', () => {
    const rect = { left: 100, top: 50, width: 640, height: 400 };
    expect(pixelAt(rect, 100, 50)).toEqual([0, 0]);
    expect(pixelAt(rect, 102, 52)).toEqual([1, 1]);
    expect(pixelAt(rect, 2000, -10)).toEqual([319, 0]);
  });

  it('moves the keyboard’s cursor a pixel, or ten with Shift, inside the picture', () => {
    expect(nudge([5, 5], 'ArrowRight', false)).toEqual([6, 5]);
    expect(nudge([5, 5], 'ArrowUp', true)).toEqual([5, 0]);
    expect(nudge([319, 5], 'ArrowRight', true)).toEqual([319, 5]);
    expect(nudge([5, 5], 'a', false)).toBeNull();
  });
});

function plotAll(p: ReturnType<typeof blank>, c: number): void {
  p.px.fill(c);
}
