import { byId, el } from '../lib/dom';
import { currentProfile } from '../lib/profile';
import { REASONS, type Reason, type ReportBody, hasReported, markReported, videoKey } from '../lib/reports';
import { type At, nowSec } from '../lib/schedule';

/** What a report is about: the video on screen, where it's watched, and how far into the file the viewer is. */
export interface ReportTarget {
  id: string;
  file: string;
  /** the profile watched, or `vhs` for the VCR (lib/reports VHS_PROFILE) */
  profile: string;
  /** the channel (1–5), or 0 for the VCR */
  channel: number;
  /** seconds into the file now */
  timestamp: () => number;
}

// Cloudflare Turnstile: tells people from bots without a puzzle for most viewers. Loaded the first time someone
// opens the list, so viewers who never report don't load it.
interface Turnstile {
  render(
    el: HTMLElement,
    options: {
      sitekey: string;
      appearance?: 'always' | 'execute' | 'interaction-only';
      theme?: 'dark' | 'light' | 'auto';
      callback?: (token: string) => void;
      'expired-callback'?: () => void;
      'error-callback'?: () => void;
    },
  ): string;
  reset(widget: string): void;
}
declare global {
  interface Window {
    turnstile?: Turnstile;
  }
}

const SCRIPT = 'https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit';
// The site key is public; it's set in web/.env (VITE_TURNSTILE_SITE_KEY)
const SITE_KEY = (import.meta.env.VITE_TURNSTILE_SITE_KEY as string | undefined) ?? '';
const TOKEN_WAIT = 30_000;

let loading: Promise<Turnstile> | null = null;
function loadTurnstile(): Promise<Turnstile> {
  loading ??= new Promise<Turnstile>((resolve, reject) => {
    if (window.turnstile) return resolve(window.turnstile);
    const s = document.createElement('script');
    s.src = SCRIPT;
    s.async = true;
    s.onload = () => (window.turnstile ? resolve(window.turnstile) : reject(new Error('no turnstile')));
    s.onerror = () => {
      loading = null;
      reject(new Error('turnstile did not load'));
    };
    document.head.append(s);
  });
  return loading;
}

/** Seconds into the file at this moment: where in the video the viewer is. */
export function videoTimestamp(at: At, now = nowSec()): number {
  return Math.max(0, (at.slot.start ?? 0) + (now - at.startsAt));
}

/** What's on a channel as a report's subject, or null when there's nothing to report (a closedown). */
export function tvTarget(at: At): ReportTarget | null {
  const { slot } = at;
  if (slot.closedown || !slot.file) return null;
  return {
    id: slot.id,
    file: slot.file,
    profile: currentProfile().id,
    channel: at.schedule.number,
    timestamp: () => videoTimestamp(at),
  };
}

/**
 * "Report Issue" at the foot of P301: a fixed list of what can be wrong with what's on. One report per video per
 * session; once sent, the button says "Reported :)" for as long as that video is on, and whenever it's on again.
 */
export class ReportButton {
  private readonly box = byId('report');
  private readonly button = byId<HTMLButtonElement>('reportBtn');
  private readonly list = byId('reportList');
  private readonly details = byId('reportDetails');
  private readonly msg = byId('reportMsg');
  private reasonButtons = new Map<string, HTMLButtonElement>();
  private target: ReportTarget | null = null;
  private shown = '';
  private sending = false;
  private widget: string | null = null;
  private token: string | null = null;
  private waiting: ((token: string | null) => void)[] = [];

  constructor() {
    this.buildReasons();
    this.button.addEventListener('click', () => this.toggle());
  }

  /** The reason buttons, built once; they stay on screen while the list is open. */
  private buildReasons(): void {
    this.reasonButtons = new Map();
    this.list.replaceChildren(
      ...REASONS.map((r) => {
        const b = el('button', '', r.label);
        b.type = 'button';
        b.setAttribute('aria-expanded', 'false');
        b.setAttribute('aria-controls', 'reportDetails');
        b.addEventListener('click', () => this.showDetails(r));
        this.reasonButtons.set(r.key, b);
        return b;
      }),
    );
  }

