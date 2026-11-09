// The back office's page as one model (back-office design 4, revised by R7 and design 11): find the title first; then
// the form (its kind, labels, overrides) and, where a link is part of the request, the link and the episode; then
// either save, or save the information and search archive.org for copies in the background. The steps only draw
// this model and call its actions; the tests drive it with a fake server.
import * as realApi from './api';
import { ApiError, type JobStarted } from './api';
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
import { ordinal } from './steps/job';
import {
  isActive,
  type BackupAnswer,
  type FileChecks,
  type FindAnswer,
  type FoundCandidate,
  type FormJson,
  type HeldEvent,
  type HeldTitle,
  type ItemAnswer,
  type JobView,
  type Kind,
  type Listing,
  type PreviewAnswer,
  type Problem,
  type SaveAnswer,
  type Spot,
  type WouldDelete,
} from './types';

export type Api = Pick<
  typeof realApi,
  | 'getLookups'
  | 'getItem'
  | 'getFileChecks'
  | 'getFind'
  | 'getEvents'
  | 'getBackup'
  | 'getJob'
  | 'postPreview'
  | 'postSave'
  | 'postReplace'
  | 'postRequest'
  | 'postRecheck'
  | 'getQueue'
  | 'postJobCancel'
>;

export type StepName = 'find' | 'held' | 'kind' | 'labels' | 'link' | 'spot' | 'review' | 'job';

/** `find` until a title is picked; `form` for a new title (or a new copy of one); `held` for one the catalogue has. */
export type Mode = 'find' | 'form' | 'held';

export interface Prompt {
  kind: 'overrides' | 'replace';
  lines: string[];
  wouldDelete?: WouldDelete;
}

export interface Find extends FindAnswer {
  name: string;
  year: number | null;
  searching: boolean;
}

/** A held show or film picked from the find step (R7.8): its listing, when it came from one. */
export interface HeldPick {
  key: string;
  name: string;
  kind: 'show' | 'film';
  copies: number;
  listing: Listing | null;
  candidate: FoundCandidate | null;
}

export interface View {
  mode: Mode;
  form: FormState;
  choices: Choices | null;
  find: Find;
  held: HeldPick | null;
  item: ItemAnswer | null;
  checks: FileChecks | null;
  events: HeldEvent[];
  noListing: boolean;
  preview: PreviewAnswer | null;
  previewing: boolean;
  problems: Problem[];
  message: string | null;
  busy: boolean;
  prompt: Prompt | null;
  replacing: FoundCandidate | null;
  job: JobView | null;
  /** Every copy search under way: the one running and the ones waiting (R7.10). */
  queue: { running: JobView | null; waiting: JobView[] };
  /** The last title sent to wait in the queue, for the note over the queue (the form has gone back to the start). */
  queued: string | null;
  /** The search found nothing: the link box is offered for the title (R7.5). */
  attach: boolean;
  saved: SaveAnswer | null;
  backup: BackupAnswer | null;
}

export interface Options {
  /** ms to wait after typing before searching (400) or previewing (300), and between asking after a job (1000). */
  searchDelay?: number;
  previewDelay?: number;
  pollDelay?: number;
}

const LINK_FIELDS = new Set(['link', 'file', 'spot', 'season', 'episode', 'who', 'date']);

function problemsOf(e: unknown): Problem[] {
  if (e instanceof ApiError) return e.problems.length ? e.problems : [{ field: 'save', message: e.message }];
  return [{ field: 'save', message: e instanceof Error ? e.message : String(e) }];
}

function emptyFind(): Find {
  return { name: '', year: null, candidates: [], held: [], events: [], searched: false, searching: false };
}

export class App {
  view: View;
  private listeners: ((view: View) => void)[] = [];
  private timers: Record<string, ReturnType<typeof setTimeout> | undefined> = {};
  private asked = 0;
  private searches = 0;
  private readonly searchDelay: number;
  private readonly previewDelay: number;
  private readonly pollDelay: number;
  /** The job this page's job panel follows: starting again stops following it (the queue still shows it). */
  private following: string | null = null;
  private queueAsking = false;

  constructor(
    private readonly api: Api = realApi,
    options: Options = {},
  ) {
    this.searchDelay = options.searchDelay ?? 400;
    this.previewDelay = options.previewDelay ?? 300;
    this.pollDelay = options.pollDelay ?? 1000;
    this.view = App.fresh();
  }

