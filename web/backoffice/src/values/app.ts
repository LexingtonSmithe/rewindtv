// The Titles page's controller (title-values R4.2, R4.3): find a held title, open it, change its values, and
// save through the "are you sure?" prompt. Y saves (the title tagged again); N sends nothing and puts every change
// back. One view, given to subscribers after each change.
import { ApiError, type ExcludeCopy, type JobStarted } from '../api';
import { choicesFrom, type Choices } from '../form';
import { isActive, type ItemAnswer, type JobView, type Lookups, type Problem, type Video } from '../types';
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
import {
  choicesFrom as itemChoices,
  move,
  saveLines,
  setSkip,
  toRows,
  useInstead,
  type ItemChoice,
  type ItemPreview,
  type ItemResult,
  type SaveRow,
} from './item';
import { DATE_SORTS, NO_FILTERS, type ReportFilters, type ReportRow, type ReportView, type SortKey } from './report';

export interface ValuesApi {
  getLookups(): Promise<Lookups>;
  getTitles(): Promise<{ rows: ReportRow[] }>;
  getTitle(key: string): Promise<TitleAnswer>;
  postTitleValues(body: ValuesBody): Promise<SavedAnswer>;
  getItem(link: string): Promise<ItemAnswer>;
  getItemPreview(key: string, link: string): Promise<ItemPreview>;
  postItemSave(key: string, link: string, rows: SaveRow[]): Promise<JobStarted>;
  getJob(id: string): Promise<{ job: JobView }>;
  postCopyWrong(key: string, copyId: number, reason?: string): Promise<{ copies: CopyRow[] }>;
  getExcludeCopies(identifier: string): Promise<{ copies: ExcludeCopy[] }>;
  postExclude(link: string, reason: string): Promise<{ marked: number[]; revived: number[] }>;
  postCopyReplace(
    key: string,
    copyId: number,
    link: string,
    file: string | null,
  ): Promise<{ copy_id: number; copies: CopyRow[] }>;
  postCopyAdd(
    key: string,
    season: number | null,
    episode: number | null,
    link: string,
    file: string | null,
  ): Promise<{ copy_id: number; copies: CopyRow[] }>;
}

/** A whole item being added: its link, the server's preview, the owner's choices, then the save's job and result. */
export interface ItemState {
  link: string;
  preview: ItemPreview | null;
  choices: ItemChoice[];
  loading: boolean;
  problems: Problem[];
  job: JobView | null;
  result: ItemResult | null;
}

/** Deleting a copy can also exclude its upload for good (upload-excludes R4.1): ticked, with why, and the upload's
 * other live copies listed (they're marked wrong with it). */
export interface ExcludeChoice {
  identifier: string;
  on: boolean;
  reason: string;
  /** The other copies it would mark wrong, once asked ("Fan tape", "Red Dwarf 1x1"); null until ticked. */
  others: string[] | null;
  problem: string | null;
}

/** The "are you sure?" prompt: saving the changes, or deleting one copy. */
export interface Prompt {
  kind: 'save' | 'delete' | 'item';
  lines: string[];
  warnings: string[];
  copyId?: number;
  exclude?: ExcludeChoice;
}

/** How a copy of an upload is named in the exclude prompt: the title, and its episode if it has one. */
export function excludeCopyName(c: ExcludeCopy): string {
  if (c.episode === null) return c.season === null ? c.title_name : `${c.title_name} series ${c.season}`;
  return `${c.title_name} ${c.season ?? '?'}x${c.episode}`;
}

/** A copy being replaced by another archive.org link, or (`add`) a spot with no usable copy being given one: the
 * link, its item's videos once looked up, the file chosen. */