  /** Below the reasons: the detail options for the chosen reason, which send the report when picked. */
  private showDetails(reason: (typeof REASONS)[number]): void {
    for (const [key, b] of this.reasonButtons) {
      const active = key === reason.key;
      b.classList.toggle('active', active);
      b.setAttribute('aria-expanded', String(active));
    }
    this.details.hidden = false;
    this.details.setAttribute('aria-label', `${reason.label}: what exactly?`);
    this.details.replaceChildren(
      ...reason.details.map((d) => {
        const b = el('button', '', d.label);
        b.type = 'button';
        b.addEventListener('click', () => void this.send(`${reason.key}:${d.key}` as Reason));
        return b;
      }),
    );
    this.details.querySelector('button')?.focus();
  }

  /** Clears any chosen reason and hides the detail options. */
  private clearDetails(): void {
    for (const b of this.reasonButtons.values()) {
      b.classList.remove('active');
      b.setAttribute('aria-expanded', 'false');
    }
    this.details.hidden = true;
    this.details.replaceChildren();
  }

  /** Called as what's on changes (and every second, cheaply): null when there's nothing to report. */
  update(target: ReportTarget | null): void {
    this.target = target;
    this.box.hidden = !target;
    const key = target ? videoKey(target) : '';
    if (key === this.shown) return;
    this.shown = key;
    this.close();
    this.msg.textContent = '';
    this.showState(!!target && hasReported(target));
  }

  private showState(done: boolean): void {
    this.button.textContent = done ? 'Reported :)' : 'Report Issue';
    this.button.disabled = done;
    this.button.classList.toggle('done', done);
  }

  private toggle(): void {
    if (this.list.hidden) this.open();
    else this.close();
  }

  private open(): void {
    this.list.hidden = false;
    this.clearDetails();
    this.button.setAttribute('aria-expanded', 'true');
    this.list.querySelector('button')?.focus();
    void this.prepareCheck();
  }

  private close(): void {
    this.list.hidden = true;
    this.clearDetails();
    this.button.setAttribute('aria-expanded', 'false');
  }

  /** Starts Turnstile's check as the list opens, so a token is usually ready by the time a reason is picked. */
  private async prepareCheck(): Promise<void> {
    if (this.widget || !SITE_KEY) return;
    try {
      const ts = await loadTurnstile();
      if (this.widget) return;
      this.widget = ts.render(byId('reportCheck'), {
        sitekey: SITE_KEY,
        appearance: 'interaction-only', // only shows itself if it needs the viewer to tick a box
        theme: 'dark',
        callback: (t) => this.gotToken(t),
        'expired-callback': () => {
          this.token = null;
          if (this.widget) ts.reset(this.widget);
        },
        'error-callback': () => this.gotToken(null),
      });
    } catch {
      this.gotToken(null);
    }
  }

  private gotToken(token: string | null): void {
    const waiter = this.waiting.shift();
    if (waiter) waiter(token);
    else this.token = token;
  }

  private nextToken(): Promise<string | null> {
    if (this.token) {
      const t = this.token;
      this.token = null;
      return Promise.resolve(t);
    }
    return new Promise((resolve) => {
      const done = (t: string | null) => {
        clearTimeout(timer);
        resolve(t);
      };
      const timer = setTimeout(() => {
        this.waiting = this.waiting.filter((w) => w !== done);
        resolve(null);
      }, TOKEN_WAIT);
      this.waiting.push(done);
    });
  }

  private async send(report: Reason): Promise<void> {
    const target = this.target;
    if (!target || this.sending || hasReported(target)) return;
    const slot = { id: target.id, file: target.file };
    this.sending = true;
    this.list.hidden = true;
    this.details.hidden = true;
    this.msg.textContent = 'Sending…';
    const body: ReportBody = {
      id: target.id,
      file: target.file,
      profile: target.profile,
      channel: target.channel,
      report,
      video_timestamp: Math.round(target.timestamp() * 10) / 10,
    };
    try {
      if (!SITE_KEY) throw new Error('not set up');
      await this.prepareCheck();
      const token = await this.nextToken();
      if (!token) throw new Error('no token');
      const r = await fetch('/api/report', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ...body, token }),
      });
      if (r.status === 204 || r.status === 409) {
        // (409: this viewer reported it already, from another tab say)
        markReported(slot);
        if (videoKey(slot) === this.shown) this.showState(true);
        this.msg.textContent = 'Thank you';
        this.close();
      } else if (r.status === 429) {
        this.msg.textContent = 'Too many reports. Try later';
      } else {
        throw new Error(String(r.status));
      }
    } catch {
      this.msg.textContent = "Couldn't send. Try again";
      if (videoKey(slot) === this.shown) this.open();
    } finally {
      this.sending = false;
      if (this.widget) window.turnstile?.reset(this.widget); // each token is good for one report
    }
  }
}
