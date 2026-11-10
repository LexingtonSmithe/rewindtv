// The Titles page's model (title-values R4.2, R4.3): a held title's labels, what the rules alone worked out,
// the owner's values, and the owner's changes not yet saved. Pure: every function returns a new state.
import { shown } from '../form';
import type { PreviewLabels } from '../types';

/** The fields the page sets, in its order: the labels, then series ratings and specials. */
export const LABEL_FIELDS = [
  'genres',
  'subjects',
  'first_shown_on',
  'countries',
  'rating',
  'audience',
  'format',
  'animated',
  'after_watershed',
] as const;
export type LabelField = (typeof LABEL_FIELDS)[number];
/** Every field the owner can hold a value for (`store.title_values.FIELDS`): `genres+` and `genres-` come only from
 * titles.json's move, so the page shows them to clear, never to set. */
export const FIELDS = [...LABEL_FIELDS, 'wikipedia_link', 'genres+', 'genres-', 'seasons', 'special'] as const;
export type ValueField = (typeof FIELDS)[number];

export const NAMES: Record<ValueField, string> = {
  genres: 'Genres',
  subjects: 'Subjects',
  first_shown_on: 'First shown on',
  countries: 'Countries',
  rating: 'Rating',
  audience: 'Audience',
  format: 'Format',
  animated: 'Animated',
  after_watershed: 'After the watershed (night only)',
  wikipedia_link: 'Wikipedia link',
  'genres+': 'Genres added',
  'genres-': 'Genres taken away',
  seasons: 'Series ratings',
  special: 'Specials',
};

export interface OwnerValue {
  value: unknown;
  source: 'hand' | 'hand-link';
  set_at: string;
  note: string | null;
  from_request: boolean;
}

export interface RatedEpisode {
  season: number | null;
  number: number | null;
  title: string | null;
  aired: string | null;
  special: boolean;
  rating: string | null;
}

/** One of a title's copies: an archive.org upload placed on an episode (or the title, for a film). */
export interface CopyRow {
  id: number;
  season: number | null;
  episode: number | null;
  identifier: string;
  file: string;
  item_url: string;
  file_url: string;
  playable: boolean | null;
  /** Why it's marked wrong (null: it isn't). */
  wrong: string | null;
  /** The copy that displaced it (null: none). */
  replaced_by: number | null;
  how: string | null;
}

export interface TitleAnswer {
  title: {
    key: string;
    kind: string;
    name: string;
    year: number | null;
    copies: number;
    /** As stored: the owner's, or what enrich found. */
    wikipedia_link: string | null;
  };
  copies: CopyRow[];
  labels: PreviewLabels;
  /** The title tagged by the rules alone (null for a segment with no tape). */
  worked_out: PreviewLabels | null;
  values: Partial<Record<ValueField, OwnerValue>>;
  episodes: RatedEpisode[];
}

/** What POST /api/title-values answers: the title tagged again. */
export type SavedAnswer = Pick<TitleAnswer, 'labels' | 'values' | 'episodes' | 'copies'> & {
  wikipedia_link: string | null;
};

export interface ValuesBody {
  key: string;
  set: Partial<Record<ValueField, unknown>>;
  clear: ValueField[];
  notes: Partial<Record<ValueField, string>>;
}

export interface ValuesState {
  answer: TitleAnswer;
  edits: Partial<Record<ValueField, unknown>>;
  clears: ReadonlySet<ValueField>;
  notes: Partial<Record<ValueField, string>>;
}

export function fromAnswer(answer: TitleAnswer): ValuesState {
  return { answer, edits: {}, clears: new Set(), notes: {} };
}

/** The title tagged again after a save: its labels, values and episodes new, no changes left. */
export function afterSave(state: ValuesState, saved: SavedAnswer): ValuesState {
  const { wikipedia_link, ...rest } = saved;
  return fromAnswer({ ...state.answer, ...rest, title: { ...state.answer.title, wikipedia_link } });
}

/** The title's copies as they are now (after one is deleted or replaced), the owner's unsaved changes kept. */
export function withCopies(state: ValuesState, copies: CopyRow[]): ValuesState {
  return { ...state, answer: { ...state.answer, copies } };
}

const empty = (v: unknown): boolean =>
  v === null ||
  v === undefined ||
  v === '' ||
  (Array.isArray(v) && v.length === 0) ||
  (typeof v === 'object' && !Array.isArray(v) && Object.keys(v as object).length === 0);

/** An object without one key. */
function without<T extends object>(o: T, key: string): T {
  return Object.fromEntries(Object.entries(o).filter(([k]) => k !== key)) as T;
}

function same(a: unknown, b: unknown): boolean {
  const norm = (v: unknown): string =>
    JSON.stringify(Array.isArray(v) ? [...(v as unknown[])].map(String).sort() : (v ?? null));
  return norm(a) === norm(b);
}

