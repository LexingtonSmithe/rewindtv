// rewind[pc] (pc-tab): a beige monitor on a desktop case, booting (boot.ts) into a Windows 95 desktop of our own programs
// (programs.ts: Minefield and Doodle), a Flash folder (flash.ts) and MS-DOS games. Opening a game runs archive.org's emulator in a window of ours
// (emulator.ts), behind a DOS screen until the game is going (cover.ts). One window at a time.
import '../styles/base.css';
import '../styles/pc.css';
import { byId, el, headerMenu, prefersLessMotion } from '../lib/dom';
import { BOOT_END, bootScreen, bootsOnLoad } from './boot';
import { SLOW_NOTE, bootLines, dosProgress, keyLines, startLine } from './cover';
import { type Running, frameDoc, runIn } from './emulator';
import { GAMES, type Game, detailsUrl, iconUrl } from './games';
import { FLASH, FOLDER_ICON, type Flash } from './flash';
import { type Cover, flashCover } from './flashCover';
import { PROGRAMS, type Program } from './programs';
import { gainOf } from './sound';
import { speakers } from './speakers';

const desktop = byId('desktop');
const win = byId('gameWindow');
const area = byId('gameArea');
const tasks = byId('tasks');
const pc = byId('pc');

/** The drive and disk lights, on while a game loads. */
function busy(on: boolean): void {
  pc.classList.toggle('busy', on);
}

/** Ends the open game; replaced on each open. */
let closeCurrent: () => void = () => {};
/** What's open (a game or one of our programs), for its Keys box and the speakers. */
interface Open {
  name: string;
  keys: string[][];
  keysFrom: string;
  focus: () => void;
  gain: (g: number) => void;
}
let current: Open | undefined;

// ----- the speakers: the open game's sound follows the knob and the mute -----

const sound = speakers((now) => current?.gain(gainOf(now)));

// ----- the desktop -----

function desktopIcon(name: string, title: string, src: string, opens: () => void): HTMLLIElement {
  const li = el('li');
  const icon = el('button', 'icon');
  icon.type = 'button';
  icon.title = title;
  const img = el('img');
  img.src = src;
  img.alt = '';
  img.loading = 'lazy';
  img.width = 48;
  img.height = 48;
  icon.append(img, el('span', 'label', name));

  // A click selects, a double-click or Enter opens, a tap on a touch screen opens (R3.3)
  let touched = false;
  icon.addEventListener('pointerup', (e) => (touched = e.pointerType === 'touch'));
  icon.addEventListener('click', (e) => {
    if (e.detail === 0 || touched) opens();
    else select(icon);
  });
  icon.addEventListener('dblclick', opens);
  li.append(icon);
  return li;
}

desktop.append(
  ...PROGRAMS.map((p) => desktopIcon(p.name, p.name, p.icon, () => openProgram(p))),
  desktopIcon('Flash', 'Flash: cartoons, toys and games', FOLDER_ICON, () => openFolder()),
  ...GAMES.map((g) => desktopIcon(g.name, `${g.name} (${g.year})`, iconUrl(g), () => open(g))),
);

function select(icon: HTMLElement): void {
  const where = icon.closest('ul') ?? desktop;
  where.querySelectorAll('.icon.selected').forEach((i) => i.classList.remove('selected'));
  icon.classList.add('selected');
  icon.focus();
}

// A click on the desktop itself clears the selection
desktop.addEventListener('click', (e) => {
  if (e.target === desktop) desktop.querySelectorAll('.icon.selected').forEach((i) => i.classList.remove('selected'));
});

// ----- the game window -----

function archiveLink(game: { id: string }, text: string): HTMLAnchorElement {
  const a = el('a', '', text);
  a.href = detailsUrl(game);
  a.target = '_blank';
  a.rel = 'noopener';
  return a;
}

/** Shows the window for what's opening: its title, foot and taskbar button; `close` ends it. */
function showWindow(
  o: Open,
  title: string,
  foot: (string | Node)[],
  body: Node[],
  kind: 'game' | 'flash' | 'program',
): void {
  byId('gameTitle').textContent = title;
  byId('gameFoot').replaceChildren(...foot);
  win.classList.toggle('program', kind === 'program');
  win.classList.toggle('flash', kind === 'flash');
  current = o;
  area.replaceChildren(...body);
  const task = el('button', 'task', o.name);
  task.type = 'button';
  task.addEventListener('click', () => o.focus());
  tasks.replaceChildren(task);
  win.hidden = false;
}

