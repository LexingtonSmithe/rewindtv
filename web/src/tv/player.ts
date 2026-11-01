import { fmtTime } from '../lib/format';
import { type At, type Schedule, type Slot, nowSec, sourceUrl } from '../lib/schedule';
import { byId } from '../lib/dom';
import type { Screen } from './screen';

const LOAD_TIMEOUT = 30_000; // archive.org can take 20s to start a big file mid-way
const MIN_SNOW = 700;
const RETRY_AFTER = 120_000; // archive.org has the odd bad minute: a failed file is tried again after this
const CUE_AHEAD = 15;

/**
 * Plays a channel's schedule in step with the clock. Two video elements: the one on screen, and a hidden standby
 * that cues up the next slot shortly before it starts, so cuts between programmes, breaks and film parts are instant.
 */
export class Player {
  schedule: Schedule | null = null;
  current: At | null = null;
  tunedIn = false;
  /** Called whenever a new slot comes on (or the same one is retuned). */
  onSlot: (at: At) => void = () => {};
  /** The volume for a slot, from the volume control and the slot's loudness. */
  volumeFor: (slot: Slot) => number = () => 1;
  muted = false;

  private video = byId<HTMLVideoElement>('video');
  private standby = byId<HTMLVideoElement>('video2');
  private cued: At | null = null;
  private loadTimer?: number;
  // Slots that failed show the test card for their slot rather than being skipped: the schedule is laid out by
  // time of day (films after the watershed stay there).
  private readonly broken = new Map<string, number>();

  constructor(private readonly screen: Screen) {
    for (const v of [this.video, this.standby]) {
      // Advance when a slot runs out (most are parts of longer files), and cue up the next one.
      v.addEventListener('timeupdate', () => {
        if (v !== this.video || !this.current) return;
        const left = this.current.startsAt + this.current.slot.duration - nowSec();
        if (left <= 0) this.tune();
        else if (left < CUE_AHEAD) this.cueNext();
      });
      v.addEventListener('ended', () => {
        if (v === this.video) this.tune();
      });
    }
    // If playback drifts more than 10s from the clock (buffering), resync.
    setInterval(() => {
      const at = this.current;
      if (!at || this.video.paused || this.video.readyState < 3) return;
      const want = this.offsetIn(at);
      if (Math.abs(this.video.currentTime - want) > 10) this.video.currentTime = want;
    }, 5000);
  }

  /** Switch to another channel's schedule: snow until it's tuned. */
  setSchedule(schedule: Schedule | null): void {
    this.schedule = schedule;
    this.broken.clear();
    if (!this.tunedIn) return;
    clearTimeout(this.loadTimer);
    this.current = this.cued = null;
    this.video.pause();
    this.screen.testCard(null);
    this.screen.snow(true);
    if (schedule) this.tune();
  }

  /** Apply the volume and mute settings to the video playing. */
  updateVolume(): void {
    this.video.muted = this.muted;
    if (this.current) this.video.volume = this.volumeFor(this.current.slot);
  }

  tune(): void {
    clearTimeout(this.loadTimer);
    const schedule = this.schedule;
    if (!schedule) return;
    const at = schedule.locate(nowSec());
    const startedAt = Date.now();
    this.current = at;
    this.screen.testCard(null);
    this.onSlot(at);

    if (at.slot.closedown || this.isBroken(at.slot)) {
      this.cued = null;
      this.video.removeAttribute('src');
      this.video.load();
      this.screen.snow(false);
      // Closedowns can run back to back (the loop's last night into its first morning).
      let resumes = at;
      for (let n = 0; n < 5 && schedule.step(resumes, 1).slot.closedown; n++) resumes = schedule.step(resumes, 1);
      const resumeAt = resumes.startsAt + resumes.slot.duration;
      this.screen.testCard(
        at.slot.closedown
          ? `Transmission resumes at ${fmtTime(resumeAt)}`
          : 'We apologise for the break in transmission',
      );
      const slotLeft = (at.startsAt + at.slot.duration - nowSec()) * 1000 + 250;
      this.loadTimer = window.setTimeout(
        () => this.tune(),
        at.slot.closedown ? slotLeft : Math.min(slotLeft, RETRY_AFTER + 250),
      );
      return;
    }

    const ready = this.cued?.slot.key === at.slot.key && this.standby.readyState >= 3;
    this.cued = null;
    if (ready) {
      this.swapPlayers();
      if (Math.abs(this.video.currentTime - this.offsetIn(at)) > 2) this.video.currentTime = this.offsetIn(at);
      this.play();
      this.screen.snow(false);
    } else {
      this.screen.snow(true);
      const src = sourceUrl(at.slot);
      if (this.video.src === src && this.video.readyState >= 1)
        this.video.currentTime = this.offsetIn(at); // same file: just seek
      else {
        this.video.src = src;
        this.video.load();
      }
      this.loadTimer = window.setTimeout(() => this.fail('timeout'), LOAD_TIMEOUT);
    }
    this.updateVolume();

    const video = this.video;
    // Recompute the offset once the file is ready, so slow loads stay in sync.
    video.onloadedmetadata = () => {
      if (this.current === at) video.currentTime = this.offsetIn(at);
    };
    video.onseeked = video.oncanplay = () => {
      if (this.current !== at || video.readyState < 3) return;
      clearTimeout(this.loadTimer);
      this.play();
      setTimeout(
        () => this.current === at && this.screen.snow(false),
        Math.max(0, MIN_SNOW - (Date.now() - startedAt)),
      );
    };
    video.onerror = () => this.fail('error');
    this.standby.onerror = this.standby.onseeked = this.standby.oncanplay = null;
  }

  private play(): void {
    if (this.tunedIn) this.video.play().catch(() => {});
  }

  private isBroken(s: Slot): boolean {
    return Date.now() - (this.broken.get(s.key) ?? -Infinity) < RETRY_AFTER;
  }

  private offsetIn(at: At): number {
    return (at.slot.start ?? 0) + Math.max(0, Math.min(nowSec() - at.startsAt, at.slot.duration - 1));
  }

  private cueNext(): void {
    const at = this.current;
    if (!at || this.cued || !this.schedule) return;
    const next = this.schedule.step(at, 1);
    if (next.slot.closedown || this.isBroken(next.slot)) return;
    this.cued = next;
    const standby = this.standby;
    standby.muted = true;
    const src = sourceUrl(next.slot);
    if (standby.src !== src) {
      standby.src = src;
      standby.load();
    }
    const seek = () => (standby.currentTime = next.slot.start ?? 0);
    if (standby.readyState >= 1) seek();
    else standby.onloadedmetadata = seek;
  }

  private swapPlayers(): void {
    this.video.pause();
    [this.video, this.standby] = [this.standby, this.video];
    this.video.classList.remove('standby');
    this.standby.classList.add('standby');
    this.standby.muted = true;
    this.updateVolume();
  }

  private fail(why: string): void {
    const at = this.current;
    if (!at) return;
    console.warn('Tape failed', why, at.slot.key);
    this.broken.set(at.slot.key, Date.now());
    clearTimeout(this.loadTimer);
    this.video.removeAttribute('src');
    this.video.load();
    this.screen.snow(false);
    this.screen.testCard('We apologise for the break in transmission');
    this.current = null;
    setTimeout(() => this.tune(), 2500);
  }
}
