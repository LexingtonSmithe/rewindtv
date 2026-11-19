// The viewer's own settings for the site (P400, customise.html): the set's sounds, how strong the CRT effects are,
// the theme, and whether the site dresses for the season (lib/season.ts). Kept in localStorage under `customise`; the shared head (partials/head.html) applies the theme and
// the CRT strength before first paint, and this applies them again whenever they change.

export const THEMES = [
  { id: 'theme_1', swatch: ['#3a3a40', '#000000', '#0000d0'] },
  { id: 'theme_2', swatch: ['#ece6da', '#c8102e', '#d8c7a5'] },
  { id: 'theme_3', swatch: ['#000000', '#0f3a18', '#a8ff1a'] },
  { id: 'theme_4', swatch: ['#000000', '#a81218', '#ffcf00'] },
  { id: 'theme_5', swatch: ['#f9d5e2', '#c43a6a', '#ffb6c8'] },
  { id: 'theme_6', swatch: ['#1f3d2b', '#6b1e24', '#5c3a1e'] },
  { id: 'theme_7', swatch: ['#e3a82b', '#5a3a22', '#1f4466'] },
  { id: 'theme_8', swatch: ['#b8006f', '#00f0ff', '#fff200'] },
  { id: 'theme_9', swatch: ['#000000', '#b026ff', '#ff5a8f'] },
] as const;

export type ThemeId = (typeof THEMES)[number]['id'];

/** The default: the teletext look, the `:root` values in base.css, with no `data-theme` set. */
export const DEFAULT_THEME: ThemeId = 'theme_1';

export interface Customise {
  /** The set's own sounds (the snow's hiss, the clunk of changing channel). */
  sounds: boolean;
  /** Their volume, 0 to 100; 50 is the level they were made at. */
  soundVolume: number;
  /** How strong the CRT effects are (scanlines, flicker, grain, the tube's glow), 0 to 100. */
  crt: number;
  theme: ThemeId;
  /** The season's touches (lib/season.ts): a hat on the set at Christmas, bats on the teletext pages in October. */
  seasonal: boolean;
}

export const DEFAULTS: Readonly<Customise> = {
  sounds: true,
  soundVolume: 50,
  crt: 100,
  theme: DEFAULT_THEME,
  seasonal: true,
};

const KEY = 'customise';

const percent = (v: unknown, fallback: number): number =>
  typeof v === 'number' && Number.isFinite(v) ? Math.max(0, Math.min(100, Math.round(v))) : fallback;

export const isTheme = (v: unknown): v is ThemeId => THEMES.some((t) => t.id === v);

/** Whatever was stored, made sound: anything missing or wrong takes its default. */
export function parseCustomise(raw: unknown): Customise {
  const o = (raw && typeof raw === 'object' ? raw : {}) as Record<string, unknown>;
  return {
    sounds: typeof o.sounds === 'boolean' ? o.sounds : DEFAULTS.sounds,
    soundVolume: percent(o.soundVolume, DEFAULTS.soundVolume),
    crt: percent(o.crt, DEFAULTS.crt),
    theme: isTheme(o.theme) ? o.theme : DEFAULTS.theme,
    seasonal: typeof o.seasonal === 'boolean' ? o.seasonal : DEFAULTS.seasonal,
  };
}

/** Storage can be unavailable (private windows): then it's the defaults, and changes last only for the page. */
export function loadCustomise(): Customise {
  try {
    const v = localStorage.getItem(KEY);
    return parseCustomise(v === null ? null : JSON.parse(v));
  } catch {
    return { ...DEFAULTS };
  }
}

export function saveCustomise(c: Customise): void {
  try {
    localStorage.setItem(KEY, JSON.stringify(c));
  } catch {
    /* not remembered, that's all */
  }
}

/** How loud the set's sounds play, as a multiple of the level they were made at (0 when off; 50% is 1). */
export function soundLevel(c: Customise): number {
  return c.sounds ? c.soundVolume / 50 : 0;
}

/** Puts the theme and the CRT strength on the page (`<html data-theme>`, `--crt`). */
export function applyCustomise(c: Customise, root: HTMLElement = document.documentElement): void {
  if (c.theme === DEFAULT_THEME) delete root.dataset.theme;
  else root.dataset.theme = c.theme;
  root.style.setProperty('--crt', String(c.crt / 100));
}
