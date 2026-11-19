// The cover over a Flash item's window, as a browser's plug-in box of the time: a grey box with the item's name, a
// loading bar from the loader's real progress, then "CLICK TO PLAY" with its keys. A key or a click lifts it, lets
// the sound out and starts it (it's held paused till then: emulator.ts).
import { el, prefersLessMotion } from '../lib/dom';
import { type Flash, kindText, loaded } from './flash';

/** The window's cover, whichever kind (main.ts's DOS cover has the same shape). */
export interface Cover {
  node: HTMLElement;
  progress: (lines: string[]) => void;
  ready: () => void;
  failed: (why: string) => void;
  onStart: () => void;
  stop: () => void;
}

export function flashCover(item: Flash, link: (text: string) => HTMLAnchorElement): Cover {
  const node = el('div', 'plug');
  const box = el('div', 'plug-box');
  const name = el('p', 'plug-name', item.name);
  const what = el('p', 'plug-what', `${kindText(item.kind)} · ${item.year}`);
  const bar = el('div', 'plug-bar');
  const fill = el('span', 'plug-fill');
  bar.append(fill);
  bar.setAttribute('role', 'progressbar');
  bar.setAttribute('aria-label', 'Loading');
  bar.setAttribute('aria-valuemin', '0');
  bar.setAttribute('aria-valuemax', '100');
  const says = el('p', 'plug-says', 'Loading...');
  box.append(name, what, bar, says);
  node.append(box);
  node.tabIndex = -1;
  let phase: 'loading' | 'ready' | 'gone' | 'failed' = 'loading';

  const cover: Cover = {
    node,
    progress: (lines) => {
      const part = loaded(lines);
      if (part === null || phase !== 'loading') return;
      const pc = Math.round(part * 100);
      fill.style.width = `${pc}%`;
      bar.setAttribute('aria-valuenow', String(pc));
      says.textContent = `Loading... ${pc}%`;
    },
    ready: () => {
      if (phase !== 'loading') return;
      phase = 'ready';
      bar.remove();
      says.replaceChildren(el('span', 'plug-play', 'CLICK TO PLAY'));
      const keys = el('table', 'plug-keys');
      for (const [key = '', does = ''] of item.keys) {
        const tr = el('tr');
        tr.append(el('th', '', key), el('td', '', does));
        keys.append(tr);
      }
      box.append(keys);
      node.classList.add('ready');
      node.focus();
    },
    failed: (why) => {
      if (phase !== 'loading') return;
      phase = 'failed';
      bar.remove();
      says.replaceChildren(`${why} `, link('Play it on archive.org'));
    },
    onStart: () => {},
    stop: () => document.removeEventListener('keydown', onKey),
  };

  const start = () => {
    if (phase !== 'ready') return;
    phase = 'gone';
    cover.stop();
    node.classList.add('gone');
    window.setTimeout(() => node.remove(), prefersLessMotion() ? 0 : 300);
    cover.onStart();
  };
  const onKey = (e: KeyboardEvent) => {
    if (phase !== 'ready' || e.ctrlKey || e.metaKey || e.altKey) return;
    if (e.target instanceof Element && e.target.closest('.dialog')) return; // a key in the Keys box
    e.preventDefault();
    start();
  };
  node.addEventListener('click', start);
  document.addEventListener('keydown', onKey);
  return cover;
}
