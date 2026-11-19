// Who's watching: while the TV is tuned in and its tab in view, a beat a minute to POST /api/watching, which answers
// with how many are watching each channel of this preset; P301's bar shows the number for this channel. A channel
// change beats once the viewer has settled (zapping past a channel doesn't count). A hidden tab stops beating, so
// it drops out of the count in a couple of minutes. If the function isn't there (the dev server, an outage), the bar
// shows nothing.
import { BEAT_EVERY, type Beat, type Counts, parseCounts } from '../lib/watching';

/** Seconds on a channel before it counts as watched */
export const SETTLE = 3;

export interface WatchingDeps {
  send: (beat: Beat) => Promise<Counts | null>;
  setTimer: (fn: () => void, ms: number) => unknown;
  clearTimer: (handle: unknown) => void;
  viewer: string;
  preset: string;
}

export class Watching {
  /** Told the count for the channel watched (undefined: not known) */
  onCount: (n: number | undefined) => void = () => {};
  private channel = 0;
  private on = false;
  private visible = true;
  private timer: unknown = null;
  private counts: Counts | null = null;
  private sent = 0;

  constructor(private readonly deps: WatchingDeps) {}

  /** Tuned in (or not) */
  setOn(on: boolean): void {
    this.on = on;
    this.reschedule(SETTLE);
  }

  setChannel(n: number): void {
    if (n === this.channel) return;
    this.channel = n;
    this.onCount(this.counts?.[String(n)]); // last known, until the next answer
    this.reschedule(SETTLE);
  }

  setVisible(visible: boolean): void {
    if (visible === this.visible) return;
    this.visible = visible;
    this.reschedule(visible ? 0 : null);
  }

  /** Beat `inSeconds` from now (null: stop) */
  private reschedule(inSeconds: number | null): void {
    if (this.timer !== null) this.deps.clearTimer(this.timer);
    this.timer = null;
    if (inSeconds === null || !this.on || !this.visible || !this.channel) return;
    this.timer = this.deps.setTimer(() => void this.beat(), inSeconds * 1000);
  }

  private async beat(): Promise<void> {
    this.timer = null;
    const seq = ++this.sent;
    const channel = this.channel;
    this.reschedule(BEAT_EVERY);
    const counts = await this.deps.send({ viewer: this.deps.viewer, preset: this.deps.preset, channel });
    if (seq !== this.sent) return; // a later beat has gone since
    this.counts = counts;
    this.onCount(counts?.[String(this.channel)]);
  }
}

/** This tab's random id, kept for the session (a reload is the same viewer, a new tab another). */
export function tabViewer(): string {
  const make = () => crypto.randomUUID();
  try {
    const kept = sessionStorage.getItem('rewind.viewer');
    if (kept) return kept;
    const id = make();
    sessionStorage.setItem('rewind.viewer', id);
    return id;
  } catch {
    return make();
  }
}

export async function postBeat(beat: Beat): Promise<Counts | null> {
  try {
    const r = await fetch('/api/watching', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(beat),
    });
    if (!r.ok) return null;
    return parseCounts(await r.json());
  } catch {
    return null;
  }
}
