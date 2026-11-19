import { describe, expect, it } from 'vitest';
import type { Store } from '../lib/storage';
import {
  type AudioRealm,
  DEFAULT_SOUND,
  SOUND_KEY,
  angleOf,
  dragTurn,
  gainOf,
  gainRoute,
  keyTurn,
  readSound,
  saveSound,
  soundText,
} from './sound';

function memory(start: Record<string, string> = {}): Store & { data: Record<string, string> } {
  const data = { ...start };
  return { data, getItem: (k) => data[k] ?? null, setItem: (k, v) => void (data[k] = v) };
}

describe("the PC's speakers", () => {
  it('remember the volume and mute, and fall back to the default on nothing or rubbish', () => {
    const store = memory();
    expect(readSound(store)).toEqual(DEFAULT_SOUND);
    saveSound(store, { volume: 35, muted: true });
    expect(readSound(store)).toEqual({ volume: 35, muted: true });
    expect(readSound(memory({ [SOUND_KEY]: '{not json' }))).toEqual(DEFAULT_SOUND);
    expect(readSound(memory({ [SOUND_KEY]: '{"volume":400,"muted":"yes"}' }))).toEqual({ volume: 100, muted: false });
    expect(readSound(null)).toEqual(DEFAULT_SOUND);
  });

  it('give no gain when muted, and the square of the knob otherwise', () => {
    expect(gainOf({ volume: 80, muted: true })).toBe(0);
    expect(gainOf({ volume: 100, muted: false })).toBe(1);
    expect(gainOf({ volume: 50, muted: false })).toBe(0.25);
    expect(gainOf({ volume: 0, muted: false })).toBe(0);
  });

  it('turn the knob from -135° to +135°', () => {
    expect(angleOf(0)).toBe(-135);
    expect(angleOf(50)).toBe(0);
    expect(angleOf(100)).toBe(135);
    expect(angleOf(150)).toBe(135);
  });

  it('take the arrow keys, Page Up and Down, Home and End, and nothing else', () => {
    expect(keyTurn(50, 'ArrowUp')).toBe(55);
    expect(keyTurn(50, 'ArrowLeft')).toBe(45);
    expect(keyTurn(98, 'ArrowRight')).toBe(100);
    expect(keyTurn(10, 'PageDown')).toBe(0);
    expect(keyTurn(50, 'Home')).toBe(0);
    expect(keyTurn(50, 'End')).toBe(100);
    expect(keyTurn(50, 'a')).toBeNull();
  });

  it('turn up for a drag up or right, a point for every 2px', () => {
    expect(dragTurn(50, 0, -20)).toBe(60);
    expect(dragTurn(50, 20, 0)).toBe(60);
    expect(dragTurn(50, -40, 40)).toBe(10);
    expect(dragTurn(5, 0, 400)).toBe(0);
  });

  it('say the level, and when it is muted', () => {
    expect(soundText({ volume: 40, muted: false })).toBe('40%');
    expect(soundText({ volume: 40, muted: true })).toBe('40%, muted');
  });
});

describe('the gain between a game and the speakers', () => {
  // A small stand-in for the Web Audio graph: each node records what it was connected to
  class Node {
    out: unknown[] = [];
    connect(target: unknown): unknown {
      this.out.push(target);
      return target;
    }
  }
  class Gain extends Node {
    gain = { value: 1 };
  }
  class Context {
    made: Gain[] = [];
    destination: Destination = new Destination(this);
    createGain(): Gain {
      const g = new Gain();
      this.made.push(g);
      return g;
    }
  }
  class Destination extends Node {
    constructor(readonly context: Context) {
      super();
    }
  }
  const realm = (): AudioRealm => {
    class N extends Node {}
    return { AudioNode: N as unknown as AudioRealm['AudioNode'], AudioDestinationNode: Destination };
  };

  it('puts one gain per context between the game and the speakers, at the level set', () => {
    const r = realm();
    const { set } = gainRoute(r, 0.25);
    const NodeClass = r.AudioNode as unknown as new () => Node;
    const ctx = new Context();
    const source = new NodeClass();
    const other = new NodeClass();
    source.connect(ctx.destination);
    other.connect(ctx.destination);
    expect(ctx.made).toHaveLength(1);
    const [gain] = ctx.made;
    expect(source.out).toEqual([gain]);
    expect(other.out).toEqual([gain]);
    expect(gain?.out).toEqual([ctx.destination]);
    expect(gain?.gain.value).toBe(0.25);
    set(0);
    expect(gain?.gain.value).toBe(0);
  });

  it("lets out a context the browser held back, once it's been seen", () => {
    const r = realm();
    const route = gainRoute(r, 1);
    const ctx = new Context();
    let resumed = 0;
    Object.assign(ctx, { state: 'suspended', resume: () => Promise.resolve(void resumed++) });
    new (r.AudioNode as unknown as new () => Node)().connect(ctx.destination);
    route.resume();
    expect(resumed).toBe(1);
  });

  it('leaves any other connection alone', () => {
    const r = realm();
    gainRoute(r, 1);
    const NodeClass = r.AudioNode as unknown as new () => Node;
    const a = new NodeClass();
    const b = new NodeClass();
    a.connect(b);
    expect(a.out).toEqual([b]);
  });

  it('takes a level set before anything is connected', () => {
    const r = realm();
    const { set } = gainRoute(r, 1);
    set(0.5);
    const ctx = new Context();
    new (r.AudioNode as unknown as new () => Node)().connect(ctx.destination);
    expect(ctx.made[0]?.gain.value).toBe(0.5);
  });
});