/** Ends what's open: its own clean-up, then the window. */
function closing(stop: () => void): () => void {
  return () => {
    stop();
    closeKeys(false);
    current = undefined;
    area.replaceChildren(); // a game's frame goes, and the game with it
    tasks.replaceChildren();
    win.hidden = true;
    busy(false);
    closeCurrent = () => {};
  };
}

/** Opens one of our programs: no frame, no cover, nothing to load. */
function openProgram(program: Program): void {
  closeCurrent();
  const app = program.start();
  const o: Open = { ...program, focus: app.focus, gain: () => {} };
  showWindow(o, program.title, [`${program.name} · Rewind 95`], [app.node], 'program');
  closeCurrent = closing(app.stop);
  app.focus();
}

/** Something archive.org's loader runs: a DOS game or a Flash item. */
interface Runnable {
  id: string;
  name: string;
  year: number;
  keys: string[][];
  keysFrom: string;
}

/** Opens the Flash folder: a window of the Flash items' icons, each opening as a game does. */
function openFolder(): void {
  closeCurrent();
  const list = el('ul', 'folder');
  list.setAttribute('aria-label', 'Flash');
  list.append(...FLASH.map((f) => desktopIcon(f.name, `${f.name} (${f.year})`, iconUrl(f), () => openFlash(f))));
  list.addEventListener('click', (e) => {
    if (e.target === list) list.querySelectorAll('.icon.selected').forEach((i) => i.classList.remove('selected'));
  });
  const node = el('div', 'app folder-app');
  node.append(list);
  const o: Open = {
    name: 'Flash',
    keys: [
      ['Tab', 'Move between the icons'],
      ['Enter', 'Open one'],
    ],
    keysFrom: 'Rewind 95',
    focus: () => list.querySelector<HTMLElement>('.icon')?.focus(),
    gain: () => {},
  };
  showWindow(o, 'Flash', [`${FLASH.length} object(s) · from archive.org`], [node], 'program');
  closeCurrent = closing(() => {});
  o.focus();
}

function open(game: Game): void {
  runItem(game, `${game.name} - MS-DOS Prompt`, 'game', coverOver(game));
}

function openFlash(item: Flash): void {
  const cover = flashCover(item, (text) => archiveLink(item, text));
  runItem(item, `${item.name} - Flash`, 'flash', cover);
}

/** Opens an item in archive.org's loader, behind its cover till it's going. */
function runItem(game: Runnable, title: string, kind: 'game' | 'flash', cover: Cover): void {
  closeCurrent();

  // A frame of our own (same origin), so the emulator is ours to drive and closing it ends the game
  const frame = el('iframe');
  frame.title = `${game.name}, on archive.org's emulator`;
  frame.allow = 'autoplay; fullscreen';
  frame.srcdoc = frameDoc(kind === 'game' ? 'sharp' : 'smooth');
  let running: Running | undefined;
  frame.addEventListener('load', () => {
    running = runIn(
      frame,
      game.id,
      {
        progress: cover.progress,
        running: () => {
          busy(false);
          cover.ready();
        },
        failed: (why) => {
          busy(false);
          cover.failed(why);
        },
      },
      gainOf(sound()),
    );
  });
  cover.onStart = () => running?.wake();
  const o: Open = {
    name: game.name,
    keys: game.keys,
    keysFrom: game.keysFrom,
    focus: () => (running ? running.focus() : frame.contentWindow?.focus()),
    gain: (g) => running?.gain(g),
  };
  const foot = [`${game.name} · ${game.year} · `, archiveLink(game, 'Runs on archive.org')];
  showWindow(o, title, foot, [frame, cover.node], kind);
  busy(true);
  closeCurrent = closing(() => {
    cover.stop();
    running?.stop();
  });
}

byId('gameClose').addEventListener('click', () => closeCurrent());

