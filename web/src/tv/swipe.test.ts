import { describe, expect, it } from 'vitest';
import { swipeDirection } from './swipe';

describe('swiping the picture', () => {
  it('goes to the next channel on a flick left, the previous on a flick right', () => {
    expect(swipeDirection(-120, 10, 200)).toBe(1);
    expect(swipeDirection(120, -10, 200)).toBe(-1);
  });

  it('leaves a tap, a slow drag and a page scroll alone', () => {
    expect(swipeDirection(-20, 0, 100)).toBeNull(); // a tap that wobbled
    expect(swipeDirection(-120, 0, 900)).toBeNull(); // too slow to be a flick
    expect(swipeDirection(-80, 200, 200)).toBeNull(); // mostly up the page: scrolling
    expect(swipeDirection(-80, 60, 200)).toBeNull(); // not clearly sideways
  });
});
