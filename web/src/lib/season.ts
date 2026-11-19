// The whole site dressed for the season (owner, 19 Nov 2026: "the whole site should feel festive or spooky, a little
// santa hat on the desktop or a pumpkin in the background"). Every page works the season out for itself from today's
// date in the UK, by the video shop's windows taken a day at a time (library/vhs.SEASONS): Valentine's on 14 February,
// Easter from Good Friday to Easter Monday, Spooktober all October and Christmas all December. The shop's summer has
// no touches outside the shop (owner's choice). `headerMenu` puts it on as `<html data-season>`, with a small touch of
// our own on each page: a prop on the logo; a Santa hat, pumpkin, heart or chick on the TV and the VCR; a motif on the
// Rewind PC's desktop (and a hat on its monitor at Christmas); and the season's shapes falling behind every other
// page (lib/falling.ts). Customise (P400) turns it off; `?season=christmas` on any page previews one (`none` previews
// none). Nothing moves with less motion: the props are still, and nothing falls.
import { loadCustomise } from './customise';
import { SHAPES, fall } from './falling';

export const SITE_SEASONS = ['valentines', 'easter', 'spooktober', 'christmas'] as const;
export type SiteSeason = (typeof SITE_SEASONS)[number];

const isSiteSeason = (v: string): v is SiteSeason => (SITE_SEASONS as readonly string[]).includes(v);

/** A day's date: the month is 1–12. */
export interface Day {
  year: number;
  month: number;
  day: number;
}

/** Easter Sunday (Gregorian), by the anonymous algorithm (Meeus/Jones/Butcher), as library/vhs.easter does. */
export function easterSunday(year: number): Day {
  const a = year % 19;
  const b = Math.floor(year / 100);
  const c = year % 100;
  const d = Math.floor(b / 4);
  const e = b % 4;
  const f = Math.floor((b + 8) / 25);
  const g = Math.floor((b - f + 1) / 3);
  const h = (19 * a + b - d - g + 15) % 30;
  const i = Math.floor(c / 4);
  const k = c % 4;
  const m = (32 + 2 * e + 2 * i - h - k) % 7;
  const n = Math.floor((a + 11 * h + 22 * m) / 451);
  const t = h + m - 7 * n + 114;
  return { year, month: Math.floor(t / 31), day: (t % 31) + 1 };
}

/** Days since 1 January 1970, for comparing dates. */
const dayNumber = (d: Day): number => Date.UTC(d.year, d.month - 1, d.day) / 86_400_000;

/** The season a UK day falls in, or null. */
export function seasonOn(d: Day): SiteSeason | null {
  if (d.month === 12) return 'christmas';
  if (d.month === 10) return 'spooktober';
  if (d.month === 2 && d.day === 14) return 'valentines';
  const fromEaster = dayNumber(d) - dayNumber(easterSunday(d.year));
  if (fromEaster >= -2 && fromEaster <= 1) return 'easter';
  return null;
}

/** Today's date in the UK (BST or GMT, whichever is in force). */
export function ukDay(now: Date): Day {
  const parts = new Intl.DateTimeFormat('en-GB', {
    timeZone: 'Europe/London',
    year: 'numeric',
    month: 'numeric',
    day: 'numeric',
  }).formatToParts(now);
  const part = (type: string): number => Number(parts.find((p) => p.type === type)?.value);
  return { year: part('year'), month: part('month'), day: part('day') };
}

/**
 * A season to preview from the page's address: `?season=christmas` (any case), or `?season=none` for none. The shop's
 * summer is a season with no touches here, so it previews none. Undefined when the address asks for nothing we know.
 */
export function previewSiteSeason(search: string): SiteSeason | null | undefined {
  const asked = new URLSearchParams(search).get('season')?.toLowerCase() ?? '';
  if (isSiteSeason(asked)) return asked;
  if (asked === 'none' || asked === 'summer') return null;
  return undefined;
}

/** The season the site wears: a preview first, else today's in the UK, unless the viewer has turned it off. */
export function siteSeason(search: string, now: Date, on: boolean): SiteSeason | null {
  const preview = previewSiteSeason(search);
  if (preview !== undefined) return preview;
  return on ? seasonOn(ukDay(now)) : null;
}

// ---------- the props: our own drawings, coloured from base.css's tokens ----------

const fill = (token: string): string => `style="fill:var(${token})"`;

/** A Santa hat, its tip flopped over to the right. */
const HAT =
  '<svg viewBox="0 0 48 40">' +
  `<path ${fill('--prop-red')} d="M6 30C8 14 18 4 32 5c8 1 12 7 12 14h-5c-1-5-4-7-8-6 5 5 7 11 9 17z"/>` +
  `<circle ${fill('--prop-white')} cx="42" cy="20" r="5"/>` +
  `<rect ${fill('--prop-white')} x="2" y="28" width="42" height="10" rx="5"/></svg>`;

