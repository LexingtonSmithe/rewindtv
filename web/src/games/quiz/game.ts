// Quickfire's rules (teletext-games R2-R4, design 6.2): a game as plain data, moved on by pure functions, so the page
// only draws it. No DOM, no storage, no clock.

/** A question as `quiz` writes it (R7.3). */
export interface Question {
  id: string;
  source: 'trivia' | 'catalogue';
  text: string;
  answers: string[];
  /** Where the right answer is in `answers`, 0-3. */
  right: number;
  hint?: string;
  explanation?: string;
  /** A catalogue question's title page. */
  link?: string;
}

/** One UK day's quiz: `starts` and `ends` are the UTC instants of 00:00 UK time, so the page needs no time zones. */
export interface Day {
  day: string;
  starts: string;
  ends: string;
  questions: Question[];
}

export type Mode = 'today' | 'practice';

export const LIVES = 3;
export const POINTS = 10;

export interface Game {
  mode: Mode;
  questions: Question[];
  /** The question being asked. */
  at: number;
  lives: number;
  score: number;
  /** Right answers in a row. */
  run: number;
  /** Right answers in all. */
  right: number;
  revealed: boolean;
  /** The answer picked for the question at `at`, while it's shown; null while it's being asked. */
  picked: number | null;
  /** Each question's pick, in order (for the day's result). */
  picks: number[];
  over: boolean;
}

export function newGame(mode: Mode, questions: Question[]): Game {
  return {
    mode,
    questions,
    at: 0,
    lives: LIVES,
    score: 0,
    run: 0,
    right: 0,
    revealed: false,
    picked: null,
    picks: [],
    over: questions.length === 0,
  };
}

export const current = (g: Game): Question | undefined => g.questions[g.at];

/** What a right answer to the question now would score: 10 × (the run + 1), half after a reveal (R2.3, R2.4). */
export function worth(g: Game): number {
  const full = POINTS * (g.run + 1);
  return g.revealed ? Math.ceil(full / 2) : full;
}

/** Answer the question now with `pick` (0-3). Ignored once answered, or when the game is over. */
export function answer(g: Game, pick: number): Game {
  const q = current(g);
  if (g.over || g.picked !== null || !q || pick < 0 || pick >= q.answers.length) return g;
  const ok = pick === q.right;
  return {
    ...g,
    picked: pick,
    picks: [...g.picks, pick],
    score: ok ? g.score + worth(g) : g.score,
    run: ok ? g.run + 1 : 0,
    right: ok ? g.right + 1 : g.right,
    lives: ok ? g.lives : g.lives - 1,
  };
}

/** Show the hint (R2.4): only while asking a question that has one. */
export function reveal(g: Game): Game {
  const q = current(g);
  if (g.over || g.picked !== null || g.revealed || !q?.hint) return g;
  return { ...g, revealed: true };
}

/**
 * On from an answered question: the game is over with no lives left, or at the end of the questions (today's ten;
 * practice adds questions as it goes, `more`).
 */
export function next(g: Game, more: Question[] = []): Game {
  if (g.over || g.picked === null) return g;
  const questions = [...g.questions, ...more];
  const over = g.lives <= 0 || g.at + 1 >= questions.length;
  return { ...g, questions, at: over ? g.at : g.at + 1, picked: null, revealed: false, over };
}

/** The day whose [starts, ends) holds `now` (milliseconds). */
export function dayAt(days: readonly Day[], now: number): Day | null {
  return days.find((d) => Date.parse(d.starts) <= now && now < Date.parse(d.ends)) ?? null;
}

/** "17/11/2026" from "2026-11-17". */
export const ukDate = (day: string): string => day.split('-').reverse().join('/');

/** The result to copy (R3.6): "Rewind TV quiz 17/11/2026: 7/10, 3 lives left". */
export function resultLine(day: string, right: number, of: number, lives: number): string {
  const left = lives <= 0 ? 'out of lives' : `${lives} ${lives === 1 ? 'life' : 'lives'} left`;
  return `Rewind TV quiz ${ukDate(day)}: ${right}/${of}, ${left}`;
}

/**
 * The next practice question (R4.1, R4.2): the first in `pool` not among the `seen` ids, or null when all are.
 */
export function nextPractice(
  pool: readonly Question[],
  seen: readonly string[],
  asked: readonly Question[],
): Question | null {
  const skip = new Set([...seen, ...asked.map((q) => q.id)]);
  return pool.find((q) => !skip.has(q.id)) ?? null;
}
