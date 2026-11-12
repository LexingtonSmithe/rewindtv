/**
 * Viewer reports: the fixed list of problems a viewer can report about what's on, and the checks a report must
 * pass. Shared by the TV page (src/tv/report.ts) and the Pages Function that stores them (functions/api/report.ts);
 * tools/rewind/reports.py pulls them and acts on each kind.
 */

/**
 * What can be reported: a reason, then what exactly. Sent and stored as "reason:detail" ("broken:freezes"), so the
 * reports table needs no new column.
 */
export const REASONS = [
  {
    key: 'broken',
    label: 'Broken',
    details: [
      { key: 'no_video', label: 'No video' },
      { key: 'no_sound', label: 'No sound' },
      { key: 'freezes', label: 'Freezes' },
      { key: 'never_loads', label: 'Never loads' },
      { key: 'errors', label: 'Errors' },
    ],
  },
  {
    key: 'incorrect_data',
    label: 'Incorrect data',
    details: [
      { key: 'title', label: 'Title' },
      { key: 'description', label: 'Description' },
      { key: 'tags', label: 'Tags' },
      { key: 'rating', label: 'Rating' },
    ],
  },
  {
    key: 'quality',
    label: 'Quality',
    details: [
      { key: 'sound', label: 'Sound' },
      { key: 'image', label: 'Image' },
      { key: 'data', label: 'Data' },
    ],
  },
  {
    key: 'nsfw',
    label: 'NSFW',
    details: [
      { key: 'nudity', label: 'Nudity' },
      { key: 'swearing', label: 'Swearing' },
      { key: 'gore', label: 'Gore' },
      { key: 'horror', label: 'Horror' },
    ],
  },
  {
    key: 'site',
    label: 'Site',
    details: [
      { key: 'player', label: 'Player' },
      { key: 'controls', label: 'Controls' },
      { key: 'navigation', label: 'Navigation' },
      { key: 'profiles', label: 'Profiles' },
    ],
  },
] as const;

type ReasonDef = (typeof REASONS)[number];
type DetailOf<R extends ReasonDef> = R['details'][number]['key'];
/** A report as stored: "broken:freezes", "nsfw:gore"… */
export type Reason = { [R in ReasonDef as R['key']]: `${R['key']}:${DetailOf<R>}` }[ReasonDef['key']];

/** The list as "reason:detail" keys, for checking what's sent. */
export const REPORT_KEYS: readonly string[] = REASONS.flatMap((r) => r.details.map((d) => `${r.key}:${d.key}`));

/** "Broken: Freezes", for a report key */
export function reportLabel(key: string): string {
  const [reason, detail] = key.split(':');
  const r = REASONS.find((x) => x.key === reason);
  const d = r?.details.find((x) => x.key === detail);
  return r && d ? `${r.label}: ${d.label}` : key;
}

/** What the page sends. The server adds when it arrived (report_timestamp) and who sent it (a salted hash). */
export interface ReportBody {
  /** archive.org identifier */
  id: string;
  /** the video file within the upload */
  file: string;
  /** the profile watched (preset_0…preset_5): channel numbers mean different channels in each; `vhs` for the VCR */
  profile: string;
  /** 1 to 5 within the profile, or 0 for the VCR (rewind-video R7) */
  channel: number;
  report: Reason;
  /** seconds into the video file when it was reported */
  video_timestamp: number;
}

/** A report from Rewind Video's VCR: no profile and no channel, so these stand in (rewind-video R7). */
export const VHS_PROFILE = 'vhs';
export const VHS_CHANNEL = 0;

const ID = /^[A-Za-z0-9._-]{1,128}$/;
// A profile id as lib/profile.ts names them: preset_0…preset_5 (and the legacy "classic" in old reports)
const PROFILE = /^[a-z0-9_-]{1,32}$/;
// A file path within an upload: printable, no way out of the upload's folder
// eslint-disable-next-line no-control-regex
const BAD_FILE = /[\u0000-\u001f\u007f\\]|(^|\/)\.\.(\/|$)/;
const LONGEST_VIDEO = 12 * 3600;

export const isReason = (v: unknown): v is Reason => typeof v === 'string' && REPORT_KEYS.includes(v);

/** A report as sent, checked field by field; anything else is turned away with why. */
export function parseReport(v: unknown): ReportBody | string {
  if (typeof v !== 'object' || v === null || Array.isArray(v)) return 'not a report';
  const r = v as Record<string, unknown>;
  const allowed = new Set(['id', 'file', 'profile', 'channel', 'report', 'video_timestamp', 'token']);
  if (Object.keys(r).some((k) => !allowed.has(k))) return 'unexpected field';
  if (typeof r.id !== 'string' || !ID.test(r.id)) return 'bad id';
  if (typeof r.file !== 'string' || !r.file || r.file.length > 300 || BAD_FILE.test(r.file)) return 'bad file';
  if (typeof r.profile !== 'string' || !PROFILE.test(r.profile)) return 'bad profile';
  if (typeof r.channel !== 'number' || !Number.isInteger(r.channel) || r.channel < 0 || r.channel > 5)
    return 'bad channel';
  // The VCR's stand-ins go together: channel 0 only from the VCR, and the VCR only as channel 0
  if ((r.channel === VHS_CHANNEL) !== (r.profile === VHS_PROFILE)) return 'bad channel';
  if (!isReason(r.report)) return 'bad report';
  const at = r.video_timestamp;
  if (typeof at !== 'number' || !Number.isFinite(at) || at < 0 || at > LONGEST_VIDEO) return 'bad video_timestamp';
  return {
    id: r.id,
    file: r.file,
    profile: r.profile,
    channel: r.channel,
    report: r.report,
    video_timestamp: Math.round(at * 10) / 10,
  };
}

// ---------- one report per video per session ----------
// Kept for the browser tab (sessionStorage): reloading doesn't let the same viewer report a video again.

const KEY = 'reported';

/** The key a video is reported under: the upload and the file in it. */
export const videoKey = (v: { id: string; file: string }) => `${v.id}/${v.file}`;

function reported(): string[] {
  try {
    const list: unknown = JSON.parse(sessionStorage.getItem(KEY) ?? '[]');
    return Array.isArray(list) ? list.filter((k): k is string => typeof k === 'string') : [];
  } catch {
    return [];
  }
}

export function hasReported(v: { id: string; file: string }): boolean {
  return reported().includes(videoKey(v));
}

export function markReported(v: { id: string; file: string }): void {
  const list = reported();
  if (list.includes(videoKey(v))) return;
  try {
    sessionStorage.setItem(KEY, JSON.stringify([...list, videoKey(v)].slice(-500)));
  } catch {
    /* storage blocked: the server still turns away a second report of it */
  }
}
