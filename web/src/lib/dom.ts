import { PROFILES, chooseProfile, currentProfile } from './profile';
import type { Chapter } from './schedule';
import { type Star, isStarred, toggleStar } from './stars';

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

/** A star button for a programme: starred, the TV changes to it as it starts. */
export function starButton(star: Star): HTMLButtonElement {
  const b = el('button', 'star', '★');
  const show = (on: boolean) => {
    b.setAttribute('aria-pressed', String(on));
    b.title = on
      ? 'Starred: the TV will change to this as it starts. Click to unstar'
      : 'Star: change to this as it starts';
    b.setAttribute('aria-label', on ? `Unstar ${star.title}` : `Star ${star.title}`);
  };
  show(isStarred(star.channel, star.start));
  b.addEventListener('click', (e) => {
    e.stopPropagation(); // not a click on the programme behind it
    show(toggleStar(star));
  });
  return b;
}

/**
 * The header's menus (each a <details>), which close when you click anywhere else: Teletext, and the profile menu,
 * whose button is the profile on now and whose list is the others to change to.
 */
export function headerMenu(): void {
  const menu = document.getElementById('profileMenu');
  if (menu) {
    const now = currentProfile();
    const summary = menu.querySelector('summary');
    if (summary) {
      summary.textContent = now.name;
      summary.title = `Schedule: ${now.name}. Choose another`;
      summary.setAttribute('aria-label', `Schedule: ${now.name}. Choose another schedule`);
    }
    menu.querySelector('.menu-items')?.replaceChildren(
      ...PROFILES.filter((p) => p.id !== now.id).map((p) => {
        const b = el('button', '', p.name);
        b.type = 'button';
        b.addEventListener('click', () => chooseProfile(p.id));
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
