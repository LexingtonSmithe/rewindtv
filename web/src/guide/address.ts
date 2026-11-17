// The full guide's view in its address (owner, 17 Nov 2026): the day on show and the programme picked, so a link
// can point at Friday's line-up or one programme. `ch` is the channel (the one listed at phone width, or the picked
// programme's), `day` a local date (left out for today), `at` the picked programme's start (seconds after EPOCH).
// Anything that isn't one of these is ignored.

export interface GuideView {
  ch: number | null;
  day: string | null;
  at: number | null;
}

const DAY = /^\d{4}-\d{2}-\d{2}$/;

/** A local midnight (ms) as the address writes a day: "2026-11-20". */
export function dayKey(start: number): string {
  const d = new Date(start);
  const pad = (n: number) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

/** The view as a query string (no "?"): "" when there's nothing to say. */
export function toGuideQuery(v: GuideView): string {
  const q = new URLSearchParams();
  if (v.ch !== null) q.set('ch', String(v.ch));
  if (v.day) q.set('day', v.day);
  if (v.at !== null) q.set('at', String(Math.round(v.at)));
  return q.toString();
}

/** What an address asks for, each part kept only when it reads as one (`channels`: the guide's channel numbers). */
export function fromGuideQuery(search: string, channels: readonly number[]): GuideView {
  const q = new URLSearchParams(search);
  const ch = Number(q.get('ch'));
  const day = q.get('day');
  const at = q.get('at');
  return {
    ch: channels.includes(ch) ? ch : null,
    day: day && DAY.test(day) ? day : null,
    at: at !== null && /^\d+$/.test(at) ? Number(at) : null,
  };
}
