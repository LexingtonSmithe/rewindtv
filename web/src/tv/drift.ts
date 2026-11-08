// Keeping in step with the clock without making a slow connection worse. A seek on archive.org takes seconds and
// throws away what was downloaded, and playing faster eats the buffer: so either is only done when it will help.

/** Behind by more than this: play a little faster, if there's video in hand to do it with. */
export const NEAR_ENOUGH = 0.75;
/** Pitch-corrected, so it sounds like a slightly brisk tape rather than chipmunks. */
export const CATCH_UP_RATE = 1.25;
/** Seconds downloaded ahead before playing faster: less, and speeding up just brings on the next stall. */
export const CATCH_UP_IF_BUFFERED = 20;
/** Behind by more than this: jump to where the clock is if it's downloaded already, else seek for it. */
export const JUMP_IF_BEHIND = 5;
export const SEEK_IF_BEHIND = 30;
/** A struggling connection runs late rather than seeking (which starts the download again), up to this far. */
export const MAX_LAG = 300;
/** Stalls within this window, this many times, mark a struggling connection. */
export const STALL_WINDOW = 5 * 60_000;
export const STALLS_TO_STRUGGLE = 2;

/** The part of a `TimeRanges` that's needed (so tests can pass plain objects). */
export interface Ranges {
  readonly length: number;
  start(i: number): number;
  end(i: number): number;
}

/** Seconds downloaded and ready beyond time t (0 if t isn't in a downloaded range). */
export function bufferedAhead(r: Ranges, t: number): number {
  for (let i = 0; i < r.length; i++) if (r.start(i) <= t && t <= r.end(i)) return r.end(i) - t;
  return 0;
}

export type Fix = 'jump' | 'seek' | 'fast' | 'normal';

/**
 * The gentlest fix for being behind the clock (drift < 0; being ahead is held for separately). `toTarget` is how
 * much is downloaded beyond where the clock is, `ahead` how much beyond the picture.
 */
export function fixFor(drift: number, ahead: number, toTarget: number, canSeek: boolean, struggling: boolean): Fix {
  // Where the clock is has downloaded already (with a little to play on): jumping there is instant and costs nothing.
  if (drift < -JUMP_IF_BEHIND && toTarget > 2) return 'jump';
  if (canSeek && drift < -(struggling ? MAX_LAG : SEEK_IF_BEHIND)) return 'seek';
  if (drift < -NEAR_ENOUGH && ahead >= CATCH_UP_IF_BUFFERED) return 'fast';
  return 'normal';
}

/** Whether recent stalls (times in ms) mark a connection that can't keep up. */
export function isStruggling(stalls: readonly number[], now: number): boolean {
  return stalls.filter((t) => now - t < STALL_WINDOW).length >= STALLS_TO_STRUGGLE;
}
