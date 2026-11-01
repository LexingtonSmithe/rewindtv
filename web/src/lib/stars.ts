/**
 * Starred programmes: the TV changes to each one's channel as it starts. Stars last while moving between the site's
 * pages (they're kept for the browser tab) but a refresh clears them.
 */

export interface Star {
  channel: number;
  /** Seconds since EPOCH, as in the schedules. */
  start: number;
  end: number;
  title: string;
}

const KEY = 'stars';

const isReload = () => {
  try {
    const nav = performance.getEntriesByType('navigation')[0] as PerformanceNavigationTiming | undefined;
    return nav?.type === 'reload';
  } catch {
    return false;
  }
};

function read(): Star[] {
  try {
    return JSON.parse(sessionStorage.getItem(KEY) ?? '[]') as Star[];
  } catch {
    return [];
  }
}

function write(stars: Star[]): void {
  try {
    sessionStorage.setItem(KEY, JSON.stringify(stars));
  } catch {
    /* not kept beyond this page, that's all */
  }
}

// A refresh starts afresh (storage can be missing or blocked, so every access is guarded)
let stars: Star[] = isReload() ? [] : read();
write(stars);
try {
  if (!stars.length) sessionStorage.removeItem('followedStar');
} catch {
  /* fine */
}

/** The star for a programme in a guide. */
export const starFor = (channel: number, b: { start: number; end: number; title: string }): Star => ({
  channel,
  start: b.start,
  end: b.end,
  title: b.title,
});

export const keyOf = (s: { channel: number; start: number }) => `${s.channel}:${s.start}`;

/** Called after any star is added or removed, so every guide on the page can redraw. */
const listeners: (() => void)[] = [];
export function onStarsChange(fn: () => void): void {
  listeners.push(fn);
}

export function isStarred(channel: number, start: number): boolean {
  return stars.some((s) => s.channel === channel && s.start === start);
}

export function toggleStar(star: Star): boolean {
  const on = !isStarred(star.channel, star.start);
  stars = on ? [...stars, star] : stars.filter((s) => keyOf(s) !== keyOf(star));
  write(stars);
  listeners.forEach((fn) => fn());
  return on;
}

/** Forget stars that have finished. */
export function pruneStars(now: number): void {
  const left = stars.filter((s) => s.end > now);
  if (left.length === stars.length) return;
  stars = left;
  write(stars);
  listeners.forEach((fn) => fn());
}

/**
 * The star the TV last changed channel for, kept with the stars so that going to another page and back doesn't
 * change channel again after the viewer has moved away from it.
 */
export const followed = {
  get(): string | null {
    try {
      return sessionStorage.getItem('followedStar');
    } catch {
      return null;
    }
  },
  set(key: string | null): void {
    try {
      if (key === null) sessionStorage.removeItem('followedStar');
      else sessionStorage.setItem('followedStar', key);
    } catch {
      /* fine */
    }
  },
};

export function allStars(): readonly Star[] {
  return stars;
}

/**
 * The star to be watching now: of those on air, the one that started first. So when stars overlap, the TV stays
 * with the earlier one until it ends, then moves to the later one if that's still on.
 */
export function starOnNow(list: readonly Star[], now: number): Star | null {
  let best: Star | null = null;
  for (const s of list)
    if (
      s.start <= now &&
      now < s.end &&
      (!best || s.start < best.start || (s.start === best.start && s.channel < best.channel))
    )
      best = s;
  return best;
}