/** A pumpkin with a grin. */
const PUMPKIN =
  '<svg viewBox="0 0 48 44">' +
  `<path ${fill('--prop-stalk')} d="M22 14c0-6 2-10 7-12l2 3c-4 2-5 5-5 9z"/>` +
  `<ellipse ${fill('--prop-orange')} cx="15" cy="28" rx="12" ry="14"/>` +
  `<ellipse ${fill('--prop-orange')} cx="33" cy="28" rx="12" ry="14"/>` +
  `<ellipse ${fill('--prop-orange-deep')} cx="24" cy="28" rx="10" ry="15"/>` +
  `<g ${fill('--prop-dark')}><path d="M12 24l5-6 4 6zM27 24l4-6 5 6z"/>` +
  '<path d="M10 31c4 6 24 6 28 0l-3 2-3-2-3 3-3-3-3 3-3-3-3 2-3-2z"/></g></svg>';

/** A heart, the shop's Valentine's shape. */
const HEART = `<svg viewBox="0 0 24 24" ${fill('--season-love')}>${SHAPES.valentines ?? ''}</svg>`.replace(
  'fill="currentColor"',
  '',
);

/** A chick hatching from its egg. */
const CHICK =
  '<svg viewBox="0 0 40 40">' +
  `<circle ${fill('--prop-yellow')} cx="20" cy="15" r="9"/>` +
  `<circle ${fill('--prop-dark')} cx="23" cy="13" r="1.5"/>` +
  `<path ${fill('--prop-orange')} d="M28 14l6 2-6 2z"/>` +
  `<path ${fill('--prop-white')} d="M5 21l5 4 5-5 5 5 5-5 5 5 5-4c1 10-6 17-15 17S4 31 5 21z"/></svg>`;

/** What sits on the TV set (and the VCR's screen), and on the logo. */
export const SET_PROPS: Readonly<Record<SiteSeason, string>> = {
  christmas: HAT,
  spooktober: PUMPKIN,
  valentines: HEART,
  easter: CHICK,
};

/** The Rewind PC's desktop motif: the season's shape, large and faint, low on the right; a pumpkin for Spooktober. */
export const WALLPAPERS: Readonly<Record<SiteSeason, string>> = {
  christmas: `<svg viewBox="0 0 24 24">${SHAPES.christmas ?? ''}</svg>`,
  spooktober: PUMPKIN,
  valentines: `<svg viewBox="0 0 24 24">${SHAPES.valentines ?? ''}</svg>`,
  easter: `<svg viewBox="0 0 24 24">${SHAPES.easter ?? ''}</svg>`,
};

/** How many shapes fall behind a teletext page: fewer than the shop's, so they stay in the background. */
export const PAGE_FLAKES = 16;

/** A prop: an `aria-hidden` element holding one of our own constant drawings (never page data). */
function prop(where: string, svg: string): HTMLElement {
  const span = document.createElement('span');
  span.className = `season-prop ${where}`;
  span.setAttribute('aria-hidden', 'true');
  span.innerHTML = svg;
  return span;
}

/**
 * Dresses the page for `season` (or undresses it, for null), each time from scratch, so Customise can switch it on
 * and off. Which touches a page gets follows what's on it: the logo; a TV set (`#player .tv`); the PC's screen and
 * monitor; and on any other page, but the video shop (which has its own, `#falling`), the falling shapes.
 */
export function dress(season: SiteSeason | null, lessMotion: boolean, doc: Document = document): void {
  const root = doc.documentElement;
  doc.querySelectorAll('.season-prop, .site-falling').forEach((e) => e.remove());
  if (!season) {
    delete root.dataset.season;
    return;
  }
  root.dataset.season = season;
  doc.querySelector('header .mosaic')?.append(prop('on-logo', SET_PROPS[season]));
  const player = doc.querySelector('#player');
  if (player?.querySelector('.tv')) player.append(prop('on-set', SET_PROPS[season]));
  const screen = doc.querySelector('.pc .screen');
  if (screen) {
    screen.prepend(prop('wallpaper', WALLPAPERS[season]));
    if (season === 'christmas') doc.querySelector('.pc .monitor')?.append(prop('on-monitor', HAT));
  }
  if (!player && !screen && !doc.getElementById('falling') && doc.body) {
    const layer = doc.createElement('div');
    layer.className = 'falling site-falling';
    layer.setAttribute('aria-hidden', 'true');
    fall(layer, season, lessMotion, PAGE_FLAKES);
    if (!layer.hidden) doc.body.prepend(layer);
  }
}

/** Puts the season on the page, by the address, today's date and the viewer's Customise setting. */
export function dressForSeason(lessMotion: boolean): void {
  dress(siteSeason(location.search, new Date(), loadCustomise().seasonal), lessMotion);
}
