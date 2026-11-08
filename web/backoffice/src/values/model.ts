// The Title values page's model (title-values R4.2, R4.3): a held title's labels, what the rules alone worked out,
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
] as const;
export type LabelField = (typeof LABEL_FIELDS)[number];
/** Every field the owner can hold a value for (`store.title_values.FIELDS`): `genres+` and `genres-` come only from
 * titles.json's move, so the page shows them to clear, never to set. */
export const FIELDS = [...LABEL_FIELDS, 'genres+', 'genres-', 'seasons', 'special'] as const;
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

export interface TitleAnswer {
  title: { key: string; kind: string; name: string; year: number | null; copies: number };
  labels: PreviewLabels;
  /** The title tagged by the rules alone (null for a segment with no tape). */
  worked_out: PreviewLabels | null;
  values: Partial<Record<ValueField, OwnerValue>>;
  episodes: RatedEpisode[];
}

/** What POST /api/title-values answers: the title tagged again. */
export type SavedAnswer = Pick<TitleAnswer, 'labels' | 'values' | 'episodes'>;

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
  return fromAnswer({ ...state.answer, ...saved });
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
  if (empty(value)) {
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
        worked ? `${name}: cleared, back to ${shown(workedOut(state, field))} as worked out.` : `${name}: cleared.`,
      );
    const note = state.notes[field];
    if (note !== undefined) lines.push(note ? `${name} note: “${note}”.` : `${name} note: taken away.`);
  }
  return lines;
}
