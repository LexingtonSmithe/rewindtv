// The Title values page's controller (title-values R4.2, R4.3): find a held title, open it, change its values, and
// save through the "are you sure?" prompt. Y saves (the title tagged again); N sends nothing and puts every change
// back. One view, given to subscribers after each change.
import { ApiError } from '../api';
import { choicesFrom, type Choices } from '../form';
import type { FindAnswer, Lookups, Problem } from '../types';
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

export interface ValuesApi {
  getLookups(): Promise<Lookups>;
  getFind(name: string, year?: number | null): Promise<FindAnswer>;
  getTitle(key: string): Promise<TitleAnswer>;
  postTitleValues(body: ValuesBody): Promise<SavedAnswer>;
}

/** A held title the search found. */
export interface Found {
  key: string;
  name: string;
  kind: string;
}

export interface ValuesView {
  choices: Choices | null;
  found: Found[];
  searched: boolean;
  searching: boolean;
  state: ValuesState | null;
  prompt: string[] | null;
  busy: boolean;
  problems: Problem[];
  message: string | null;
}

/** The held titles in a find answer, once each: listed ones held, unlisted ones, events. */
export function heldIn(answer: FindAnswer): Found[] {
  const out = new Map<string, Found>();
  for (const c of answer.candidates) if (c.held) out.set(c.held, { key: c.held, name: c.name, kind: c.kind });
  for (const h of answer.held) out.set(h.key, { key: h.key, name: h.name, kind: h.kind });
  for (const e of answer.events) out.set(e.key, { key: e.key, name: e.name, kind: 'event' });
  return [...out.values()];
}

export class ValuesApp {
  view: ValuesView = {
    choices: null,
    found: [],
    searched: false,
    searching: false,
    state: null,
    prompt: null,
    busy: false,
    problems: [],
    message: null,
  };
  private readonly listeners: ((v: ValuesView) => void)[] = [];
  private searchSeq = 0;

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

  /** Load the choice lists, then the title named in the address (if any). */
  async start(key: string | null): Promise<void> {
    try {
      this.set({ choices: choicesFrom(await this.api.getLookups()) });
      if (key) await this.open(key);
    } catch (e) {
      this.failed(e);
    }
  }

  async search(name: string, year: number | null = null): Promise<void> {
    const seq = ++this.searchSeq;
    if (name.trim().length < 2) return this.set({ found: [], searched: false, searching: false });
    this.set({ searching: true });
    try {
      const answer = await this.api.getFind(name, year);
      if (seq === this.searchSeq) this.set({ found: heldIn(answer), searched: answer.searched, searching: false });
    } catch (e) {
      if (seq === this.searchSeq) this.set({ searching: false });
      this.failed(e);
    }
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
