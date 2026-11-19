import { describe, expect, it } from 'vitest';
import { BEAT_EVERY, type Beat, type Counts } from '../lib/watching';
import { SETTLE, Watching } from './watching';

/** A Watching on a fake clock: `run(s)` moves time on, firing the timers due. */
function rig(answer: (b: Beat) => Counts | null = (b) => ({ [String(b.channel)]: 7 })) {
  let t = 0;
  let next = 1;
  const timers = new Map<number, { at: number; fn: () => void }>();
  const sent: Beat[] = [];
  const told: (number | undefined)[] = [];
  const w = new Watching({
    send: async (b) => (sent.push(b), answer(b)),
    setTimer: (fn, ms) => (timers.set(next, { at: t + ms, fn }), next++),
    clearTimer: (h) => timers.delete(h as number),
    viewer: 'aaaaaaaa-1',
    preset: 'preset_0',
  });
  w.onCount = (n) => told.push(n);
  const run = async (s: number) => {
    const end = t + s * 1000;
    for (;;) {
      const due = [...timers.entries()].filter(([, x]) => x.at <= end).sort((a, b) => a[1].at - b[1].at)[0];
      if (!due) break;
      timers.delete(due[0]);
      t = due[1].at;
      due[1].fn();
      await Promise.resolve();
      await Promise.resolve();
    }
    t = end;
  };
  return { w, sent, told, run };
}

describe('Watching', () => {
  it('says nothing until tuned in', async () => {
    const { w, sent, run } = rig();
    w.setChannel(3);
    await run(120);
    expect(sent).toEqual([]);
  });

  it('beats once settled on a channel, then every minute', async () => {
    const { w, sent, told, run } = rig();
    w.setChannel(3);
    w.setOn(true);
    await run(SETTLE - 1);
    expect(sent).toEqual([]);
    await run(1);
    expect(sent).toEqual([{ viewer: 'aaaaaaaa-1', preset: 'preset_0', channel: 3 }]);
    expect(told.at(-1)).toBe(7);
    await run(BEAT_EVERY * 2);
    expect(sent).toHaveLength(3);
  });

  it("doesn't count zapping past a channel", async () => {
    const { w, sent, run } = rig();
    w.setChannel(1);
    w.setOn(true);
    for (const n of [2, 3, 4]) {
      await run(1);
      w.setChannel(n);
    }
    await run(SETTLE);
    expect(sent.map((b) => b.channel)).toEqual([4]);
  });

  it('stops while the tab is hidden and beats as soon as it is back', async () => {
    const { w, sent, run } = rig();
    w.setChannel(3);
    w.setOn(true);
    await run(SETTLE);
    w.setVisible(false);
    await run(BEAT_EVERY * 5);
    expect(sent).toHaveLength(1);
    w.setVisible(true);
    await run(0);
    expect(sent).toHaveLength(2);
  });

  it('shows the last count known for a channel changed to, then the fresh one', async () => {
    const { w, told, run } = rig(() => ({ '3': 2, '4': 5 }));
    w.setChannel(3);
    w.setOn(true);
    await run(SETTLE);
    w.setChannel(4);
    expect(told.at(-1)).toBe(5);
  });

  it('shows nothing when there is no answer', async () => {
    const { w, told, run } = rig(() => null);
    w.setChannel(3);
    w.setOn(true);
    await run(SETTLE);
    expect(told.at(-1)).toBeUndefined();
  });
});
