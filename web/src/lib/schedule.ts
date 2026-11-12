// Every viewer works out the same "now playing" from the clock: a channel's schedule loops from EPOCH,
// so the slot on air is (now - EPOCH) mod the loop's length. No server needed.

import type { PanelInfo } from './panel';
import { dataUrl } from './profile';

export const EPOCH = Date.UTC(2026, 0, 1);
export const CHANNELS = [1, 2, 3, 4, 5] as const;
export type ChannelNumber = (typeof CHANNELS)[number];

export function isChannel(n: number): n is ChannelNumber {
  return (CHANNELS as readonly number[]).includes(n);
}

/** Seconds since EPOCH. */
export function nowSec(): number {
  return (Date.now() - EPOCH) / 1000;
}

export interface Chapter {
  at: number;
  title: string;
  episode?: string;
  summary?: string;
  link?: string;
  source?: string;
  approx?: boolean;
  /** What P301 shows for this programme (the enrichment-display spike; see lib/panel.ts). */
  info?: PanelInfo;
}

/** A programme, film part, ad break or closedown as listed once in a schedule file. */
export interface Media {
  id: string;
  file: string;
  /** The programme's name, or null when identity lives on the chapter (chapters[0].title / .info). */
  title: string | null;
  description?: string;
  timing?: string;
  chapters?: Chapter[];
  date?: string | null;
  region?: string | null;
  break?: boolean;
  closedown?: boolean;
  /** Measured loudness, for levelling the volume. */
  lufs?: number;
}

/** One slot in the running order: what plays, for how long, and from where in the file. */
export interface Slot extends Media {
  duration: number;
  start?: number;
  key: string;
}

/** The file tools/catalogue.py writes: each programme once ("media"), then the running order as [media, length, start]. */
export interface ScheduleFile {
  channel: string;
  number: number;
  loudness_target?: number | null;
  version?: number;
  media?: Media[];
  slots?: [number, number, number?][];
  items?: (Media & { duration: number; start?: number })[];
}

/** Where the clock is in a schedule: which slot, and when it started (seconds since EPOCH). */
export interface At {
  index: number;
  slot: Slot;
  startsAt: number;
  schedule: Schedule;
}

export class Schedule {
  readonly starts: Float64Array;
  readonly total: number;

  constructor(
    readonly number: number,
    readonly name: string,
    readonly slots: Slot[],
    readonly loudnessTarget: number | null = null,
  ) {
    if (!slots.length) throw new Error('A schedule needs at least one slot');
    this.starts = new Float64Array(slots.length);
    let t = 0;
    slots.forEach((s, i) => {
      this.starts[i] = t;
      t += s.duration;
    });
    this.total = t;
  }

  static fromFile(file: ScheduleFile): Schedule {
    const raw =
      file.version === 2 && file.media && file.slots
        ? file.slots.map(([m, duration, start]) => ({ ...file.media![m]!, duration, ...(start ? { start } : {}) }))
        : (file.items ?? []);
    const slots = raw.map((it, i) => ({ ...it, key: `${file.number}/${i}:${it.id}/${it.file}` }));
    return new Schedule(file.number, file.channel, slots, file.loudness_target ?? null);
  }

  /** A day of test card, for a channel whose schedule is missing. */
  static offAir(n: number): Schedule {
    return new Schedule(n, `Channel ${n}`, [
      {
        id: 'closedown',
        file: '',
        title: 'No signal',
        closedown: true,
        duration: 86400,
        chapters: [],
        description: 'Nothing is showing on this channel yet.',
        key: `${n}/off`,
      },
    ]);
  }

  /** The slot on air at time t. Loops run for months, so this is a binary search over the slots' start times. */
  locate(t: number): At {
    const pos = ((t % this.total) + this.total) % this.total;
    let lo = 0;
    let hi = this.slots.length - 1;
    while (lo < hi) {
      const mid = (lo + hi + 1) >> 1;
      if (this.starts[mid]! <= pos) lo = mid;
      else hi = mid - 1;
    }
    return { index: lo, slot: this.slots[lo]!, startsAt: t - pos + this.starts[lo]!, schedule: this };
  }

  /** The slot after (or before) one, wrapping round the loop. */
  step(at: At, by: 1 | -1): At {
    const index = (at.index + by + this.slots.length) % this.slots.length;
    const slot = this.slots[index]!;
    return {
      index,
      slot,
      startsAt: by === 1 ? at.startsAt + at.slot.duration : at.startsAt - slot.duration,
      schedule: this,
    };
  }
}

export function isFilmPart(s: Media): boolean {
  return (s.title ?? '').startsWith('Film: ');
}

/** archive.org's address for a slot's video file. */
export function sourceUrl(s: Pick<Media, 'id' | 'file'>): string {
  return `https://archive.org/download/${s.id}/${s.file.split('/').map(encodeURIComponent).join('/')}`;
}

const loaded = new Map<number, Promise<Schedule>>();

/** A channel's schedule in the current profile, fetched once; a missing one comes back as a day of test card. */
export function loadSchedule(n: number): Promise<Schedule> {
  let p = loaded.get(n);
  if (!p) {
    p = fetch(dataUrl(`schedule_${n}.json`))
      .then((r) => (r.ok ? (r.json() as Promise<ScheduleFile>) : Promise.reject(new Error(String(r.status)))))
      .then(Schedule.fromFile)
      .catch(() => Schedule.offAir(n));
    loaded.set(n, p);
  }
  return p;
}

/**
 * When each thing next goes out on a channel, from `from` (seconds since EPOCH) round one whole loop. Keyed the way
 * listings.json keys its entries: a film by its slot title, a programme by its name (its episodes' first chapter),
 * and a tape or reel by its archive.org id.
 */
export function nextAirings(schedule: Schedule, from: number): Map<string, number> {
  const out = new Map<string, number>();
  const note = (key: string | undefined, t: number) => {
    if (key && !out.has(key)) out.set(key, t);
  };
  let at = schedule.locate(from);
  for (let n = 0; n < schedule.slots.length; n++, at = schedule.step(at, 1)) {
    const s = at.slot;
    if (s.closedown) continue;
    const t = Math.max(at.startsAt, from);
    if (isFilmPart(s)) note(s.title ?? undefined, t);
    else {
      note(s.id, t);
      note(s.chapters?.[0]?.title, t);
    }
  }
  return out;
}
