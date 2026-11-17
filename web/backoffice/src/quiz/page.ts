// The Quiz page (teletext-games R8.2, design 7, 11.2): every question Quickfire may ask, trivia and the catalogue's,
// and No Signal's puzzles, with a search, the source and whether it's struck; Strike (why, then asked) and Lift (asked, Y/N). A strike takes effect at
// the next `quiz`: a day already begun keeps its questions.
import type { QuizRow } from '../api';
import { ApiError } from '../api';
import { el, fill, setValue, show } from '../dom';

export interface QuizApi {
  getQuiz(): Promise<{ rows: QuizRow[] }>;
  postQuizStrike(id: string, why: string): Promise<{ id: string; struck: boolean }>;
  postQuizLift(id: string): Promise<{ id: string; lifted: boolean }>;
}

export type Source = 'all' | 'trivia' | 'catalogue' | 'hangman';
const SOURCE_NAMES = { trivia: 'Trivia API', catalogue: 'catalogue', hangman: 'No Signal' } as const;
export type Struck = 'all' | 'struck' | 'live';

/** Shown at once, at most: a search narrows the rest. */
export const SHOWN = 200;

/** Rows whose id, question, answer or reason holds the search (any case), of the source and struck state chosen. */
export function matching(rows: QuizRow[], q: string, source: Source = 'all', struck: Struck = 'all'): QuizRow[] {
  const t = q.trim().toLowerCase();
  return rows.filter(
    (r) =>
      (source === 'all' || r.source === source) &&
      (struck === 'all' || (struck === 'struck') === !!r.struck) &&
      (!t || [r.id, r.text, r.answer, r.struck?.why ?? ''].some((s) => s.toLowerCase().includes(t))),
  );
}

type Asking = { kind: 'strike'; row: QuizRow } | { kind: 'lift'; row: QuizRow };

export class QuizPage {
  readonly root: HTMLElement;
  private rows: QuizRow[] = [];
  private asking: Asking | null = null;
  private readonly search: HTMLInputElement;
  private readonly source: HTMLSelectElement;
  private readonly struck: HTMLSelectElement;
  private readonly count: HTMLElement;
  private readonly message: HTMLElement;
  private readonly body: HTMLElement;
  private readonly prompt: HTMLElement;
  private readonly promptLines: HTMLElement;
  private readonly why: HTMLInputElement;
  private readonly whyField: HTMLElement;
  private readonly problem: HTMLElement;
  private readonly promptYes: HTMLButtonElement;

