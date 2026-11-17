// Typed calls to the back office's server, one per endpoint (back-office design 3). A refusal the page can show
// beside its fields (422) comes back as an ApiError with its problems; the write lock held elsewhere (409) with the
// holder's message.
import type {
  BackupAnswer,
  Candidate,
  FileChecks,
  FindAnswer,
  FormJson,
  HeldEvent,
  ItemAnswer,
  JobView,
  Kind,
  Lookups,
  PreviewAnswer,
  Problem,
  SaveAnswer,
  WouldDelete,
} from './types';
import type { ItemPreview, SaveRow } from './values/item';
import type { CopyRow, SavedAnswer, TitleAnswer, ValuesBody } from './values/model';
import type { ReportRow } from './values/report';

export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
    readonly problems: Problem[] = [],
  ) {
    super(message);
  }
}

type Fetch = typeof fetch;
let fetcher: Fetch = (...args) => fetch(...args);

/** For tests: answer calls without a server. */
export function useFetch(f: Fetch): void {
  fetcher = f;
}

async function call<T>(path: string, body?: unknown): Promise<T> {
  const init: RequestInit =
    body === undefined
      ? { method: 'GET' }
      : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) };
  const answer = await fetcher(path, init);
  const data = (await answer.json().catch(() => ({}))) as {
    problems?: Problem[];
    error?: string;
  } & Record<string, unknown>;
  if (!answer.ok) {
    const problems = data.problems ?? [];
    const message = data.error ?? (problems.map((p) => p.message).join('; ') || `error ${answer.status}`);
    throw new ApiError(answer.status, message, problems);
  }
  return data as T;
}

const query = (params: Record<string, string | number | null | undefined>): string =>
  new URLSearchParams(
    Object.entries(params)
      .filter((e): e is [string, string | number] => e[1] !== null && e[1] !== undefined)
      .map(([k, v]) => [k, String(v)]),
  ).toString();

export const getLookups = (): Promise<Lookups> => call('/api/lookups');
export const getItem = (link: string): Promise<ItemAnswer> => call(`/api/item?${query({ link })}`);
export const getFileChecks = (identifier: string, file: string): Promise<FileChecks> =>
  call(`/api/file-checks?${query({ identifier, file })}`);
export const getListings = (kind: Kind, name: string, year?: number | null): Promise<{ candidates: Candidate[] }> =>
  call(`/api/listings?${query({ kind, name, year })}`);
export const getEvents = (q: string): Promise<{ events: HeldEvent[] }> => call(`/api/events?${query({ q })}`);
export const getBackup = (): Promise<BackupAnswer> => call('/api/backup');
export const postPreview = (form: FormJson): Promise<PreviewAnswer> => call('/api/preview', form);
export const postSave = (form: FormJson): Promise<SaveAnswer> => call('/api/save', form);
export const postReplace = (
  replace: string,
  form: FormJson,
  confirm: boolean,
): Promise<{ would_delete?: WouldDelete; deleted: WouldDelete | false } & Partial<SaveAnswer>> =>
  call('/api/replace', { replace, form, confirm });
export const getFind = (name: string, year?: number | null): Promise<FindAnswer> =>
  call(`/api/find?${query({ name, year })}`);
/** A job started, or queued behind the one running (R7.10): its id, its place while it waits, and whether the same
 * work was already running or waiting. */
export interface JobStarted {
  job: string;
  position?: number | null;
  already?: boolean;
}
/** Save a listed show's or film's information and search for its copies (R7.4); `name` is shown in the queue. */
export const postRequest = (form: FormJson, name?: string | null): Promise<JobStarted> =>
  call('/api/request', name ? { ...form, name } : form);
/** Search again for a held title's copies (R7.8). */
export const postRecheck = (key: string): Promise<JobStarted> => call('/api/recheck', { key });
export const getJob = (id: string): Promise<{ job: JobView }> => call(`/api/jobs?${query({ id })}`);
/** The search running (or none) and the ones waiting, first to run first (R7.10). */
export const getQueue = (): Promise<{ job: JobView | null; queue: JobView[] }> => call('/api/jobs');
/** Take a waiting search out of the queue. */
export const postJobCancel = (id: string): Promise<{ job: JobView }> => call('/api/job-cancel', { id });
/** A held title for the Titles page: labels, worked out, the owner's values, episodes (title-values R4.2). */
export const getTitle = (key: string): Promise<TitleAnswer> => call(`/api/title?${query({ key })}`);
/** Set, clear and note the owner's values; the title is tagged again. */
export const postTitleValues = (body: ValuesBody): Promise<SavedAnswer> => call('/api/title-values', body);
/** Every held title as a row of the Titles report: the page filters and sorts them. */
export const getTitles = (): Promise<{ rows: ReportRow[] }> => call('/api/titles');
/** Mark one of a title's copies wrong (it stops playing; reversible). */
export const postCopyWrong = (key: string, copyId: number, reason?: string): Promise<{ copies: CopyRow[] }> =>
  call('/api/copy-wrong', { key, copy_id: copyId, reason: reason ?? null });
