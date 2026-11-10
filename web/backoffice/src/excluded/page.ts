// The Excluded page (upload-excludes R4.2–R4.4): every upload the owner said never to use, with a search, a box to
// exclude another by link before any search finds it, and Lift on each (asked first). Its own small model: the rows,
// what's typed, and the one prompt.
import type { ExcludeCopy, ExcludeRow } from '../api';
import { ApiError } from '../api';
import { el, fill, setValue, show } from '../dom';
import { excludeCopyName } from '../values/app';

export interface ExcludedApi {
  getExcludes(): Promise<{ rows: ExcludeRow[] }>;
  getExcludeCopies(identifier: string): Promise<{ copies: ExcludeCopy[] }>;
  postExclude(link: string, reason: string, note?: string | null): Promise<{ identifier: string; marked: number[] }>;
  postExcludeLift(identifier: string): Promise<{ identifier: string; lifted: boolean }>;
}

/** What the Y/N prompt is about to do. */
type Asking = { kind: 'lift'; identifier: string } | { kind: 'add'; link: string; reason: string; others: string[] };

/** Rows whose identifier, reason or note holds the search (any case). */
export function matching(rows: ExcludeRow[], q: string): ExcludeRow[] {
  const t = q.trim().toLowerCase();
  if (!t) return rows;
  return rows.filter((r) => [r.identifier, r.reason, r.note ?? ''].some((s) => s.toLowerCase().includes(t)));
}

const day = (iso: string): string => iso.slice(0, 10);

export class ExcludedPage {
  readonly root: HTMLElement;
  private rows: ExcludeRow[] = [];
  private asking: Asking | null = null;
  private readonly search: HTMLInputElement;
  private readonly link: HTMLInputElement;
  private readonly reason: HTMLInputElement;
  private readonly note: HTMLInputElement;
  private readonly message: HTMLElement;
  private readonly problem: HTMLElement;
  private readonly count: HTMLElement;
  private readonly body: HTMLElement;
  private readonly prompt: HTMLElement;
  private readonly promptLines: HTMLElement;
  private readonly promptYes: HTMLButtonElement;

