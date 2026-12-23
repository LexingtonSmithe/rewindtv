// No Signal's rules (teletext-games R12, design 11.3): guess a show, a film or an actor a letter at a time. A game as
// plain data, moved on by pure functions, so the page only draws it. No DOM, no storage, no clock.
import { type Dated, ukDate } from '../days';

/** A puzzle as `quiz` writes it (design 11.2). */
export interface Puzzle {
  id: string;
  kind: 'show' | 'film' | 'actor';
  answer: string;
  clue?: string;
  /** A show's or film's page. */
  link?: string;
}

export interface PuzzleDay extends Dated {
  puzzles: Puzzle[];
}

export type Mode = 'today' | 'practice';

/** Wrong letters that lose a puzzle (R12.3). */
export const MISSES = 7;
export const POINTS = 10;
/** Puzzles lost that end practice (R12.7). */
export const LOSSES = 3;

/** "É" -> "E": a letter as it's guessed; anything else comes back as it was, upper case. */
export function fold(ch: string): string {
  return ch.normalize('NFKD').replace(/[̀-ͯ]/g, '').toUpperCase();
}

/** Whether a character of an answer is guessed (a letter), rather than shown from the start. */
export const guessed = (ch: string): boolean => /^[A-Z]$/.test(fold(ch));

/** One puzzle being played. */
export interface Round {
  puzzle: Puzzle;
  /** Letters tried, A-Z, in order. */
  tried: string[];
  misses: number;
  clued: boolean;
}

export const newRound = (puzzle: Puzzle): Round => ({ puzzle, tried: [], misses: 0, clued: false });

/** The answer's letters to find, folded, each once. */
export function letters(answer: string): Set<string> {
  return new Set([...answer].filter(guessed).map(fold));
}

export const solved = (r: Round): boolean => [...letters(r.puzzle.answer)].every((l) => r.tried.includes(l));
export const lost = (r: Round): boolean => r.misses >= MISSES && !solved(r);
export const finished = (r: Round): boolean => solved(r) || lost(r);

/** Try a letter. A letter tried before, anything not A-Z, or a finished puzzle changes nothing. */
export function guessLetter(r: Round, letter: string): Round {
  const l = fold(letter);
  if (finished(r) || !/^[A-Z]$/.test(l) || r.tried.includes(l)) return r;
  const hit = letters(r.puzzle.answer).has(l);
  return { ...r, tried: [...r.tried, l], misses: r.misses + (hit ? 0 : 1) };
}

/** Show the clue (R12.4): the puzzle then scores half. Only while it's being played, and only if it has one. */
export function showClue(r: Round): Round {
  return r.puzzle.clue && !finished(r) && !r.clued ? { ...r, clued: true } : r;
}

/** What a puzzle scores (R12.5): 10 for each wrong letter not used, half after the clue; nothing unless solved. */
export function points(r: Round): number {
  return solved(r) ? worth(r) : 0;
}

/** What solving the puzzle now would score: 10 for each wrong letter left, half after the clue. */
export function worth(r: Round): number {
  const full = POINTS * (MISSES - r.misses);
  return r.clued ? Math.ceil(full / 2) : full;
}

/** Whether a tried letter is in the answer. */
export const hit = (r: Round, letter: string): boolean => letters(r.puzzle.answer).has(fold(letter));

/** Each character of the answer: shown (found, or never guessed) or still a block. */
export function shownAnswer(r: Round, reveal = false): { ch: string; shown: boolean }[] {
  return [...r.puzzle.answer].map((ch) => ({ ch, shown: reveal || !guessed(ch) || r.tried.includes(fold(ch)) }));
}

/** A puzzle's outcome, kept for the day's result. */
export interface Outcome {
  id: string;
  solved: boolean;
  points: number;
}

export interface Game {
  mode: Mode;
  puzzles: Puzzle[];
  at: number;
  round: Round | null;
  score: number;
  outcomes: Outcome[];
  over: boolean;
}

export function newGame(mode: Mode, puzzles: Puzzle[]): Game {
  const first = puzzles[0];
  return { mode, puzzles, at: 0, round: first ? newRound(first) : null, score: 0, outcomes: [], over: !first };
}

export const losses = (g: Game): number => g.outcomes.filter((o) => !o.solved).length;
export const solvedCount = (g: Game): number => g.outcomes.filter((o) => o.solved).length;

/** A round's move applied to the game; a puzzle just finished adds its outcome and score. */
function withRound(g: Game, round: Round): Game {
  if (g.over || !g.round || round === g.round) return g;
  if (!finished(round)) return { ...g, round };
  const won = points(round);
  return {
    ...g,
    round,
    score: g.score + won,
    outcomes: [...g.outcomes, { id: round.puzzle.id, solved: solved(round), points: won }],
  };
}

export const guess = (g: Game, letter: string): Game => (g.round ? withRound(g, guessLetter(g.round, letter)) : g);
export const clue = (g: Game): Game => (g.round ? withRound(g, showClue(g.round)) : g);

/** Whether the game ends after the puzzle just finished: today's after its last, practice at three lost. */
export function lastOne(g: Game): boolean {
  return g.mode === 'today' ? g.at + 1 >= g.puzzles.length : losses(g) >= LOSSES;
}

/** On to the next puzzle once this one is finished; practice brings `more`. Over at the end (`lastOne`). */
export function next(g: Game, more: Puzzle[] = []): Game {
  if (g.over || !g.round || !finished(g.round)) return g;
  const puzzles = [...g.puzzles, ...more];
  const following = puzzles[g.at + 1];
  if (lastOne(g) || !following) return { ...g, puzzles, over: true };
  return { ...g, puzzles, at: g.at + 1, round: newRound(following) };
}

/** The result to copy (R12.6): "rewind[teletext] No Signal 17/11/2026: 4/5, 210 points". */
export function resultLine(day: string, solvedN: number, of: number, score: number): string {
  return `rewind[teletext] No Signal ${ukDate(day)}: ${solvedN}/${of}, ${score} ${score === 1 ? 'point' : 'points'}`;
}

/** The next practice puzzle: the first in `pool` not seen lately and not in this game, or null. */
export function nextPractice(
  pool: readonly Puzzle[],
  seen: readonly string[],
  asked: readonly Puzzle[],
): Puzzle | null {
  const skip = new Set([...seen, ...asked.map((p) => p.id)]);
  return pool.find((p) => !skip.has(p.id)) ?? null;
}

export const KIND_NAMES = { show: 'TV SHOW', film: 'FILM', actor: 'ACTOR' } as const;
