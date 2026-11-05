// Times on the fixtures' loop. Every fixture channel loops once a day from EPOCH (2026-01-01 00:00 UTC, a Thursday,
// and GMT in London, so the guides' local times read the same as these).

const EPOCH = Date.UTC(2026, 0, 1);

/** A moment on the loop: hours and minutes into day `day` (0 = EPOCH's own day). */
export function onLoop(hours: number, minutes = 0, seconds = 0, day = 0): Date {
  return new Date(EPOCH + (((day * 24 + hours) * 60 + minutes) * 60 + seconds) * 1000);
}
