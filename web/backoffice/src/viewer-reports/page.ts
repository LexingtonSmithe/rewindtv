// The Reports page: viewers' reports by upload and reason, open ones first. Nothing changes because of a report on its
// own: the owner gets new ones from the site, may check the file or measure its sound first, then resolves one
// upload's reports of one reason (remove the file, mark it NSFW, set its sound level, mark a copy wrong, or dismiss),
// asked first. Its own small model: the uploads, the filter, what each check found, and the one prompt.
import type {
  JobStarted,
  ReportCopy,
  ReportReason,
  ReportUpload,
  Resolution,
  ResolveAnswer,
  ResolveBody,
} from '../api';
import { ApiError } from '../api';
import { el, fill, show } from '../dom';
import { isActive, type JobView } from '../types';

export interface ReportsApi {
  getReports(): Promise<{ uploads: ReportUpload[] }>;
  postReportsPull(): Promise<JobStarted>;
  postReportCheck(id: string, file: string): Promise<JobStarted>;
  postReportMeasure(id: string, file: string): Promise<JobStarted>;
  postReportResolve(body: ResolveBody): Promise<ResolveAnswer>;
  getJob(id: string): Promise<{ job: JobView }>;
}

export type Filter = 'open' | 'resolved' | 'all';

const FILTERS: [Filter, string][] = [
  ['open', 'Open'],
  ['resolved', 'Resolved'],
  ['all', 'All'],
];

/** What each resolution's button says. */
export const ACTIONS: [Resolution, string][] = [
  ['remove', 'Remove the file'],
  ['nsfw', 'Mark NSFW'],
  ['level', 'Set the level'],
  ['wrong', 'Mark the copy wrong'],
  ['dismiss', 'Dismiss'],
];

/** The resolution a reason most often wants: drawn as the main button. */
export function suggested(reason: string): Resolution {
  return (
    ({ broken: 'remove', nsfw: 'nsfw', quality: 'level', incorrect_data: 'wrong' } as Record<string, Resolution>)[
      reason
    ] ?? 'dismiss'
  );
}

/** The uploads the filter and search show: open (any reason open), resolved (none open) or all; the search over the
 * title, identifier, file and the copies' titles (any case). */
export function shown(uploads: ReportUpload[], filter: Filter, q: string): ReportUpload[] {
  const t = q.trim().toLowerCase();
  return uploads.filter(
    (u) =>
      (filter === 'all' || (filter === 'open') === u.open > 0) &&
      (!t || [u.title, u.id, u.file, ...u.copies.map((c) => c.title_name)].some((s) => s.toLowerCase().includes(t))),
  );
}

export function copyName(c: ReportCopy): string {
  if (c.episode === null) return c.season === null ? c.title_name : `${c.title_name} series ${c.season}`;
  const title = c.episode_title ? ` “${c.episode_title}”` : '';
  return `${c.title_name} ${c.season ?? '?'}x${c.episode}${title}`;
}

/** An ISO time as "2026-11-02 12:00". */
const when = (iso: string | null): string => (iso ? iso.slice(0, 16).replace('T', ' ') : '');

const plural = (n: number, one: string, many = `${one}s`): string => `${n} ${n === 1 ? one : many}`;

const keyOf = (u: { id: string; file: string }): string => `${u.id}/${u.file}`;

interface Asking {
  upload: ReportUpload;
  reason: ReportReason;
  action: Resolution;
  why: string;
  copy: ReportCopy | null;
}

export class ReportsPage {
  readonly root: HTMLElement;
  private uploads: ReportUpload[] = [];
  private filter: Filter = 'open';
  private asking: Asking | null = null;
  /** What a check or measurement found, by upload file. */
  private readonly found = new Map<string, string>();
  /** Uploads with a check or measurement under way, and whether a pull is. */
  private readonly busy = new Set<string>();
  private pulling = false;
  private readonly pollDelay: number;
  private readonly search: HTMLInputElement;
  private readonly chips: HTMLElement;
  private readonly pull: HTMLButtonElement;
  private readonly message: HTMLElement;
  private readonly problem: HTMLElement;
  private readonly count: HTMLElement;
  private readonly list: HTMLElement;
  private readonly prompt: HTMLElement;
  private readonly promptLines: HTMLElement;
  private readonly promptYes: HTMLButtonElement;
  /** The why typed for each reason, kept across redraws. */
  private readonly whys = new Map<string, string>();
  /** The copy chosen for each reason, kept across redraws. */
  private readonly copies = new Map<string, number>();

