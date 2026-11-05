// The TV-follow rule (R3): while watching, move to a favourite that begins on another channel unless the current
// programme is itself a favourite; on profile change / startup, move to a favourite already on air. Kept pure here
// (no DOM, no player) so the decision is unit-tested on plain data; tv/main.ts maps the schedules onto it.

/** One channel's programme on air now, as the follow rule sees it. */
export interface Airing {
  channel: number;
  /** When it started (seconds since EPOCH). */
  start: number;
  /** Whether it is a favourite of the current preset. */
  fav: boolean;
}

/**
 * Which channel to move to while watching (R3.1), or null to stay. The viewer is on `channel`, and `onNow` lists
 * each channel's programme on air now with whether it's a favourite. A favourite "begins on another channel" when
 * its start falls in the window just passed (prevTick, now]. If the current programme is a favourite, never move.
 * Among favourites that just began on other channels, the lowest channel number wins.
 */
export function followWhileWatching(
  channel: number,
  onNow: readonly Airing[],
  now: number,
  prevTick: number,
): number | null {
  const current = onNow.find((a) => a.channel === channel);
  if (current?.fav) return null; // a favourite you're watching isn't interrupted
  const began = onNow
    .filter((a) => a.channel !== channel && a.fav && a.start > prevTick && a.start <= now)
    .sort((a, b) => a.channel - b.channel);
  return began[0]?.channel ?? null;
}

/**
 * Which channel to move to on profile change / startup (R3.2): a favourite already on air, lowest channel first,
 * or null if none is on now.
 */
export function favouriteOnAir(onNow: readonly Airing[]): number | null {
  const fav = onNow.filter((a) => a.fav).sort((a, b) => a.channel - b.channel);
  return fav[0]?.channel ?? null;
}
