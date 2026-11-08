import { fmtTime } from '../lib/format';
import { type At, type Schedule, type Slot, nowSec, sourceUrl } from '../lib/schedule';
import { byId } from '../lib/dom';
import type { Screen } from './screen';
import { CATCH_UP_RATE, NEAR_ENOUGH, SEEK_IF_BEHIND, bufferedAhead, fixFor, isStruggling } from './drift';

const LOAD_TIMEOUT = 45_000; // archive.org can take 20s to answer and as long again to seek into a big file
const MIN_SNOW = 700;
const RETRY_AFTER = 120_000; // archive.org has the odd bad minute: a failed file is tried again after this
const CUE_AHEAD = 15;
// Tuning in: keep the snow up until this many seconds have downloaded (or for PREROLL_WAIT at most), so a long
// file doesn't start on a sliver and stall at once. The file is asked for PREROLL_LEAD further on to allow for it.
const PREROLL = 4;
const PREROLL_WAIT = 8_000;
const PREROLL_LEAD = 2;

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
  /** How long a seek takes here, in seconds: measured as we go, and added on so a seek lands where the clock will be. */
  private seekLag = 6;
  private seekStarted = 0;
  private holdUntil = 0;
  private lastSeek = 0;
  /** A jump within what's downloaded: instant, so it mustn't count towards seekLag. */
  private quickSeek = false;
  /** When playback stalled for want of data (ms), to tell a connection that can't keep up. */
  private stalls: number[] = [];

  constructor(private readonly screen: Screen) {
    for (const v of [this.video, this.standby]) {
      // Advance when a slot runs out (most are parts of longer files), and cue up the next one.
      v.addEventListener('timeupdate', () => {
        if (v !== this.video || !this.current) return;
        const left = this.current.startsAt + this.current.slot.duration - nowSec();
        if (left <= 0) this.tune();
        else if (left < CUE_AHEAD) this.cueNext();
      });
      v.addEventListener('ended', () => v === this.video && this.tune());
      v.addEventListener('seeking', () => {
        this.seekStarted = this.quickSeek ? 0 : performance.now();
        this.quickSeek = false;
      });
      v.addEventListener('waiting', () => {
        if (v !== this.video || v.seeking || this.screen.snowing) return;
        this.stalls = [...this.stalls, Date.now()].slice(-10);
      });
      v.addEventListener('seeked', () => {
        if (v !== this.video || !this.seekStarted) return;
        const took = (performance.now() - this.seekStarted) / 1000;
        this.seekLag = Math.min(20, Math.max(1, this.seekLag * 0.5 + took * 0.5));
        this.seekStarted = 0;
      });
    }
    setInterval(() => this.keepInStep(), 1000);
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
    this.holdUntil = 0;
    this.screen.testCard(null);
    this.onSlot(at);

    if (at.slot.closedown || this.isBroken(at.slot)) {
      this.cued = null;
      this.video.removeAttribute('src');
      delete this.video.dataset.file;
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
    const video = ready ? this.swapPlayers() : this.video;
    video.playbackRate = 1;
    this.updateVolume();
    if (ready) {
      // Cued up at the slot's start, which is now: play, and let keepInStep() trim any gap.
      this.play();
      this.screen.snow(false);
      return;
    }

    this.screen.snow(true);
    const file = `${at.slot.id}/${at.slot.file}`;
    if (video.dataset.file === file && video.readyState >= 1)
      this.seek(at, PREROLL_LEAD); // same file: just seek
    else {
      // Ask for the file from where the clock will be once it arrives (a media fragment), so the browser
      // doesn't start from the beginning and seek afterwards.
      video.dataset.file = file;
      video.src = `${sourceUrl(at.slot)}#t=${this.aim(at, PREROLL_LEAD).toFixed(1)}`;
      video.load();
    }
    this.loadTimer = window.setTimeout(() => this.fail('timeout'), LOAD_TIMEOUT);

    video.onloadedmetadata = () => {
      if (this.current !== at) return;
      // A few uploads are broken: archive.org lists the full length, but the file only plays its first part.
      // It can't reach where the clock is, so it gets the test card rather than playing from the beginning.
      if (video.duration + 5 < this.offsetIn(at)) return this.fail('the file is shorter than its listing', true);
      // In case the fragment wasn't honoured, or the load was slow: aim again from now.
      if (Math.abs(video.currentTime - this.aim(at, PREROLL_LEAD)) > this.seekLag + 2) this.seek(at, PREROLL_LEAD);
    };
    let prerolling = false;
    let waited = false;
    const start = () => {
      if (this.current !== at || video.readyState < 3 || video.seeking) return;
      // A few seconds in hand before the snow lifts (fewer near the file's end), or PREROLL_WAIT, whichever is first.
      const wanted = Math.min(PREROLL, video.duration - video.currentTime - 0.5);
      if (!waited && bufferedAhead(video.buffered, video.currentTime) < wanted) {
        if (!prerolling) {
          prerolling = true;
          clearTimeout(this.loadTimer);
          this.loadTimer = window.setTimeout(() => {
            waited = true;
            start();
          }, PREROLL_WAIT);
        }
        return;
      }
      clearTimeout(this.loadTimer);
      video.onloadedmetadata = video.oncanplay = video.onseeked = video.onprogress = null;
      // Landed ahead of the clock: keep the snow up until it catches up, then go. Behind: go now, and
      // keepInStep() plays a little faster until it's level.
      const ahead = video.currentTime - this.offsetIn(at);
      const wait = Math.max(MIN_SNOW - (Date.now() - startedAt), ahead * 1000, 0);
      setTimeout(() => {
        if (this.current !== at) return;
        this.play();
        this.screen.snow(false);
      }, wait);
    };
    // progress too: while prerolling, each new piece downloaded may be enough.
    video.oncanplay = video.onseeked = video.onprogress = start;
    video.onerror = () => this.fail('error');
    this.standby.onerror = null;
  }

  /** Where the clock says the file should be: the slot's start point plus how far into the slot we are. */
  private offsetIn(at: At, ahead = 0): number {
    return (at.slot.start ?? 0) + Math.max(0, Math.min(nowSec() + ahead - at.startsAt, at.slot.duration - 1));
  }

  /** Where to seek to: where the clock will be by the time the seek lands (plus any lead for prerolling). */
  private aim(at: At, lead = 0): number {
    return this.offsetIn(at, this.seekLag + lead);
  }

  private seek(at: At, lead = 0): void {
    this.lastSeek = Date.now();
    this.video.currentTime = this.aim(at, lead);
  }

  /**
   * Once a second: how far the picture is from where the clock says it should be, and the gentlest fix (`fixFor`).
   * Ahead: hold the picture until the clock catches up. Behind: jump if the clock's point has downloaded already;
   * play a little faster only with plenty in hand; seek only when far behind, and on a connection that keeps stalling
   * run late instead, since a seek starts the download again.
   */
  private keepInStep(): void {
    const at = this.current;
    const v = this.video;
    if (!at || !this.tunedIn || v.seeking || v.readyState < 2 || this.screen.snowing) return;
    const target = this.offsetIn(at);
    const drift = v.currentTime - target; // + ahead, - behind
    if (this.holdUntil) {
      if (Date.now() >= this.holdUntil) {
        this.holdUntil = 0;
        this.play();
      }
      return;
    }
    if (drift > NEAR_ENOUGH * 2 && !v.paused) {
      v.pause();
      this.holdUntil = Date.now() + drift * 1000;
      return;
    }
    const now = Date.now();
    const fix = fixFor(
      drift,
      bufferedAhead(v.buffered, v.currentTime),
      bufferedAhead(v.buffered, target),
      now - this.lastSeek > SEEK_IF_BEHIND * 1000,
      isStruggling(this.stalls, now),
    );
    if (fix === 'jump') {
      this.quickSeek = true;
      v.currentTime = target;
    } else if (fix === 'seek') this.seek(at);
    v.playbackRate = fix === 'fast' ? CATCH_UP_RATE : 1;
  }

  private play(): void {
    if (this.tunedIn) this.video.play().catch(() => {});
  }

  private isBroken(s: Slot): boolean {
    return Date.now() - (this.broken.get(s.key) ?? -Infinity) < RETRY_AFTER;
  }

  private cueNext(): void {
    const at = this.current;
    if (!at || this.cued || !this.schedule) return;
    const next = this.schedule.step(at, 1);
    if (next.slot.closedown || this.isBroken(next.slot)) return;
    this.cued = next;
    const standby = this.standby;
    standby.muted = true;
    standby.playbackRate = 1;
    const file = `${next.slot.id}/${next.slot.file}`;
    if (standby.dataset.file !== file) {
      standby.dataset.file = file;
      standby.src = `${sourceUrl(next.slot)}#t=${(next.slot.start ?? 0).toFixed(1)}`;
      standby.load();
    }
    const seek = () => (standby.currentTime = next.slot.start ?? 0);
    if (standby.readyState >= 1) seek();
    else standby.onloadedmetadata = seek;
  }

  private swapPlayers(): HTMLVideoElement {
    this.video.pause();
    [this.video, this.standby] = [this.standby, this.video];
    this.video.classList.remove('standby');
    this.standby.classList.add('standby');
    this.standby.muted = true;
    return this.video;
  }

  /** Test card for the slot; tried again after RETRY_AFTER, or never this visit if the file itself is broken. */
  private fail(why: string, forGood = false): void {
    const at = this.current;
    if (!at) return;
    console.warn('Tape failed', why, at.slot.key);
    this.broken.set(at.slot.key, forGood ? Infinity : Date.now());
    clearTimeout(this.loadTimer);
    this.video.removeAttribute('src');
    delete this.video.dataset.file;
    this.video.load();
    this.screen.snow(false);
    this.screen.testCard('We apologise for the break in transmission');
    this.current = null;
    setTimeout(() => this.tune(), 2500);
  }
}