  constructor(
    private readonly api: ReportsApi,
    options: { pollDelay?: number } = {},
  ) {
    this.pollDelay = options.pollDelay ?? 1000;
    this.search = el('input', {
      type: 'search',
      id: 'reports-search',
      placeholder: 'Search titles, uploads and files…',
      'aria-label': 'Search the reports',
      oninput: () => this.draw(),
    });
    this.chips = el('div', { class: 'chips', role: 'group', 'aria-label': 'Show' });
    this.pull = el('button', { type: 'button', onclick: () => void this.getNew() }, 'Get new reports');
    this.message = el('p', { class: 'note', 'aria-live': 'polite' });
    this.problem = el('p', { class: 'warning', 'aria-live': 'polite' });
    this.count = el('p', { class: 'count' });
    this.list = el('div');
    this.promptLines = el('div', { class: 'lines' });
    this.promptYes = el('button', { type: 'button', onclick: () => void this.answer(true) }, 'Yes (Y)');
    this.prompt = el(
      'div',
      { class: 'prompt', role: 'dialog', 'aria-modal': 'true', 'aria-labelledby': 'reports-prompt', hidden: true },
      el(
        'div',
        { class: 'box' },
        el('h2', { id: 'reports-prompt' }, 'Are you sure?'),
        this.promptLines,
        el(
          'p',
          {},
          this.promptYes,
          ' ',
          el('button', { type: 'button', onclick: () => void this.answer(false) }, 'No (N)'),
        ),
      ),
    );
    document.addEventListener('keydown', (e) => {
      if (this.prompt.hidden) return;
      const k = e.key.toLowerCase();
      if (k === 'y') void this.answer(true);
      else if (k === 'n' || k === 'escape') void this.answer(false);
      else return;
      e.preventDefault();
    });
    this.root = el(
      'div',
      {},
      el(
        'p',
        { class: 'note' },
        'Nothing changes because of a report on its own. Resolve each here; run schedule (then deploy) for a change ' +
          'to go out.',
      ),
      el('p', {}, this.pull),
      this.message,
      this.problem,
      el('div', { class: 'filters' }, this.search, this.chips),
      this.count,
      this.list,
      this.prompt,
    );
  }

  async start(): Promise<void> {
    await this.load();
  }

  private async load(): Promise<void> {
    try {
      this.uploads = (await this.api.getReports()).uploads;
    } catch (e) {
      fill(this.problem, `The back office isn't answering: ${(e as Error).message}`);
    }
    this.draw();
  }

  setFilter(filter: Filter): void {
    this.filter = filter;
    this.draw();
  }

  private draw(): void {
    fill(
      this.chips,
      ...FILTERS.map(([f, name]) =>
        el(
          'button',
          { type: 'button', 'aria-pressed': String(f === this.filter), onclick: () => this.setFilter(f) },
          name,
        ),
      ),
    );
    this.pull.disabled = this.pulling;
    fill(this.pull, this.pulling ? 'Getting new reports…' : 'Get new reports');
    const list = shown(this.uploads, this.filter, this.search.value);
    const open = this.uploads.reduce((n, u) => n + u.open, 0);
    fill(
      this.count,
      `${plural(list.length, 'upload')} shown · ${plural(open, 'report')} open across ${plural(
        this.uploads.filter((u) => u.open > 0).length,
        'upload',
      )}.`,
    );
    fill(
      this.list,
      ...(list.length ? list.map((u) => this.drawUpload(u)) : [el('p', { class: 'note' }, 'No reports to show.')]),
    );
    show(this.prompt, !!this.asking);
    const a = this.asking;
    fill(this.promptLines, ...(a ? this.promptText(a).map((line) => el('p', {}, line)) : []));
  }

  private drawUpload(u: ReportUpload): HTMLElement {
    const key = keyOf(u);
    const busy = this.busy.has(key);
    const marks = [
      !u.marks.held ? el('span', { class: 'not' }, 'Not held (dropped since?)') : null,
      u.marks.broken ? el('span', { class: 'not' }, `Removed: ${u.marks.broken}`) : null,
      u.marks.nsfw ? el('span', { class: 'warning' }, 'NSFW') : null,
      u.marks.held
        ? el('span', {}, u.marks.lufs === null ? 'Level unmeasured' : `Level ${u.marks.lufs.toFixed(1)} LUFS`)
        : null,
    ].filter((m): m is HTMLSpanElement => m !== null);
    const found = this.found.get(key);
    return el(
      'section',
      { class: 'step report-upload' },
      el(
        'h2',
        {},
        el('a', { href: u.link, target: '_blank', rel: 'noopener' }, u.title),
        ' ',
        el('span', { class: 'note' }, `${u.id} · ${u.file}`),
      ),
      el(
        'p',
        {},
        u.copies.length
          ? `Plays as: ${u.copies.map(copyName).join('; ')}`
          : el('span', { class: 'note' }, 'No copy plays it now.'),
      ),
      el('p', { class: 'marks' }, ...marks.flatMap((m, i) => (i ? [' · ', m] : [m]))),
      u.marks.held
        ? el(
            'p',
            {},
            el(
              'button',
              { type: 'button', class: 'small', disabled: busy, onclick: () => void this.check(u, 'check') },
              'Check the file',
            ),
            ' ',
            el(
              'button',
              { type: 'button', class: 'small', disabled: busy, onclick: () => void this.check(u, 'measure') },
              'Measure the sound',
            ),
            ' ',
            el('span', { class: 'note', 'aria-live': 'polite' }, busy ? 'Working…' : (found ?? '')),
          )
        : null,
      ...u.reasons.filter((r) => this.filter !== 'open' || r.open > 0).map((r) => this.drawReason(u, r)),
    );
  }

