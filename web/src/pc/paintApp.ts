// Doodle's window (paint.ts is the drawing): the tools and pen sizes down the side, the picture, the sixteen colours
// beneath, and Undo, New and Save. Drawn with a mouse, a pen or a finger; or with the keys: the arrows move a cursor
// (Shift for ten), Space puts the pen down and lifts it (a shape's first corner, then its second; a fill), Escape
// drops a shape, a tool's letter picks it, [ and ] the pen's size, , and . the colour, Ctrl+Z undoes.
import { el } from '../lib/dom';
import type { App } from './minesApp';
import {
  COLOURS,
  HEIGHT,
  History,
  type Picture,
  SIZES,
  TOOLS,
  type Tool,
  WIDTH,
  blank,
  copy,
  cssColour,
  fill,
  nudge,
  pixelAt,
  rgba,
  shape,
  stroke,
} from './paint';

type Point = [number, number];

export function paintApp(): App {
  const node = el('div', 'app paint');
  const tools = el('div', 'paint-tools');
  tools.setAttribute('role', 'toolbar');
  tools.setAttribute('aria-label', 'Tools');
  const page = el('div', 'paint-page');
  const canvas = el('canvas', 'paint-canvas');
  canvas.width = WIDTH;
  canvas.height = HEIGHT;
  canvas.tabIndex = 0;
  canvas.setAttribute('role', 'img');
  canvas.setAttribute('aria-label', 'Your picture. Arrow keys move the cursor, Space draws.');
  const cursorBox = el('span', 'paint-cursor');
  cursorBox.hidden = true;
  const sheet = el('div', 'paint-sheet');
  sheet.append(canvas, cursorBox);
  page.append(sheet);
  const foot = el('div', 'paint-foot');
  const palette = el('div', 'paint-palette');
  palette.setAttribute('role', 'toolbar');
  palette.setAttribute('aria-label', 'Colours');
  const well = el('span', 'paint-well');
  well.setAttribute('aria-hidden', 'true');
  const actions = el('div', 'paint-actions');
  foot.append(well, palette, actions);
  node.append(tools, page, foot);

  const ctx = canvas.getContext('2d');
  const pic: Picture = blank();
  const history = new History();
  const image = ctx?.createImageData(WIDTH, HEIGHT);
  let tool: Tool = 'pencil';
  let size = SIZES[0]!;
  let colour = COLOURS[0]!;
  let frame = 0;

  const paint = () => {
    frame = 0;
    if (!ctx || !image) return;
    rgba(pic, image.data);
    ctx.putImageData(image, 0, 0);
  };
  const redraw = () => {
    if (!frame) frame = requestAnimationFrame(paint);
  };

  // ----- the tools, sizes and colours -----

  const toolButtons = TOOLS.map((t) => {
    const b = el('button', 'w95-btn paint-tool');
    b.type = 'button';
    b.dataset.tool = t.tool;
    b.title = `${t.name} (${t.key})`;
    b.setAttribute('aria-label', t.name);
    b.append(el('span', `tool-art ${t.tool}`));
    b.addEventListener('click', () => pickTool(t.tool));
    tools.append(b);
    return b;
  });
  const sizeButtons = SIZES.map((s) => {
    const b = el('button', 'w95-btn paint-size');
    b.type = 'button';
    b.title = `Pen ${s}px ([ and ])`;
    b.setAttribute('aria-label', `Pen size ${s}`);
    const dot = el('span', 'size-dot');
    dot.style.setProperty('--dot', `${s + 1}px`);
    b.append(dot);
    b.addEventListener('click', () => pickSize(s));
    tools.append(b);
    return b;
  });
  const swatches = COLOURS.map((c) => {
    const b = el('button', 'swatch');
    b.type = 'button';
    b.style.setProperty('--swatch', cssColour(c));
    b.setAttribute('aria-label', `Colour ${cssColour(c)}`);
    b.addEventListener('click', () => pickColour(c));
    palette.append(b);
    return b;
  });

  const button = (label: string, title: string, act: () => void) => {
    const b = el('button', 'w95-btn', label);
    b.type = 'button';
    b.title = title;
    b.addEventListener('click', act);
    actions.append(b);
    return b;
  };
  const undoButton = button('Undo', 'Undo (Ctrl+Z)', () => undo());
  button('New', 'A clean page', () => {
    history.keep(pic);
    pic.px.fill(0xffffff);
    redraw();
    marks();
  });
  button('Save', 'Save the picture (a PNG)', () => {
    canvas.toBlob((blob) => {
      if (!blob) return;
      const a = el('a');
      a.href = URL.createObjectURL(blob);
      a.download = 'doodle.png';
      a.click();
      window.setTimeout(() => URL.revokeObjectURL(a.href), 1000);
    });
  });

  function marks(): void {
    toolButtons.forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.tool === tool)));
    sizeButtons.forEach((b, i) => b.setAttribute('aria-pressed', String(SIZES[i] === size)));
    swatches.forEach((b, i) => b.setAttribute('aria-pressed', String(COLOURS[i] === colour)));
    well.style.setProperty('--swatch', cssColour(colour));
    undoButton.disabled = history.size === 0;
    node.dataset.tool = tool;
  }
  function pickTool(t: Tool): void {
    dropShape();
    tool = t;
    marks();
  }
  function pickSize(s: number): void {
    size = s;
    marks();
  }
  function pickColour(c: number): void {
    colour = c;
    marks();
  }
  function undo(): void {
    dropShape();
    if (history.undo(pic)) redraw();
    marks();
  }

  // ----- drawing: one gesture at a time, from a pointer or the keys -----

  const isShape = () => TOOLS.find((t) => t.tool === tool)?.shape ?? false;
  /** The gesture under way: where it began (for a shape, the picture before it), where it last was. */
  let gesture: { from: Point; last: Point; before?: Picture } | undefined;

  function begin(at: Point): void {
    history.keep(pic);
    if (tool === 'fill') {
      fill(pic, at[0], at[1], colour);
      gesture = undefined;
    } else {
      gesture = { from: at, last: at, before: isShape() ? copy(pic) : undefined };
      if (!isShape()) stroke(pic, tool, at, at, size, colour);
    }
    redraw();
    marks();
  }
  function moveTo(at: Point): void {
    if (!gesture) return;
    if (gesture.before) {
      pic.px.set(gesture.before.px);
      shape(pic, tool, gesture.from, at, size, colour);
    } else stroke(pic, tool, gesture.last, at, size, colour);
    gesture.last = at;
    redraw();
  }
  function end(): void {
    gesture = undefined;
  }
  /** A shape half drawn is taken back (Escape, or another tool). */
  function dropShape(): void {
    if (!gesture?.before) return end();
    pic.px.set(gesture.before.px);
    history.drop(); // the picture kept for it is the one before it
    end();
    redraw();
  }

  canvas.addEventListener('pointerdown', (e) => {
    if (e.button !== 0) return;
    e.preventDefault();
    canvas.focus();
    canvas.setPointerCapture(e.pointerId);
    cursorBox.hidden = true;
    begin(pixelAt(canvas.getBoundingClientRect(), e.clientX, e.clientY));
  });
  canvas.addEventListener('pointermove', (e) => {
    if (gesture) moveTo(pixelAt(canvas.getBoundingClientRect(), e.clientX, e.clientY));
  });
  canvas.addEventListener('pointerup', end);
  canvas.addEventListener('pointercancel', end);
  canvas.addEventListener('contextmenu', (e) => e.preventDefault());

  // the keyboard's cursor
  let cursor: Point = [Math.floor(WIDTH / 2), Math.floor(HEIGHT / 2)];
  let penDown = false;
  const showCursor = () => {
    const lo = -Math.floor((size - 1) / 2); // the pen's mark is centred on the cursor (paint.stamp)
    cursorBox.hidden = false;
    cursorBox.style.left = `${((cursor[0] + lo) / WIDTH) * 100}%`;
    cursorBox.style.top = `${((cursor[1] + lo) / HEIGHT) * 100}%`;
    cursorBox.style.width = `${(size / WIDTH) * 100}%`;
    cursorBox.style.height = `${(size / HEIGHT) * 100}%`;
    cursorBox.classList.toggle('down', penDown);
  };
  canvas.addEventListener('focus', () => {
    if (canvas.matches(':focus-visible')) showCursor();
  });
  canvas.addEventListener('blur', () => {
    cursorBox.hidden = true;
    if (penDown && !isShape()) {
      penDown = false;
      end();
    }
  });
  canvas.addEventListener('keydown', (e) => {
    const to = nudge(cursor, e.key, e.shiftKey);
    if (to) {
      cursor = to;
      if (penDown) moveTo(cursor);
    } else if (e.key === ' ' || e.key === 'Enter') {
      if (tool === 'fill') begin(cursor);
      else if (!penDown) {
        begin(cursor);
        penDown = true;
      } else {
        penDown = false;
        end();
      }
    } else if (e.key === 'Escape' && penDown) {
      penDown = false;
      dropShape();
    } else return;
    e.preventDefault();
    e.stopPropagation();
    showCursor();
  });

  // the window's keys (wherever the focus is in it)
  node.addEventListener('keydown', (e) => {
    if (e.altKey || e.metaKey) return;
    if (e.ctrlKey) {
      if (e.key === 'z' || e.key === 'Z') {
        e.preventDefault();
        undo();
      }
      return;
    }
    const t = TOOLS.find((x) => x.key.toLowerCase() === e.key.toLowerCase());
    const sizeAt = SIZES.indexOf(size);
    const colourAt = COLOURS.indexOf(colour);
    if (t) pickTool(t.tool);
    else if (e.key === '[') pickSize(SIZES[Math.max(0, sizeAt - 1)]!);
    else if (e.key === ']') pickSize(SIZES[Math.min(SIZES.length - 1, sizeAt + 1)]!);
    else if (e.key === ',') pickColour(COLOURS[(colourAt + COLOURS.length - 1) % COLOURS.length]!);
    else if (e.key === '.') pickColour(COLOURS[(colourAt + 1) % COLOURS.length]!);
    else return;
    e.preventDefault();
    if (!cursorBox.hidden) showCursor();
  });

  marks();
  redraw();
  return { node, focus: () => canvas.focus(), stop: () => cancelAnimationFrame(frame) };
}
