/**
 * POST /api/watching: a tuned-in TV's beat (src/lib/watching.ts), answered with how many are watching each channel
 * of that preset. Kept in D1's `watching` table (watching-schema.sql), beside the reports.
 *
 * Nothing about a viewer is kept: a row is a random per-tab id, the preset, the channel and when it was last seen,
 * keyed with a salted hash of the IP and the day (as reports are) so one address can't count as a crowd: at most
 * `perAddress` viewers each. Rows older than ten minutes are cleared as beats come in.
 */
import { BEAT_EVERY, COUNTS_FOR, type Counts, parseBeat } from '../../src/lib/watching';

interface D1Statement {
  bind(...values: unknown[]): D1Statement;
  first<T>(): Promise<T | null>;
  all<T>(): Promise<{ results: T[] }>;
  run(): Promise<unknown>;
}
interface D1Database {
  prepare(query: string): D1Statement;
}
export interface Env {
  REPORTS: D1Database;
  TURNSTILE_SECRET?: string;
  REPORT_SALT?: string;
}
interface Context {
  request: Request;
  env: Env;
}

export const LIMITS = {
  bodyBytes: 256,
  /** Viewers counted from one address at once (a household, not a crowd) */
  perAddress: 5,
  /** A beat sooner than this after the last, on the same channel, isn't written again (seconds) */
  minGap: Math.floor(BEAT_EVERY / 3),
  /** Rows not seen for this long are deleted (seconds) */
  keepFor: 600,
};

export interface Row {
  key: string;
  address: string;
  preset: string;
  channel: number;
  seen: number;
}

/** Where beats go: D1 in production, a fake in the tests. */
export interface Store {
  get(key: string): Promise<Row | null>;
  /** Other viewers from this address seen since `since`. */
  fromAddress(address: string, key: string, since: number): Promise<number>;
  put(row: Row): Promise<void>;
  counts(preset: string, since: number): Promise<Counts>;
  clear(before: number): Promise<void>;
}

export function d1Store(db: D1Database): Store {
  return {
    get: (key) =>
      db.prepare('SELECT key, address, preset, channel, seen FROM watching WHERE key = ?').bind(key).first<Row>(),
    async fromAddress(address, key, since) {
      const r = await db
        .prepare('SELECT COUNT(*) AS n FROM watching WHERE address = ? AND key != ? AND seen >= ?')
        .bind(address, key, since)
        .first<{ n: number }>();
      return r?.n ?? 0;
    },
    async put(r) {
      await db
        .prepare(
          'INSERT INTO watching (key, address, preset, channel, seen) VALUES (?, ?, ?, ?, ?) ' +
            'ON CONFLICT (key) DO UPDATE SET preset = excluded.preset, channel = excluded.channel, seen = excluded.seen',
        )
        .bind(r.key, r.address, r.preset, r.channel, r.seen)
        .run();
    },
    async counts(preset, since) {
      const { results } = await db
        .prepare('SELECT channel, COUNT(*) AS n FROM watching WHERE preset = ? AND seen >= ? GROUP BY channel')
        .bind(preset, since)
        .all<{ channel: number; n: number }>();
      return Object.fromEntries(results.map((r) => [String(r.channel), r.n]));
    },
    async clear(before) {
      await db.prepare('DELETE FROM watching WHERE seen < ?').bind(before).run();
    },
  };
}

async function hash(text: string): Promise<string> {
  const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(text));
  return [...new Uint8Array(digest)]
    .slice(0, 16)
    .map((b) => b.toString(16).padStart(2, '0'))
    .join('');
}

const reply = (status: number, body?: unknown) =>
  new Response(body === undefined ? null : JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json', 'Cache-Control': 'no-store' },
  });

export interface Deps {
  store: Store;
  /** Seconds since the epoch */
  now: () => number;
  salt: string;
  /** Whether to clear old rows on this beat (a small chance each, so it costs little) */
  sweep: () => boolean;
}

export async function handleBeat(request: Request, deps: Deps): Promise<Response> {
  const origin = request.headers.get('Origin');
  if (!origin || origin !== new URL(request.url).origin) return reply(403, { error: 'wrong origin' });
  if (!(request.headers.get('Content-Type') ?? '').startsWith('application/json'))
    return reply(415, { error: 'json only' });
  const text = await request.text();
  if (text.length > LIMITS.bodyBytes) return reply(413, { error: 'too big' });
  let raw: unknown;
  try {
    raw = JSON.parse(text);
  } catch {
    return reply(400, { error: 'bad json' });
  }
  const beat = parseBeat(raw);
  if (typeof beat === 'string') return reply(400, { error: beat });

  const now = deps.now();
  const day = new Date(now * 1000).toISOString().slice(0, 10);
  const address = await hash(`${deps.salt}|${day}|${request.headers.get('CF-Connecting-IP') ?? 'unknown'}`);
  const key = await hash(`${address}|${beat.viewer}`);
  const since = now - COUNTS_FOR;

  const last = await deps.store.get(key);
  const fresh = last !== null && last.seen >= since;
  const unchanged = fresh && last.preset === beat.preset && last.channel === beat.channel;
  if (!(unchanged && now - last.seen < LIMITS.minGap)) {
    // A new viewer from an address already counted `perAddress` times isn't counted (they still see the counts)
    if (fresh || (await deps.store.fromAddress(address, key, since)) < LIMITS.perAddress)
      await deps.store.put({ key, address, preset: beat.preset, channel: beat.channel, seen: now });
  }
  if (deps.sweep()) await deps.store.clear(now - LIMITS.keepFor);
  return reply(200, { counts: await deps.store.counts(beat.preset, since) });
}

export const onRequestPost = async ({ request, env }: Context): Promise<Response> => {
  const salt = env.REPORT_SALT || env.TURNSTILE_SECRET;
  if (!salt || !env.REPORTS) return reply(503, { error: 'not set up' });
  return handleBeat(request, {
    store: d1Store(env.REPORTS),
    now: () => Math.floor(Date.now() / 1000),
    salt,
    sweep: () => Math.random() < 0.02,
  });
};
