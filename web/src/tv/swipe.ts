// Swiping the picture to change channel on a phone (owner, 17 Nov 2026): left for the next channel, right for the
// previous, as flicking through. Only a clear sideways flick counts, so a page scroll or a tap never changes channel.

export const MIN_DISTANCE = 50; // px
export const MAX_TIME = 600; // ms
/** How much more sideways than up or down a swipe must be. */
export const SIDEWAYS = 1.5;

/** A touch that moved `dx`, `dy` pixels in `ms`: next channel (1), previous (-1), or not a swipe (null). */
export function swipeDirection(dx: number, dy: number, ms: number): 1 | -1 | null {
  if (ms > MAX_TIME || Math.abs(dx) < MIN_DISTANCE || Math.abs(dx) < SIDEWAYS * Math.abs(dy)) return null;
  return dx < 0 ? 1 : -1;
}

/** Call `step` when the element is swiped (one finger; the page's own scrolling is left alone). */
export function onSwipe(el: HTMLElement, step: (by: 1 | -1) => void): void {
  let from: { x: number; y: number; at: number } | null = null;
  el.addEventListener(
    'touchstart',
    (e) => {
      const t = e.touches[0];
      from = e.touches.length === 1 && t ? { x: t.clientX, y: t.clientY, at: e.timeStamp } : null;
    },
    { passive: true },
  );
  el.addEventListener(
    'touchend',
    (e) => {
      const t = e.changedTouches[0];
      if (!from || !t) return;
      const by = swipeDirection(t.clientX - from.x, t.clientY - from.y, e.timeStamp - from.at);
      from = null;
      if (by) step(by);
    },
    { passive: true },
  );
}