/** Put another archive.org link where a copy is: checked, saved, the old copy marked wrong. */
export const postCopyReplace = (
  key: string,
  copyId: number,
  link: string,
  file: string | null,
): Promise<{ copy_id: number; copies: CopyRow[] }> => call('/api/copy-replace', { key, copy_id: copyId, link, file });
/** Give an episode (or, with no season and episode, a film) with no usable copy a copy from a link. */
export const postCopyAdd = (
  key: string,
  season: number | null,
  episode: number | null,
  link: string,
  file: string | null,
): Promise<{ copy_id: number; copies: CopyRow[] }> => call('/api/copy-add', { key, season, episode, link, file });
/** Where each video of an archive.org item would go on a held show or film (nothing written). */
export const getItemPreview = (key: string, link: string): Promise<ItemPreview> =>
  call(`/api/item-preview?${query({ key, link })}`);
/** Save the chosen videos of an item as copies, as a background job: its id. */
export const postItemSave = (key: string, link: string, rows: SaveRow[]): Promise<JobStarted> =>
  call('/api/item-save', { key, link, rows });

/** An upload the owner said never to use (upload-excludes R1). */
export interface ExcludeRow {
  identifier: string;
  reason: string;
  source: 'hand' | 'file';
  set_at: string;
  note: string | null;
}
/** A live copy of an upload, which excluding it would mark wrong. */
export interface ExcludeCopy {
  id: number;
  title_key: string;
  title_name: string;
  kind: string;
  season: number | null;
  episode: number | null;
  episode_title: string | null;
  file_name: string;
}
/** Every exclude, newest first. */
export const getExcludes = (): Promise<{ rows: ExcludeRow[] }> => call('/api/excludes');
/** An upload's live copies, and its exclude if it has one. */
export const getExcludeCopies = (
  identifier: string,
): Promise<{ identifier: string; copies: ExcludeCopy[]; excluded: ExcludeRow | null }> =>
  call(`/api/exclude-copies?${query({ identifier })}`);
/** Never use this upload (a link or an identifier): its live copies are marked wrong with it. */
export const postExclude = (
  link: string,
  reason: string,
  note?: string | null,
): Promise<{ identifier: string; marked: number[]; revived: number[] }> =>
  call('/api/exclude', { link, reason, note: note ?? null });
/** Lift an exclude: later searches may find the upload again. */
export const postExcludeLift = (identifier: string): Promise<{ identifier: string; lifted: boolean }> =>
  call('/api/exclude-lift', { identifier });

/** A question Quickfire may ask, and its strike if the owner struck it (teletext-games R8). */
export interface QuizRow {
  id: string;
  source: 'trivia' | 'catalogue' | 'hangman';
  text: string;
  answer: string;
  struck: { why: string; struck_at: string } | null;
}
/** Every question there is now (No Signal's puzzles too: source `hangman`), struck or not. */
export const getQuiz = (): Promise<{ rows: QuizRow[] }> => call('/api/quiz');
/** Strike a question, with why: the next `quiz` leaves it out. */
export const postQuizStrike = (id: string, why: string): Promise<{ id: string; struck: boolean }> =>
  call('/api/quiz-strike', { id, why });
/** Lift a strike. */
export const postQuizLift = (id: string): Promise<{ id: string; lifted: boolean }> => call('/api/quiz-lift', { id });

/** One viewer's report, as kept: what they said, where and when, and what was done (null while open). */
export interface ViewerReport {
  n: number;
  report: string;
  said: string;
  channel: number | null;
  where: string;
  at: number;
  at_text: string;
  when: string | null;
  video: string;
  outcome: string | null;
  handled: string | null;
}
/** An upload's reports of one reason (Broken, NSFW…): how many are open, from how many viewers, the last outcome. */
export interface ReportReason {
  reason: string;
  label: string;
  open: number;
  viewers: number;
  latest: string | null;
  outcome: string | null;
  handled: string | null;
  reports: ViewerReport[];
}
/** A copy of a reported file: the title and spot it plays as. */
export interface ReportCopy {
  id: number;
  title_key: string;
  title_name: string;
  kind: string;
  season: number | null;
  episode: number | null;
  episode_title: string | null;
}
/** An upload's file viewers reported, with what the store says of it now. */
export interface ReportUpload {
  id: string;
  file: string;
  title: string;
  link: string;
  duration: number;
  marks: { held: boolean; broken: string | null; nsfw: boolean; lufs: number | null };
  copies: ReportCopy[];
  open: number;
  latest: string;
  /** The level measured here since the back office started, for "Set the level". */
  measured: number | null;
  reasons: ReportReason[];
}
export type Resolution = 'remove' | 'nsfw' | 'level' | 'wrong' | 'dismiss';
export interface ResolveBody {
  id: string;
  file: string;
  reason: string;
  action: Resolution;
  why: string | null;
  copy_id: number | null;
}
export interface ResolveAnswer {
  outcome: string;
  resolved: number[];
  revived: number[];
  uploads: ReportUpload[];
}
/** Every upload viewers reported, open ones first. */
export const getReports = (): Promise<{ uploads: ReportUpload[]; resolutions: Resolution[] }> => call('/api/reports');
/** Pull the new reports from the site, as a job. */
export const postReportsPull = (): Promise<JobStarted> => call('/api/reports-pull', {});
/** Does archive.org serve the file, and is it as long as listed? A job; nothing written. */
export const postReportCheck = (id: string, file: string): Promise<JobStarted> =>
  call('/api/report-check', { id, file });
/** Measure the file's sound around the moments reported, as a job; nothing written. */
export const postReportMeasure = (id: string, file: string): Promise<JobStarted> =>
  call('/api/report-measure', { id, file });
/** Resolve one upload's open reports of one reason. */
export const postReportResolve = (body: ResolveBody): Promise<ResolveAnswer> => call('/api/report-resolve', body);
