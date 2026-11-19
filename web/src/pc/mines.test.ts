import { describe, expect, it } from 'vitest';
import {
  type Field,
  type Level,
  LEVELS,
  at,
  choose,
  display,
  flag,
  layMines,
  minesLeft,
  move,
  neighbours,
  newField,
  open,
  squareText,
} from './mines';

/** A field with mines exactly where given (rows of '.' and '*'), already under way. */
function laid(rows: string[]): Field {
  const level: Level = { name: 'Test', rows: rows.length, cols: rows[0]!.length, mines: 0 };
  const field = newField(level);
  rows.forEach((line, r) =>
    [...line].forEach((ch, c) => {
      if (ch === '*') field.squares[at(field, r, c)]!.mine = true;
    }),
  );
  level.mines = field.squares.filter((s) => s.mine).length;
  field.squares.forEach((s, i) => (s.near = neighbours(field, i).filter((j) => field.squares[j]!.mine).length));
  field.state = 'playing';
  return field;
}

/** A steady stand-in for Math.random. */
function seeded(seed: number): () => number {
  let s = seed;
  return () => {
    s = (s * 1103515245 + 12345) % 2 ** 31;
    return s / 2 ** 31;
  };
}

describe('Minefield', () => {
  it('has three levels, each with room for its mines', () => {
    expect(LEVELS.map((l) => l.name)).toEqual(['Easy', 'Medium', 'Hard']);
    for (const l of LEVELS) expect(l.mines).toBeLessThan(l.rows * l.cols - 9);
  });

  it('counts a corner, an edge and a middle square’s neighbours', () => {
    const field = newField(LEVELS[0]!);
    expect(neighbours(field, at(field, 0, 0))).toHaveLength(3);
    expect(neighbours(field, at(field, 0, 4))).toHaveLength(5);
    expect(neighbours(field, at(field, 4, 4))).toHaveLength(8);
  });

  it('never puts a mine on the first square opened, nor next to it', () => {
    for (let seed = 1; seed < 40; seed++) {
      const field = newField(LEVELS[2]!);
      const first = at(field, 7, 12);
      open(field, first, seeded(seed));
      expect(field.squares.filter((s) => s.mine)).toHaveLength(99);
      for (const i of [first, ...neighbours(field, first)]) expect(field.squares[i]!.mine).toBe(false);
      expect(field.state).not.toBe('lost');
    }
  });

  it('keeps just the first square clear when the field is too full for its neighbours', () => {
    const field = newField({ name: 'Packed', rows: 3, cols: 3, mines: 8 });
    layMines(field, 4, seeded(3));
    expect(field.squares[4]!.mine).toBe(false);
    expect(field.squares.filter((s) => s.mine)).toHaveLength(8);
  });

  it('opens an empty square’s neighbours, and theirs, stopping at the numbers', () => {
    const field = laid(['....', '....', '...*']);
    open(field, at(field, 0, 0));
    const opened = field.squares.map((s) => (s.open ? 'o' : '.')).join('');
    expect(opened).toBe('oooooooooo' + 'o.');
    expect(field.state).toBe('won');
  });

  it('is lost on a mine: every mine shows, and the one that went off is kept', () => {
    const field = laid(['*..', '...', '..*']);
    open(field, at(field, 0, 0));
    expect(field.state).toBe('lost');
    expect(field.boom).toBe(0);
    expect(field.squares[at(field, 2, 2)]!.open).toBe(true);
    // nothing more happens
    open(field, at(field, 1, 1));
    expect(field.squares[at(field, 1, 1)]!.open).toBe(false);
  });

  it('is won when every safe square is open, and flags the mines', () => {
    const field = laid(['*.', '..']);
    for (const i of [1, 2, 3]) open(field, i);
    expect(field.state).toBe('won');
    expect(field.squares[0]!.flag).toBe(true);
    expect(minesLeft(field)).toBe(0);
  });

  it('won’t open a flagged square, and counts flags against the mines', () => {
    const field = laid(['*..', '...', '...']);
    flag(field, 0);
    expect(minesLeft(field)).toBe(0);
    open(field, 0);
    expect(field.state).toBe('playing');
    flag(field, 0);
    flag(field, 1);
    flag(field, 2);
    expect(minesLeft(field)).toBe(-1);
  });

  it('clears round an opened number once its flags are all down', () => {
    const field = laid(['*..', '...', '...']);
    open(field, at(field, 1, 1));
    expect(field.squares[at(field, 1, 1)]!.near).toBe(1);
    choose(field, at(field, 1, 1)); // no flag yet: nothing
    expect(field.squares[at(field, 0, 1)]!.open).toBe(false);
    flag(field, 0);
    choose(field, at(field, 1, 1));
    expect(field.state).toBe('won');
  });

  it('goes off when the flags round a number are wrong', () => {
    const field = laid(['*..', '...', '...']);
    open(field, at(field, 1, 1));
    flag(field, at(field, 0, 1));
    choose(field, at(field, 1, 1));
    expect(field.state).toBe('lost');
  });

  it('moves with the arrow keys, Home and End, stopping at the edges', () => {
    const field = newField(LEVELS[0]!);
    expect(move(field, 0, 'ArrowUp')).toBe(0);
    expect(move(field, 0, 'ArrowRight')).toBe(1);
    expect(move(field, 0, 'ArrowDown')).toBe(9);
    expect(move(field, 10, 'Home')).toBe(9);
    expect(move(field, 10, 'End')).toBe(17);
    expect(move(field, 80, 'ArrowDown')).toBe(80);
    expect(move(field, 0, 'x')).toBeNull();
  });

  it('says each square to a screen reader', () => {
    const field = laid(['*..', '...', '...']);
    expect(squareText(field, 4)).toBe('row 2, column 2: hidden');
    open(field, 4);
    expect(squareText(field, 4)).toBe('row 2, column 2: 1');
    flag(field, 0);
    expect(squareText(field, 0)).toBe('row 1, column 1: flagged');
  });

  it('shows its counts in three digits', () => {
    expect(display(7)).toBe('007');
    expect(display(-5)).toBe('-05');
    expect(display(1234)).toBe('999');
  });
});