  private drawReason(u: ReportUpload, r: ReportReason): HTMLElement {
    const head =
      r.open > 0
        ? `${r.label}: ${r.open} open, ${plural(r.viewers, 'viewer')} · latest ${when(r.latest)}`
        : `${r.label}: resolved, ${r.outcome ?? ''} (${when(r.handled)})`;
    const details = el(
      'details',
      { class: 'series report-reason', open: r.open > 0 },
      el('summary', {}, head),
      el(
        'div',
        { class: 'table-wrap' },
        el(
          'table',
          { class: 'report' },
          el(
            'thead',
            {},
            el(
              'tr',
              {},
              el('th', {}, 'Said'),
              el('th', {}, 'Where'),
              el('th', {}, 'Video time'),
              el('th', {}, 'Reported'),
              el('th', {}, 'Done'),
            ),
          ),
          el(
            'tbody',
            {},
            ...r.reports.map((x) =>
              el(
                'tr',
                {},
                el('td', {}, x.said),
                el('td', {}, x.where),
                el('td', {}, el('a', { href: x.video, target: '_blank', rel: 'noopener' }, x.at_text)),
                el('td', {}, when(x.when)),
                el('td', { class: x.handled ? 'mine' : 'guess' }, x.outcome ?? 'open'),
              ),
            ),
          ),
        ),
      ),
      r.open > 0 ? this.drawResolve(u, r) : null,
    );
    return details;
  }

  private drawResolve(u: ReportUpload, r: ReportReason): HTMLElement {
    const rkey = `${keyOf(u)}#${r.reason}`;
    const why = el('input', {
      'aria-label': `Why (${r.label}, ${u.file})`,
      placeholder: 'why (optional): never loads, a film poster…',
      value: this.whys.get(rkey) ?? '',
      oninput: (e: Event) => this.whys.set(rkey, (e.target as HTMLInputElement).value),
    });
    const chosen = this.copies.get(rkey) ?? u.copies[0]?.id;
    const copy =
      u.copies.length > 1
        ? el(
            'select',
            {
              'aria-label': `Which copy (${u.file})`,
              onchange: (e: Event) => this.copies.set(rkey, Number((e.target as HTMLSelectElement).value)),
            },
            ...u.copies.map((c) => el('option', { value: c.id, selected: c.id === chosen }, copyName(c))),
          )
        : null;
    const main = suggested(r.reason);
    const buttons = ACTIONS.map(([action, label]) => {
      const text = action === 'level' && u.measured !== null ? `Set the level to ${u.measured.toFixed(1)} LUFS` : label;
      const off =
        (action !== 'dismiss' && !u.marks.held) ||
        (action === 'level' && u.measured === null) ||
        (action === 'wrong' && !u.copies.length) ||
        (action === 'remove' && !!u.marks.broken) ||
        (action === 'nsfw' && u.marks.nsfw);
      return el(
        'button',
        {
          type: 'button',
          class: action === main ? 'small primary' : 'small',
          disabled: off,
          title: action === 'level' && u.measured === null ? 'Measure the sound first' : null,
          onclick: () => {
            const pick = u.copies.find((c) => c.id === (this.copies.get(rkey) ?? u.copies[0]?.id)) ?? null;
            this.ask({ upload: u, reason: r, action, why: (this.whys.get(rkey) ?? '').trim(), copy: pick });
          },
        },
        text,
      );
    });
    return el(
      'div',
      { class: 'resolve' },
      el('p', {}, why),
      copy ? el('p', {}, copy) : null,
      el('p', { class: 'resolve-buttons' }, ...buttons.flatMap((b, i) => (i ? [' ', b] : [b]))),
    );
  }

