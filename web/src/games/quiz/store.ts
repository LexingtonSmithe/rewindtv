// What Quickfire keeps in this browser (teletext-games R3.3, R4.2, R4.3): today's go, the practice questions asked
// lately, and the best practice score. Nothing is sent anywhere; without storage the game still plays, just
// unremembered.
import { type Store, browserStore } from '../../lib/storage';

export const TODAY_KEY = 'quiz:today';
export const SEEN_KEY = 'quiz:seen';
export const BEST_KEY = 'quiz:best';
/** Practice questions asked lately, not asked again until this many more have gone by (R4.2). */
export const SEEN_KEPT = 200;

/** A day's go, saved after every answer: a game left halfway counts as played (design 6.2). */
export interface TodayGo {
  day: string;
  score: number;
  lives: number;
  right: number;
  picks: number[];
}

export function read(store: Store | null, key: string): unknown {
  try {
    return JSON.parse(store?.getItem(key) ?? 'null');
  } catch {
    return null;
  }
}

export function write(store: Store | null, key: string, value: unknown): void {
  try {
    store?.setItem(key, JSON.stringify(value));
  } catch {
    /* not remembered, that's all */
  }
}

/** The go saved for `day`, or null (none, or another day's). */
export function loadToday(day: string, store: Store | null = browserStore()): TodayGo | null {
  const g = read(store, TODAY_KEY) as Partial<TodayGo> | null;
  if (!g || g.day !== day || typeof g.score !== 'number' || typeof g.lives !== 'number' || !Array.isArray(g.picks))
    return null;
  return {
    day,
    score: g.score,
    lives: g.lives,
    right: typeof g.right === 'number' ? g.right : 0,
    picks: g.picks.filter((p) => typeof p === 'number'),
  };
}

export function saveToday(go: TodayGo, store: Store | null = browserStore()): void {
  write(store, TODAY_KEY, go);
}

export function loadSeen(store: Store | null = browserStore()): string[] {
  const s = read(store, SEEN_KEY);
  return Array.isArray(s) ? s.filter((x): x is string => typeof x === 'string').slice(-SEEN_KEPT) : [];
}

/** `id` added to the practice questions seen, the oldest dropped past SEEN_KEPT. */
export function addSeen(id: string, store: Store | null = browserStore()): string[] {
  const seen = [...loadSeen(store).filter((x) => x !== id), id].slice(-SEEN_KEPT);
  write(store, SEEN_KEY, seen);
  return seen;
}

export function loadBest(store: Store | null = browserStore()): number {
  const b = read(store, BEST_KEY);
  return typeof b === 'number' && b > 0 ? b : 0;
}

/** Keeps `score` if it beats the best. Returns the best. */
export function saveBest(score: number, store: Store | null = browserStore()): number {
  const best = Math.max(loadBest(store), score);
  if (best === score && score > 0) write(store, BEST_KEY, best);
  return best;
}
