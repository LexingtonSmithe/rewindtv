import { loadCustomise, soundLevel } from '../lib/customise';
import { byId, prefersLessMotion } from '../lib/dom';

/**
 * How loud the set's own sounds (hiss, clunk) are, over the levels below: half, so they sit under the programmes,
 * times the viewer's site sounds setting on P400 (off, or louder or quieter).
 */
const EFFECTS_VOLUME = 0.5 * soundLevel(loadCustomise());

/**
 * Everything drawn over the picture: analogue snow (with its hiss), the test card, the power-on line, the roll
 * as a picture locks on, the channel number, captions and the "NEXT" strip.
 */
/** Seconds of static once tuned in before the set shows it's still searching (archive.org being slow). */
export const SLOW_TUNING = 8;

/** The set's own words while it searches, its dots stepping on: "3  SEARCHING", "3  SEARCHING.", … */
export function searchingText(channel: string, step: number): string {
  return `${channel}  SEARCHING${'.'.repeat(step % 4)}`;
}

export class Screen {
  readonly tv = byId('tv');
  private readonly canvas = byId<HTMLCanvasElement>('snow');
  private readonly ctx = this.canvas.getContext('2d')!;
  private readonly image = this.ctx.createImageData(this.canvas.width, this.canvas.height);
  private drawing = false;
  private audio?: AudioContext;
  private noise?: GainNode;
  private hissLevel = 0;
  private osdTimer?: number;
  private captionTimer?: number;
  private zapTimer?: number;
  private slowTimer?: number;
  private dotsTimer?: number;
  private on = false;
  /** The channel the set is on, for its "SEARCHING" display (set by the TV page). */
  channelLabel: () => string = () => '';

  /** Called when the snow starts or stops: tuning, as opposed to a cut between programmes. */
  onTuning: () => void = () => {};

  constructor() {
    this.startDrawing(); // the screen is snowy until someone tunes in
  }

  get snowing(): boolean {
    return this.tv.classList.contains('snow');
  }

  snow(on: boolean): void {
    const was = this.snowing;
    this.tv.classList.toggle('snow', on);
    this.updateHiss();
    if (on) this.startDrawing();
    else this.drawing = false;
    this.slowNote(on);
    if (on !== was) this.onTuning(); // the channel number shows when tuning, not on every cut
    if (!on && was) {
      // the picture rolls and settles as it locks on
      this.tv.classList.remove('settle');
      void this.tv.offsetWidth;
      this.tv.classList.add('settle');
      setTimeout(() => this.tv.classList.remove('settle'), 500);
    }
  }

  /**
   * Static that lasts once tuned in (archive.org can take 20 seconds or more for a first byte): after SLOW_TUNING
   * seconds the set's own green display says it's still searching, and it goes as soon as the picture comes.
   */
  private slowNote(snowing: boolean): void {
    clearTimeout(this.slowTimer);
    clearInterval(this.dotsTimer);
    const note = byId('slowTuning');
    note.hidden = true;
    if (!snowing || !this.on) return;
    this.slowTimer = window.setTimeout(() => {
      if (!this.snowing) return;
      let step = 3;
      note.textContent = searchingText(this.channelLabel(), step);
      note.hidden = false;
      // the dots step on, as a set's display does while it searches (still, if less motion is asked for)
      if (!prefersLessMotion())
        this.dotsTimer = window.setInterval(() => (note.textContent = searchingText(this.channelLabel(), ++step)), 500);
    }, SLOW_TUNING * 1000);
  }

  testCard(message: string | null): void {
    this.tv.classList.toggle('testcard-on', message !== null);
    if (message !== null) byId('cardMsg').textContent = message;
  }

  /** Switching on: the picture opens out from a bright line, and the hiss of the snow can start. */
  powerOn(): void {
    this.on = true;
    this.tv.classList.add('powering');
    setTimeout(() => this.tv.classList.remove('powering'), 800);
    this.startHiss();
  }

  /**
   * Changing channel: the picture blanks to a line for a moment, and the set gives the clunk and crackle of the
   * tuner, so a change shows and sounds even from snow to snow.
   */
  zap(): void {
    this.tv.classList.remove('zapping');
    void this.tv.offsetWidth;
    this.tv.classList.add('zapping');
    clearTimeout(this.zapTimer);
    this.zapTimer = window.setTimeout(() => this.tv.classList.remove('zapping'), 300);
    this.clunk();
  }