export interface Replacing {
  mode: 'replace' | 'add';
  /** The copy being replaced (null when adding). */
  copyId: number | null;
  /** The spot being given a link (null for a film). */
  season: number | null;
  episode: number | null;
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
  /** A whole archive.org item being added (item-links R2, R3). */
  item: ItemState | null;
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
    item: null,
    busy: false,
    problems: [],
    message: null,
  };
  private readonly listeners: ((v: ValuesView) => void)[] = [];

  private readonly pollDelay: number;

  constructor(
    private readonly api: ValuesApi,
    options: { pollDelay?: number } = {},
  ) {
    this.pollDelay = options.pollDelay ?? 1000;
  }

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
    // (a date column starts newest first: what's just been added is what wants reviewing)
    this.set({ report: { ...r, sort: key, desc: r.sort === key ? !r.desc : DATE_SORTS.has(key) } });
  }

  showLetter(letter: string): void {
    this.set({ report: { ...this.view.report, letter } });
  }

  /** Back to the report from editing, where it was; unsaved changes go. */
  async back(): Promise<void> {
    this.set({ state: null, prompt: null, replacing: null, item: null, problems: [], message: null });
    await this.load();
  }

  async open(key: string): Promise<void> {
    this.set({ busy: true, message: null, problems: [], prompt: null, replacing: null, item: null });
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
    const c = s?.answer.copies.find((x) => x.id === copyId);
    if (!s || !c) return;
    const exclude = { identifier: c.identifier, on: false, reason: '', others: null, problem: null };
    this.set({ prompt: { kind: 'delete', copyId, ...deleteLines(s, copyId), exclude } });
  }

  /** Tick or untick "Never use this upload for any title"; ticked, the upload's other live copies are asked for. */
  async setExcludeOn(on: boolean): Promise<void> {
    const prompt = this.view.prompt;
    if (!prompt?.exclude) return;
    this.set({ prompt: { ...prompt, exclude: { ...prompt.exclude, on, problem: null } } });
    if (!on || prompt.exclude.others) return;
    try {
      const { copies } = await this.api.getExcludeCopies(prompt.exclude.identifier);
      const now = this.view.prompt;
      if (!now?.exclude || now.copyId !== prompt.copyId) return;
      const others = copies.filter((c) => c.id !== prompt.copyId).map(excludeCopyName);
      this.set({ prompt: { ...now, exclude: { ...now.exclude, others } } });
    } catch (e) {
      this.failed(e);
    }
  }

  setExcludeReason(reason: string): void {
    const prompt = this.view.prompt;
    if (prompt?.exclude) this.set({ prompt: { ...prompt, exclude: { ...prompt.exclude, reason, problem: null } } });
  }

  /** Y does what was asked; N (or Escape) does nothing (for a save, it also puts every change back). */
  async answerPrompt(yes: boolean): Promise<void> {
    const s = this.view.state;
    const prompt = this.view.prompt;
    if (!prompt || !s) return;
    if (!yes) return this.set({ prompt: null, state: prompt.kind === 'save' ? fromAnswer(s.answer) : s });
    if (prompt.exclude?.on && !prompt.exclude.reason.trim()) {
      return this.set({
        prompt: { ...prompt, exclude: { ...prompt.exclude, problem: 'Say why it’s never to be used.' } },
      });
    }
    this.set({ prompt: null, busy: true, problems: [], message: null });
    try {
      if (prompt.kind === 'item') {
        this.set({ busy: false });
        await this.saveItem();
        return;
      }
      if (prompt.kind === 'delete' && prompt.exclude?.on) {
        const { marked } = await this.api.postExclude(prompt.exclude.identifier, prompt.exclude.reason.trim());
        const { copies } = await this.api.getTitle(s.answer.title.key);
        const n = marked.length;
        this.set({
          state: withCopies(this.view.state ?? s, copies),
          busy: false,
          message: `Upload excluded: ${n} ${n === 1 ? 'copy' : 'copies'} marked wrong. Searches won’t find it again.`,
        });
        return;
      }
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
    const c = this.view.state?.answer.copies.find((x) => x.id === copyId);
    this.set({
      replacing: {
        mode: 'replace',
        copyId,
        season: c?.season ?? null,
        episode: c?.episode ?? null,
        link: '',
        videos: null,
        file: null,
        checking: false,
        problems: [],
      },
    });
  }

  /** Give an episode (or, with nulls, a film) with no usable copy a link (item-links R1). */
  startAdd(season: number | null, episode: number | null): void {
    this.set({
      replacing: {
        mode: 'add',
        copyId: null,
        season,
        episode,
        link: '',
        videos: null,
        file: null,
        checking: false,
        problems: [],
      },
    });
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
      const key = s.answer.title.key;
      const got =
        r.mode === 'add'
          ? await this.api.postCopyAdd(key, r.season, r.episode, r.link.trim(), r.file)
          : await this.api.postCopyReplace(key, r.copyId!, r.link.trim(), r.file);
      this.set({
        state: withCopies(this.view.state ?? s, got.copies),
        replacing: null,
        busy: false,
        message:
          r.mode === 'add'
            ? `Copy added: copy ${got.copy_id}.`
            : `Copy replaced: the new copy is ${got.copy_id}, the old one marked wrong.`,
      });
    } catch (e) {
      const problems = e instanceof ApiError ? e.problems : [];
      this.set({
        busy: false,
        replacing: { ...r, problems: problems.length ? problems : [{ field: 'link', message: String(e) }] },
      });
    }
  }

  // ---------- a whole archive.org item (item-links R2, R3) ----------

  openItem(): void {
    this.set({
      item: { link: '', preview: null, choices: [], loading: false, problems: [], job: null, result: null },
    });
  }

  closeItem(): void {
    this.set({ item: null });
  }

  /** Where each video of the item would go, nothing written (R2.1, R2.2). */
  async previewItem(link: string): Promise<void> {
    const s = this.view.state;
    const it = this.view.item;
    if (!s || !it) return;
    this.set({ item: { ...it, link, preview: null, choices: [], loading: !!link.trim(), problems: [], result: null } });
    if (!link.trim()) return;
    try {
      const preview = await this.api.getItemPreview(s.answer.title.key, link.trim());
      const now = this.view.item;
      if (now?.link === link) this.set({ item: { ...now, preview, choices: itemChoices(preview), loading: false } });
    } catch (e) {
      const now = this.view.item;
      if (now?.link === link)
        this.set({
          item: {
            ...now,
            loading: false,
            problems: e instanceof ApiError ? e.problems : [{ field: 'link', message: String(e) }],
          },
        });
    }
  }

  private choose(f: (c: ItemChoice[]) => ItemChoice[]): void {
    const it = this.view.item;
    if (it) this.set({ item: { ...it, choices: f(it.choices) } });
  }

  moveItemRow(file: string, season: number, episode: number): void {
    this.choose((c) => move(c, file, season, episode));
  }

  skipItemRow(file: string, skip: boolean): void {
    this.choose((c) => setSkip(c, file, skip));
  }

  useItemRowInstead(file: string): void {
    this.choose((c) => useInstead(c, file));
  }

  /** Save: the prompt says how many are saved and skipped, and warns of each copy that will be marked wrong. */
  askItemSave(): void {
    const it = this.view.item;
    if (it?.preview) this.set({ prompt: { kind: 'item', ...saveLines(it.choices) } });
  }

  /** The save as a background job: each video checked, then saved; the title's copies as they are after (R3). */
  private async saveItem(): Promise<void> {
    const s = this.view.state;
    const it = this.view.item;
    if (!s || !it?.preview) return;
    let id: string;
    try {
      id = (await this.api.postItemSave(s.answer.title.key, it.link.trim(), toRows(it.choices))).job;
    } catch (e) {
      this.set({
        item: { ...it, problems: e instanceof ApiError ? e.problems : [{ field: 'link', message: String(e) }] },
      });
      return;
    }
    for (;;) {
      let job: JobView;
      try {
        job = (await this.api.getJob(id)).job;
      } catch (e) {
        const now = this.view.item;
        if (now) this.set({ item: { ...now, problems: [{ field: 'job', message: String(e) }] } });
        return;
      }
      const now = this.view.item;
      if (!now) return;
      this.set({ item: { ...now, job } });
      if (!isActive(job)) break;
      await new Promise((r) => setTimeout(r, this.pollDelay));
    }
    const done = this.view.item;
    const job = done?.job;
    if (!done || !job) return;
    if (job.state === 'failed' || job.state === 'cancelled') {
      const message = job.state === 'cancelled' ? 'taken out of the queue' : (job.error ?? 'the save failed');
      this.set({ item: { ...done, problems: [{ field: 'save', message }] } });
      return;
    }
    const result = job.result as unknown as ItemResult;
    this.set({
      item: { ...done, result, preview: null, choices: [] },
      state: this.view.state ? withCopies(this.view.state, result.copies) : this.view.state,
    });
  }
}