  private promptText(a: Asking): string[] {
    const what = `${a.reason.label}, ${plural(a.reason.open, 'report')}`;
    const why = a.why ? `: ${a.why}` : '';
    const lines: Record<Resolution, string[]> = {
      remove: [`Remove ${a.upload.file} (${what})${why}?`, 'It stops playing everywhere; every copy of it goes dark.'],
      nsfw: [`Mark ${a.upload.file} NSFW (${what})?`, 'Off children’s channels, and night only elsewhere.'],
      level: [
        `Set ${a.upload.file}’s level to ${a.upload.measured?.toFixed(1) ?? '?'} LUFS (${what})?`,
        a.upload.marks.lufs === null ? 'It’s unmeasured now.' : `It’s ${a.upload.marks.lufs.toFixed(1)} LUFS now.`,
      ],
      wrong: [
        `Mark ${a.copy ? copyName(a.copy) : 'the copy'} wrong (${what})${why}?`,
        'Its spot takes another copy, or opens for a recheck.',
      ],
      dismiss: [
        `Dismiss ${plural(a.reason.open, 'report')} of ${a.upload.file} (${a.reason.label})${why}?`,
        'Nothing changes.',
      ],
    };
    return lines[a.action];
  }

  private ask(asking: Asking): void {
    this.asking = asking;
    this.draw();
    this.promptYes.focus();
  }

  async answer(yes: boolean): Promise<void> {
    const a = this.asking;
    this.asking = null;
    this.draw();
    if (!yes || !a) return;
    fill(this.problem, '');
    try {
      const done = await this.api.postReportResolve({
        id: a.upload.id,
        file: a.upload.file,
        reason: a.reason.reason,
        action: a.action,
        why: a.why || null,
        copy_id: a.action === 'wrong' ? (a.copy?.id ?? null) : null,
      });
      const rkey = `${keyOf(a.upload)}#${a.reason.reason}`;
      this.whys.delete(rkey);
      this.copies.delete(rkey);
      this.uploads = done.uploads;
      fill(this.message, `${a.upload.file}, ${a.reason.label}: ${done.outcome}.`);
    } catch (e) {
      fill(this.problem, e instanceof ApiError ? e.message : String(e));
    }
    this.draw();
  }

  /** Run a job to its end, asking after it every pollDelay; the job as it ended. */
  private async runJob(started: Promise<JobStarted>): Promise<JobView> {
    const id = (await started).job;
    for (;;) {
      const job = (await this.api.getJob(id)).job;
      if (!isActive(job)) return job;
      await new Promise((r) => setTimeout(r, this.pollDelay));
    }
  }

  private failed(job: JobView): string | null {
    if (job.state === 'failed') return job.error ?? 'it failed';
    if (job.state === 'cancelled') return 'taken out of the queue';
    return null;
  }

  /** Get the reports made since the last kept, then read the list again. */
  async getNew(): Promise<void> {
    if (this.pulling) return;
    this.pulling = true;
    fill(this.problem, '');
    this.draw();
    try {
      const job = await this.runJob(this.api.postReportsPull());
      const why = this.failed(job);
      if (why) fill(this.problem, why);
      else {
        const n = (job.result as unknown as { pulled: number }).pulled;
        fill(this.message, n ? `${plural(n, 'new report')}.` : 'No new reports.');
      }
    } catch (e) {
      fill(this.problem, e instanceof ApiError ? e.message : String(e));
    }
    this.pulling = false;
    await this.load();
  }

  /** Check the file, or measure its sound: what was found is shown beside the buttons; a measurement can then be
   * kept as its level. */
  async check(u: ReportUpload, what: 'check' | 'measure'): Promise<void> {
    const key = keyOf(u);
    if (this.busy.has(key)) return;
    this.busy.add(key);
    this.draw();
    let found: string;
    try {
      const job = await this.runJob(
        what === 'check' ? this.api.postReportCheck(u.id, u.file) : this.api.postReportMeasure(u.id, u.file),
      );
      const why = this.failed(job);
      if (why) found = `Couldn’t: ${why}`;
      else if (what === 'check') {
        const r = job.result as unknown as { verdict: string; why: string };
        found =
          r.verdict === 'broken'
            ? `Broken: ${r.why}`
            : r.verdict === 'plays'
              ? `Plays: ${r.why}`
              : `Can’t tell: ${r.why}`;
      } else {
        const r = job.result as unknown as { lufs: number | null; on_file: number | null };
        const was = r.on_file === null ? 'unmeasured' : `${r.on_file.toFixed(1)} LUFS`;
        found = r.lufs === null ? 'Couldn’t read the sound.' : `Measures ${r.lufs.toFixed(1)} LUFS (on file: ${was}).`;
      }
    } catch (e) {
      found = `Couldn’t: ${e instanceof ApiError ? e.message : String(e)}`;
    }
    this.found.set(key, found);
    this.busy.delete(key);
    if (what === 'measure') await this.load();
    else this.draw();
  }
}
