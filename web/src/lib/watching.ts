// Who's watching: the TV sends a beat a minute while tuned in (src/tv/watching.ts) and POST /api/watching
// (functions/api/watching.ts) answers with how many are watching each channel of that preset. Shared by both, so
// the page and the function agree on what a beat is.

/** How often a tuned-in, visible TV says it's still watching (seconds). */
export const BEAT_EVERY = 60;
/** A viewer counts while their last beat is this recent (seconds): two beats' grace for a slow network. */
export const COUNTS_FOR = 150;

export interface Beat {
  /** A random id for this tab, kept for the session only: never anything about the viewer */
  viewer: string;
  /** The preset watched (preset_0…): channel numbers mean different channels in each */
  preset: string;
  /** 1 to 5 */
  channel: number;
}

/** {channel: viewers} for the preset beaten, the sender included. */
export type Counts = Record<string, number>;

const VIEWER = /^[a-z0-9-]{8,64}$/;
const PRESET = /^preset_\d{1,2}$/;

/** A beat as sent, checked; or why it's refused. */
export function parseBeat(raw: unknown): Beat | string {
  if (typeof raw !== 'object' || raw === null || Array.isArray(raw)) return 'not an object';
  const r = raw as Record<string, unknown>;
  if (Object.keys(r).some((k) => !['viewer', 'preset', 'channel'].includes(k))) return 'unexpected field';
  if (typeof r.viewer !== 'string' || !VIEWER.test(r.viewer)) return 'bad viewer';
  if (typeof r.preset !== 'string' || !PRESET.test(r.preset)) return 'bad preset';
  if (typeof r.channel !== 'number' || !Number.isInteger(r.channel) || r.channel < 1 || r.channel > 5)
    return 'bad channel';
  return { viewer: r.viewer, preset: r.preset, channel: r.channel };
}

/** The counts in an answer, or null if it isn't one (a dev server without the function, an error page). */
export function parseCounts(raw: unknown): Counts | null {
  if (typeof raw !== 'object' || raw === null) return null;
  const counts = (raw as { counts?: unknown }).counts;
  if (typeof counts !== 'object' || counts === null || Array.isArray(counts)) return null;
  const out: Counts = {};
  for (const [k, v] of Object.entries(counts)) if (typeof v === 'number' && v >= 0) out[k] = Math.floor(v);
  return out;
}

/** What P301's bar says, teletext style; empty when it isn't known. */
export function watchingLabel(n: number | undefined): string {
  if (!n) return '';
  return n === 1 ? 'JUST YOU' : `${n.toLocaleString('en-GB')} WATCHING`;
}
