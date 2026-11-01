import { byId, settings } from '../lib/dom';

const STEPS = 20;
const ICON_ON =
  '<svg viewBox="0 0 24 24"><path d="M3 9v6h4l5 5V4L7 9H3zm13.5 3a4.5 4.5 0 0 0-2.5-4v8a4.5 4.5 0 0 0 2.5-4zM14 3.2v2.1a7 7 0 0 1 0 13.4v2.1a9 9 0 0 0 0-17.6z"/></svg>';
const ICON_OFF =
  '<svg viewBox="0 0 24 24"><path d="M3 9v6h4l5 5V4L7 9H3zm13.6 3 2.7-2.7-1.4-1.4-2.7 2.7-2.7-2.7-1.4 1.4 2.7 2.7-2.7 2.7 1.4 1.4 2.7-2.7 2.7 2.7 1.4-1.4z"/></svg>';

/**
 * Gain for a video so it plays at the same loudness as the rest. Uploads were recorded at all sorts of levels:
 * each video's loudness (LUFS) was measured, and every one is brought to the target. The target sits below a typical
 * programme, which leaves room to bring quiet recordings up as well as loud ones down. Unmeasured videos play at the
 * typical level; with no target at all (nothing measured yet), everything plays as recorded.
 */
export function levellingGain(lufs: number | undefined, target: number | null): number {
  if (target === null) return 1;
  if (lufs === undefined) return 0.5;
  return 10 ** ((target - lufs) / 20);
}

/** The next multiple of 10% up or down from a volume (0 to 1): 43% goes to 50% or 40%, and 40% to 50% or 30%. */
export function nextTen(level: number, dir: 1 | -1): number {
  const pct = Math.round(level * 100);
  const next = dir > 0 ? Math.floor(pct / 10) * 10 + 10 : Math.ceil(pct / 10) * 10 - 10;
  return Math.max(0, Math.min(100, next)) / 100;
}

/** The volume control, the mute button and the on-screen volume bar. */
export class Volume {
  level: number;
  muted: boolean;
  /** Called after any change, to apply it to whatever is playing. */
  onChange: (showBar: boolean) => void = () => {};

  private readonly slider = byId<HTMLInputElement>('volume');
  private readonly label = byId('volPct');
  private readonly button = byId('muteBtn');
  private readonly bar = byId('volBar');

  constructor() {
    const saved = settings.load('volume', { vol: 1, muted: false });
    this.level = saved.vol;
    this.muted = saved.muted;
    this.bar.innerHTML = '<i></i>'.repeat(STEPS);
    this.slider.addEventListener('input', () => this.set(+this.slider.value / 100, false));
    this.render();
  }

  set(level: number, muted = this.muted, showBar = true): void {
    this.level = Math.max(0, Math.min(1, level));
    this.muted = muted || this.level === 0;
    settings.save('volume', { vol: this.level, muted: this.muted });
    this.render();
    this.onChange(showBar);
  }

  nudge(by: number): void {
    this.set(this.level + by, false);
  }

  /** V+ and V−: to the next 10% in that direction. */
  step(dir: 1 | -1): void {
    this.set(nextTen(this.level, dir), false);
  }

  toggleMute(): void {
    this.set(this.level || 0.5, !this.muted);
  }

  /** The volume for a video with this loudness. */
  volumeFor(lufs: number | undefined, target: number | null): number {
    return Math.max(0, Math.min(1, this.level * levellingGain(lufs, target)));
  }

  private render(): void {
    const pct = Math.round(this.level * 100);
    this.slider.value = String(pct);
    this.slider.style.setProperty('--fill', this.muted ? '0%' : `${pct}%`);
    this.label.textContent = this.muted ? 'Mute' : `${pct}%`;
    this.button.innerHTML = this.muted ? ICON_OFF : ICON_ON;
    this.button.setAttribute('aria-label', this.muted ? 'Unmute' : 'Mute');
    const lit = Math.round(this.level * STEPS);
    [...this.bar.children].forEach((e, i) => e.classList.toggle('on', !this.muted && i < lit));
  }
}
