import { byId, settings } from '../lib/dom';

type Size = 'standard' | 'large' | 'fullscreen';

/**
 * Standard, large and full screen. Full screen uses the Fullscreen API, or for browsers that refuse it (iPhone)
 * a .fill class that fills the window instead; the controls float over the picture and hide when idle.
 */
export class PlayerSize {
  /** Called after the size changes: the guide's labels depend on its width. */
  onResize: () => void = () => {};
  private readonly player = byId('player');
  private idleTimer?: number;

  constructor() {
    document.body.dataset.size = settings.load<string>('size', 'standard') === 'large' ? 'large' : 'standard';
    document
      .querySelectorAll<HTMLButtonElement>('.sizes button')
      .forEach((b) => b.addEventListener('click', () => this.set(b.dataset.size as Size)));
    document.addEventListener('fullscreenchange', () => {
      if (document.fullscreenElement) this.player.classList.remove('fill');
      this.mark();
      this.wake();
    });
    this.player.addEventListener('mousemove', () => this.wake());
    this.player.addEventListener('touchstart', () => this.wake(), { passive: true });
    byId('tv').addEventListener('dblclick', () => this.set('fullscreen'));
    this.mark();
  }

  get full(): boolean {
    return !!document.fullscreenElement || this.player.classList.contains('fill');
  }

  set(size: Size): void {
    if (size === 'fullscreen' && !this.full) {
      if (!this.player.requestFullscreen) return this.fill(true);
      // Some embedded browsers leave the request hanging rather than rejecting it.
      const fallback = setTimeout(() => !document.fullscreenElement && this.fill(true), 1000);
      this.player.requestFullscreen().catch(() => {
        clearTimeout(fallback);
        this.fill(true);
      });
      return;
    }
    if (document.fullscreenElement) document.exitFullscreen();
    this.fill(false);
    if (size === 'fullscreen') return; // toggled off
    document.body.dataset.size = size;
    settings.save('size', size);
    this.mark();
    this.onResize();
  }

  toggleLarge(): void {
    this.set(document.body.dataset.size === 'large' ? 'standard' : 'large');
  }

  /** Escape leaves the window-filling mode (the Fullscreen API handles Escape itself). */
  escape(): boolean {
    if (!this.player.classList.contains('fill')) return false;
    this.fill(false);
    return true;
  }

  /** In full screen, hide the controls and cursor after a few idle seconds. */
  wake(): void {
    this.player.classList.remove('idle');
    clearTimeout(this.idleTimer);
    if (this.full) this.idleTimer = window.setTimeout(() => this.player.classList.add('idle'), 3000);
  }

  private fill(on: boolean): void {
    this.player.classList.toggle('fill', on);
    this.mark();
    this.wake();
  }

  private mark(): void {
    const active = this.full ? 'fullscreen' : document.body.dataset.size;
    document
      .querySelectorAll<HTMLButtonElement>('.sizes button')
      .forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.size === active)));
  }
}