// ----- maximise: the game window fills the screen above the taskbar (kept for the next game, as Windows does) -----

const maxButton = byId('gameMax');

function toggleMax(): void {
  const max = win.classList.toggle('max');
  maxButton.setAttribute('aria-pressed', String(max));
  maxButton.textContent = max ? '❐' : '□';
  maxButton.title = max ? 'Restore' : 'Maximise';
  maxButton.setAttribute('aria-label', maxButton.title);
}

maxButton.addEventListener('click', toggleMax);
win.querySelector('.titlebar')?.addEventListener('dblclick', (e) => {
  if (!(e.target instanceof Element && e.target.closest('button'))) toggleMax();
});

// ----- full screen: the monitor's glass fills the display (the Fullscreen API, else .fill, as the TV does) -----

const glass = byId('screen');
const fullButton = byId('fullButton');
const isFull = (): boolean => !!document.fullscreenElement || glass.classList.contains('fill');

function markFull(): void {
  fullButton.setAttribute('aria-pressed', String(isFull()));
}

function fill(on: boolean): void {
  glass.classList.toggle('fill', on);
  markFull();
}

function toggleFull(): void {
  if (isFull()) {
    if (document.fullscreenElement) void document.exitFullscreen();
    fill(false);
    return;
  }
  if (!glass.requestFullscreen) return fill(true);
  // some embedded browsers leave the request hanging rather than refusing it
  const fallback = window.setTimeout(() => !document.fullscreenElement && fill(true), 1000);
  glass.requestFullscreen().catch(() => {
    clearTimeout(fallback);
    fill(true);
  });
}

fullButton.addEventListener('click', toggleFull);
document.addEventListener('fullscreenchange', () => {
  if (document.fullscreenElement) glass.classList.remove('fill');
  markFull();
  // a running game keeps the keyboard
  current?.focus();
});
// F for full screen and M to mute on the desktop (in a game the keys are the game's); Escape leaves the window-filling
// kind
document.addEventListener('keydown', (e) => {
  if (e.ctrlKey || e.metaKey || e.altKey) return;
  if (e.target instanceof Element && e.target.closest('input, textarea, .dialog, .start-menu')) return;
  if (e.key === 'Escape' && glass.classList.contains('fill')) fill(false);
  else if ((e.key === 'f' || e.key === 'F') && win.hidden) toggleFull();
  else if ((e.key === 'm' || e.key === 'M') && win.hidden) byId('muteButton').click();
});

// ----- the Keys box: the open game's controls, from its title bar's ? -----

const keysBox = byId('keysBox');

function openKeys(): void {
  if (!current) return;
  const shown = current;
  byId('keysTitle').textContent = `Keys - ${shown.name}`;
  byId('keysTable').replaceChildren(
    ...shown.keys.map(([key = '', what = '']) => {
      const tr = el('tr');
      tr.append(el('th', '', key), el('td', '', what));
      return tr;
    }),
  );
  byId('keysFrom').textContent = `From ${shown.keysFrom}.`;
  keysBox.hidden = false;
  byId('keysOk').focus();
}

/** Closes the Keys box, giving the game its keyboard back unless the game is closing too. */
function closeKeys(back = true): void {
  if (keysBox.hidden) return;
  keysBox.hidden = true;
  if (back) current?.focus();
}

byId('gameKeys').addEventListener('click', () => (keysBox.hidden ? openKeys() : closeKeys()));
byId('keysOk').addEventListener('click', () => closeKeys());
byId('keysClose').addEventListener('click', () => closeKeys());
keysBox.addEventListener('keydown', (e) => {
  if (e.key === 'Escape') closeKeys();
});

// ----- the DOS cover (R4a) -----

