// Doodle, the PC's own paint program (owner, 19 Nov 2026): a picture of crisp pixels, drawn with a pencil, a brush, an
// eraser, lines, boxes, rings and a fill, in sixteen colours, with undo. Our own version: its own name, look and
// tools. This is the drawing itself, pure, on a buffer of pixels (paintApp.ts puts it on a canvas).

export const WIDTH = 320;
export const HEIGHT = 200;

/** A picture: one 0xRRGGBB colour per pixel, row by row. */
export interface Picture {
  w: number;
  h: number;
  px: Uint32Array;
}

export type Tool = 'pencil' | 'brush' | 'eraser' | 'line' | 'box' | 'ring' | 'fill';

export interface ToolInfo {
  tool: Tool;
  name: string;
  key: string;
  /** Drawn from where the pointer went down to where it is (a preview until it's let go). */
  shape: boolean;
}

export const TOOLS: readonly ToolInfo[] = [
  { tool: 'pencil', name: 'Pencil', key: 'P', shape: false },
  { tool: 'brush', name: 'Brush', key: 'B', shape: false },
  { tool: 'eraser', name: 'Eraser', key: 'E', shape: false },
  { tool: 'line', name: 'Line', key: 'L', shape: true },
  { tool: 'box', name: 'Box', key: 'X', shape: true },
  { tool: 'ring', name: 'Ring', key: 'O', shape: true },
  { tool: 'fill', name: 'Fill', key: 'F', shape: false },
];

/** The sixteen colours of the era's displays. */
export const COLOURS: readonly number[] = [
  0x000000, 0x808080, 0x800000, 0x808000, 0x008000, 0x008080, 0x000080, 0x800080, 0xffffff, 0xc0c0c0, 0xff0000,
  0xffff00, 0x00ff00, 0x00ffff, 0x0000ff, 0xff00ff,
];

export const WHITE = 0xffffff;

/** Pen sizes, in pixels. */
export const SIZES: readonly number[] = [1, 2, 4, 7];

export function blank(w = WIDTH, h = HEIGHT, colour = WHITE): Picture {
  return { w, h, px: new Uint32Array(w * h).fill(colour) };
}

export function copy(p: Picture): Picture {
  return { w: p.w, h: p.h, px: p.px.slice() };
}

export function get(p: Picture, x: number, y: number): number | undefined {
  return x >= 0 && y >= 0 && x < p.w && y < p.h ? p.px[y * p.w + x] : undefined;
}

export function plot(p: Picture, x: number, y: number, colour: number): void {
  if (x >= 0 && y >= 0 && x < p.w && y < p.h) p.px[y * p.w + x] = colour;
}

/** A pen's mark at one point: a square (pencil, eraser) or a round (brush) of `size` pixels across. */
export function stamp(p: Picture, x: number, y: number, size: number, colour: number, round = false): void {
  const lo = -Math.floor((size - 1) / 2);
  const hi = lo + size - 1;
  const r = size / 2;
  for (let dy = lo; dy <= hi; dy++)
    for (let dx = lo; dx <= hi; dx++) {
      if (round && size > 2 && (dx - (lo + hi) / 2) ** 2 + (dy - (lo + hi) / 2) ** 2 > r * r) continue;
      plot(p, x + dx, y + dy, colour);
    }
}

/** The points of a straight line, end to end (Bresenham's). */
export function linePoints(x0: number, y0: number, x1: number, y1: number): [number, number][] {
  const out: [number, number][] = [];
  const dx = Math.abs(x1 - x0);
  const dy = -Math.abs(y1 - y0);
  const sx = x0 < x1 ? 1 : -1;
  const sy = y0 < y1 ? 1 : -1;
  let err = dx + dy;
  let x = x0;
  let y = y0;
  for (;;) {
    out.push([x, y]);
    if (x === x1 && y === y1) return out;
    const e2 = 2 * err;
    if (e2 >= dy) {
      err += dy;
      x += sx;
    }
    if (e2 <= dx) {
      err += dx;
      y += sy;
    }
  }
}

export function line(
  p: Picture,
  x0: number,
  y0: number,
  x1: number,
  y1: number,
  size: number,
  colour: number,
  round = false,
): void {
  for (const [x, y] of linePoints(x0, y0, x1, y1)) stamp(p, x, y, size, colour, round);
}

/** A box's outline between two corners. */
export function box(p: Picture, x0: number, y0: number, x1: number, y1: number, size: number, colour: number): void {
  line(p, x0, y0, x1, y0, size, colour);
  line(p, x1, y0, x1, y1, size, colour);
  line(p, x1, y1, x0, y1, size, colour);
  line(p, x0, y1, x0, y0, size, colour);
}

/** A ring (an ellipse's outline) inside the box between two corners. */
export function ring(p: Picture, x0: number, y0: number, x1: number, y1: number, size: number, colour: number): void {
  const cx = (x0 + x1) / 2;
  const cy = (y0 + y1) / 2;
  const rx = Math.abs(x1 - x0) / 2;
  const ry = Math.abs(y1 - y0) / 2;
  const steps = Math.max(8, Math.ceil((rx + ry) * 2));
  let last: [number, number] | undefined;
  for (let i = 0; i <= steps; i++) {
    const a = (i / steps) * Math.PI * 2;
    const pt: [number, number] = [Math.round(cx + rx * Math.cos(a)), Math.round(cy + ry * Math.sin(a))];
    if (last) line(p, last[0], last[1], pt[0], pt[1], size, colour);
    last = pt;
  }
}

