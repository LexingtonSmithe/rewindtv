import { describe, expect, it } from 'vitest';
import { type Deps, LIMITS, type Store, type StoredReport, handleReport } from '../functions/api/report';
import { PROFILES } from '../src/lib/profile';
import { VHS_CHANNEL, VHS_PROFILE, parseReport } from '../src/lib/reports';

const SITE = 'https://rewindtv.pages.dev';
const good = {
  id: 'robot-wars-s01',
  file: 'Robot Wars S01E06.mp4',
  profile: 'preset_0',
  channel: 3,
  report: 'quality:sound',
  video_timestamp: 123.45,
};

function memoryStore(): Store & { rows: StoredReport[] } {
  const rows: StoredReport[] = [];
  return {
    rows,
    senderCount: async (reporter, since) =>
      rows.filter((r) => r.reporter === reporter && r.report_timestamp >= since).length,
    siteCount: async (since) => rows.filter((r) => r.report_timestamp >= since).length,
    async add(r) {
      if (rows.some((x) => x.reporter === r.reporter && x.id === r.id && x.file === r.file)) return false;
      rows.push(r);
      return true;
    },
  };
}

function deps(store: Store, over: Partial<Deps> = {}): Deps {
  let t = Date.UTC(2026, 10, 2, 12);
  return { store, verify: async (token) => token === 'ok', now: () => new Date((t += 1000)), salt: 's', ...over };
}

function post(body: unknown, headers: Record<string, string> = {}): Request {
  return new Request(`${SITE}/api/report`, {
    method: 'POST',
    headers: { Origin: SITE, 'Content-Type': 'application/json', 'CF-Connecting-IP': '203.0.113.7', ...headers },
    body: typeof body === 'string' ? body : JSON.stringify(body),
  });
}

describe('parseReport', () => {
  it('accepts a good report and rounds the timestamp', () => {
    expect(parseReport({ ...good, token: 'x' })).toEqual({ ...good, video_timestamp: 123.5 });
  });

  it('accepts a report from the VCR as profile vhs, channel 0 (rewind-video R7)', () => {
    const vhs = { ...good, profile: VHS_PROFILE, channel: VHS_CHANNEL };
    expect(parseReport(vhs)).toMatchObject({ profile: 'vhs', channel: 0 });
    expect(parseReport({ ...good, channel: VHS_CHANNEL })).toBe('bad channel'); // channel 0 only from the VCR
    expect(parseReport({ ...good, profile: VHS_PROFILE })).toBe('bad channel'); // the VCR only as channel 0
  });

  it.each(PROFILES.map((p) => p.id))('accepts the profile the site sends: %s', (profile) => {
    expect(parseReport({ ...good, profile })).toMatchObject({ profile });
  });

  it.each([
    [{ ...good, report: 'spam' }, 'bad report'],
    [{ ...good, report: 'broken' }, 'bad report'], // a reason needs its detail now
    [{ ...good, report: 'too_loud' }, 'bad report'], // an old reason: no longer sent
    [{ ...good, report: 'broken:gore' }, 'bad report'], // a detail of another reason
    [{ ...good, id: '../etc' }, 'bad id'],
    [{ ...good, file: '../other/x.mp4' }, 'bad file'],
    [{ ...good, file: 'a\nb.mp4' }, 'bad file'],
    [{ ...good, channel: 9 }, 'bad channel'],
    [{ ...good, channel: 2.5 }, 'bad channel'],
    [{ ...good, video_timestamp: -1 }, 'bad video_timestamp'],
    [{ ...good, video_timestamp: Number.NaN }, 'bad video_timestamp'],
    [{ ...good, profile: 'Classic!' }, 'bad profile'],
    [{ ...good, profile: 'preset 0' }, 'bad profile'],
    [{ ...good, extra: 1 }, 'unexpected field'],
    [[good], 'not a report'],
  ])('turns away %o', (body, why) => {
    expect(parseReport(body)).toBe(why);
  });
});

describe('POST /api/report', () => {
  it('stores a checked report with a hashed sender, never the address', async () => {
    const store = memoryStore();
    const r = await handleReport(post({ ...good, token: 'ok' }), deps(store));
    expect(r.status).toBe(204);
    expect(store.rows).toHaveLength(1);
    const row = store.rows[0]!;
    expect(row).toMatchObject({ ...good, video_timestamp: 123.5 });
    expect(row.reporter).toMatch(/^[0-9a-f]{32}$/);
    expect(JSON.stringify(row)).not.toContain('203.0.113.7');
    expect(row.report_timestamp).toMatch(/^2026-11-02T12:00:01/);
  });

  it('needs a Turnstile token that Cloudflare accepts', async () => {
    const store = memoryStore();
    expect((await handleReport(post(good), deps(store))).status).toBe(400);
    expect((await handleReport(post({ ...good, token: 'bot' }), deps(store))).status).toBe(403);
    expect(store.rows).toHaveLength(0);
  });

  it('only takes reports from its own pages, as JSON, small', async () => {
    const store = memoryStore();
    const body = { ...good, token: 'ok' };
    expect((await handleReport(post(body, { Origin: 'https://evil.example' }), deps(store))).status).toBe(403);
    expect((await handleReport(post(body, { 'Content-Type': 'text/plain' }), deps(store))).status).toBe(415);
    const big = JSON.stringify({ ...body, file: 'x'.repeat(LIMITS.bodyBytes) });
    expect((await handleReport(post(big), deps(store))).status).toBe(413);
    expect((await handleReport(post('{nope'), deps(store))).status).toBe(400);
    expect(store.rows).toHaveLength(0);
  });

  it('takes one report of a video from each sender', async () => {
    const store = memoryStore();
    const d = deps(store);
    expect((await handleReport(post({ ...good, token: 'ok' }), d)).status).toBe(204);
    expect((await handleReport(post({ ...good, report: 'broken:freezes', token: 'ok' }), d)).status).toBe(409);
    // ...but another viewer can report it too
    const other = post({ ...good, token: 'ok' }, { 'CF-Connecting-IP': '198.51.100.2' });
    expect((await handleReport(other, d)).status).toBe(204);
    expect(store.rows).toHaveLength(2);
  });

  it('limits how many one sender can make in an hour', async () => {
    const store = memoryStore();
    const d = deps(store);
    const statuses = [];
    for (let i = 0; i < LIMITS.perSenderHour + 2; i++)
      statuses.push((await handleReport(post({ ...good, id: `tape-${i}`, token: 'ok' }), d)).status);
    expect(statuses.filter((s) => s === 204)).toHaveLength(LIMITS.perSenderHour);
    expect(statuses.at(-1)).toBe(429);
  });

  it('stops taking reports when the whole site has had its day’s worth', async () => {
    const store = memoryStore();
    const now = new Date(Date.UTC(2026, 10, 2, 12)).toISOString();
    for (let i = 0; i < LIMITS.siteDay; i++)
      store.rows.push({ ...good, id: `t${i}`, report: 'broken:errors', report_timestamp: now, reporter: `r${i}` });
    expect((await handleReport(post({ ...good, token: 'ok' }), deps(store))).status).toBe(503);
  });
});
