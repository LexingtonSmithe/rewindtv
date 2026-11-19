// Minefield, the PC's own mines game (owner, 19 Nov 2026): clear a field without opening a mine; each opened square
// says how many of its eight neighbours hide one. Our own version: its own name, look and levels' names. This is the
// game itself, pure (minesApp.ts draws it). The first square opened is never a mine, nor next to one.

export interface Level {
  name: string;
  rows: number;
  cols: number;
  mines: number;
}

export const LEVELS: readonly Level[] = [
  { name: 'Easy', rows: 9, cols: 9, mines: 10 },
  { name: 'Medium', rows: 16, cols: 16, mines: 40 },
  { name: 'Hard', rows: 16, cols: 30, mines: 99 },
];

export interface Square {
  mine: boolean;
  open: boolean;
  flag: boolean;
  /** Mines among its neighbours. */
  near: number;
}

export type State = 'ready' | 'playing' | 'won' | 'lost';

export interface Field {
  level: Level;
  squares: Square[];
  state: State;
  /** The square that went off, when lost. */
  boom?: number;
}

export function newField(level: Level): Field {
  return {
    level,
    squares: Array.from({ length: level.rows * level.cols }, () => ({
      mine: false,
      open: false,
      flag: false,
      near: 0,
    })),
    state: 'ready',
  };
}

export function at(field: Field, row: number, col: number): number {
  return row * field.level.cols + col;
}

/** The squares around one (up to eight). */
export function neighbours(field: Field, i: number): number[] {
  const { rows, cols } = field.level;
  const row = Math.floor(i / cols);
  const col = i % cols;
  const out: number[] = [];
  for (let dr = -1; dr <= 1; dr++)
    for (let dc = -1; dc <= 1; dc++) {
      const r = row + dr;
      const c = col + dc;
      if ((dr || dc) && r >= 0 && r < rows && c >= 0 && c < cols) out.push(r * cols + c);
    }
  return out;
}

/** Lays the mines, keeping `safe` and its neighbours clear (where the field has room). */
export function layMines(field: Field, safe: number, random: () => number = Math.random): void {
  const clear = new Set([safe, ...neighbours(field, safe)]);
  let spots = field.squares.map((_, i) => i).filter((i) => !clear.has(i));
  // a field too crowded to keep the neighbours clear keeps only the square itself
  if (spots.length < field.level.mines) spots = field.squares.map((_, i) => i).filter((i) => i !== safe);
  for (let n = 0; n < field.level.mines && spots.length; n++) {
    const pick = Math.floor(random() * spots.length);
    const [i] = spots.splice(pick, 1);
    const square = i === undefined ? undefined : field.squares[i];
    if (square) square.mine = true;
  }
  field.squares.forEach((s, i) => {
    s.near = neighbours(field, i).filter((j) => field.squares[j]?.mine).length;
  });
}

function won(field: Field): boolean {
  return field.squares.every((s) => s.mine || s.open);
}

/** Opens a square (the first lays the mines). An empty square opens its neighbours too, and theirs. */
export function open(field: Field, i: number, random: () => number = Math.random): void {
  if (field.state === 'won' || field.state === 'lost') return;
  const square = field.squares[i];
  if (!square || square.open || square.flag) return;
  if (field.state === 'ready') {
    layMines(field, i, random);
    field.state = 'playing';
  }
  if (square.mine) {
    square.open = true;
    field.state = 'lost';
    field.boom = i;
    for (const s of field.squares) if (s.mine) s.open = true;
    return;
  }
  const todo = [i];
  while (todo.length) {
    const j = todo.pop()!;
    const s = field.squares[j];
    if (!s || s.open || s.flag || s.mine) continue;
    s.open = true;
    if (s.near === 0) todo.push(...neighbours(field, j));
  }
  if (won(field)) win(field);
}

function win(field: Field): void {
  field.state = 'won';
  for (const s of field.squares) if (s.mine) s.flag = true;
}

/** Plants or lifts a flag on a closed square. */
export function flag(field: Field, i: number): void {
  if (field.state === 'won' || field.state === 'lost') return;
  const square = field.squares[i];
  if (square && !square.open) square.flag = !square.flag;
}

/** On an opened number with as many flags around it: opens the rest of its neighbours. */
export function clearAround(field: Field, i: number): void {
  const square = field.squares[i];
  if (!square?.open || square.near === 0 || field.state !== 'playing') return;
  const around = neighbours(field, i);
  const flags = around.filter((j) => field.squares[j]?.flag).length;
  if (flags !== square.near) return;
  for (const j of around) open(field, j);
}

/** What a square does when it's chosen: opens it, or clears around an opened number. */
export function choose(field: Field, i: number, random: () => number = Math.random): void {
  if (field.squares[i]?.open) clearAround(field, i);
  else open(field, i, random);
}

/** Mines still to find: the mines less the flags (may go below nothing, as flags are only guesses). */
export function minesLeft(field: Field): number {
  return field.level.mines - field.squares.filter((s) => s.flag).length;
}

/** The square a key moves to from `i`, or null for a key that doesn't move. */
export function move(field: Field, i: number, key: string): number | null {
  const { rows, cols } = field.level;
  const row = Math.floor(i / cols);
  const col = i % cols;
  switch (key) {
    case 'ArrowUp':
      return Math.max(0, row - 1) * cols + col;
    case 'ArrowDown':
      return Math.min(rows - 1, row + 1) * cols + col;
    case 'ArrowLeft':
      return row * cols + Math.max(0, col - 1);
    case 'ArrowRight':
      return row * cols + Math.min(cols - 1, col + 1);
    case 'Home':
      return row * cols;
    case 'End':
      return row * cols + cols - 1;
    default:
      return null;
  }
}

/** What a square says to a screen reader. */
export function squareText(field: Field, i: number): string {
  const s = field.squares[i];
  const { cols } = field.level;
  const where = `row ${Math.floor(i / cols) + 1}, column ${(i % cols) + 1}`;
  if (!s) return where;
  if (s.open && s.mine) return `${where}: mine`;
  if (s.open) return `${where}: ${s.near || 'clear'}`;
  return `${where}: ${s.flag ? 'flagged' : 'hidden'}`;
}

/** A clock's three digits, as on the game's displays ("007", "-05", "999"). */
export function display(n: number): string {
  const v = Math.max(-99, Math.min(999, Math.trunc(n)));
  return v < 0 ? `-${String(-v).padStart(2, '0')}` : String(v).padStart(3, '0');
}