/** What the rules alone give a field (what clearing it puts back). */
export function workedOut(state: ValuesState, field: ValueField): unknown {
  if (field === 'wikipedia_link') return state.answer.values.wikipedia_link ? null : state.answer.title.wikipedia_link;
  const w = state.answer.worked_out;
  return w && (LABEL_FIELDS as readonly string[]).includes(field) ? w[field as LabelField] : null;
}

/** A field as it stands with the changes: its value, and whether it's the owner's (else worked out). */
export function current(state: ValuesState, field: ValueField): { value: unknown; owner: boolean } {
  if (state.clears.has(field)) return { value: workedOut(state, field), owner: false };
  if (field in state.edits) return { value: state.edits[field], owner: true };
  const held = state.answer.values[field];
  if (held) return { value: held.value, owner: true };
  return { value: workedOut(state, field), owner: false };
}

/** Set a field. An empty value, or the value already held, isn't a change; empty with a value held clears it. */
export function setField(state: ValuesState, field: ValueField, value: unknown): ValuesState {
  const held = state.answer.values[field];
  const edits = without(state.edits, field);
  const clears = new Set(state.clears);
  clears.delete(field);
  if (field === 'wikipedia_link' && value === '') {
    // "" is a value: no article, kept from enrich (unless nothing was there and nothing is held: no change)
    if (held ? held.value !== '' : !!state.answer.title.wikipedia_link) edits[field] = '';
  } else if (empty(value)) {
    if (held) clears.add(field);
  } else if (!held || !same(held.value, value)) {
    edits[field] = value;
  }
  return { ...state, edits, clears };
}

/** Take the owner's value away (the worked-out one comes back). Nothing to clear isn't a change. */
export function clearField(state: ValuesState, field: ValueField): ValuesState {
  return setField(state, field, null);
}

export function setNote(state: ValuesState, field: ValueField, note: string): ValuesState {
  const notes = without(state.notes, field);
  if (note.trim() !== (state.answer.values[field]?.note ?? '')) notes[field] = note.trim();
  return { ...state, notes };
}

function asRecord(v: unknown): Record<string, unknown> {
  return v && typeof v === 'object' && !Array.isArray(v) ? { ...(v as Record<string, unknown>) } : {};
}

/** Rate a whole series by hand (`{"3": {"rating": "15"}}`), or (null) let its episodes' own ratings stand. */
export function setSeasonRating(state: ValuesState, season: number, rating: string | null): ValuesState {
  const seasons = without(asRecord(current(state, 'seasons').value), String(season));
  return setField(state, 'seasons', rating ? { ...seasons, [String(season)]: { rating } } : seasons);
}

/** Mark an episode special (true) or regular (false) by hand, or (null) as the listing has it. */
export function setSpecial(state: ValuesState, season: number, episode: number, special: boolean | null): ValuesState {
  const key = `${season}x${episode}`;
  const marks = without(asRecord(current(state, 'special').value), key);
  return setField(state, 'special', special === null ? marks : { ...marks, [key]: special });
}

export function seasonRating(state: ValuesState, season: number): string | null {
  const r = asRecord(current(state, 'seasons').value)[String(season)];
  return (asRecord(r).rating as string | undefined) ?? null;
}

export function specialMark(state: ValuesState, season: number, episode: number): boolean | null {
  const m = asRecord(current(state, 'special').value)[`${season}x${episode}`];
  return typeof m === 'boolean' ? m : null;
}

export function hasChanges(state: ValuesState): boolean {
  return Object.keys(state.edits).length > 0 || state.clears.size > 0 || Object.keys(state.notes).length > 0;
}

/** The changes as the server takes them. */
export function toBody(state: ValuesState): ValuesBody {
  return {
    key: state.answer.title.key,
    set: { ...state.edits },
    clear: FIELDS.filter((f) => state.clears.has(f)),
    notes: { ...state.notes },
  };
}

function valueText(field: ValueField, value: unknown): string {
  if (field === 'wikipedia_link') return value ? String(value) : 'none (left empty)';
  const r = asRecord(value);
  if (field === 'seasons') {
    const parts = Object.entries(r).map(([s, v]) => `series ${s} ${String(asRecord(v).rating)}`);
    return parts.length ? parts.join(', ') : 'none';
  }
  if (field === 'special') {
    const parts = Object.entries(r).map(([e, v]) => `${e} ${v ? 'special' : 'regular'}`);
    return parts.length ? parts.join(', ') : 'none';
  }
  return shown(value);
}

/** The prompt's lines, one per change (R4.3): "Rating: 15, worked out as PG." */
export function changeLines(state: ValuesState): string[] {
  const lines: string[] = [];
  for (const field of FIELDS) {
    const name = NAMES[field];
    const worked = (LABEL_FIELDS as readonly string[]).includes(field)
      ? `, worked out as ${shown(workedOut(state, field))}`
      : '';
    if (field in state.edits) lines.push(`${name}: ${valueText(field, state.edits[field])}${worked}.`);
    else if (state.clears.has(field))
      lines.push(
        worked
          ? `${name}: cleared, back to ${shown(workedOut(state, field))} as worked out.`
          : field === 'wikipedia_link'
            ? `${name}: cleared, back to what enrich finds.`
            : `${name}: cleared.`,
      );
    const note = state.notes[field];
    if (note !== undefined) lines.push(note ? `${name} note: “${note}”.` : `${name} note: taken away.`);
  }
  return lines;
}