  private static fresh(): View {
    return {
      mode: 'find',
      form: emptyForm(),
      choices: null,
      find: emptyFind(),
      held: null,
      item: null,
      checks: null,
      events: [],
      noListing: false,
      preview: null,
      previewing: false,
      problems: [],
      message: null,
      busy: false,
      prompt: null,
      replacing: null,
      job: null,
      queue: { running: null, waiting: [] },
      queued: null,
      attach: false,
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

  async start(): Promise<void> {
    try {
      const [lookups, backup] = await Promise.all([this.api.getLookups(), this.api.getBackup()]);
      this.set({ choices: choicesFrom(lookups), backup });
    } catch (e) {
      this.set({ message: `The back office isn't answering: ${(e as Error).message}` });
      return;
    }
    void this.watchQueue();
  }

  // ---------- which steps show ----------

  /** Whether a link is part of this request: an event's, a title added by hand, or one the search found nothing for
   * (R7.5–R7.7). A listed show or film otherwise has its copies searched for. */
  needsLink(view: View = this.view): boolean {
    // (replacing a wrong title saves through the link-request service, which needs the link: R5.2)
    return view.form.kind === 'event' || view.noListing || view.attach || !!view.replacing;
  }

  /** Whether Save means "save the information and search for copies" (R7.4). */
  isCopySearch(view: View = this.view): boolean {
    return view.mode === 'form' && !this.needsLink(view) && !!view.form.listing;
  }

  openSteps(view: View = this.view): Set<StepName> {
    const open = new Set<StepName>(['find']);
    if (view.mode === 'held') {
      open.add('held');
      if (view.job) open.add('job');
      return open;
    }
    if (view.mode !== 'form') return open;
    open.add('kind');
    if (!view.form.kind) return open;
    if (view.noListing || view.preview) open.add('labels');
    if (this.needsLink(view)) {
      open.add('link');
      if (view.form.kind !== 'film') open.add('spot');
    }
    if (view.noListing || view.preview) open.add('review');
    if (view.job) open.add('job');
    return open;
  }

  // ---------- step 1: find (R7.1) ----------

  search(name: string, year: number | null): Promise<void> {
    const ask = ++this.searches;
    this.set({ find: { ...this.view.find, name, year, searched: false, searching: name.trim().length >= 2 } });
    return this.later('search', this.searchDelay, async () => {
      if (name.trim().length < 2) {
        this.set({ find: { ...emptyFind(), name, year } });
        return;
      }
      try {
        const found = await this.api.getFind(name.trim(), year);
        if (ask === this.searches) this.set({ find: { ...found, name, year, searching: false } });
      } catch (e) {
        if (ask === this.searches) this.set({ find: { ...emptyFind(), name, year }, problems: problemsOf(e) });
      }
    });
  }

  /** "No results for your title, would you like to add manually?": only after a search that found nothing. */
  offerManual(view: View = this.view): boolean {
    const f = view.find;
    return f.searched && !f.searching && !f.candidates.length && !f.held.length && !f.events.length;
  }

  private clearForm(kind: Kind | '' = ''): Partial<View> {
    return {
      form: emptyForm(kind),
      item: null,
      checks: null,
      noListing: false,
      preview: null,
      problems: [],
      prompt: null,
      job: null,
      attach: false,
      saved: null,
      held: null,
    };
  }

  /** A listing picked (R7.2): its kind from its source; a held show or film opens its held view instead (R7.8). */
  pickCandidate(c: FoundCandidate): Promise<void> {
    if (c.held && c.kind !== 'event') {
      const listing = { source: c.source, id: c.id };
      this.set({
        ...this.clearForm(),
        mode: 'held',
        held: { key: c.held, name: c.name, kind: c.kind, copies: c.copies, listing, candidate: c },
      });
      return Promise.resolve();
    }
    let form: FormState = { ...emptyForm(c.kind), listing: { source: c.source, id: c.id } };
    form = withListingKind(form, impliedKind(form.listing!));
    this.set({ ...this.clearForm(c.kind), mode: 'form', form });
    return this.refreshPreview();
  }

  pickHeld(h: HeldTitle): void {
    this.set({ ...this.clearForm(), mode: 'held', held: { ...h, listing: null, candidate: null } });
  }

  /** A held event: a new episode (and copy) for it, with its link (R7.6). */
  pickEvent(e: HeldEvent): void {
    this.addManually('event', e.name);
  }

  /** The manual form (R7.7): any kind, titled as searched, with the link; the guesses pre-set. */
  addManually(kind: Kind | '' = '', title: string = this.view.find.name.trim()): void {
    let form: FormState = { ...emptyForm(kind), title };
    for (const [field, value] of Object.entries(UNLISTED_EVENT_DEFAULTS)) {
      form = setValue(form, field as Field, value);
    }
    this.set({ ...this.clearForm(kind), mode: 'form', form, noListing: true });
  }

  /** "Wrong title?" on a held candidate: pick the right listing next, and Save replaces it (R5.2). */
  markWrong(c: FoundCandidate | null): void {
    this.set({ replacing: c, mode: 'find', held: null });
  }

  async findEvents(q: string): Promise<void> {
    try {
      this.set({ events: (await this.api.getEvents(q)).events });
    } catch {
      this.set({ events: [] });
    }
  }

  // ---------- the form: kind, labels, title, link, spot ----------

  setKind(kind: Kind): Promise<void> {
    this.set({ form: setValue(this.view.form, 'kind', kind) });
    return this.refreshPreview();
  }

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

  async loadItem(link: string): Promise<void> {
    const form = { ...this.view.form, link: link.trim(), file: null };
    this.set({ form, item: null, checks: null, problems: [], message: null });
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
    } catch (e) {
      this.set({ problems: problemsOf(e) });
    }
  }

  // ---------- the preview ----------

  /** Enough to ask the server how the title would be saved: a listing, or a title by hand with what it needs. */
  canPreview(view: View = this.view): boolean {
    const f = view.form;
    if (view.mode !== 'form' || !f.kind) return false;
    if (f.listing) return true;
    if (!view.noListing || !f.title.trim()) return false;
    if (f.kind === 'event') return !!f.spot.who?.trim() && !!f.spot.date;
    if (f.kind === 'show') return f.spot.season !== undefined && f.spot.season !== null && f.spot.episode !== undefined;
    return true;
  }

  private json(view: View = this.view): FormJson {
    const json = toJson(view.form);
    return this.needsLink(view) ? json : { ...json, link: '', file: null, spot: null };
  }

  refreshPreview(): Promise<void> {
    if (!this.canPreview()) return Promise.resolve();
    return this.later('preview', this.previewDelay, async () => {
      if (!this.canPreview()) return;
      const ask = ++this.asked;
      this.set({ previewing: true });
      try {
        const preview = await this.api.postPreview({ ...this.json(), link: '', file: null });
        if (ask !== this.asked) return; // (a newer one is on its way)
        let form = this.view.form;
        if (form.listing) form = applyWorkedOut(form, preview.worked_out, form.workedOut.kind as Kind | undefined);
        if (form.listing && form.kind === 'event' && preview.episode && !form.spot.who) {
          form = { ...form, spot: { ...form.spot, who: preview.episode.title, date: preview.episode.aired } };
        }
        this.set({ preview, form, previewing: false, problems: [] });
      } catch (e) {
        if (ask === this.asked) this.set({ previewing: false, problems: problemsOf(e) });
      }
    });
  }

  // ---------- review and the button ----------

  /** What still stops the button: the field rules (without the link's, when there's no link to give), the link's
   * checks (when there is one), and the schedulability check's missing fields. */
  missing(view: View = this.view): string[] {
    const link = this.needsLink(view);
    const fromRules = rules(toJson(view.form))
      .map((p) => p.field)
      .filter((f) => link || !LINK_FIELDS.has(f));
    const fromChecks = link && !view.checks?.ok ? ['link'] : [];
    const fromPreview = view.preview?.missing ?? ['preview']; // (the schedulability check needs a preview)
    return [...new Set([...fromRules, ...fromChecks, ...fromPreview])];
  }

  canSave(view: View = this.view): boolean {
    return !view.busy && !view.previewing && !isActive(view.job) && this.missing(view).length === 0;
  }

  /** The button's words (R7.4, R7.6). */
  buttonText(view: View = this.view): string {
    if (view.busy) return 'Saving…';
    if (view.replacing) return 'Replace and save';
    if (this.isCopySearch(view)) return 'Add TV/Film information to the database and search for copies?';
    if (view.attach) return 'Attach this link';
    return 'Add to the database';
  }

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
    await this.go();
  }