/** Fills the patch of one colour that (x, y) is in, as far as it runs (edges touching, not corners). Returns the
 * pixels changed. */
export function fill(p: Picture, x: number, y: number, colour: number): number {
  const from = get(p, x, y);
  if (from === undefined || from === colour) return 0;
  let changed = 0;
  const todo: [number, number][] = [[x, y]];
  while (todo.length) {
    const [sx, sy] = todo.pop()!;
    if (get(p, sx, sy) !== from) continue;
    // run left and right along the row, then look above and below the run
    let l = sx;
    while (get(p, l - 1, sy) === from) l--;
    let r = sx;
    while (get(p, r + 1, sy) === from) r++;
    for (let i = l; i <= r; i++) {
      p.px[sy * p.w + i] = colour;
      changed++;
      if (get(p, i, sy - 1) === from) todo.push([i, sy - 1]);
      if (get(p, i, sy + 1) === from) todo.push([i, sy + 1]);
    }
  }
  return changed;
}

/** Draws a shape tool from one point to another (onto a fresh copy of the picture before it, for the preview). */
export function shape(
  p: Picture,
  tool: Tool,
  a: [number, number],
  b: [number, number],
  size: number,
  colour: number,
): void {
  if (tool === 'line') line(p, a[0], a[1], b[0], b[1], size, colour);
  else if (tool === 'box') box(p, a[0], a[1], b[0], b[1], size, colour);
  else if (tool === 'ring') ring(p, a[0], a[1], b[0], b[1], size, colour);
}

/** A freehand tool's stroke from one point to the next. */
export function stroke(
  p: Picture,
  tool: Tool,
  a: [number, number],
  b: [number, number],
  size: number,
  colour: number,
): void {
  if (tool === 'pencil') line(p, a[0], a[1], b[0], b[1], size, colour);
  else if (tool === 'brush') line(p, a[0], a[1], b[0], b[1], size + 2, colour, true);
  else if (tool === 'eraser') line(p, a[0], a[1], b[0], b[1], size * 2 + 2, WHITE);
}

/** Undo: the pictures before each change, the newest last, `limit` at most. */
export class History {
  private past: Uint32Array[] = [];
  constructor(private readonly limit = 30) {}

  /** Keeps the picture as it is before a change. */
  keep(p: Picture): void {
    this.past.push(p.px.slice());
    if (this.past.length > this.limit) this.past.shift();
  }

  /** Puts the picture back as it was before the last change; false when there's nothing to undo. */
  undo(p: Picture): boolean {
    const before = this.past.pop();
    if (!before) return false;
    p.px.set(before);
    return true;
  }

  /** Forgets the last picture kept (a change taken back before it was made). */
  drop(): void {
    this.past.pop();
  }

  get size(): number {
    return this.past.length;
  }
}

/** The picture as RGBA bytes, for a canvas's ImageData. */
export function rgba(p: Picture, out = new Uint8ClampedArray(p.w * p.h * 4)): Uint8ClampedArray {
  for (let i = 0; i < p.px.length; i++) {
    const c = p.px[i]!;
    out[i * 4] = c >> 16;
    out[i * 4 + 1] = (c >> 8) & 0xff;
    out[i * 4 + 2] = c & 0xff;
    out[i * 4 + 3] = 255;
  }
  return out;
}

/** A colour as CSS ("#c0c0c0"). */
export function cssColour(c: number): string {
  return `#${c.toString(16).padStart(6, '0')}`;
}

/** The pixel under a point on the canvas as shown (it's scaled to fit). */
export function pixelAt(
  rect: { left: number; top: number; width: number; height: number },
  clientX: number,
  clientY: number,
  w = WIDTH,
  h = HEIGHT,
): [number, number] {
  const x = Math.floor(((clientX - rect.left) / rect.width) * w);
  const y = Math.floor(((clientY - rect.top) / rect.height) * h);
  return [Math.min(w - 1, Math.max(0, x)), Math.min(h - 1, Math.max(0, y))];
}

/** Where a key moves the keyboard's cursor (Shift for bigger steps), or null for a key that doesn't move it. */
export function nudge(at: [number, number], key: string, big: boolean, w = WIDTH, h = HEIGHT): [number, number] | null {
  const step = big ? 10 : 1;
  const [x, y] = at;
  const to: [number, number] | null =
    key === 'ArrowLeft'
      ? [x - step, y]
      : key === 'ArrowRight'
        ? [x + step, y]
        : key === 'ArrowUp'
          ? [x, y - step]
          : key === 'ArrowDown'
            ? [x, y + step]
            : null;
  return to && [Math.min(w - 1, Math.max(0, to[0])), Math.min(h - 1, Math.max(0, to[1]))];
}
