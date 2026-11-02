/**
 * POST /api/report: a viewer's report about what's on (see src/lib/reports.ts), stored in D1 for
 * tools/rewind/reports.py to pull. Cloudflare Pages deploys this with the site; the rest of the site stays static.
 *
 * Against bots and mass reporting, a report must:
 * - come from this site (Origin), as a small JSON body with only the expected fields
 * - carry a Cloudflare Turnstile token that Cloudflare confirms (one use each)
 * - be the sender's first report of that video today, and within their hourly and daily allowance
 * - fit within the whole site's daily allowance, so a flood can't fill the database
 * Senders are told apart by a salted hash of their IP address and the date: no address is stored, and the hash
 * changes every day.
 */
import { type ReportBody, parseReport } from '../../src/lib/reports';

// ---------- the parts of Cloudflare's runtime used here ----------

interface D1Statement {
  bind(...values: unknown[]): D1Statement;
  first<T>(): Promise<T | null>;
  run(): Promise<unknown>;
}
interface D1Database {
  prepare(query: string): D1Statement;
}
export interface Env {
  REPORTS: D1Database;
  /** Turnstile's secret key for this site (a Pages secret) */
  TURNSTILE_SECRET?: string;
  /** Salt for the sender hash (a Pages secret); Turnstile's secret is used if it's not set */
  REPORT_SALT?: string;
}
interface Context {
  request: Request;
  env: Env;
}

// ---------- limits ----------

export const LIMITS = {
  bodyBytes: 2048,
  perSenderHour: 6,
  perSenderDay: 20,
  siteDay: 1000,
};

/** A report as stored: one row in D1's `reports` table (see reports-schema.sql). */
export interface StoredReport extends ReportBody {
  report_timestamp: string;
  reporter: string;
}

/** Where reports go, and how many there have been: D1 in production, a fake in the tests. */
export interface Store {
  /** Reports from this sender since `since` (ISO time). */
  senderCount(reporter: string, since: string): Promise<number>;
  /** Reports from everyone since `since`. */
  siteCount(since: string): Promise<number>;
  /** False if this sender has already reported this video (today's hash is the same sender, same day). */
  add(r: StoredReport): Promise<boolean>;
}

export function d1Store(db: D1Database): Store {
  const count = async (q: string, ...values: unknown[]) =>
    (
      await db
        .prepare(q)
        .bind(...values)
        .first<{ n: number }>()
    )?.n ?? 0;
  return {
    senderCount: (reporter, since) =>
      count('SELECT COUNT(*) AS n FROM reports WHERE reporter = ? AND report_timestamp >= ?', reporter, since),
    siteCount: (since) => count('SELECT COUNT(*) AS n FROM reports WHERE report_timestamp >= ?', since),
    async add(r) {
      try {
        await db
          .prepare(
            'INSERT INTO reports (id, file, profile, channel, report, video_timestamp, report_timestamp, reporter) ' +
              'VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
          )
          .bind(r.id, r.file, r.profile, r.channel, r.report, r.video_timestamp, r.report_timestamp, r.reporter)
          .run();
        return true;
      } catch (e) {
        if (String(e).includes('UNIQUE')) return false; // one report per sender per video
        throw e;
      }
    },
  };
}

/** Asks Cloudflare whether a Turnstile token is genuine (and unused). */
export async function turnstileVerify(token: string, secret: string, ip: string | null): Promise<boolean> {
  const form = new FormData();
  form.append('secret', secret);
  form.append('response', token);
  if (ip) form.append('remoteip', ip);
  try {
    const r = await fetch('https://challenges.cloudflare.com/turnstile/v0/siteverify', { method: 'POST', body: form });
    const out: { success?: boolean } = await r.json();
    return out.success === true;
  } catch {
    return false;
  }
}

async function senderHash(salt: string, ip: string, day: string): Promise<string> {
  const bytes = new TextEncoder().encode(`${salt}|${day}|${ip}`);
  const digest = await crypto.subtle.digest('SHA-256', bytes);
  return [...new Uint8Array(digest)]
    .slice(0, 16)
    .map((b) => b.toString(16).padStart(2, '0'))
    .join('');
}

const reply = (status: number, error?: string) =>
  new Response(error ? JSON.stringify({ error }) : null, {
    status,
    headers: { 'Content-Type': 'application/json', 'Cache-Control': 'no-store' },
  });

export interface Deps {
  store: Store;
  verify: (token: string, ip: string | null) => Promise<boolean>;
  now: () => Date;
  salt: string;
}

export async function handleReport(request: Request, deps: Deps): Promise<Response> {
  // From this site's own pages only
  const origin = request.headers.get('Origin');
  if (!origin || origin !== new URL(request.url).origin) return reply(403, 'wrong origin');
  if (!(request.headers.get('Content-Type') ?? '').startsWith('application/json')) return reply(415, 'json only');
  const text = await request.text();
  if (text.length > LIMITS.bodyBytes) return reply(413, 'too big');
  let raw: unknown;
  try {
    raw = JSON.parse(text);
  } catch {
    return reply(400, 'bad json');
  }
  const token = (raw as { token?: unknown } | null)?.token;
  if (typeof token !== 'string' || !token || token.length > 2048) return reply(400, 'no check token');
  const body = parseReport(raw);
  if (typeof body === 'string') return reply(400, body);

  const ip = request.headers.get('CF-Connecting-IP');
  if (!(await deps.verify(token, ip))) return reply(403, 'check failed');

  const now = deps.now();
  const iso = now.toISOString();
  const reporter = await senderHash(deps.salt, ip ?? 'unknown', iso.slice(0, 10));
  const hourAgo = new Date(now.getTime() - 3600_000).toISOString();
  const dayAgo = new Date(now.getTime() - 86400_000).toISOString();
  if ((await deps.store.senderCount(reporter, hourAgo)) >= LIMITS.perSenderHour) return reply(429, 'slow down');
  if ((await deps.store.senderCount(reporter, dayAgo)) >= LIMITS.perSenderDay) return reply(429, 'slow down');
  if ((await deps.store.siteCount(dayAgo)) >= LIMITS.siteDay) return reply(503, 'busy');

  const added = await deps.store.add({ ...body, report_timestamp: iso, reporter });
  return added ? reply(204) : reply(409, 'already reported');
}

export const onRequestPost = async ({ request, env }: Context): Promise<Response> => {
  const secret = env.TURNSTILE_SECRET;
  if (!secret || !env.REPORTS) return reply(503, 'reports are not set up');
  return handleReport(request, {
    store: d1Store(env.REPORTS),
    verify: (token, ip) => turnstileVerify(token, secret, ip),
    now: () => new Date(),
    salt: env.REPORT_SALT || secret,
  });
};
