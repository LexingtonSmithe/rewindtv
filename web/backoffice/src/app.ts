// The back office's "add by link" page as one model (back-office design 4): the form state, what the server said,
// and every action the steps take. The steps only draw it and call these; the tests drive it with a fake server.
import * as realApi from './api';
import { ApiError } from './api';
import {
  applyWorkedOut,
  choicesFrom,
  emptyForm,
  impliedKind,
  listOverrides,
  overrideMessages,
  putAllBack,
  putBack,
  setValue,
  toJson,
  UNLISTED_EVENT_DEFAULTS,
  withListingKind,
  type Choices,
  type Field,
  type FormState,
} from './form';
import { rules } from './rules';
import type {
  BackupAnswer,
  Candidate,
  FileChecks,
  HeldEvent,
  ItemAnswer,
  Kind,
  PreviewAnswer,
  Problem,
  SaveAnswer,
  Spot,
  WouldDelete,
} from './types';

export type Api = Pick<
  typeof realApi,
  | 'getLookups'
  | 'getItem'
  | 'getFileChecks'
  | 'getListings'
  | 'getEvents'
  | 'getBackup'
  | 'postPreview'
  | 'postSave'
  | 'postReplace'
>;

export type StepName = 'link' | 'kind' | 'listing' | 'labels' | 'spot' | 'review';

export interface Prompt {
  kind: 'overrides' | 'replace';
  lines: string[];
  wouldDelete?: WouldDelete;
}

export interface View {
  form: FormState;
  choices: Choices | null;
  item: ItemAnswer | null;
  checks: FileChecks | null;
  candidates: Candidate[];
  searching: boolean;
  events: HeldEvent[];
  noListing: boolean;
  preview: PreviewAnswer | null;
  previewing: boolean;
  problems: Problem[];
  message: string | null;
  busy: boolean;
  prompt: Prompt | null;
  replacing: Candidate | null;
  saved: SaveAnswer | null;
  backup: BackupAnswer | null;
}

export interface Options {
  /** ms to wait after typing before searching (400) or previewing (300); 0 in tests. */
  searchDelay?: number;
  previewDelay?: number;
}

function problemsOf(e: unknown): Problem[] {
  if (e instanceof ApiError) return e.problems.length ? e.problems : [{ field: 'save', message: e.message }];
  return [{ field: 'save', message: e instanceof Error ? e.message : String(e) }];
}

export class App {
  view: View;
  private listeners: ((view: View) => void)[] = [];
  private timers: Record<string, ReturnType<typeof setTimeout> | undefined> = {};
  private asked = 0;
  private readonly searchDelay: number;
  private readonly previewDelay: number;

  constructor(
    private readonly api: Api = realApi,
    options: Options = {},
  ) {
    this.searchDelay = options.searchDelay ?? 400;
    this.previewDelay = options.previewDelay ?? 300;
    this.view = App.fresh(emptyForm());
  }

  private static fresh(form: FormState): View {
    return {
      form,
      choices: null,
      item: null,
      checks: null,
      candidates: [],
      searching: false,
      events: [],
      noListing: false,
      preview: null,
      previewing: false,
      problems: [],
      message: null,
      busy: false,
      prompt: null,
      replacing: null,
      saved: null,
      backup: null,
    };
  }

  subscribe(listener: (view: View) => void): void {
    this.listeners.push(listener);
    listener(this.view);
  }

  private set(patch: Partial<View>): void {
    this.view = { ...this.view, ...patch };
    for (const listener of this.listeners) listener(this.view);
  }

  private later(name: string, ms: number, run: () => Promise<void>): Promise<void> {
    clearTimeout(this.timers[name]);
    if (ms <= 0) return run();
    return new Promise((resolve) => {
      this.timers[name] = setTimeout(() => void run().then(resolve), ms);
    });
  }

  // ---------- starting ----------

  async start(): Promise<void> {
    try {
      const [lookups, backup] = await Promise.all([this.api.getLookups(), this.api.getBackup()]);
      this.set({ choices: choicesFrom(lookups), backup });
    } catch (e) {
      this.set({ message: `The back office isn't answering: ${(e as Error).message}` });
    }
  }

