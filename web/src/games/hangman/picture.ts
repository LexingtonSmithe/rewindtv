// No Signal's picture (teletext-games R12, design 11.3): a test card of our own in teletext blocks (colour bars, a
// circle, a grey step and the channel's name), seven bands deep. Each wrong letter covers one more band with still
// snow; at seven the set says NO SIGNAL. Not any broadcaster's card: ours.
import { el } from '../../lib/dom';
import { MISSES } from './game';

/** Which band each wrong letter snows over, in turn (scattered, so the card fades rather than wipes). */
export const BAND_ORDER = [3, 0, 5, 1, 6, 2, 4] as const;

const BARS = ['white', 'yellow', 'cyan', 'green', 'magenta', 'red', 'blue', 'black'] as const;

function band(i: number): HTMLElement {
  const b = el('div', `tc-band tc-band-${i}`);
  if (i <= 1) for (const c of BARS) b.append(el('span', `tc-bar tc-${c}`));
  else if (i === 5) for (let s = 0; s < 6; s++) b.append(el('span', `tc-step tc-step-${s}`));
  else if (i === 6) b.append(el('span', 'tc-name', 'rewind[tv]'));
  else b.append(el('span', 'tc-grid'));
  return b;
}

/** The card with `misses` bands snowed over. */
export function picture(misses: number): HTMLElement {
  const card = el('div', 'test-card');
  card.setAttribute('role', 'img');
  const n = Math.min(Math.max(misses, 0), MISSES);
  card.setAttribute('aria-label', n >= MISSES ? 'No signal' : `${n} of ${MISSES} wrong letters`);
  const snowed = new Set<number>(BAND_ORDER.slice(0, n));
  for (let i = 0; i < MISSES; i++) {
    const b = band(i);
    if (snowed.has(i)) b.classList.add('snow');
    card.append(b);
  }
  card.append(el('span', 'tc-circle'));
  if (n >= MISSES) {
    card.classList.add('lost');
    card.append(el('span', 'tc-nosignal', 'NO SIGNAL'));
  }
  return card;
}
