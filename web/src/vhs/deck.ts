// The VCR's deck (rewind-video R3, design 7): plays a rented tape piece by piece, from wherever it was left. One
// <video>, no standby: there's no clock to keep up with. A card on the tape is drawn, and timed here. Jumps and the
// rewind run behind scan lines that cover archive.org's slow seeks.
import { byId } from '../lib/dom';
import { sourceUrl } from '../lib/schedule';
import { type Piece, type Tape, clamp, locate, rewindTime, tapeEnd } from '../lib/tape';
import { PendingJump, SETTLE, scanSign } from './vcr';

const LOAD_TIMEOUT = 45_000; // archive.org can take 20s to answer and as long again to seek into a big file
const CARD_TICK = 250;

export type DeckState = 'stopped' | 'playing' | 'paused' | 'scanning' | 'rewinding' | 'ended' | 'ejected';

export class Deck {
  state: DeckState = 'stopped';
  /** Called as the piece on screen changes. */
  onPiece: (piece: Piece) => void = () => {};
  /** Called as the deck's state changes (play, pause, scan, the end). */
  onState: (state: DeckState) => void = () => {};
  /** The volume for a piece, from the volume control and the piece's loudness. */
  volumeFor: (piece: Piece) => number = () => 1;
  muted = false;

  private readonly video = byId<HTMLVideoElement>('video');
  private readonly tv = byId('tv');
  private readonly card = byId('tapeCard');
  private readonly scan = byId('scan');
  private index = -1;
  /** For a card: how far into it (s), and when that was so (ms), while it runs. */
  private cardAt = 0;
  private cardSince = 0;
  private cardTimer?: number;
  private loadTimer?: number;
  private settleTimer?: number;
  private readonly pending = new PendingJump();
  /** Where the counter shows during a scan or a rewind. */
  private shown: number | null = null;
  private resumeAfter = false;

  constructor(readonly tape: Tape) {
    this.video.addEventListener('ended', () => this.next());
    this.video.addEventListener('error', () => this.video.getAttribute('src') && this.fail());
    this.video.addEventListener('playing', () => {
      clearTimeout(this.loadTimer);
      this.endScan();
    });
    this.video.addEventListener('loadedmetadata', () => {
      const piece = this.piece;
      const offset = piece ? this.tape.position - piece.start : 0;
      // A file shorter than its listing: as the TV does, it's a broken copy, not the end of the tape
      if (piece && Number.isFinite(this.video.duration) && this.video.duration + 5 < offset) this.fail();
    });
  }

  /** The piece on screen, if any. */
  get piece(): Piece | null {
    return this.tape.pieces[this.index] ?? null;
  }

  /** Where the tape is now (s, through the whole tape). */
  get position(): number {
    const piece = this.piece;
    if (!piece || this.state === 'stopped' || this.state === 'ended' || this.state === 'ejected')
      return this.tape.position;
    if (piece.kind === 'card') return piece.start + this.cardOffset();
    return clamp(piece.start + (this.video.currentTime || 0), this.tape);
  }

  /** What the counter shows: where a scan is heading, else where the tape is. */
  get counter(): number {
    return this.shown ?? this.position;
  }

  get busy(): boolean {
    return this.state === 'scanning' || this.state === 'rewinding';
  }

  /** Start from where the tape was left (the first press of Play). */
  start(): void {
    this.seek(this.tape.position, true);
  }

  toggle(): void {
    if (this.busy || this.state === 'ended' || this.state === 'ejected') return; // (at the end: Rewind or Eject)
    if (this.state === 'playing') this.pause();
    else if (this.state === 'stopped') this.start();
    else this.resume();
  }

  pause(): void {
    if (this.state !== 'playing') return;
    this.tape.position = this.position;
    this.cardAt = this.cardOffset();
    clearInterval(this.cardTimer);
    this.video.pause();
    this.setState('paused');
  }

  private resume(): void {
    const piece = this.piece;
    if (!piece) return this.start();
    this.setState('playing');
    if (piece.kind === 'card') this.runCard();
    else void this.video.play().catch(() => {});
  }

  /** ◀◀ ◀ ▶ ▶▶ (R3.3): the jumps add up while the scan shows, then the deck seeks once they stop. */
  jump(by: number): void {
    if (this.state === 'rewinding' || this.state === 'ejected') return;
    if (!this.busy) this.resumeAfter = this.state === 'playing' || this.state === 'stopped';
    const now = performance.now();
    this.shown = this.pending.press(this.tape, this.position, by, now);
    this.showScan(scanSign(by));
    this.video.pause();
    clearInterval(this.cardTimer);
    this.setState('scanning');
    clearTimeout(this.settleTimer);
    this.settleTimer = window.setTimeout(() => {
      const target = this.pending.take();
      if (target !== null) this.seek(target, this.resumeAfter, true);
    }, SETTLE);
  }

  /** Rewind to the start (R3.4): the counter runs back, then the tape waits on its first piece, paused. */
  rewindAll(): Promise<void> {
    if (this.state === 'rewinding' || this.state === 'ejected') return Promise.resolve();
    clearTimeout(this.settleTimer);
    this.pending.take();
    const from = this.busy ? (this.shown ?? this.position) : this.position;
    this.video.pause();
    clearInterval(this.cardTimer);
    this.setState('rewinding');
    this.showScan('◀◀ REW');
    const took = rewindTime(from) * 1000;
    const began = performance.now();
    return new Promise((done) => {
      const step = () => {
        const t = Math.min(1, (performance.now() - began) / took);
        this.shown = from * (1 - t);
        if (t < 1) return void requestAnimationFrame(step);
        this.tape.position = 0;
        this.seek(0, false);
        this.endScan(true);
        done();
      };
      requestAnimationFrame(step);
    });
  }