  /** Y saves; N sends nothing and puts every overridden field back (R3.5a). */
  async answerPrompt(yes: boolean): Promise<void> {
    const prompt = this.view.prompt;
    if (!prompt) return;
    if (!yes) {
      this.set({ prompt: null, form: prompt.kind === 'overrides' ? putAllBack(this.view.form) : this.view.form });
      if (prompt.kind === 'overrides') await this.refreshPreview();
      return;
    }
    this.set({ prompt: null });
    await this.go();
  }

  private go(): Promise<void> {
    return this.isCopySearch() ? this.searchForCopies() : this.save();
  }

  private async save(): Promise<void> {
    this.set({ busy: true, problems: [], message: null });
    try {
      const json = toJson(this.view.form);
      const held = this.view.replacing?.held;
      const saved = held ? await this.api.postReplace(held, json, true) : await this.api.postSave(json);
      this.set({ busy: false, saved: saved as SaveAnswer, replacing: null, attach: false });
      this.refreshBackup();
    } catch (e) {
      this.set({ busy: false, problems: problemsOf(e) });
    }
  }

  private refreshBackup(): void {
    this.api
      .getBackup()
      .then((backup) => this.set({ backup }))
      .catch(() => undefined);
  }

  // ---------- the copy search (R7.4, R7.5, R7.8) ----------

