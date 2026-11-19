// The PC's speakers (owner, 19 Nov 2026): a volume knob and a mute button for the games' sound, remembered.
//
// How the sound is turned down: archive.org's loader gives DOSBox an `SDL2.audioContext`, and SDL connects its sound
// to that context's speakers (`destination`). The frame is ours (same origin), so before the game starts we wrap the
// frame's `AudioNode.prototype.connect`: anything connected straight to a context's speakers goes through a GainNode
// of ours first (`gainRoute`). The loader's own mute (which suspends the context) still holds the sound until the
// viewer starts the game.
import type { Store } from '../lib/storage';

/** Where the speakers' setting is kept. */
export const SOUND_KEY = 'rewind.pc.sound';

export interface Sound {
  /** 0 to 100. */
  volume: number;
  muted: boolean;
}

export const DEFAULT_SOUND: Readonly<Sound> = { volume: 60, muted: false };

/** One click of the knob (arrow keys, a wheel notch). */
export const STEP = 5;

/** How far the knob turns either side of upright, in degrees. */
export const TURN = 135;

export function clampVolume(v: number): number {
  return Math.min(100, Math.max(0, Math.round(v)));
}

/** The kept setting, or the default where there's none or it's spoilt. */
export function readSound(store: Store | null): Sound {
  try {
    const o: unknown = JSON.parse(store?.getItem(SOUND_KEY) ?? 'null');
    if (!o || typeof o !== 'object') return { ...DEFAULT_SOUND };
    const { volume, muted } = o as Partial<Record<keyof Sound, unknown>>;
    return {
      volume: typeof volume === 'number' && Number.isFinite(volume) ? clampVolume(volume) : DEFAULT_SOUND.volume,
      muted: typeof muted === 'boolean' ? muted : DEFAULT_SOUND.muted,
    };
  } catch {
    return { ...DEFAULT_SOUND };
  }
}

export function saveSound(store: Store | null, sound: Sound): void {
  try {
    store?.setItem(SOUND_KEY, JSON.stringify(sound));
  } catch {
    // no storage: the setting lasts until the page closes
  }
}

/** The gain for a setting: nothing when muted, else the knob's square (so its travel sounds even to the ear). */
export function gainOf(sound: Sound): number {
  return sound.muted ? 0 : (sound.volume / 100) ** 2;
}

/** The knob's angle from upright for a volume: -135° at 0, +135° at 100. */
export function angleOf(volume: number): number {
  return -TURN + (clampVolume(volume) / 100) * TURN * 2;
}

/** The volume a key turns the knob to, or null for a key the knob doesn't take. */
export function keyTurn(volume: number, key: string): number | null {
  switch (key) {
    case 'ArrowUp':
    case 'ArrowRight':
      return clampVolume(volume + STEP);
    case 'ArrowDown':
    case 'ArrowLeft':
      return clampVolume(volume - STEP);
    case 'PageUp':
      return clampVolume(volume + STEP * 4);
    case 'PageDown':
      return clampVolume(volume - STEP * 4);
    case 'Home':
      return 0;
    case 'End':
      return 100;
    default:
      return null;
  }
}

/** The volume a drag turns the knob to: up or right louder, a point for every 2px. */
export function dragTurn(from: number, dx: number, dy: number): number {
  return clampVolume(from + (dx - dy) / 2);
}

/** What the knob says to a screen reader. */
export function soundText(sound: Sound): string {
  return sound.muted ? `${sound.volume}%, muted` : `${sound.volume}%`;
}

// ----- the gain between the game and the speakers -----

type Connect = (this: unknown, target: unknown, ...rest: unknown[]) => unknown;

/** The parts of a frame's window the route needs (a test passes its own). */
export interface AudioRealm {
  AudioNode: { prototype: { connect: Connect } };
  AudioDestinationNode: abstract new (...args: never[]) => { context: GainMaker };
}

interface GainMaker {
  createGain(): GainLike;
  state?: string;
  resume?: () => Promise<void>;
}

interface GainLike {
  gain: { value: number };
}

/** The route: `set` the gain; `resume` every context it has seen that a browser held back (they're let out at the
 * viewer's key or click). */
export interface Route {
  set: (gain: number) => void;
  resume: () => void;
}

/** Puts a gain of ours between everything in `realm` and its speakers. Call it before anything is connected (before
 * the game starts). */
export function gainRoute(realm: AudioRealm, initial: number): Route {
  const proto = realm.AudioNode.prototype;
  const original = proto.connect;
  const gains = new Map<GainMaker, GainLike>();
  let level = initial;

  proto.connect = function (this: unknown, target: unknown, ...rest: unknown[]): unknown {
    if (!(target instanceof realm.AudioDestinationNode)) return original.call(this, target, ...rest);
    const ctx = target.context;
    let gain = gains.get(ctx);
    if (!gain) {
      gain = ctx.createGain();
      gain.gain.value = level;
      original.call(gain, target);
      gains.set(ctx, gain);
    }
    return original.call(this, gain, ...rest);
  };

  return {
    set: (g) => {
      level = g;
      for (const gain of gains.values()) gain.gain.value = g;
    },
    resume: () => {
      for (const ctx of gains.keys()) if (ctx.state === 'suspended') void ctx.resume?.();
    },
  };
}