  /** Which steps are open: each opens when the one above is settled. */
  openSteps(view: View = this.view): Set<StepName> {
    const open = new Set<StepName>(['link']);
    if (!view.checks?.ok) return open;
    open.add('kind');
    if (!view.form.kind) return open;
    open.add('listing');
    if (!view.form.listing && !view.noListing) return open;
    if (view.noListing || view.preview) open.add('labels');
    if (view.noListing || view.preview) open.add('spot');
    if (view.noListing || view.preview) open.add('review');
    return open;
  }

  // ---------- step 1: the link ----------

  async loadItem(link: string): Promise<void> {
    const form = { ...this.view.form, link: link.trim(), file: null };
    this.set({ form, item: null, checks: null, preview: null, problems: [], message: null, saved: null });
    if (!form.link) return;
    try {
      const item = await this.api.getItem(form.link);
      this.set({ item, problems: [] });
      if (item.selected) await this.chooseFile(item.selected);
    } catch (e) {
      this.set({ problems: problemsOf(e) });
    }
  }

  async chooseFile(file: string): Promise<void> {
    const item = this.view.item;
    if (!item) return;
    this.set({ form: { ...this.view.form, file }, checks: null });
    try {
      this.set({ checks: await this.api.getFileChecks(item.identifier, file) });
      await this.refreshPreview();
    } catch (e) {
      this.set({ problems: problemsOf(e) });
    }
  }

  // ---------- step 2: the kind ----------

  setKind(kind: Kind): Promise<void> {
    const form = setValue(this.view.form, 'kind', kind);
    const leavingEvent = kind !== 'event' && this.view.noListing;
    this.set({ form, noListing: leavingEvent ? false : this.view.noListing });
    return this.refreshPreview();
  }

  // ---------- step 3: the listing ----------

  search(name: string, year: number | null): Promise<void> {
    return this.later('search', this.searchDelay, async () => {
      const kind = this.view.form.kind;
      if (!kind || name.trim().length < 2) {
        this.set({ candidates: [], searching: false });
        return;
      }
      this.set({ searching: true });
      try {
        const { candidates } = await this.api.getListings(kind, name.trim(), year);
        this.set({ candidates, searching: false });
      } catch (e) {
        this.set({ candidates: [], searching: false, problems: problemsOf(e) });
      }
    });
  }

  pickListing(c: Candidate): Promise<void> {
    let form: FormState = { ...this.view.form, listing: { source: c.source, id: c.id } };
    form = withListingKind(form, impliedKind(form.listing!));
    this.set({ form, noListing: false, preview: null });
    return this.refreshPreview();
  }

  /** "Wrong title?" on a held candidate: the right listing is picked next, and Save replaces the wrong one. */
  markWrong(c: Candidate | null): void {
    this.set({ replacing: c });
  }

  /** An event with nothing listed (a match, a fight): the owner fills its fields, the guesses pre-set (R3.6). */
  chooseNoListing(): void {
    let form = withListingKind({ ...this.view.form, listing: null }, null);
    form = { ...form, workedOut: {}, overridden: new Set() };
    for (const [field, value] of Object.entries(UNLISTED_EVENT_DEFAULTS)) {
      if (form.values[field as Exclude<Field, 'kind'>] === undefined) form = setValue(form, field as Field, value);
    }
    this.set({ form, noListing: true, preview: null });
  }

  async findEvents(q: string): Promise<void> {
    try {
      this.set({ events: (await this.api.getEvents(q)).events });
    } catch {
      this.set({ events: [] });
    }
  }

  // ---------- steps 4 and 5: labels, title, spot ----------

  // (each returns the preview it starts, for whoever needs to wait for it)
  setLabel(field: Field, value: unknown): Promise<void> {
    this.set({ form: setValue(this.view.form, field, value) });
    return this.refreshPreview();
  }

  putBack(field: Field): Promise<void> {
    this.set({ form: putBack(this.view.form, field) });
    return this.refreshPreview();
  }

  setTitle(title: string): Promise<void> {
    this.set({ form: { ...this.view.form, title } });
    return this.refreshPreview();
  }

  setSpot(patch: Partial<Spot>): Promise<void> {
    this.set({ form: { ...this.view.form, spot: { ...this.view.form.spot, ...patch } } });
    return this.refreshPreview();
  }

  setWikipedia(link: string): void {
    this.set({ form: { ...this.view.form, wikipedia: link } });
  }