  /** Take the tape out (R4.2): it stops where it is, ready to go back to the shop, or to go in again. */
  eject(): void {
    if (this.busy || this.state === 'ejected') return;
    this.tape.position = this.position;
    clearTimeout(this.loadTimer);
    clearTimeout(this.settleTimer);
    this.pending.take();
    this.video.pause();
    this.video.removeAttribute('src');
    this.video.load();
    this.index = -1;
    this.tv.classList.remove('testcard-on');
    this.card.hidden = false;
    byId('tapeCardText').textContent = 'TAPE EJECTED';
    this.endScan(true);
    this.setState('ejected');
  }

  /** Put the ejected tape back in: it waits, paused, where it was taken out. */
  insert(): void {
    if (this.state !== 'ejected') return;
    this.setState('stopped');
    this.seek(this.tape.position, false);
  }

  updateVolume(): void {
    this.video.muted = this.muted;
    const piece = this.piece;
    if (piece && piece.kind !== 'card') this.video.volume = Math.max(0, Math.min(1, this.volumeFor(piece)));
  }

  /** Go to `position` and play from there (or wait, paused). */
  private seek(position: number, play: boolean, fromScan = false): void {
    clearTimeout(this.loadTimer);
    clearInterval(this.cardTimer);
    this.tape.position = clamp(position, this.tape);
    if (this.tape.position >= tapeEnd(this.tape)) return this.end();
    const { piece, index, offset } = locate(this.tape, this.tape.position);
    const same = index === this.index;
    this.index = index;
    this.tv.classList.remove('testcard-on');
    if (!same) this.onPiece(piece);
    if (piece.kind === 'card') {
      this.video.pause();
      this.video.removeAttribute('src');
      this.video.load();
      this.card.hidden = false;
      byId('tapeCardText').textContent = piece.text ?? '';
      this.cardAt = offset;
      this.setState(play ? 'playing' : 'paused');
      if (play) this.runCard();
      if (fromScan) this.endScan();
      return;
    }
    this.card.hidden = true;
    const url = sourceUrl({ id: piece.id!, file: piece.file! });
    if (same && this.video.getAttribute('src')?.startsWith(url)) {
      this.video.currentTime = offset;
    } else {
      this.video.src = `${url}#t=${offset.toFixed(1)}`;
      this.loadTimer = window.setTimeout(() => this.fail(), LOAD_TIMEOUT);
    }
    this.updateVolume();
    this.setState(play ? 'playing' : 'paused');
    if (play) void this.video.play().catch(() => {});
    else if (fromScan) this.endScan();
  }

  /** The next piece, from its start: a cut, as on a tape. */
  private next(): void {
    const piece = this.piece;
    if (!piece) return;
    this.seek(piece.start + piece.length, this.state === 'playing');
  }

  /** A file that won't play: a trailer, cartoon or advert is skipped; the film shows the test card. */
  private fail(): void {
    clearTimeout(this.loadTimer);
    const piece = this.piece;
    if (!piece) return;
    console.warn('Tape failed', piece.id, piece.file);
    if (piece.kind !== 'film') return this.seek(piece.start + piece.length, true);
    this.video.removeAttribute('src');
    this.video.load();
    this.endScan(true);
    byId('cardMsg').textContent = 'This tape is chewed';
    this.tv.classList.add('testcard-on');
    this.setState('stopped');
  }

  /** The end of the tape (R3.8): stopped, with Rewind and Eject. */
  private end(): void {
    this.tape.position = tapeEnd(this.tape);
    this.video.pause();
    this.video.removeAttribute('src');
    this.video.load();
    this.index = -1;
    this.card.hidden = false;
    byId('tapeCardText').textContent = 'END OF TAPE';
    this.endScan(true);
    this.setState('ended');
  }

  private runCard(): void {
    clearInterval(this.cardTimer);
    this.cardSince = performance.now();
    this.cardTimer = window.setInterval(() => {
      const piece = this.piece;
      if (!piece || this.state !== 'playing') return;
      if (this.cardOffset() >= piece.length) {
        clearInterval(this.cardTimer);
        this.next();
      }
    }, CARD_TICK);
  }

  private cardOffset(): number {
    const running = this.state === 'playing' && this.cardTimer !== undefined;
    return this.cardAt + (running ? (performance.now() - this.cardSince) / 1000 : 0);
  }

  private showScan(sign: string): void {
    byId('scanSign').textContent = sign;
    this.scan.hidden = false;
  }

  /** Takes the scan away once it has shown its least time (or at once, `now`). */
  private endScan(now = false): void {
    if (this.scan.hidden) return;
    const hold = now ? 0 : this.pending.holdFor(performance.now());
    window.setTimeout(() => {
      if (this.pending.target !== null || this.state === 'rewinding') return; // pressed again meanwhile
      this.scan.hidden = true;
      this.shown = null;
    }, hold);
  }

  private setState(state: DeckState): void {
    if (state !== 'playing') clearInterval(this.cardTimer);
    this.state = state;
    this.onState(state);
  }
}
