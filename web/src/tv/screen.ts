import { byId } from '../lib/dom';

/**
 * Everything drawn over the picture: analogue snow (with its hiss), the test card, the power-on line, the roll
 * as a picture locks on, the channel number, captions and the "NEXT" strip.
 */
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
    if (on !== was) this.onTuning(); // the channel number shows when tuning, not on every cut
    if (!on && was) {
      // the picture rolls and settles as it locks on
      this.tv.classList.remove('settle');
      void this.tv.offsetWidth;
      this.tv.classList.add('settle');
      setTimeout(() => this.tv.classList.remove('settle'), 500);
    }
  }

  testCard(message: string | null): void {
    this.tv.classList.toggle('testcard-on', message !== null);
    if (message !== null) byId('cardMsg').textContent = message;
  }

  /** Switching on: the picture opens out from a bright line, and the hiss of the snow can start. */
  powerOn(): void {
    this.tv.classList.add('powering');
    setTimeout(() => this.tv.classList.remove('powering'), 800);
    this.startHiss();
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

  private updateHiss(): void {
    if (this.noise && this.audio)
      this.noise.gain.setTargetAtTime(this.snowing ? 0.04 * this.hissLevel : 0, this.audio.currentTime, 0.05);
  }
}