  // ---------- the preview ----------

  /** Whether there's enough to ask the server how the title would be saved. */
  canPreview(view: View = this.view): boolean {
    const f = view.form;
    if (!view.checks?.ok || !f.kind) return false;
    if (f.listing) return true;
    return view.noListing && !!f.title.trim() && !!f.spot.who?.trim() && !!f.spot.date;
  }

  refreshPreview(): Promise<void> {
    if (!this.canPreview()) return Promise.resolve();
    return this.later('preview', this.previewDelay, async () => {
      if (!this.canPreview()) return;
      const ask = ++this.asked;
      this.set({ previewing: true });
      try {
        const preview = await this.api.postPreview(toJson(this.view.form));
        if (ask !== this.asked) return; // (a newer one is on its way)
        let form = this.view.form;
        if (form.listing) form = applyWorkedOut(form, preview.worked_out, form.workedOut.kind as Kind | undefined);
        if (form.listing && preview.spot && preview.spot[0] !== null) {
          form = { ...form, spot: { ...form.spot, season: preview.spot[0], episode: preview.spot[1] } };
        }
        if (form.listing && form.kind === 'event' && preview.episode && !form.spot.who) {
          form = { ...form, spot: { ...form.spot, who: preview.episode.title, date: preview.episode.aired } };
        }
        this.set({ preview, form, previewing: false, problems: [] });
      } catch (e) {
        if (ask === this.asked) this.set({ previewing: false, problems: problemsOf(e) });
      }
    });
  }

  // ---------- step 6: review and save ----------

  /** What still stops Save: the field rules' problems and the schedulability check's missing fields. */
  missing(view: View = this.view): string[] {
    const fromRules = rules(toJson(view.form)).map((p) => p.field);
    const fromPreview = view.preview?.missing ?? ['preview']; // (the schedulability check needs a preview)
    return [...new Set([...fromRules, ...fromPreview])];
  }

  canSave(view: View = this.view): boolean {
    return !view.busy && !!view.checks?.ok && !view.previewing && this.missing(view).length === 0;
  }

  /** Save, or first the prompt: what a replace would delete, or the overrides (R3.5a). */
  async requestSave(): Promise<void> {
    if (!this.canSave()) return;
    const replacing = this.view.replacing;
    if (replacing?.held) {
      try {
        const answer = await this.api.postReplace(replacing.held, toJson(this.view.form), false);
        const going = answer.would_delete!;
        this.set({
          prompt: {
            kind: 'replace',
            wouldDelete: going,
            lines: [
              `${going.name} will be deleted: ${going.episodes} episodes and ${going.copies} copies (their files stay).`,
              ...overrideMessages(this.view.form),
            ],
          },
        });
      } catch (e) {
        this.set({ problems: problemsOf(e) });
      }
      return;
    }
    if (listOverrides(this.view.form).length) {
      this.set({ prompt: { kind: 'overrides', lines: overrideMessages(this.view.form) } });
      return;
    }
    await this.save();
  }

  /** Y saves; N sends nothing and puts every overridden field back, so the owner looks again (R3.5a). */
  async answerPrompt(yes: boolean): Promise<void> {
    const prompt = this.view.prompt;
    if (!prompt) return;
    if (!yes) {
      this.set({ prompt: null, form: prompt.kind === 'overrides' ? putAllBack(this.view.form) : this.view.form });
      if (prompt.kind === 'overrides') await this.refreshPreview();
      return;
    }
    this.set({ prompt: null });
    await this.save();
  }

  private async save(): Promise<void> {
    this.set({ busy: true, problems: [], message: null });
    try {
      const json = toJson(this.view.form);
      const held = this.view.replacing?.held;
      const saved = held ? await this.api.postReplace(held, json, true) : await this.api.postSave(json);
      this.set({ busy: false, saved: saved as SaveAnswer, replacing: null });
      this.api
        .getBackup()
        .then((backup) => this.set({ backup }))
        .catch(() => undefined);
    } catch (e) {
      this.set({ busy: false, problems: problemsOf(e) });
    }
  }

  /** After a save: a clean form for the next link, keeping the kind. */
  addAnother(): void {
    const { choices, backup } = this.view;
    this.view = { ...App.fresh(emptyForm(this.view.form.kind)), choices, backup };
    this.set({});
  }
}