function coverOver(game: Game): Cover {
  const node = el('div', 'dos');
  const text = el('pre', 'dos-text');
  node.append(text);
  const still = prefersLessMotion();
  const timers: number[] = [];
  let phase: 'boot' | 'ready' | 'gone' | 'failed' = 'boot';

  const lines = bootLines(game);
  let shown = still ? lines.length : 0;
  let progress: string[] = [];
  const draw = () => {
    text.textContent = [...lines.slice(0, shown), ...(shown >= lines.length ? progress : [])].join('\n');
    text.scrollTop = text.scrollHeight;
  };

  // 1. booting: the lines scroll up, then the loader's progress below them
  const step = () => {
    shown += 1;
    draw();
    if (shown < lines.length) timers.push(window.setTimeout(step, 90 + Math.random() * 140));
  };
  if (still) draw();
  else step();

  // archive.org slow to send the game: offer its own page as well
  timers.push(
    window.setTimeout(() => {
      if (phase !== 'boot') return;
      const slow = el('p', 'dos-slow', 'archive.org is slow today. Still loading, or ');
      slow.append(archiveLink(game, 'play it there'));
      node.append(slow);
    }, SLOW_NOTE * 1000),
  );

  const cover: Cover = {
    node,
    progress: (now) => {
      progress = dosProgress(now);
      if (phase === 'boot') draw();
    },
    // 2. running, held: the prompt
    ready: () => {
      if (phase !== 'boot') return;
      phase = 'ready';
      node.querySelector('.dos-slow')?.remove();
      shown = lines.length;
      progress = [];
      draw();
      text.append(
        `${startLine(game)}\n\nKEYS:\n${keyLines(game).join('\n')}\n\n`,
        el('span', 'dos-prompt', 'PRESS ANY KEY TO START'),
      );
      node.focus();
    },
    failed: (why) => {
      if (phase !== 'boot') return;
      phase = 'failed';
      node.querySelector('.dos-slow')?.remove();
      const p = el('p', 'dos-slow', `${why.toUpperCase()} `);
      p.append(archiveLink(game, 'Play it on archive.org'));
      node.append(p);
    },
    onStart: () => {},
    stop: () => {
      timers.forEach((t) => clearTimeout(t));
      document.removeEventListener('keydown', onKey);
    },
  };

  // 3. a key or a click starts it: the cover lifts, the sound comes on, the game takes the keyboard
  const start = () => {
    if (phase !== 'ready') return;
    phase = 'gone';
    cover.stop();
    node.classList.add('gone');
    window.setTimeout(() => node.remove(), still ? 0 : 400);
    cover.onStart();
  };
  const onKey = (e: KeyboardEvent) => {
    if (phase !== 'ready' || e.ctrlKey || e.metaKey || e.altKey) return;
    if (e.target instanceof Element && e.target.closest('.dialog')) return; // a key in the Keys box
    e.preventDefault();
    start();
  };
  node.tabIndex = -1;
  node.addEventListener('click', start);
  document.addEventListener('keydown', onKey);

  return cover;
}

// ----- the taskbar -----

function tick(): void {
  byId('pcClock').textContent = new Date().toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' });
}
tick();
setInterval(tick, 5000);

// ----- the Start menu: our programs, the Flash folder, the games, then Shut Down -----

const startButton = byId('startButton');
const startMenu = byId('startMenu');

function startItem(label: string, art: HTMLElement, act: () => void, big = false): HTMLLIElement {
  const li = el('li');
  li.setAttribute('role', 'none');
  const b = el('button', big ? 'start-item big' : 'start-item');
  b.type = 'button';
  b.setAttribute('role', 'menuitem');
  b.append(art, el('span', '', label));
  b.addEventListener('click', () => {
    closeStart();
    act();
  });
  li.append(b);
  return li;
}

function glyph(text: string): HTMLElement {
  const g = el('span', 'glyph', text);
  g.setAttribute('aria-hidden', 'true');
  return g;
}

const sep = el('li', 'sep');
sep.setAttribute('role', 'separator');
byId('startItems').append(
  ...PROGRAMS.map((program) => {
    const img = el('img');
    img.src = program.icon;
    img.alt = '';
    return startItem(program.name, img, () => openProgram(program));
  }),
  (() => {
    const img = el('img');
    img.src = FOLDER_ICON;
    img.alt = '';
    return startItem('Flash', img, openFolder);
  })(),
  ...GAMES.map((game) => {
    const img = el('img');
    img.src = iconUrl(game);
    img.alt = '';
    img.loading = 'lazy';
    return startItem(game.name, img, () => open(game));
  }),
  sep,
  startItem('Shut Down...', glyph('⏻'), shutDown, true),
);

