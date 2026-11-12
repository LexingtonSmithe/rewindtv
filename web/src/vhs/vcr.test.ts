import { describe, expect, it } from 'vitest';
import type { Tape } from '../lib/tape';
import { BIG_JUMP, PendingJump, SCAN_AT_LEAST, SMALL_JUMP, scanSign } from './vcr';

const tape: Tape = {
  v: 1,
  film: 'hook',
  pieces: [{ kind: 'film', start: 0, length: 3600, id: 'hook', file: 'f.mp4' }],
  position: 0,
  rentedAt: '2026-11-13T20:00:00.000Z',
};

describe('a jump', () => {
  it('adds up the presses made while the scan shows (R3.3)', () => {
    const j = new PendingJump();
    expect(j.press(tape, 600, SMALL_JUMP, 0)).toBe(630);
    expect(j.press(tape, 600, BIG_JUMP, 500)).toBe(930); // from where it's heading, not where the tape is
    expect(j.press(tape, 600, -SMALL_JUMP, 900)).toBe(900);
    expect(j.take()).toBe(900);
    expect(j.take()).toBeNull();
  });

  it('stops at the start and the end of the tape', () => {
    const j = new PendingJump();
    expect(j.press(tape, 100, -BIG_JUMP, 0)).toBe(0);
    j.take();
    expect(j.press(tape, 3500, BIG_JUMP, 0)).toBe(3600);
  });

  it('keeps the scan up for its least time, from the first press', () => {
    const j = new PendingJump();
    j.press(tape, 0, SMALL_JUMP, 1000);
    j.press(tape, 0, SMALL_JUMP, 1800);
    expect(j.holdFor(1500)).toBe(SCAN_AT_LEAST - 500);
    expect(j.holdFor(5000)).toBe(0);
  });

  it('says which way it goes', () => {
    expect(scanSign(30)).toBe('▶▶ FF');
    expect(scanSign(-300)).toBe('◀◀ REW');
  });
});