  constructor(private readonly api: ExcludedApi) {
    this.search = el('input', {
      type: 'search',
      id: 'exclude-search',
      placeholder: 'Search identifiers and reasons…',
      'aria-label': 'Search the excluded uploads',
      oninput: () => this.draw(),
    });
    this.link = el('input', { id: 'exclude-link', placeholder: 'https://archive.org/details/…' });
    this.reason = el('input', { id: 'exclude-why', placeholder: 'a fan edit, the American version…' });
    this.note = el('input', { id: 'exclude-note', placeholder: 'optional' });
    this.problem = el('p', { class: 'warning', 'aria-live': 'polite' });
    this.message = el('p', { class: 'note', 'aria-live': 'polite' });
    this.count = el('p', { class: 'note' });
    this.body = el('tbody');
    this.promptLines = el('div', { class: 'lines' });
    this.promptYes = el('button', { type: 'button', onclick: () => void this.answer(true) }, 'Yes (Y)');
    this.prompt = el(
      'div',
      { class: 'prompt', role: 'dialog', 'aria-modal': 'true', 'aria-labelledby': 'excluded-prompt', hidden: true },
      el(
        'div',
        { class: 'box' },
        el('h2', { id: 'excluded-prompt' }, 'Are you sure?'),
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
    const add = el(
      'form',
      {
        class: 'step fields',
        onsubmit: (e: Event) => {
          e.preventDefault();
          void this.askAdd();
        },
      },
      el('h2', {}, 'Never use an upload'),
      el(
        'div',
        { class: 'field wide' },
        el('label', { for: 'exclude-link' }, 'archive.org link or identifier'),
        this.link,
      ),
      el('div', { class: 'field' }, el('label', { for: 'exclude-why' }, 'Why'), this.reason),
      el('div', { class: 'field' }, el('label', { for: 'exclude-note' }, 'Note'), this.note),
      el('p', { class: 'wide' }, el('button', { type: 'submit' }, 'Exclude')),
      el('div', { class: 'wide' }, this.problem),
    );
    this.root = el(
      'div',
      {},
      el(
        'p',
        { class: 'note' },
        'Copy searches never take these uploads. Excluding one marks its copies wrong; lifting it changes no copy.',
      ),
      add,
      this.message,
      el(
        'section',
        { class: 'step' },
        el('h2', {}, 'Excluded uploads'),
        this.search,
        this.count,
        el(
          'table',
          { class: 'report' },
          el(
            'thead',
            {},
            el(
              'tr',
              {},
              el('th', {}, 'Upload'),
              el('th', {}, 'Why'),
              el('th', {}, 'When'),
              el('th', {}, 'From'),
              el('th', {}, ''),
            ),
          ),
          this.body,
        ),
      ),
      this.prompt,
    );
  }

  async start(): Promise<void> {
    try {
      this.rows = (await this.api.getExcludes()).rows;
    } catch (e) {
      fill(this.message, `The back office isn't answering: ${(e as Error).message}`);
    }
    this.draw();
  }

  private draw(): void {
    const shown = matching(this.rows, this.search.value);
    fill(
      this.count,
      shown.length === this.rows.length ? `${this.rows.length} excluded.` : `${shown.length} of ${this.rows.length}.`,
    );
    fill(
      this.body,
      ...shown.map((r) =>
        el(
          'tr',
          {},
          el(
            'td',
            { class: 'name' },
            el(
              'a',
              { href: `https://archive.org/details/${r.identifier}`, target: '_blank', rel: 'noopener' },
              r.identifier,
            ),
          ),
          el('td', {}, r.reason, r.note ? el('span', { class: 'note' }, ` · ${r.note}`) : null),
          el('td', {}, day(r.set_at)),
          el('td', {}, r.source === 'file' ? 'uploads.json' : 'you'),
          el(
            'td',
            {},
            el(
              'button',
              {
                type: 'button',
                class: 'small',
                'aria-label': `Lift the exclude on ${r.identifier}`,
                onclick: () => this.ask({ kind: 'lift', identifier: r.identifier }),
              },
              'Lift',
            ),
          ),
        ),
      ),
    );
    show(this.prompt, !!this.asking);
    const a = this.asking;
    fill(
      this.promptLines,
      ...(a?.kind === 'lift'
        ? [el('p', {}, `Lift the exclude on ${a.identifier}?`), el('p', {}, 'Later searches may find it again.')]
        : a?.kind === 'add'
          ? [
              el('p', {}, `Never use ${a.link}: ${a.reason}?`),
              a.others.length
                ? el('p', {}, `Marked wrong with it: ${a.others.join(', ')}.`)
                : el('p', { class: 'note' }, 'No copy of it plays now.'),
            ]
          : []),
    );
  }

  private ask(asking: Asking): void {
    this.asking = asking;
    this.draw();
    this.promptYes.focus();
  }

  /** Check what was typed, then ask, listing the copies it would mark wrong. */
  private async askAdd(): Promise<void> {
    const link = this.link.value.trim();
    const reason = this.reason.value.trim();
    fill(this.problem, '');
    if (!link) return void fill(this.problem, 'Give an archive.org link or identifier.');
    if (!reason) return void fill(this.problem, 'Say why it’s never to be used.');
    try {
      const { copies } = await this.api.getExcludeCopies(link);
      this.ask({ kind: 'add', link, reason, others: copies.map(excludeCopyName) });
    } catch (e) {
      fill(this.problem, e instanceof ApiError ? e.message : String(e));
    }
  }

  async answer(yes: boolean): Promise<void> {
    const a = this.asking;
    this.asking = null;
    this.draw();
    if (!yes || !a) return;
    try {
      if (a.kind === 'lift') {
        await this.api.postExcludeLift(a.identifier);
        fill(this.message, `Lifted: ${a.identifier} may be found again.`);
      } else {
        const { identifier, marked } = await this.api.postExclude(a.link, a.reason, this.note.value.trim() || null);
        const n = marked.length;
        fill(this.message, `Excluded ${identifier}: ${n} ${n === 1 ? 'copy' : 'copies'} marked wrong.`);
        for (const input of [this.link, this.reason, this.note]) setValue(input, '');
      }
      this.rows = (await this.api.getExcludes()).rows;
    } catch (e) {
      fill(this.problem, e instanceof ApiError ? e.message : String(e));
    }
    this.draw();
  }
}
