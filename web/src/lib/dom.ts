import { dressForSeason } from './season';
import { installPageKeys } from './teletext';
import { PROFILES, chooseProfile, currentProfile } from './profile';
import type { Chapter } from './schedule';
import { type FavTarget, isFav, toggleEpisodeFav, toggleTitleFav } from './stars';

/** An element that must be in the page. */
export function byId<T extends HTMLElement = HTMLElement>(id: string): T {
  const el = document.getElementById(id);
  if (!el) throw new Error(`#${id} is missing from the page`);
  return el as T;
}

/** A new element with a class and text. */
export function el<K extends keyof HTMLElementTagNameMap>(tag: K, className = '', text = ''): HTMLElementTagNameMap[K] {
  const e = document.createElement(tag);
  if (className) e.className = className;
  if (text) e.textContent = text;
  return e;
}

/** Phone width, where the guides list one channel at a time (the 600px breakpoint the stylesheets use). */
const NARROW = '(max-width: 600px)';

export function isNarrow(): boolean {
  return typeof matchMedia === 'function' && matchMedia(NARROW).matches;
}

/** Whether the viewer has asked their system for less motion: the static is drawn still, nothing glides. */
export function prefersLessMotion(): boolean {
  return typeof matchMedia === 'function' && matchMedia('(prefers-reduced-motion: reduce)').matches;
}

/** Calls `then` whenever the page crosses into or out of phone width. */
export function onNarrowChange(then: () => void): void {
  if (typeof matchMedia === 'function') matchMedia(NARROW).addEventListener('change', then);
}

/** The channel tabs over a one-channel list: `chosen` highlighted, `watching` marked, `pick` called on a click. */
export function channelTabs(
  channels: readonly number[],
  chosen: number,
  watching: number | null,
  pick: (n: number) => void,
): HTMLElement {
  const tabs = el('div', 'chtabs');
  tabs.setAttribute('role', 'tablist');
  for (const n of channels) {
    const tab = el('button', n === watching ? 'watching' : '', String(n));
    tab.setAttribute('role', 'tab');
    tab.setAttribute('aria-selected', String(n === chosen));
    tab.title = `Channel ${n}'s listings`;
    tab.addEventListener('click', () => pick(n));
    tabs.append(tab);
  }
  return tabs;
}

/** A programme summary, with "— via Wikipedia" linking to where it came from. */
export function setSummary(target: HTMLElement, c: Partial<Chapter>, fallback = ''): void {
  target.textContent = c.summary || fallback;
  if (c.summary && c.source) {
    const link = el('a', '', c.source);
    link.href = c.link || '#';
    link.target = '_blank';
    link.rel = 'noopener';
    const small = el('small', '', ' — via ');
    small.append(link);
    target.append(small);
  }
}

/** Settings remembered per browser; storage can be unavailable (private windows), so both sides fail quietly. */
export const settings = {
  load<T>(key: string, fallback: T): T {
    try {
      const v = localStorage.getItem(key);
      return v === null ? fallback : (JSON.parse(v) as T);
    } catch {
      return fallback;
    }
  },
  save(key: string, value: unknown): void {
    try {
      localStorage.setItem(key, JSON.stringify(value));
    } catch {
      /* not remembered, that's all */
    }
  },
};

/** Keeps every `.tt-date` and `.tt-clock` on the page showing today and the time. */
export function startClock(): void {
  const tick = () => {
    const d = new Date();
    const day = d.toLocaleDateString('en-GB', { weekday: 'short', day: '2-digit', month: 'short' }).replace(',', '');
    document.querySelectorAll('.tt-date').forEach((e) => (e.textContent = day));
    document.querySelectorAll('.tt-clock').forEach((e) => (e.textContent = d.toLocaleTimeString('en-GB')));
  };
  tick();
  setInterval(tick, 1000);
}

/**
 * A favourite (star) button for a title or one of its episodes: favouriting makes the TV change to it as it starts.
 * A target with `ep` favourites that episode; without, the whole show. A disabled target shows the star but can't be
 * toggled (a catalogue title the current preset doesn't carry).
 */
export function starButton(target: FavTarget): HTMLButtonElement {
  const b = el('button', 'star', '★');
  const toggle = () =>
    target.onToggle
      ? target.onToggle()
      : target.ep === undefined
        ? toggleTitleFav(target.presetId, target.key)
        : toggleEpisodeFav(target.presetId, target.key, target.ep);
  const show = (on: boolean) => {
    b.setAttribute('aria-pressed', String(on));
    b.title = on
      ? 'Favourited: the TV will change to this as it starts. Click to remove'
      : 'Favourite: change to this as it starts';
    b.setAttribute('aria-label', on ? `Remove favourite ${target.label}` : `Favourite ${target.label}`);
  };
  show(isFav(target.presetId, target.key, target.ep));
  if (target.disabled) {
    b.disabled = true;
    b.title = 'Not in this schedule: favourite it where it’s shown';
    b.setAttribute('aria-label', `${target.label} is not in this schedule`);
  } else {
    b.addEventListener('click', (e) => {
      e.stopPropagation(); // not a click on the programme behind it
      show(toggle());
    });
  }
  return b;
}

/**
 * The header's menus (each a <details>), which close when you click anywhere else: Teletext, and the profile menu,
 * whose button is the profile on now and whose list is every profile, the one on now ticked. Every page calls it, so
 * it also puts on the season (lib/season.ts).
 */
export function headerMenu(): void {
  installPageKeys();
  dressForSeason(prefersLessMotion());
  const menu = document.getElementById('profileMenu');
  if (menu) {
    const now = currentProfile();
    const summary = menu.querySelector('summary');
    // Off on the video shop's pages (build/partials presetsOff): it shows the preset but won't open
    const off = menu.getAttribute('aria-disabled') === 'true';
    if (summary) {
      summary.textContent = now.name;
      summary.title = off ? `Schedule: ${now.name}. Change it from the TV` : `Schedule: ${now.name}. Choose another`;
      summary.setAttribute(
        'aria-label',
        off ? `Schedule: ${now.name}. Not used here` : `Schedule: ${now.name}. Choose another schedule`,
      );
      if (off) summary.addEventListener('click', (e) => e.preventDefault());
    }
    menu.querySelector('.menu-items')?.replaceChildren(
      ...PROFILES.map((p) => {
        const b = el('button', '', p.name);
        b.type = 'button';
        if (p.id === now.id) {
          // on now: ticked, and choosing it again just closes the menu
          b.setAttribute('aria-current', 'true');
          b.addEventListener('click', () => menu.removeAttribute('open'));
        } else {
          b.addEventListener('click', () => chooseProfile(p.id));
        }
        return b;
      }),
    );
  }
  document.addEventListener('click', (e) => {
    document.querySelectorAll<HTMLDetailsElement>('details.menu[open]').forEach((menu) => {
      if (!menu.contains(e.target as Node)) menu.removeAttribute('open');
    });
  });
}
