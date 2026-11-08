// The Titles page's controller (title-values R4.2, R4.3): find a held title, open it, change its values, and
// save through the "are you sure?" prompt. Y saves (the title tagged again); N sends nothing and puts every change
// back. One view, given to subscribers after each change.
import { ApiError } from '../api';
import { choicesFrom, type Choices } from '../form';
import type { ItemAnswer, Lookups, Problem, Video } from '../types';
import {
  afterSave,
  blankWarnings,
  changeLines,
  deleteLines,
  clearField,
  fromAnswer,
  hasChanges,
  setField,
  setNote,
  setSeasonRating,
  setSpecial,
  toBody,
  withCopies,
  type CopyRow,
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
  getItem(link: string): Promise<ItemAnswer>;
  postCopyWrong(key: string, copyId: number, reason?: string): Promise<{ copies: CopyRow[] }>;
  postCopyReplace(
    key: string,
    copyId: number,
    link: string,
    file: string | null,
  ): Promise<{ copy_id: number; copies: CopyRow[] }>;
}

/** The "are you sure?" prompt: saving the changes, or deleting one copy. */
export interface Prompt {
  kind: 'save' | 'delete';
  lines: string[];
  warnings: string[];
  copyId?: number;
}

/** A copy being replaced by another archive.org link: the link, its item's videos once looked up, the file chosen. */
export interface Replacing {
  copyId: number;
  link: string;
  videos: Video[] | null;
  file: string | null;
  checking: boolean;
  problems: Problem[];
}

export interface ValuesView {
  choices: Choices | null;
  /** Every held title (null until loaded). */
  rows: ReportRow[] | null;
  /** How the report is filtered, sorted and which letter it's on. */
  report: ReportView;
  /** The title being edited (the report is hidden meanwhile). */
  state: ValuesState | null;
  prompt: Prompt | null;
  replacing: Replacing | null;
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
    replacing: null,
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
    this.set({ state: null, prompt: null, replacing: null, problems: [], message: null });
    await this.load();
  }

  async open(key: string): Promise<void> {
    this.set({ busy: true, message: null, problems: [], prompt: null, replacing: null });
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

  /** Save: the prompt lists each change first (R4.3), and warns of every field that would be left blank. With
   * nothing changed, nothing is asked or sent. */
  save(): void {
    const s = this.view.state;
    if (!s || !hasChanges(s)) return this.set({ message: 'Nothing has changed.' });
    this.set({ prompt: { kind: 'save', lines: changeLines(s), warnings: blankWarnings(s) } });
  }

  /** Delete a copy: asked first, with a warning when it's the last of its episode that plays. */
  askDelete(copyId: number): void {
    const s = this.view.state;
    if (s) this.set({ prompt: { kind: 'delete', copyId, ...deleteLines(s, copyId) } });
  }

  /** Y does what was asked; N (or Escape) does nothing (for a save, it also puts every change back). */
  async answerPrompt(yes: boolean): Promise<void> {
    const s = this.view.state;
    const prompt = this.view.prompt;
    if (!prompt || !s) return;
    if (!yes) return this.set({ prompt: null, state: prompt.kind === 'save' ? fromAnswer(s.answer) : s });
    this.set({ prompt: null, busy: true, problems: [], message: null });
    try {
      if (prompt.kind === 'delete') {
        const { copies } = await this.api.postCopyWrong(s.answer.title.key, prompt.copyId!);
        this.set({
          state: withCopies(this.view.state ?? s, copies),
          busy: false,
          message: 'Copy deleted (marked wrong).',
        });
        return;
      }
      const saved = await this.api.postTitleValues(toBody(s));
      this.set({ state: afterSave(s, saved), busy: false, message: `Saved: ${s.answer.title.name} tagged again.` });
    } catch (e) {
      this.failed(e);
    }
  }

  // ---------- replacing a copy with another link ----------

  startReplace(copyId: number): void {
    this.set({ replacing: { copyId, link: '', videos: null, file: null, checking: false, problems: [] } });
  }

  cancelReplace(): void {
    this.set({ replacing: null });
  }

  /** The new link: its item looked up, so a link to an item of several videos can have its file chosen. */
  async setReplaceLink(link: string): Promise<void> {
    const r = this.view.replacing;
    if (!r) return;
    this.set({ replacing: { ...r, link, videos: null, file: null, problems: [], checking: !!link.trim() } });
    if (!link.trim()) return;
    try {
      const item = await this.api.getItem(link);
      const now = this.view.replacing;
      if (now?.link === link)
        this.set({ replacing: { ...now, videos: item.videos, file: item.selected, checking: false } });
    } catch (e) {
      const now = this.view.replacing;
      if (now?.link === link)
        this.set({
          replacing: {
            ...now,
            checking: false,
            problems: e instanceof ApiError ? e.problems : [{ field: 'link', message: String(e) }],
          },
        });
    }
  }

  setReplaceFile(file: string | null): void {
    const r = this.view.replacing;
    if (r) this.set({ replacing: { ...r, file } });
  }

  /** Put the new link where the copy is: checked on the server as the add page's links are; the old copy is marked
   * wrong once the new one is saved. A refusal shows its reason and changes nothing. */
  async submitReplace(): Promise<void> {
    const s = this.view.state;
    const r = this.view.replacing;
    if (!s || !r || !r.link.trim()) return;
    this.set({ busy: true, replacing: { ...r, problems: [] }, message: null });
    try {
      const got = await this.api.postCopyReplace(s.answer.title.key, r.copyId, r.link.trim(), r.file);
      this.set({
        state: withCopies(this.view.state ?? s, got.copies),
        replacing: null,
        busy: false,
        message: `Copy replaced: the new copy is ${got.copy_id}, the old one marked wrong.`,
      });
    } catch (e) {
      const problems = e instanceof ApiError ? e.problems : [];
      this.set({
        busy: false,
        replacing: { ...r, problems: problems.length ? problems : [{ field: 'link', message: String(e) }] },
      });
    }
  }
}
