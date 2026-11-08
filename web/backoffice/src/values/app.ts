// The Title values page's controller (title-values R4.2, R4.3): find a held title, open it, change its values, and
// save through the "are you sure?" prompt. Y saves (the title tagged again); N sends nothing and puts every change
// back. One view, given to subscribers after each change.
import { ApiError } from '../api';
import { choicesFrom, type Choices } from '../form';
import type { Lookups, Problem } from '../types';
import {
  afterSave,
  changeLines,
  clearField,
  fromAnswer,
  hasChanges,
  setField,
  setNote,
  setSeasonRating,
  setSpecial,
  toBody,
  type SavedAnswer,
  type TitleAnswer,
  type ValueField,
  type ValuesBody,
  type ValuesState,
} from './model';
import { NO_FILTERS, type ReportFilters, type ReportRow, type ReportView, type SortKey } from './report';

export interface ValuesApi {
  getLookups(): Promise<Lookups>;
  getTitles(): Promise<{ rows: ReportRow[] }>;
  getTitle(key: string): Promise<TitleAnswer>;
  postTitleValues(body: ValuesBody): Promise<SavedAnswer>;
}

export interface ValuesView {
  choices: Choices | null;
  /** Every held title (null until loaded). */
  rows: ReportRow[] | null;
  /** How the report is filtered, sorted and which letter it's on. */
  report: ReportView;
  /** The title being edited (the report is hidden meanwhile). */
  state: ValuesState | null;
  prompt: string[] | null;
  busy: boolean;
  problems: Problem[];
  message: string | null;
}

export class ValuesApp {
  view: ValuesView = {
    choices: null,
    rows: null,
    report: { filters: NO_FILTERS, sort: 'name', desc: false, letter: 'A' },
    state: null,
    prompt: null,
    busy: false,
    problems: [],
    message: null,
  };
  private readonly listeners: ((v: ValuesView) => void)[] = [];

  constructor(private readonly api: ValuesApi) {}

  subscribe(f: (v: ValuesView) => void): void {
    this.listeners.push(f);
    f(this.view);
  }

  private set(change: Partial<ValuesView>): void {
    this.view = { ...this.view, ...change };
    for (const f of this.listeners) f(this.view);
  }

  private failed(e: unknown): void {
    const problems = e instanceof ApiError ? e.problems : [];
    this.set({ busy: false, problems, message: e instanceof Error ? e.message : String(e) });
  }

  /** Load the choice lists and every held title, then the title named in the address (if any). */
  async start(key: string | null): Promise<void> {
    try {
      this.set({ choices: choicesFrom(await this.api.getLookups()) });
      await this.load();
      if (key) await this.open(key);
    } catch (e) {
      this.failed(e);
    }
  }

  /** Every held title, asked again (after a save, so the report shows what changed). */
  async load(): Promise<void> {
    try {
      this.set({ rows: (await this.api.getTitles()).rows });
    } catch (e) {
      this.failed(e);
    }
  }

  filter(change: Partial<ReportFilters>): void {
    this.set({ report: { ...this.view.report, filters: { ...this.view.report.filters, ...change } } });
  }

  /** Sort by a column; the same column again turns the order round. */
  sortBy(key: SortKey): void {
    const r = this.view.report;
    this.set({ report: { ...r, sort: key, desc: r.sort === key ? !r.desc : false } });
  }

  showLetter(letter: string): void {
    this.set({ report: { ...this.view.report, letter } });
  }

  /** Back to the report from editing, where it was; unsaved changes go. */
  async back(): Promise<void> {
    this.set({ state: null, prompt: null, problems: [], message: null });
    await this.load();
  }

  async open(key: string): Promise<void> {
    this.set({ busy: true, message: null, problems: [], prompt: null });
    try {
      this.set({ state: fromAnswer(await this.api.getTitle(key)), busy: false });
    } catch (e) {
      this.failed(e);
    }
  }

  private change(f: (s: ValuesState) => ValuesState): void {
    if (this.view.state) this.set({ state: f(this.view.state), message: null, problems: [] });
  }

  setField(field: ValueField, value: unknown): void {
    this.change((s) => setField(s, field, value));
  }

  clearField(field: ValueField): void {
    this.change((s) => clearField(s, field));
  }

  setNote(field: ValueField, note: string): void {
    this.change((s) => setNote(s, field, note));
  }

  setSeasonRating(season: number, rating: string | null): void {
    this.change((s) => setSeasonRating(s, season, rating));
  }

  setSpecial(season: number, episode: number, special: boolean | null): void {
    this.change((s) => setSpecial(s, season, episode, special));
  }

  /** Save: the prompt lists each change first (R4.3). With nothing changed, nothing is asked or sent. */
  save(): void {
    const s = this.view.state;
    if (!s || !hasChanges(s)) return this.set({ message: 'Nothing has changed.' });
    this.set({ prompt: changeLines(s) });
  }

  /** Y sends the changes; N (or Escape) sends nothing and puts every change back. */
  async answerPrompt(yes: boolean): Promise<void> {
    const s = this.view.state;
    if (!this.view.prompt || !s) return;
    if (!yes) return this.set({ prompt: null, state: fromAnswer(s.answer) });
    this.set({ prompt: null, busy: true, problems: [], message: null });
    try {
      const saved = await this.api.postTitleValues(toBody(s));
      this.set({ state: afterSave(s, saved), busy: false, message: `Saved: ${s.answer.title.name} tagged again.` });
    } catch (e) {
      this.failed(e);
    }
  }
}
