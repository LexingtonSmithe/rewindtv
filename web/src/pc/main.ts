// Rewind PC (pc-tab, stage 1): a beige monitor showing a Windows 95 desktop of MS-DOS games. Opening one puts
// archive.org's emulator in a window, behind a DOS screen until the game is going (cover.ts). One game at a time.
import '../styles/base.css';
import '../styles/pc.css';
import { byId, el, headerMenu, prefersLessMotion } from '../lib/dom';
import { LOAD_FALLBACK, bootLines, coverSeconds, startLine } from './cover';
import { GAMES, type Game, detailsUrl, embedUrl, iconUrl } from './games';

const desktop = byId('desktop');
const win = byId('gameWindow');
const area = byId('gameArea');
const tasks = byId('tasks');

/** Ends the open game's timers and listeners; replaced on each open. */
let closeCurrent: () => void = () => {};

// ----- the desktop -----

for (const game of GAMES) {
  const li = el('li');
  const icon = el('button', 'icon');
  icon.type = 'button';
  icon.title = `${game.name} (${game.year})`;
  const img = el('img');
  img.src = iconUrl(game);
  img.alt = '';
  img.loading = 'lazy';
  img.width = 48;
  img.height = 48;
  icon.append(img, el('span', 'label', game.name));

  // A click selects, a double-click or Enter opens, a tap on a touch screen opens (R3.3)
  let touched = false;
  icon.addEventListener('pointerup', (e) => (touched = e.pointerType === 'touch'));
  icon.addEventListener('click', (e) => {
    if (e.detail === 0 || touched) open(game);
    else select(icon);
  });
  icon.addEventListener('dblclick', () => open(game));
  li.append(icon);
  desktop.append(li);
}

function select(icon: HTMLElement): void {
  desktop.querySelectorAll('.icon.selected').forEach((i) => i.classList.remove('selected'));
  icon.classList.add('selected');
  icon.focus();
}

// A click on the desktop itself clears the selection
desktop.addEventListener('click', (e) => {
  if (e.target === desktop) desktop.querySelectorAll('.icon.selected').forEach((i) => i.classList.remove('selected'));
});

// ----- the game window -----

function open(game: Game): void {
  closeCurrent();
  byId('gameTitle').textContent = `${game.name} - MS-DOS Prompt`;

  const foot = byId('gameFoot');
  foot.replaceChildren(`${game.name} · ${game.year} · `);
  const link = el('a', '', 'Runs on archive.org');
  link.href = detailsUrl(game);
  link.target = '_blank';
  link.rel = 'noopener';
  foot.append(link);

  const frame = el('iframe');
  frame.src = embedUrl(game);
  frame.title = `${game.name}, on archive.org's emulator`;
  frame.allow = 'fullscreen';
  frame.allowFullscreen = true;
  const cover = coverOver(game, frame);
  area.replaceChildren(frame, cover.node);

  const task = el('button', 'task', game.name);
  task.type = 'button';
  task.addEventListener('click', () => frame.focus());
  tasks.replaceChildren(task);

  win.hidden = false;
  closeCurrent = () => {
    cover.stop();
    area.replaceChildren(); // the iframe goes, and the game with it
    tasks.replaceChildren();
    win.hidden = true;
    closeCurrent = () => {};
  };
}

byId('gameClose').addEventListener('click', () => closeCurrent());

// ----- the DOS cover (R4a) -----

function coverOver(game: Game, frame: HTMLIFrameElement): { node: HTMLElement; stop: () => void } {
  const node = el('div', 'dos');
  const text = el('pre', 'dos-text');
  node.append(text);
  const still = prefersLessMotion();
  const timers: number[] = [];
  const later = (fn: () => void, ms: number) => timers.push(window.setTimeout(fn, ms));
  let loaded = false;
  let booted = false;
  let phase: 'boot' | 'ready' | 'run' | 'gone' = 'boot';

  const show = (s: string) => {
    text.textContent = s;
    text.scrollTop = text.scrollHeight;
  };

  // 1. booting: the lines scroll up while the embed loads
  const lines = bootLines(game);
  let shown = 0;
  const step = () => {
    shown += 1;
    show(lines.slice(0, shown).join('\n'));
    if (shown < lines.length) later(step, 90 + Math.random() * 140);
    else {
      booted = true;
      ready();
    }
  };
  if (still) {
    show(lines.join('\n'));
    booted = true;
  } else step();

  frame.addEventListener('load', () => {
    loaded = true;
    ready();
  });

  // archive.org slow to answer: offer its own page
  later(() => {
    if (loaded || phase !== 'boot') return;
    const slow = el('p', 'dos-slow', 'archive.org is slow to answer. ');
    const a = el('a', '', 'Open it there');
    a.href = detailsUrl(game);
    a.target = '_blank';
    a.rel = 'noopener';
    slow.append(a);
    node.append(slow);
  }, LOAD_FALLBACK * 1000);

  // 2. ready: clicks pass through the cover to archive.org's own start button
  function ready(): void {
    if (!loaded || !booted || phase !== 'boot') return;
    phase = 'ready';
    node.querySelector('.dos-slow')?.remove();
    node.classList.add('through');
    show(`${lines.join('\n')}\n${startLine(game)}\n\n`);
    text.append(el('span', 'dos-prompt', 'CLICK TO START'));
  }

  // 3. started: the click went into the frame (the page loses focus to it), so the game is on its way
  const onBlur = () => {
    window.setTimeout(() => {
      if (phase !== 'ready' || document.activeElement !== frame) return;
      phase = 'run';
      node.classList.remove('through');
      const base = `${lines.join('\n')}\n${startLine(game)}\n\nLoading`;
      let dots = 0;
      show(base);
      if (!still) timers.push(window.setInterval(() => show(base + '.'.repeat((dots = (dots + 1) % 4))), 400));
      later(reveal, coverSeconds(game.size) * 1000);
    }, 0);
  };
  window.addEventListener('blur', onBlur);

  // a click ends the wait sooner
  node.addEventListener('click', () => {
    if (phase === 'run') reveal();
  });

  function reveal(): void {
    if (phase === 'gone') return;
    phase = 'gone';
    stop();
    node.classList.add('gone');
    window.setTimeout(() => node.remove(), still ? 0 : 400);
    frame.focus();
  }

  function stop(): void {
    timers.forEach((t) => {
      clearTimeout(t);
      clearInterval(t);
    });
    window.removeEventListener('blur', onBlur);
  }

  return { node, stop };
}

// ----- the taskbar -----

function tick(): void {
  byId('pcClock').textContent = new Date().toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' });
}
tick();
setInterval(tick, 5000);

// Start does nothing yet (its menu is stage 2)
byId('startButton').addEventListener('click', (e) => e.preventDefault());

headerMenu();
