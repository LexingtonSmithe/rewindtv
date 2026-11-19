// The PC's emulator (pc-tab R4): archive.org's own loader (the Emularity, GPL) run in a frame of our own, not
// archive.org's embed page. Every file it needs is served with CORS: the loader and engine from
// emularity-*.ux-b.archive.org, each game's metadata and zip from cors.archive.org. Run here, it isn't muted (it mutes
// only on archive.org's own host, unless a cookie the embed can't read is set), its canvas is ours to size, and it says
// when the game is running (`before_run`), so the DOS cover needs no guessing.
//
// The frame is same-origin (srcdoc) so the page can drive it; removing the frame ends the game cleanly. Its sound goes
// through a gain of ours (sound.ts `gainRoute`), so the speakers' knob turns it down.
//
// Flash items (flash.ts) take the loader's Ruffle path: Ruffle swaps our canvas for its own player (keeping the canvas's
// attributes, so `#canvas` still finds it) and starts playing at once, so it's paused until the viewer starts it.
import { type AudioRealm, type Route, gainRoute } from './sound';

/** archive.org's file system and loader, as its own embed page loads them. */
export const BROWSERFS_URL = 'https://archive.org/services/emularity/engine/browserfs.min.js';
export const LOADER_URL = 'https://emularity-config.ux-b.archive.org/loader.js';

/** The frame's page: the loader's two scripts and a canvas filling the frame, its own splash hidden (the cover shows
 * its progress instead). A DOS game's pixels are kept sharp; Flash is drawn smooth. */
export function frameDoc(pixels: 'sharp' | 'smooth' = 'sharp'): string {
  return [
    '<!doctype html><html lang="en-GB"><head><meta charset="utf-8">',
    '<style>',
    'html,body{margin:0;height:100%;background:#000;overflow:hidden}',
    // the loader sets the canvas to 640px by 480px; it's scaled to fit, its shape kept
    '#canvas{position:absolute;inset:0;width:100%!important;height:100%!important;object-fit:contain;',
    `${pixels === 'sharp' ? 'image-rendering:pixelated;' : ''}outline:none;display:block}`,
    '.emularity-splash-screen{visibility:hidden!important}',
    '</style>',
    `<script src="${BROWSERFS_URL}"></script>`,
    `<script src="${LOADER_URL}"></script>`,
    '</head><body><canvas id="canvas" tabindex="0"></canvas></body></html>',
  ].join('');
}

/** What the loader gives back: the emulator. */
export interface Emulator {
  start(options: { hasCustomCSS: boolean }): unknown;
  setMute(muted: boolean): unknown;
}

/** The frame's window once the loader's scripts have run. */
/** Ruffle's player, where it has taken the canvas's place: it can be paused and played. */
interface Playable {
  pause?: () => void;
  play?: () => void;
  focus: () => void;
}

interface EmuWindow extends Window {
  IALoader?: new (canvas: HTMLCanvasElement, game: string, callbacks: { before_run: () => void }) => Emulator;
  SDL2?: { audioContext?: AudioContext };
}

export interface Hooks {
  /** The loader's own progress, as lines, whenever it changes. */
  progress: (lines: string[]) => void;
  /** The game is running (its sound held until `wake`). */
  running: () => void;
  /** It couldn't load. */
  failed: (why: string) => void;
}

/** A game started in the frame: `wake` lets its sound out and gives it the keyboard; `focus` gives the keyboard back
 * (after the Keys box); `gain` sets its loudness (0 to 1); `stop` ends the watching. */
export interface Running {
  wake: () => void;
  focus: () => void;
  gain: (g: number) => void;
  stop: () => void;
}

/** The loader's progress screen as lines: its title, then a line per file ("Game File (1 of 1)  2.1MB/5.7MB"). */
export function progressLines(title: string, rows: readonly (readonly string[])[]): string[] {
  const lines = rows
    .map((cells) =>
      cells
        .map((c) => c.trim())
        .filter(Boolean)
        .join('  '),
    )
    .filter(Boolean);
  return [title.trim(), ...lines].filter(Boolean);
}

/** Whether the loader's title says it gave up ("Failed to download game data!", "Non-system disk or disk error"…). */
export function loadFailed(title: string): boolean {
  return /fail|error|bad or unusable/i.test(title);
}

/** Starts a game in its frame (once the frame's scripts have loaded), its sound at `gain`. */
export function runIn(frame: HTMLIFrameElement, id: string, hooks: Hooks, gain: number): Running {
  const w = frame.contentWindow as EmuWindow | null;
  const doc = frame.contentDocument;
  const canvas = doc?.getElementById('canvas') as HTMLCanvasElement | null;
  let watch = 0;
  let last = '';

  if (!w?.IALoader || !doc || !canvas) {
    hooks.failed("archive.org's emulator didn't load");
    return { wake: () => {}, focus: () => {}, gain: () => {}, stop: () => {} };
  }

  // before the game starts, so its sound (SDL's, or Ruffle's) is connected through it
  const realm = w as unknown as Partial<AudioRealm>;
  const route: Route =
    realm.AudioNode && realm.AudioDestinationNode
      ? gainRoute(realm as AudioRealm, gain)
      : { set: () => {}, resume: () => {} };
  const resume = () => {
    const ctx = w.SDL2?.audioContext;
    if (ctx && ctx.state === 'suspended') void ctx.resume();
    route.resume();
  };
  /** What's showing the game: our canvas, or Ruffle's player in its place. */
  const screen = (): Playable => (doc.getElementById('canvas') as Playable | null) ?? canvas;

  const emu: Emulator = new w.IALoader(canvas, id, {
    before_run: () => {
      clearInterval(watch);
      emu.setMute(true); // held until the viewer starts it (the cover's prompt)
      screen().pause?.(); // Flash plays at once: hold it too
      hooks.running();
    },
  });
  emu.start({ hasCustomCSS: true });

  // the loader's progress screen, read as it changes
  watch = window.setInterval(() => {
    const splash = doc.querySelector('.emularity-splash-screen');
    if (!splash) return;
    const title = splash.querySelector(':scope > span')?.textContent ?? '';
    const rows = [...splash.querySelectorAll('tr')].map((tr) => [...tr.cells].map((c) => c.textContent ?? ''));
    const lines = progressLines(title, rows);
    const now = lines.join('\n');
    if (now !== last) {
      last = now;
      hooks.progress(lines);
    }
    if (loadFailed(title)) {
      clearInterval(watch);
      hooks.failed(title.trim());
    }
  }, 250);

  return {
    wake: () => {
      emu.setMute(false);
      screen().play?.();
      resume();
      // a browser may hold sound until the frame itself is used: let it out at its first key or click too
      w.addEventListener('keydown', resume);
      w.addEventListener('pointerdown', resume);
      screen().focus();
    },
    focus: () => screen().focus(),
    gain: route.set,
    stop: () => clearInterval(watch),
  };
}