  /** How loud the snow's hiss is, 0 to 1 (it follows the volume control). */
  setHiss(level: number): void {
    this.hissLevel = level;
    this.updateHiss();
  }

  flashOsd(text: string, volumeBar = false): void {
    const osd = byId('osd');
    const bar = byId('volBar');
    osd.textContent = text;
    osd.classList.remove('hide');
    bar.classList.toggle('hide', !volumeBar);
    clearTimeout(this.osdTimer);
    this.osdTimer = window.setTimeout(() => {
      osd.classList.add('hide');
      bar.classList.add('hide');
    }, 3000);
  }

  caption(text: string, ms = 3500): void {
    const c = byId('caption');
    c.textContent = text;
    c.classList.add('show');
    clearTimeout(this.captionTimer);
    this.captionTimer = window.setTimeout(() => c.classList.remove('show'), ms);
  }

  nextUp(title: string | null): void {
    if (title) byId('nextTitle').textContent = title;
    byId('nextup').classList.toggle('show', !!title);
  }

  private startDrawing(): void {
    if (this.drawing) return;
    this.drawing = true;
    const draw = () => {
      if (!this.drawing) return;
      // Analogue snow smears along each line, and whole lines run lighter or darker.
      const d = this.image.data;
      const w = this.canvas.width;
      for (let y = 0, i = 0; y < this.canvas.height; y++) {
        const bias = (Math.random() - 0.5) * 70;
        let prev = 128;
        for (let x = 0; x < w; x++, i += 4) {
          const v = prev * 0.35 + Math.random() * 255 * 0.65 + bias;
          prev = v;
          d[i] = d[i + 1] = d[i + 2] = v < 0 ? 0 : v > 255 ? 255 : v;
          d[i + 3] = 255;
        }
      }
      this.ctx.putImageData(this.image, 0, 0);
      // Less motion asked for: one still frame of static (drawn again on the next tuning), not a moving one
      if (prefersLessMotion()) {
        this.drawing = false;
        return;
      }
      requestAnimationFrame(draw);
    };
    draw();
  }

  private startHiss(): void {
    if (this.audio) return;
    try {
      this.audio = new AudioContext();
      const buf = this.audio.createBuffer(1, this.audio.sampleRate * 2, this.audio.sampleRate);
      const ch = buf.getChannelData(0);
      for (let i = 0; i < ch.length; i++) ch[i] = Math.random() * 2 - 1;
      const src = this.audio.createBufferSource();
      src.buffer = buf;
      src.loop = true;
      this.noise = this.audio.createGain();
      this.noise.gain.value = 0;
      src.connect(this.noise).connect(this.audio.destination);
      src.start();
    } catch {
      /* no audio, no hiss */
    }
  }

  /** A short low thump with a crackle on top, at a level that follows the volume control. */
  private clunk(): void {
    const ac = this.audio;
    if (!ac || this.hissLevel === 0) return;
    const t = ac.currentTime;
    const level = 0.25 * EFFECTS_VOLUME * this.hissLevel;

    const thump = ac.createOscillator();
    thump.type = 'sine';
    thump.frequency.setValueAtTime(140, t);
    thump.frequency.exponentialRampToValueAtTime(60, t + 0.08);
    const thumpGain = ac.createGain();
    thumpGain.gain.setValueAtTime(level, t);
    thumpGain.gain.exponentialRampToValueAtTime(0.001, t + 0.1);
    thump.connect(thumpGain).connect(ac.destination);
    thump.start(t);
    thump.stop(t + 0.12);

    const length = Math.floor(ac.sampleRate * 0.06);
    const buf = ac.createBuffer(1, length, ac.sampleRate);
    const ch = buf.getChannelData(0);
    for (let i = 0; i < length; i++) ch[i] = (Math.random() * 2 - 1) * (1 - i / length);
    const crackle = ac.createBufferSource();
    crackle.buffer = buf;
    const highpass = ac.createBiquadFilter();
    highpass.type = 'highpass';
    highpass.frequency.value = 2000;
    const crackleGain = ac.createGain();
    crackleGain.gain.value = level * 0.6;
    crackle.connect(highpass).connect(crackleGain).connect(ac.destination);
    crackle.start(t);
  }

  private updateHiss(): void {
    if (this.noise && this.audio)
      this.noise.gain.setTargetAtTime(
        this.snowing ? 0.04 * EFFECTS_VOLUME * this.hissLevel : 0,
        this.audio.currentTime,
        0.05,
      );
  }
}