  private searchForCopies(): Promise<void> {
    return this.runJob(() => this.api.postRequest(this.json(), this.view.preview?.title.name));
  }

  /** "Search for more copies?" on a held title (R7.8). */
  searchHeld(): Promise<void> {
    const held = this.view.held;
    if (!held) return Promise.resolve();
    return this.runJob(() => this.api.postRecheck(held.key));
  }

  /** Start the search and follow it; one sent to wait behind another resets the page for the next title, the queue
   * panel noting where it went (R7.10). */
  private async runJob(start: () => Promise<JobStarted>): Promise<void> {
    const name = (this.view.mode === 'held' ? this.view.held?.name : this.view.preview?.title.name) ?? 'The search';
    this.set({ busy: true, problems: [], message: null, job: null, attach: false, queued: null });
    let started: JobStarted;
    try {
      started = await start();
    } catch (e) {
      this.set({ busy: false, problems: problemsOf(e) });
      return;
    }
    this.set({ busy: false });
    void this.watchQueue();
    if (started.position) {
      this.addAnother();
      const place = started.position === 1 ? 'next' : ordinal(started.position);
      this.set({ queued: `${name} ${started.already ? 'is already in' : 'added to'} the queue: ${place} to run.` });
      return;
    }
    await this.watch(started.job);
  }

  /** Ask after a job until it ends, unless the owner starts again meanwhile (the queue panel still shows it); nothing
   * found offers the link box for the title (R7.5). */
  private async watch(id: string): Promise<void> {
    this.following = id;
    for (;;) {
      let job: JobView;
      try {
        job = (await this.api.getJob(id)).job;
      } catch (e) {
        if (this.following === id) this.set({ problems: problemsOf(e) });
        return;
      }
      if (this.following !== id) return;
      this.set({ job });
      if (!isActive(job)) break;
      await new Promise((r) => setTimeout(r, this.pollDelay));
      if (this.following !== id) return;
    }
    this.following = null;
    const job = this.view.job!;
    if (job.state === 'done') this.refreshBackup();
    if (job.state === 'done' && job.result && job.result.copies_added === 0) this.offerLink();
  }

  /** Nothing found: "Unable to find copies, do you have a link…?", the link box for the now-held title (R7.5). */
  private offerLink(): void {
    const held = this.view.held;
    if (this.view.mode === 'held') {
      if (!held?.listing) return; // (a title with no listing: links are managed on their own page later)
      let form: FormState = { ...emptyForm(held.kind), listing: held.listing };
      form = withListingKind(form, held.kind);
      this.set({ mode: 'form', form, attach: true });
      void this.refreshPreview();
      return;
    }
    this.set({ attach: true });
  }

  /** Back to the start, for the next title (a search of this one carries on, in the queue panel). */
  addAnother(): void {
    const { choices, backup, queue } = this.view;
    this.following = null;
    this.view = { ...App.fresh(), choices, backup, queue };
    this.set({});
  }

  // ---------- the queue (R7.10) ----------

  /** Ask after the searches under way, once a pollDelay, until there are none. One loop at a time. */
  private async watchQueue(): Promise<void> {
    if (this.queueAsking) return;
    this.queueAsking = true;
    try {
      for (;;) {
        const { job, queue } = await this.api.getQueue();
        const had = this.view.queue.running ?? this.view.queue.waiting[0];
        this.set({ queue: { running: job, waiting: queue } });
        if (had && !job && queue.length === 0) this.refreshBackup(); // (the last one ended: saves were made)
        if (!job && queue.length === 0) return;
        await new Promise((r) => setTimeout(r, this.pollDelay));
      }
    } catch {
      // (the server has gone: the page's next action reports it)
    } finally {
      this.queueAsking = false;
    }
  }

  /** Take a waiting search out of the queue. */
  async cancelJob(id: string): Promise<void> {
    try {
      const { job } = await this.api.postJobCancel(id);
      if (this.view.job?.id === id) this.set({ job });
      const { running, waiting } = this.view.queue;
      this.set({ queue: { running, waiting: waiting.filter((j) => j.id !== id) } });
    } catch (e) {
      this.set({ problems: problemsOf(e) });
    }
  }
}
