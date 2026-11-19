// What No Signal keeps in this browser (teletext-games R12.6, R12.7): today's go, the practice puzzles played lately,
// and the best practice score. Nothing is sent anywhere; without storage the game still plays, just unremembered.
import { type Store, browserStore } from '../../lib/storage';
import { read, write } from '../quiz/store';
import type { Outcome } from './game';

export const TODAY_KEY = 'hangman:today';
export const SEEN_KEY = 'hangman:seen';
export const BEST_KEY = 'hangman:best';
export const SEEN_KEPT = 200;

/** A day's go, saved after every guess: a game left halfway counts as played (as Quickfire's). */
export interface TodayGo {
  day: string;
  score: number;
  outcomes: Outcome[];
}

export function loadToday(day: string, store: Store | null = browserStore()): TodayGo | null {
  const g = read(store, TODAY_KEY) as Partial<TodayGo> | null;
  if (!g || g.day !== day || typeof g.score !== 'number' || !Array.isArray(g.outcomes)) return null;
  const outcomes = g.outcomes.filter(
    (o): o is Outcome =>
      !!o && typeof o.id === 'string' && typeof o.solved === 'boolean' && typeof o.points === 'number',
  );
  return { day, score: g.score, outcomes };
}

export function saveToday(go: TodayGo, store: Store | null = browserStore()): void {
  write(store, TODAY_KEY, go);
}

export function loadSeen(store: Store | null = browserStore()): string[] {
  const s = read(store, SEEN_KEY);
  return Array.isArray(s) ? s.filter((x): x is string => typeof x === 'string').slice(-SEEN_KEPT) : [];
}

export function addSeen(id: string, store: Store | null = browserStore()): string[] {
  const seen = [...loadSeen(store).filter((x) => x !== id), id].slice(-SEEN_KEPT);
  write(store, SEEN_KEY, seen);
  return seen;
}

export function loadBest(store: Store | null = browserStore()): number {
  const b = read(store, BEST_KEY);
  return typeof b === 'number' && b > 0 ? b : 0;
}

export function saveBest(score: number, store: Store | null = browserStore()): number {
  const best = Math.max(loadBest(store), score);
  if (best === score && score > 0) write(store, BEST_KEY, best);
  return best;
}
