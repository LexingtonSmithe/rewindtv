import { describe, expect, it } from 'vitest';
import { type Deps, LIMITS, type Row, type Store, handleBeat } from '../functions/api/watching';
import { COUNTS_FOR, parseBeat, parseCounts, watchingLabel } from '../src/lib/watching';

const SITE = 'https://rewindtv.pages.dev';
const beat = { viewer: 'b1c2d3e4-0000-4000-8000-000000000001', preset: 'preset_0', channel: 3 };

function memoryStore(): Store & { rows: Map<string, Row>; writes: number } {
  const rows = new Map<string, Row>();
  const store = {
    rows,
    writes: 0,
    get: async (key: string) => rows.get(key) ?? null,
    fromAddress: async (address: string, key: string, since: number) =>
      [...rows.values()].filter((r) => r.address === address && r.key !== key && r.seen >= since).length,
    async put(r: Row) {
      store.writes++;
      rows.set(r.key, { ...r });
    },
    counts: async (preset: string, since: number) => {
      const out: Record<string, number> = {};
      for (const r of rows.values())
        if (r.preset === preset && r.seen >= since) out[r.channel] = (out[r.channel] ?? 0) + 1;
      return out;
    },
    async clear(before: number) {
      for (const [k, r] of rows) if (r.seen < before) rows.delete(k);
    },
  };
  return store;
}

function clock(start = 1_800_000_000) {
  let t = start;
  return { now: () => t, wait: (s: number) => (t += s) };
}

function deps(store: Store, c = clock(), over: Partial<Deps> = {}): Deps {
  return { store, now: c.now, salt: 's', sweep: () => false, ...over };
}

function post(body: unknown, ip = '203.0.113.7', headers: Record<string, string> = {}): Request {
  return new Request(`${SITE}/api/watching`, {
    method: 'POST',
    headers: { Origin: SITE, 'Content-Type': 'application/json', 'CF-Connecting-IP': ip, ...headers },
    body: typeof body === 'string' ? body : JSON.stringify(body),
  });
}

const countsOf = async (r: Response) => ((await r.json()) as { counts: Record<string, number> }).counts;

describe('parseBeat', () => {
  it('accepts a good beat', () => {
    expect(parseBeat(beat)).toEqual(beat);
  });

  it.each([
    [{ ...beat, viewer: 'x' }, 'bad viewer'],
    [{ ...beat, viewer: 'NOT-LOWER-CASE-123' }, 'bad viewer'],
    [{ ...beat, preset: 'alex' }, 'bad preset'],
    [{ ...beat, channel: 0 }, 'bad channel'],
    [{ ...beat, channel: 6 }, 'bad channel'],
    [{ ...beat, channel: 2.5 }, 'bad channel'],
    [{ ...beat, extra: 1 }, 'unexpected field'],
    [[beat], 'not an object'],
  ])('refuses %j: %s', (raw, why) => {
    expect(parseBeat(raw)).toBe(why);
  });
});

describe('handleBeat', () => {
  it('counts the sender and answers with every channel of the preset', async () => {
    const store = memoryStore();
    const c = clock();
    await handleBeat(post({ ...beat, viewer: 'aaaaaaaa-1', channel: 1 }, '198.51.100.1'), deps(store, c));
    await handleBeat(post({ ...beat, viewer: 'aaaaaaaa-2', preset: 'preset_2' }, '198.51.100.2'), deps(store, c));
    const r = await handleBeat(post(beat), deps(store, c));
    expect(r.status).toBe(200);
    expect(r.headers.get('Cache-Control')).toBe('no-store');
    expect(await countsOf(r)).toEqual({ '1': 1, '3': 1 }); // preset_2's viewer isn't counted here
  });

  it('keeps no address: the row holds hashes only', async () => {
    const store = memoryStore();
    await handleBeat(post(beat), deps(store));
    const [row] = [...store.rows.values()];
    expect(JSON.stringify(row)).not.toContain('203.0.113.7');
    expect(JSON.stringify(row)).not.toContain(beat.viewer);
  });

  it('drops a viewer whose beats stop', async () => {
    const store = memoryStore();
    const c = clock();
    await handleBeat(post({ ...beat, viewer: 'aaaaaaaa-1' }, '198.51.100.1'), deps(store, c));
    c.wait(COUNTS_FOR + 1);
    expect(await countsOf(await handleBeat(post(beat), deps(store, c)))).toEqual({ '3': 1 });
  });

  it('moves a viewer who changes channel, without counting them twice', async () => {
    const store = memoryStore();
    const c = clock();
    await handleBeat(post(beat), deps(store, c));
    c.wait(5);
    const r = await handleBeat(post({ ...beat, channel: 4 }), deps(store, c));
    expect(await countsOf(r)).toEqual({ '4': 1 });
  });

  it("doesn't write a beat that comes too soon after the last on the same channel", async () => {
    const store = memoryStore();
    const c = clock();
    await handleBeat(post(beat), deps(store, c));
    c.wait(LIMITS.minGap - 1);
    await handleBeat(post(beat), deps(store, c));
    expect(store.writes).toBe(1);
    c.wait(2);
    await handleBeat(post(beat), deps(store, c));
    expect(store.writes).toBe(2);
  });

  it('counts at most a household from one address', async () => {
    const store = memoryStore();
    const c = clock();
    let last: Response | null = null;
    for (let i = 0; i < LIMITS.perAddress + 3; i++)
      last = await handleBeat(post({ ...beat, viewer: `aaaaaaaa-${i}` }), deps(store, c));
    expect(await countsOf(last!)).toEqual({ '3': LIMITS.perAddress });
    // one already counted carries on being counted
    c.wait(60);
    const again = await handleBeat(post({ ...beat, viewer: 'aaaaaaaa-0' }), deps(store, c));
    expect(again.status).toBe(200);
  });

  it('clears old rows on a sweep', async () => {
    const store = memoryStore();
    const c = clock();
    await handleBeat(post({ ...beat, viewer: 'aaaaaaaa-1' }, '198.51.100.1'), deps(store, c));
    c.wait(LIMITS.keepFor + 1);
    await handleBeat(post(beat), deps(store, c, { sweep: () => true }));
    expect(store.rows.size).toBe(1);
  });

  it.each([
    ['another site', post(beat, undefined, { Origin: 'https://example.com' }), 403],
    ['not JSON', post(beat, undefined, { 'Content-Type': 'text/plain' }), 415],
    ['too big', post({ ...beat, pad: 'x'.repeat(400) }), 413],
    ['bad JSON', post('{'), 400],
    ['a bad beat', post({ ...beat, channel: 9 }), 400],
  ])('refuses %s', async (_, request, status) => {
    const store = memoryStore();
    expect((await handleBeat(request, deps(store))).status).toBe(status);
    expect(store.rows.size).toBe(0);
  });
});

describe('the page side', () => {
  it("reads counts, and nothing from an answer that isn't one", () => {
    expect(parseCounts({ counts: { '3': 2, '4': 1.7 } })).toEqual({ '3': 2, '4': 1 });
    expect(parseCounts('<!doctype html>')).toBeNull();
    expect(parseCounts({ counts: [] })).toBeNull();
  });

  it('says it teletext style', () => {
    expect(watchingLabel(undefined)).toBe('');
    expect(watchingLabel(0)).toBe('');
    expect(watchingLabel(1)).toBe('JUST YOU');
    expect(watchingLabel(1234)).toBe('1,234 WATCHING');
  });
});
