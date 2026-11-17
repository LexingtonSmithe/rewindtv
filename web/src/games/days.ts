// The games' UK days (teletext-games design 3, 11.3): each day `quiz` writes carries `starts` and `ends`, the UTC
// instants of 00:00 UK time, so the page never works out time zones. Shared by Quickfire and No Signal.

/** A planned day: `starts` and `ends` are ISO instants. */
export interface Dated {
  day: string;
  starts: string;
  ends: string;
}

/** The day whose [starts, ends) holds `now` (milliseconds). */
export function dayAt<D extends Dated>(days: readonly D[], now: number): D | null {
  return days.find((d) => Date.parse(d.starts) <= now && now < Date.parse(d.ends)) ?? null;
}

/** "17/11/2026" from "2026-11-17". */
export const ukDate = (day: string): string => day.split('-').reverse().join('/');
