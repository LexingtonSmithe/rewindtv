// The shapes the back office's page and its server share (back-office design 3, tools/rewind/backoffice/).

export type Kind = 'show' | 'film' | 'event';
export type ListingSource = 'tvmaze' | 'tmdb-movie' | 'tmdb-tv';

export interface Listing {
  source: ListingSource;
  id: number;
}

/** Where the copy goes: a show's series and episode, or an event's who and date. Numbers may still be text. */
export interface Spot {
  season?: number | string | null;
  episode?: number | string | null;
  who?: string | null;
  date?: string | null;
}

/** The labels a request can set (corrections/titles.json's keys, plus the year). */
export interface Labels {
  genres?: string[];
  first_shown_on?: string | null;
  countries?: string[];
  rating?: string | null;
  audience?: string | null;
  format?: string | null;
  animated?: boolean | null;
  year?: number | string | null;
}

export interface Override {
  worked_out: unknown;
  owner: unknown;
}

/** The form as the server takes it (forms.py's docstring). */
export interface FormJson {
  link: string;
  file?: string | null;
  kind: Kind | '';
  listing?: Listing | null;
  title?: string | null;
  spot?: Spot | null;
  labels?: Labels;
  overrides?: Record<string, Override>;
  wikipedia?: string | null;
}

export interface Problem {
  field: string;
  message: string;
}

export interface Lookups {
  kinds: string[];
  genres: { name: string; subs: string[] }[];
  first_shown_on_channels: string[];
  countries: string[];
  ratings: string[];
  audiences: string[];
  formats: string[];
  seasonal_kinds: string[];
}

export interface Video {
  file: string;
  original: string;
  length: number;
  link: string;
}

export interface ItemAnswer {
  identifier: string;
  title: string;
  description: string;
  date: string | null;
  videos: Video[];
  selected: string | null;
  why_not_selected: string | null;
}

export interface FileChecks {
  plays: boolean | null;
  language: string | null;
  mismatch: string | null;
  ok: boolean;
  why: string | null;
}

export interface Candidate {
  source: ListingSource;
  id: number;
  name: string;
  years: [number | null, number | null];
  country: string | null;
  exact: boolean;
  url: string;
  held: string | null;
  copies: number;
}

export interface HeldEvent {
  key: string;
  name: string;
  year: number | null;
  episodes: number;
}

export interface BackupAnswer {
  latest: string | null;
  saves_since: number;
  folder_set: boolean;
}

export interface PreviewLabels {
  genres: string[];
  subjects: string[];
  countries: string[];
  rating: string | null;
  rating_shown: string;
  rating_guessed: boolean;
  audience: string | null;
  first_shown_on: string | null;
  format: string | null;
  animated: boolean | null;
  dayparts: string[];
  year: number | null;
  /** Only ever the owner's value (retire-hand-lists R1): the rules give false. */
  after_watershed?: boolean;
}

export interface Channel {
  profile: string;
  profile_name: string;
  number: number;
  name: string;
  takes: boolean;
  why: string | null;
}

export interface PreviewAnswer {
  title: {
    key: string;
    kind: Kind;
    name: string;
    year: number | null;
    summary: string | null;
    wikipedia_link: string | null;
    held: boolean;
    renown: number | null;
  };
  labels: PreviewLabels;
  worked_out: PreviewLabels;
  episodes: { season: number; number: number; title: string | null; aired: string | null; special: boolean }[];
  spot: [number | null, number | null] | null;
  episode: { title: string; aired: string | null } | null;
  missing: string[];
  channels: Channel[];
  suggested_kind: Kind | null;
  suggested_why: string | null;
}

export interface SaveAnswer {
  title_key: string;
  name: string | null;
  spot: [number | null, number | null];
  copy_id: number;
  outcome: 'added' | 'held';
}

export interface WouldDelete {
  key: string;
  name: string;
  kind: string;
  year: number | null;
  episodes: number;
  copies: number;
  genres: string[];
  origin: string | null;
}

/** A candidate from /api/find: a listing, with the kind its source implies (or `event`, held as one). */
export interface FoundCandidate extends Candidate {
  kind: Kind;
}

/** A show or film the catalogue holds that no listing matched (an unlisted one). */
export interface HeldTitle {
  key: string;
  name: string;
  kind: 'show' | 'film';
  copies: number;
}

export interface FindAnswer {
  candidates: FoundCandidate[];
  held: HeldTitle[];
  events: HeldEvent[];
  searched: boolean;
}

export interface Coverage {
  kind: string;
  copies: number;
  listed?: number;
  with_copy?: number;
  by_series?: { series: number; listed: number; with_copy: number }[];
}

export interface JobResult {
  status: 'found' | 'resolved' | 'checked' | 'held';
  title_key: string;
  name: string;
  kind: string;
  copies_added: number;
  coverage: Coverage;
}

export type JobState = 'queued' | 'running' | 'done' | 'failed' | 'cancelled';

/** Still to finish: waiting in the queue or running (back-office R7.10). */
export const isActive = (job: { state: JobState } | null | undefined): boolean =>
  job?.state === 'queued' || job?.state === 'running';

export interface JobView {
  id: string;
  label: string;
  /** The title's name, for the queue's list. */
  name: string;
  state: JobState;
  /** Its place in the queue while it waits (1 = next), else null. */
  position: number | null;
  lines: string[];
  progress: { what: string; done: number; total: number | null; uploads: number };
  seconds: number;
  result: JobResult | null;
  error: string | null;
}