const items = (): HTMLElement[] => [...startMenu.querySelectorAll<HTMLElement>('.start-item')];

function openStart(): void {
  startMenu.hidden = false;
  startButton.setAttribute('aria-expanded', 'true');
  items().at(-1)?.focus(); // Shut Down, nearest the button, as Windows starts at the foot
}

function closeStart(back = false): void {
  if (startMenu.hidden) return;
  startMenu.hidden = true;
  startButton.setAttribute('aria-expanded', 'false');
  if (back) startButton.focus();
}

startButton.addEventListener('click', () => (startMenu.hidden ? openStart() : closeStart()));
startMenu.addEventListener('keydown', (e) => {
  const list = items();
  const at = list.indexOf(document.activeElement as HTMLElement);
  if (e.key === 'Escape') closeStart(true);
  else if (e.key === 'ArrowDown') list[(at + 1) % list.length]?.focus();
  else if (e.key === 'ArrowUp') list[(at - 1 + list.length) % list.length]?.focus();
  else return;
  e.preventDefault();
});
// a click anywhere else closes it
document.addEventListener('click', (e) => {
  if (e.target instanceof Node && !startMenu.contains(e.target) && !startButton.contains(e.target)) closeStart();
});

// ----- the power: Shut Down, the button, the tube going off -----

const powerButton = byId('powerButton');
const safe = byId('safeScreen');
let poweredOn = true;

/** Windows shuts down: the game closes, and the screen says it's safe to turn off. */
function shutDown(): void {
  closeCurrent();
  safe.hidden = false;
}

function setPower(on: boolean): void {
  poweredOn = on;
  powerButton.setAttribute('aria-pressed', String(on));
  if (!on) {
    endBoot(false);
    closeCurrent();
    closeStart();
    pc.classList.add('off', 'going');
    window.setTimeout(() => pc.classList.remove('going'), prefersLessMotion() ? 0 : 500);
  } else {
    safe.hidden = true;
    pc.classList.remove('off', 'going');
  }
  glass.inert = !on;
  if (on && !prefersLessMotion()) boot();
}

powerButton.addEventListener('click', () => setPower(!poweredOn));

// ----- the boot: BIOS, "Starting Windows 95...", the splash, about three seconds; a key or a click skips it -----

const bootLayer = byId('boot');
const BOOTED = 'rewind.pc.booted';
let bootTimer = 0;

function bootedThisTab(): boolean {
  try {
    return sessionStorage.getItem(BOOTED) === '1';
  } catch {
    return false;
  }
}

function boot(): void {
  endBoot(false);
  const began = Date.now();
  const bios = byId('biosText');
  const foot = byId('biosFoot');
  const starting = byId('startingText');
  const splash = byId('splash');
  bootLayer.hidden = false;
  const draw = () => {
    const now = bootScreen(Date.now() - began);
    bios.hidden = foot.hidden = now.part !== 'bios';
    starting.hidden = now.part !== 'starting';
    splash.hidden = now.part !== 'splash';
    if (now.part === 'bios') {
      bios.textContent = now.lines.join('\n');
      foot.textContent = now.foot;
    } else if (now.part === 'starting') starting.textContent = now.text;
    else if (now.part === 'done') endBoot(true);
  };
  draw();
  bootTimer = window.setInterval(draw, 50);
  // a safety net, should the timer be held back (a tab in the background)
  window.setTimeout(() => endBoot(true), BOOT_END + 2000);
}

/** Ends the boot: to the desktop (`done`), or cut short by the power going off. */
function endBoot(done: boolean): void {
  clearInterval(bootTimer);
  if (bootLayer.hidden) return;
  bootLayer.hidden = true;
  if (!done) return;
  try {
    sessionStorage.setItem(BOOTED, '1');
  } catch {
    // no storage: it boots again next time, which is harmless
  }
}

// any key or click skips the boot
document.addEventListener('keydown', () => endBoot(true));
bootLayer.addEventListener('pointerdown', () => endBoot(true));

if (bootsOnLoad(bootedThisTab(), prefersLessMotion())) boot();

headerMenu();