  constructor(private readonly api: QuizApi) {
    const redraw = () => this.draw();
    this.search = el('input', {
      type: 'search',
      id: 'quiz-search',
      placeholder: 'Search questions, answers and reasons…',
      'aria-label': 'Search the questions',
      oninput: redraw,
    });
    this.source = el(
      'select',
      { id: 'quiz-source', 'aria-label': 'Source', onchange: redraw },
      el('option', { value: 'all' }, 'Every source'),
      el('option', { value: 'trivia' }, 'The Trivia API'),
      el('option', { value: 'catalogue' }, 'The catalogue'),
      el('option', { value: 'hangman' }, 'No Signal'),
    );
    this.struck = el(
      'select',
      { id: 'quiz-struck', 'aria-label': 'Struck or not', onchange: redraw },
      el('option', { value: 'all' }, 'Struck or not'),
      el('option', { value: 'struck' }, 'Struck'),
      el('option', { value: 'live' }, 'Not struck'),
    );
    this.count = el('p', { class: 'note' });
    this.message = el('p', { class: 'note', 'aria-live': 'polite' });
    this.body = el('tbody');
    this.promptLines = el('div', { class: 'lines' });
    this.why = el('input', { id: 'quiz-why', placeholder: 'about 2012, wrong, too hard…' });
    this.whyField = el('p', { class: 'field' }, el('label', { for: 'quiz-why' }, 'Why'), this.why);
    this.problem = el('p', { class: 'warning', 'aria-live': 'polite' });
    this.promptYes = el('button', { type: 'submit' }, 'Yes');
    this.prompt = el(
      'div',
      { class: 'prompt', role: 'dialog', 'aria-modal': 'true', 'aria-labelledby': 'quiz-prompt', hidden: true },
      el(
        'form',
        {
          class: 'box',
          onsubmit: (e: Event) => {
            e.preventDefault();
            void this.answer(true);
          },
        },
        el('h2', { id: 'quiz-prompt' }, 'Are you sure?'),
        this.promptLines,
        this.whyField,
        this.problem,
        el(
          'p',
          {},
          this.promptYes,
          ' ',
          el('button', { type: 'button', onclick: () => void this.answer(false) }, 'No'),
        ),
      ),
    );
    document.addEventListener('keydown', (e) => {
      if (this.prompt.hidden) return;
      const k = e.key.toLowerCase();
      if (k === 'escape') void this.answer(false);
      else if (e.target === this.why)
        return; // (typing why)
      else if (k === 'y') void this.answer(true);
      else if (k === 'n') void this.answer(false);
      else return;
      e.preventDefault();
    });
    this.root = el(
      'div',
      {},
      el(
        'p',
        { class: 'note' },
        'Every question Quickfire may ask. A strike leaves it out from the next `quiz` on; a day already begun keeps it.',
      ),
      this.message,
      el(
        'section',
        { class: 'step' },
        el('p', { class: 'fields' }, this.search, ' ', this.source, ' ', this.struck),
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
              el('th', {}, 'Question'),
              el('th', {}, 'Answer'),
              el('th', {}, 'From'),
              el('th', {}, 'Struck'),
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
      this.rows = (await this.api.getQuiz()).rows;
    } catch (e) {
      fill(this.message, `The back office isn't answering: ${(e as Error).message}`);
    }
    this.draw();
  }

  private draw(): void {
    const all = matching(this.rows, this.search.value, this.source.value as Source, this.struck.value as Struck);
    const shown = all.slice(0, SHOWN);
    const struck = this.rows.filter((r) => r.struck).length;
    fill(
      this.count,
      all.length === this.rows.length
        ? `${this.rows.length} questions, ${struck} struck.`
        : `${all.length} of ${this.rows.length}.`,
      all.length > SHOWN ? ` Showing the first ${SHOWN}: search for the rest.` : '',
    );
    fill(
      this.body,
      ...shown.map((r) =>
        el(
          'tr',
          { 'data-id': r.id },
          el('td', { class: 'name' }, r.text, el('span', { class: 'note' }, ` · ${r.id}`)),
          el('td', {}, r.answer),
          el('td', {}, SOURCE_NAMES[r.source]),
          el('td', {}, r.struck ? `${r.struck.why} (${r.struck.struck_at.slice(0, 10)})` : ''),
          el(
            'td',
            {},
            el(
              'button',
              {
                type: 'button',
                class: 'small',
                'aria-label': `${r.struck ? 'Lift the strike on' : 'Strike'} ${r.id}`,
                onclick: () => this.ask({ kind: r.struck ? 'lift' : 'strike', row: r }),
              },
              r.struck ? 'Lift' : 'Strike',
            ),
          ),
        ),
      ),
    );
    show(this.prompt, !!this.asking);
    const a = this.asking;
    show(this.whyField, a?.kind === 'strike');
    fill(
      this.promptLines,
      ...(a?.kind === 'strike'
        ? [el('p', {}, `Strike “${a.row.text}”?`), el('p', { class: 'note' }, 'Say why, then Yes.')]
        : a?.kind === 'lift'
          ? [el('p', {}, `Lift the strike on “${a.row.text}”?`), el('p', {}, 'The next `quiz` may ask it again.')]
          : []),
    );
  }

  private ask(asking: Asking): void {
    this.asking = asking;
    fill(this.problem, '');
    setValue(this.why, '');
    this.draw();
    (asking.kind === 'strike' ? this.why : this.promptYes).focus();
  }

  async answer(yes: boolean): Promise<void> {
    const a = this.asking;
    if (yes && a?.kind === 'strike' && !this.why.value.trim()) {
      fill(this.problem, 'Say why it’s struck.');
      return;
    }
    this.asking = null;
    this.draw();
    if (!yes || !a) return;
    try {
      if (a.kind === 'strike') {
        await this.api.postQuizStrike(a.row.id, this.why.value.trim());
        fill(this.message, `Struck: ${a.row.text}`);
      } else {
        await this.api.postQuizLift(a.row.id);
        fill(this.message, `Lifted: ${a.row.text}`);
      }
      this.rows = (await this.api.getQuiz()).rows;
    } catch (e) {
      fill(this.message, e instanceof ApiError ? e.message : String(e));
    }
    this.draw();
  }
}
