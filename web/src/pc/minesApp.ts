// Minefield's window (mines.ts is the game): the mines left, a New button, the time, the level, and the field. A click
// or a tap opens a square (or clears round an opened number); a right click, a long press or Flag mode plants a flag.
// Keys: the arrows move, Space or Enter opens, F flags, N starts again.
import { el } from '../lib/dom';
import { type Field, LEVELS, choose, display, flag, minesLeft, move, newField, squareText } from './mines';

/** How long a press on a touch screen takes to plant a flag. */
const LONG_PRESS = 450;

export interface App {
  node: HTMLElement;
  focus: () => void;
  stop: () => void;
}

export function minesApp(): App {
  const node = el('div', 'app mines');
  const bar = el('div', 'mines-bar');
  const left = el('span', 'lcd');
  left.title = 'Mines left';
  const clock = el('span', 'lcd');
  clock.title = 'Seconds';
  const again = el('button', 'w95-btn', 'New');
  again.type = 'button';
  again.title = 'New game (N)';
  const level = el('select', 'w95-select');
  level.setAttribute('aria-label', 'Level');
  LEVELS.forEach((l, i) => level.append(new Option(`${l.name} (${l.cols}×${l.rows})`, String(i))));
  const flagMode = el('button', 'w95-btn', 'Flag');
  flagMode.type = 'button';
  flagMode.title = 'Flag mode: a tap plants a flag (F flags with the keys)';
  flagMode.setAttribute('aria-pressed', 'false');
  bar.append(left, again, level, flagMode, clock);
  const grid = el('div', 'mines-grid');
  grid.setAttribute('role', 'grid');
  grid.setAttribute('aria-label', 'Minefield');
  const says = el('p', 'mines-says');
  says.setAttribute('aria-live', 'polite');
  node.append(bar, el('div', 'mines-wrap'), says);
  node.querySelector('.mines-wrap')?.append(grid);

  let field: Field = newField(LEVELS[0]!);
  let cells: HTMLElement[] = [];
  let cursor = 0;
  let seconds = 0;
  let timer = 0;
  let flagging = false;

  const stopClock = () => {
    clearInterval(timer);
    timer = 0;
  };

  const draw = () => {
    field.squares.forEach((s, i) => {
      const cell = cells[i]!;
      cell.className = 'sq';
      if (s.open) cell.classList.add('open');
      if (s.open && s.mine) cell.classList.add('mine');
      if (s.flag) cell.classList.add('flag');
      if (i === field.boom) cell.classList.add('boom');
      if (s.flag && field.state === 'lost' && !s.mine) cell.classList.add('wrong');
      cell.textContent = s.open && !s.mine && s.near ? String(s.near) : '';
      if (s.open && !s.mine && s.near) cell.dataset.n = String(s.near);
      else delete cell.dataset.n;
      cell.setAttribute('aria-label', squareText(field, i));
      cell.tabIndex = i === cursor ? 0 : -1;
    });
    left.textContent = display(minesLeft(field));
    clock.textContent = display(seconds);
    node.classList.toggle('won', field.state === 'won');
    node.classList.toggle('lost', field.state === 'lost');
    again.textContent = field.state === 'won' ? 'Cleared!' : field.state === 'lost' ? 'Again?' : 'New';
  };

  const act = (i: number, plant: boolean) => {
    const before = field.state;
    if (plant) flag(field, i);
    else choose(field, i);
    if (before === 'ready' && field.state !== 'ready' && !timer) {
      timer = window.setInterval(() => {
        seconds += 1;
        clock.textContent = display(seconds);
      }, 1000);
    }
    if (field.state === 'won') {
      stopClock();
      says.textContent = `Cleared in ${seconds} seconds.`;
    } else if (field.state === 'lost') {
      stopClock();
      says.textContent = 'Boom! Press N for another go.';
    }
    draw();
  };

  const build = () => {
    stopClock();
    seconds = 0;
    cursor = 0;
    field = newField(LEVELS[Number(level.value)] ?? LEVELS[0]!);
    says.textContent = '';
    grid.style.setProperty('--cols', String(field.level.cols));
    grid.style.setProperty('--rows', String(field.level.rows));
    cells = [];
    const rows: HTMLElement[] = [];
    for (let r = 0; r < field.level.rows; r++) {
      const row = el('div', 'mines-row');
      row.setAttribute('role', 'row');
      for (let c = 0; c < field.level.cols; c++) {
        const cell = el('div', 'sq');
        cell.setAttribute('role', 'gridcell');
        cell.dataset.i = String(cells.length);
        cells.push(cell);
        row.append(cell);
      }
      rows.push(row);
    }
    grid.replaceChildren(...rows);
    draw();
  };

  const cellOf = (t: EventTarget | null): number | undefined => {
    const i = t instanceof HTMLElement ? t.closest<HTMLElement>('.sq')?.dataset.i : undefined;
    return i === undefined ? undefined : Number(i);
  };

  // a press: a long one on a touch screen plants a flag; a right click always does
  let press = 0;
  let pressed: number | undefined;
  let longDone = false;
  grid.addEventListener('pointerdown', (e) => {
    const i = cellOf(e.target);
    if (i === undefined) return;
    cursor = i;
    longDone = false;
    pressed = i;
    if (e.pointerType === 'touch') {
      press = window.setTimeout(() => {
        longDone = true;
        act(i, true);
      }, LONG_PRESS);
    }
  });
  const cancelPress = () => clearTimeout(press);
  grid.addEventListener('pointerup', cancelPress);
  grid.addEventListener('pointercancel', cancelPress);
  grid.addEventListener('pointerleave', cancelPress);
  grid.addEventListener('click', (e) => {
    const i = cellOf(e.target);
    if (i === undefined || longDone || (pressed !== undefined && pressed !== i)) return;
    act(i, flagging);
    cells[i]?.focus();
  });
  grid.addEventListener('contextmenu', (e) => {
    e.preventDefault();
    const i = cellOf(e.target);
    if (i !== undefined && !longDone) act(i, true);
  });

  grid.addEventListener('keydown', (e) => {
    const to = move(field, cursor, e.key);
    if (to !== null) {
      cursor = to;
      draw();
      cells[cursor]?.focus();
    } else if (e.key === ' ' || e.key === 'Enter') act(cursor, false);
    else if (e.key === 'f' || e.key === 'F') act(cursor, true);
    else return;
    e.preventDefault();
  });
  node.addEventListener('keydown', (e) => {
    if ((e.key === 'n' || e.key === 'N') && !e.ctrlKey && !e.metaKey && !e.altKey) {
      e.preventDefault();
      build();
      cells[0]?.focus();
    }
  });

  again.addEventListener('click', () => {
    build();
    cells[0]?.focus();
  });
  level.addEventListener('change', build);
  flagMode.addEventListener('click', () => {
    flagging = !flagging;
    flagMode.setAttribute('aria-pressed', String(flagging));
  });

  build();
  return { node, focus: () => cells[cursor]?.focus(), stop: stopClock };
}
