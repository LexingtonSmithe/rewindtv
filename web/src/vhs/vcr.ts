// The VCR's rules that don't need a page (rewind-video R3, design 7): jumps that add up while the scan shows, and
// the wording on the deck.
import { type Tape, jump } from '../lib/tape';

export const SMALL_JUMP = 30;
export const BIG_JUMP = 5 * 60;
/** After the last press, how long before the deck seeks (ms): presses within it add to the jump. */
export const SETTLE = 1500;
/** The scan shows this long at least (ms), however quick the seek. */
export const SCAN_AT_LEAST = 2000;

/**
 * A jump being made: where the tape is heading while the scan shows. Each press adds to it (R3.3); the deck seeks
 * once the presses stop.
 */
export class PendingJump {
  target: number | null = null;
  /** When the scan began (ms), for its least time. */
  began = 0;

  /** A press of `by` seconds from `position` (or from where the jump is already heading). Returns the target. */
  press(tape: Tape, position: number, by: number, now: number): number {
    if (this.target === null) this.began = now;
    this.target = jump(tape, this.target ?? position, by);
    return this.target;
  }

  /** The target, and the jump cleared. */
  take(): number | null {
    const t = this.target;
    this.target = null;
    return t;
  }

  /** How much longer the scan must show (ms) for its least time. */
  holdFor(now: number): number {
    return Math.max(0, this.began + SCAN_AT_LEAST - now);
  }
}

/** The sign over the scan lines: forwards or back. */
export const scanSign = (by: number): string => (by >= 0 ? '▶▶ FF' : '◀◀ REW');

/** What a piece is called at the top of the box panel. */
export const PIECE_LABEL = {
  opener: 'ON TAPE',
  card: 'ON TAPE',
  trailer: 'TRAILER',
  cartoon: 'CARTOON',
  advert: 'ADVERT',
  film: 'FEATURE',
} as const;
