/**
 * Viewer reports: the fixed list of problems a viewer can report about what's on, and the checks a report must
 * pass. Shared by the TV page (src/tv/report.ts) and the Pages Function that stores them (functions/api/report.ts);
 * tools/rewind/reports.py pulls them and acts on each kind.
 */

export const REASONS = [
  { key: 'broken', label: 'Broken' },
  { key: 'not_as_listed', label: 'Not as listed' },
  { key: 'poor_quality', label: 'Poor Quality' },
  { key: 'nsfw', label: 'NSFW' },
  { key: 'freezing', label: 'Freezing' },
  { key: 'too_loud', label: 'Too Loud' },
] as const;

export type Reason = (typeof REASONS)[number]['key'];

/** What the page sends. The server adds when it arrived (report_timestamp) and who sent it (a salted hash). */
export interface ReportBody {
  /** archive.org identifier */
  id: string;
  /** the video file within the upload */
  file: string;
  /** the profile watched (classic, alex…): channel numbers mean different channels in each */
  profile: string;
  channel: number;
  report: Reason;
  /** seconds into the video file when it was reported */
  video_timestamp: number;
}

const ID = /^[A-Za-z0-9._-]{1,128}$/;
const PROFILE = /^[a-z0-9-]{1,32}$/;
// A file path within an upload: printable, no way out of the upload's folder
// eslint-disable-next-line no-control-regex
const BAD_FILE = /[\u0000-\u001f\u007f\\]|(^|\/)\.\.(\/|$)/;
const LONGEST_VIDEO = 12 * 3600;

export const isReason = (v: unknown): v is Reason => REASONS.some((r) => r.key === v);

/** A report as sent, checked field by field; anything else is turned away with why. */
export function parseReport(v: unknown): ReportBody | string {
  if (typeof v !== 'object' || v === null || Array.isArray(v)) return 'not a report';
  const r = v as Record<string, unknown>;
  const allowed = new Set(['id', 'file', 'profile', 'channel', 'report', 'video_timestamp', 'token']);
  if (Object.keys(r).some((k) => !allowed.has(k))) return 'unexpected field';
  if (typeof r.id !== 'string' || !ID.test(r.id)) return 'bad id';
  if (typeof r.file !== 'string' || !r.file || r.file.length > 300 || BAD_FILE.test(r.file)) return 'bad file';
  if (typeof r.profile !== 'string' || !PROFILE.test(r.profile)) return 'bad profile';
  if (typeof r.channel !== 'number' || !Number.isInteger(r.channel) || r.channel < 1 || r.channel > 5)
    return 'bad channel';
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