// ---------- episodes, by series ----------

export interface Series {
  /** The series number (0: specials; null: episodes with none). */
  season: number | null;
  episodes: RatedEpisode[];
}

/** The title's episodes grouped by series, in order (specials, series 0, last). */
export function seriesOf(episodes: RatedEpisode[]): Series[] {
  const by = new Map<number | null, RatedEpisode[]>();
  for (const e of episodes) by.set(e.season, [...(by.get(e.season) ?? []), e]);
  const order = (n: number | null): number => (n === null ? 1e9 : n === 0 ? 1e8 : n);
  return [...by.entries()]
    .sort((a, b) => order(a[0]) - order(b[0]))
    .map(([season, eps]) => ({ season, episodes: [...eps].sort((a, b) => (a.number ?? 0) - (b.number ?? 0)) }));
}

export function seriesName(season: number | null): string {
  return season === null ? 'No series' : season === 0 ? 'Specials' : `Series ${season}`;
}

/** "13 episodes · rated PG, 12 · 1 special · 2 changed" for a series' heading. */
export function seriesLine(state: ValuesState, series: Series): string {
  const ratings = [...new Set(series.episodes.map((e) => e.rating ?? '?'))];
  const hand = series.season !== null ? seasonRating(state, series.season) : null;
  const specials = series.episodes.filter((e) => {
    const mark = e.season !== null && e.number !== null ? specialMark(state, e.season, e.number) : null;
    return mark ?? e.special;
  }).length;
  const marked = series.episodes.filter(
    (e) => e.season !== null && e.number !== null && specialMark(state, e.season, e.number) !== null,
  ).length;
  const n = series.episodes.length;
  return [
    `${n} ${n === 1 ? 'episode' : 'episodes'}`,
    hand ? `rated ${hand} by you` : `rated ${ratings.join(', ')}`,
    specials ? `${specials} ${specials === 1 ? 'special' : 'specials'}` : '',
    marked ? `${marked} marked by you` : '',
  ]
    .filter(Boolean)
    .join(' · ');
}

// ---------- blank fields: warned of at the prompt ----------

/** The fields worth warning about when they'd be left blank (subjects and the rest are often rightly empty). */
const WARN_BLANK: ValueField[] = [
  'genres',
  'first_shown_on',
  'countries',
  'rating',
  'audience',
  'format',
  'wikipedia_link',
];

/** "⚠ Rating will be blank." for each such field left with no value after the changes. */
export function blankWarnings(state: ValuesState): string[] {
  return WARN_BLANK.filter((f) => !(f === 'format' && state.answer.title.kind === 'film'))
    .filter((f) => empty(current(state, f).value))
    .map((f) => `⚠ ${NAMES[f]} will be blank.`);
}

// ---------- copies ----------

/** Whether a copy can play: not marked wrong, not known to be unplayable. */
export const usable = (c: CopyRow): boolean => !c.wrong && c.playable !== false;

/** An episode's copies. */
export function copiesOf(state: ValuesState, season: number | null, episode: number | null): CopyRow[] {
  return state.answer.copies.filter((c) => c.season === season && c.episode === episode);
}

/** The copies that aren't on any of the title's episodes (all of a film's). */
export function looseCopies(state: ValuesState): CopyRow[] {
  const spots = new Set(state.answer.episodes.map((e) => `${e.season}x${e.number}`));
  return state.answer.copies.filter((c) => !spots.has(`${c.season}x${c.episode}`));
}

export function spotName(c: Pick<CopyRow, 'season' | 'episode'>): string {
  if (c.season === null && c.episode === null) return 'the title';
  return c.episode === null ? seriesName(c.season) : `${c.season ?? '?'}x${c.episode}`;
}

/** The prompt's lines for deleting a copy: what goes, that it can be put back, and a warning when it's the spot's
 * last copy that plays. */
export function deleteLines(state: ValuesState, copyId: number): { lines: string[]; warnings: string[] } {
  const c = state.answer.copies.find((x) => x.id === copyId);
  if (!c) return { lines: [], warnings: [] };
  const others = state.answer.copies.filter(
    (x) => x.id !== c.id && x.season === c.season && x.episode === c.episode && usable(x),
  );
  return {
    lines: [
      `Delete the copy of ${spotName(c)}: ${c.identifier} / ${c.file}?`,
      'It stops playing and is marked wrong; the record stays, so it can be put back.',
    ],
    warnings: others.length ? [] : [`⚠ ${spotName(c)} will have no copy to play.`],
  };
}
