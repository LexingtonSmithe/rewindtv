// The VCR's own sounds (owner, 12 Nov 2026): the tape going in on a new rental, the eject, and the whirr of a rewind.
// Recorded sounds, trimmed and levelled (assets/sounds/). They follow the site sounds setting on Customise (P400),
// as the TV set's hiss and clunk do, and the VCR's own volume and mute.
import ejectUrl from '../assets/sounds/vhs-eject.mp3';
import insertUrl from '../assets/sounds/vhs-insert.mp3';
import rewindUrl from '../assets/sounds/vhs-rewind.mp3';
import { loadCustomise, soundLevel } from '../lib/customise';

export type DeckSound = 'insert' | 'eject' | 'rewind';

const URLS: Record<DeckSound, string> = { insert: insertUrl, eject: ejectUrl, rewind: rewindUrl };
/** Under the programmes (owner, 12 Nov 2026: halved from 0.6), times the viewer's site sounds setting. */
const EFFECTS_VOLUME = 0.3 * soundLevel(loadCustomise());
const FADE_MS = 250;

export class DeckSounds {
  /** The VCR's volume (0 to 1) and mute, kept in step by the page. */
  level = 1;
  muted = false;
  private readonly audio = new Map<DeckSound, HTMLAudioElement>();
  private fades = new Map<DeckSound, number>();

  private get volume(): number {
    return this.muted ? 0 : Math.max(0, Math.min(1, EFFECTS_VOLUME * this.level));
  }

  private element(name: DeckSound): HTMLAudioElement {
    let a = this.audio.get(name);
    if (!a) {
      a = new Audio(URLS[name]);
      a.preload = 'auto';
      this.audio.set(name, a);
    }
    return a;
  }

  /** Play a sound from its start (silently skipped when the sounds are off or the page may not play yet). */
  play(name: DeckSound): void {
    const volume = this.volume;
    if (volume === 0) return;
    clearInterval(this.fades.get(name));
    const a = this.element(name);
    a.currentTime = 0;
    a.volume = volume;
    void a.play().catch(() => {});
  }

  /** Fade a sound out and stop it (the rewind, once the counter reaches the start). */
  stop(name: DeckSound): void {
    const a = this.audio.get(name);
    if (!a || a.paused) return;
    const from = a.volume;
    const began = performance.now();
    clearInterval(this.fades.get(name));
    this.fades.set(
      name,
      window.setInterval(() => {
        const t = Math.min(1, (performance.now() - began) / FADE_MS);
        a.volume = from * (1 - t);
        if (t < 1) return;
        clearInterval(this.fades.get(name));
        a.pause();
      }, 25),
    );
  }
}
