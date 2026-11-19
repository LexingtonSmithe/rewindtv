// The season's shapes falling behind the video shop's shelves and the teletext pages (owner, 19 Nov 2026): snowflakes
// at Christmas, bats in Spooktober, hearts for Valentine's, eggs at Easter, suns in the summer (the shop only). Simple
// shapes of our own, drawn in the season's colour, each falling from the top and faded out by two-thirds of the way
// down (base.css's `fall`). Not with less motion.
import { seeded } from './seeded';

/** Each season's shape, a 24×24 SVG drawn in `currentColor`. */
export const SHAPES: Readonly<Record<string, string>> = {
  christmas:
    '<g stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M12 2v20M3.3 7l17.4 10M3.3 17L20.7 7"/>' +
    '<path d="M9 4l3 2 3-2M9 20l3-2 3 2"/></g>',
  spooktober:
    // Wings swept up to their tips, a scalloped trailing edge, a small head with two pointed ears, hardly any body (owner, 19 Nov 2026)
    '<path fill="currentColor" d="M.6 7.5Q5 11 10.6 10.2L10.6 7.2 11.5 8.8Q12 8.6 12.5 8.8L13.4 7.2 13.4 10.2' +
    'Q19 11 23.4 7.5Q21.4 10.5 21.8 14.6Q19.6 12.6 17.4 14.4Q15.3 12.6 13.2 14.8Q12 15.6 10.8 14.8' +
    'Q8.7 12.6 6.6 14.4Q4.4 12.6 2.2 14.6Q2.6 10.5.6 7.5Z"/>',
  valentines:
    '<path fill="currentColor" d="M12 21s-7.5-4.6-9.6-9.3C.9 8.2 3 4.5 6.6 4.5c2.2 0 3.6 1.3 5.4 3.3 1.8-2 3.2-3.3 ' +
    '5.4-3.3 3.6 0 5.7 3.7 4.2 7.2C19.5 16.4 12 21 12 21z"/>',
  easter:
    '<ellipse cx="12" cy="13" rx="7" ry="9" fill="currentColor"/>' +
    '<path d="M5.5 11l2.2-1.6 2.2 1.6 2.1-1.6 2.1 1.6 2.2-1.6 2.2 1.6" stroke="#000" stroke-width="1.3" fill="none" opacity=".45"/>',
  summer:
    '<circle cx="12" cy="12" r="5" fill="currentColor"/><g stroke="currentColor" stroke-width="2" stroke-linecap="round">' +
    '<path d="M12 1.5v3M12 19.5v3M1.5 12h3M19.5 12h3M4.6 4.6l2.1 2.1M17.3 17.3l2.1 2.1M4.6 19.4l2.1-2.1M17.3 6.7l2.1-2.1"/></g>',
};

/** How many fall at once (owner, 19 Nov 2026: up from 24, a tad more). */
export const FLAKES = 32;

/** One falling shape: where it starts across (%), its size (px), how long a fall takes and how far into one it is at
 * load (s; negative, so the shapes are already falling when the page opens), its drift sideways (px) and spin (deg). */
export interface Flake {
  left: number;
  size: number;
  duration: number;
  delay: number;
  drift: number;
  spin: number;
}

/** The shapes' places and paces, the same for a season every visit. */
export function flakes(season: string, count = FLAKES): Flake[] {
  const rng = seeded(`falling:${season}`);
  return Array.from({ length: count }, () => {
    const duration = 9 + rng() * 8;
    return {
      left: Math.round(rng() * 1000) / 10,
      size: Math.round(14 + rng() * 16),
      duration: Math.round(duration * 10) / 10,
      delay: -Math.round(rng() * duration * 10) / 10,
      drift: Math.round((rng() - 0.5) * 80),
      spin:
        season === 'christmas' || season === 'summer'
          ? Math.round((rng() - 0.5) * 360)
          : Math.round((rng() - 0.5) * 40),
    };
  });
}

/** Fill `layer` with `count` of the season's falling shapes (empty it out of season, for a season with no shape, or
 * with less motion). */
export function fall(layer: HTMLElement, season: string | null, lessMotion: boolean, count = FLAKES): void {
  layer.replaceChildren();
  const shape = season ? SHAPES[season] : undefined;
  layer.hidden = !shape || lessMotion;
  if (!shape || lessMotion || !season) return;
  layer.dataset.season = season;
  for (const f of flakes(season, count)) {
    const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    svg.setAttribute('viewBox', '0 0 24 24');
    svg.setAttribute('class', 'flake');
    svg.style.cssText =
      `left:${f.left}%;width:${f.size}px;height:${f.size}px;animation-duration:${f.duration}s;` +
      `animation-delay:${f.delay}s;--drift:${f.drift}px;--spin:${f.spin}deg`;
    svg.innerHTML = shape; // (our own constant shapes, never page data)
    layer.append(svg);
  }
}
