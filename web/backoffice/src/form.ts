// The page's form state (back-office design 4, R3.5a): what the owner has set, what the listing worked out, and which
// fields the owner overrode. Pure: every function returns a new state, so the steps and the tests share one model.
import type { FormJson, Kind, Listing, Lookups, Override, PreviewLabels, Spot } from './types';

/** The fields that can be worked out from a listing and so overridden: the kind and the labels. */
export const OVERRIDABLE = [
  'kind',
  'year',
  'genres',
  'first_shown_on',
  'countries',
  'rating',
  'audience',
  'format',
  'animated',
] as const;
export type Field = (typeof OVERRIDABLE)[number];

const NAMES: Record<Field, string> = {
  kind: 'Kind',
  year: 'Year',
  genres: 'Genres',
  first_shown_on: 'First shown on',
  countries: 'Countries',
  rating: 'Rating',
  audience: 'Audience',
  format: 'Format',
  animated: 'Animated',
};

export interface FormState {
  link: string;
  file: string | null;
  kind: Kind | '';
  listing: Listing | null;
  title: string;
  spot: Spot;
  wikipedia: string;
  /** The values as they'll be sent: the kind is above, the rest here by field. */
  values: Partial<Record<Exclude<Field, 'kind'>, unknown>>;
  /** What the listing worked out (from /api/preview), by field. Empty for an unlisted event. */
  workedOut: Partial<Record<Field, unknown>>;
  overridden: ReadonlySet<Field>;
}

export function emptyForm(kind: Kind | '' = ''): FormState {
  return {
    link: '',
    file: null,
    kind,
    listing: null,
    title: '',
    spot: {},
    wikipedia: '',
    values: {},
    workedOut: {},
    overridden: new Set(),
  };
}

/** The defaults an unlisted event starts with (R3.6): the guesses the owner can change. */
export const UNLISTED_EVENT_DEFAULTS = { countries: ['GB'], rating: 'U', audience: 'family' } as const;

function same(a: unknown, b: unknown): boolean {
  const norm = (v: unknown): string =>
    JSON.stringify(Array.isArray(v) ? [...(v as unknown[])].map(String).sort() : (v ?? null));
  return norm(a) === norm(b);
}

export function valueOf(state: FormState, field: Field): unknown {
  return field === 'kind' ? state.kind : state.values[field];
}

/** Set a field. Where a value was worked out, a different one marks the field overridden; the same one clears it. */
export function setValue(state: FormState, field: Field, value: unknown): FormState {
  const next: FormState =
    field === 'kind'
      ? { ...state, kind: value as Kind | '' }
      : { ...state, values: { ...state.values, [field]: value } };
  const overridden = new Set(state.overridden);
  if (field in state.workedOut && !same(state.workedOut[field], value)) overridden.add(field);
  else overridden.delete(field);
  return { ...next, overridden };
}

/** Take what the listing worked out (a preview's `worked_out`, and the kind asked for): fields the owner hasn't
 * overridden take it; overridden ones keep the owner's value. */
export function applyWorkedOut(state: FormState, worked: Partial<PreviewLabels>, kind?: Kind): FormState {
  const workedOut: Partial<Record<Field, unknown>> = {};
  for (const field of OVERRIDABLE) {
    if (field === 'kind') {
      if (kind) workedOut.kind = kind;
    } else if (field in worked) {
      workedOut[field] = (worked as Record<string, unknown>)[field];
    }
  }
  let next: FormState = { ...state, workedOut };
  for (const field of Object.keys(workedOut) as Field[]) {
    if (!state.overridden.has(field)) next = setValue(next, field, workedOut[field]);
  }
  return next;
}

/** The kind a listing implies (a TMDB film is a film, a TV listing a show), kept as the kind's worked-out value
 * without changing what the owner chose: an event on a film listing is then an override (R3.5a, R3.5b). */
export function impliedKind(listing: Listing): Kind {
  return listing.source === 'tmdb-movie' ? 'film' : 'show';
}

export function withListingKind(state: FormState, implied: Kind | null): FormState {
  const workedOut = { ...state.workedOut };
  const overridden = new Set(state.overridden);
  if (implied === null) {
    delete workedOut.kind;
    overridden.delete('kind');
  } else {
    workedOut.kind = implied;
    if (state.kind !== implied) overridden.add('kind');
    else overridden.delete('kind');
  }
  return { ...state, workedOut, overridden };
}

/** Put one overridden field back to what was worked out. */
export function putBack(state: FormState, field: Field): FormState {
  if (!(field in state.workedOut)) return state;
  return setValue(state, field, state.workedOut[field]);
}

/** Put every overridden field back (the prompt's N, R3.5a). */
export function putAllBack(state: FormState): FormState {
  let next = state;
  for (const field of state.overridden) next = putBack(next, field);
  return next;
}

export interface OverrideRow {
  field: Field;
  name: string;
  workedOut: unknown;
  owner: unknown;
}

/** The overridden fields, in the form's order. */
export function listOverrides(state: FormState): OverrideRow[] {
  return OVERRIDABLE.filter((f) => state.overridden.has(f)).map((field) => ({
    field,
    name: NAMES[field],
    workedOut: state.workedOut[field],
    owner: valueOf(state, field),
  }));
}

export function shown(value: unknown): string {
  if (Array.isArray(value)) return value.length ? value.join(', ') : 'none';
  if (value === true) return 'yes';
  if (value === false) return 'no';
  return value === null || value === undefined || value === '' ? 'none' : String(value);
}

/** The prompt's lines: "Rating has been overridden: 15, worked out as PG." */
export function overrideMessages(state: FormState): string[] {
  return listOverrides(state).map(
    (o) => `${o.name} has been overridden: ${shown(o.owner)}, worked out as ${shown(o.workedOut)}.`,
  );
}

/** The form as the server takes it. A listed title sends only the labels the owner overrode (the rest are the
 * listing's, worked out again on the server); an unlisted event sends every label it has. */
export function toJson(state: FormState): FormJson {
  const listed = state.listing !== null;
  const labels: Record<string, unknown> = {};
  for (const [field, value] of Object.entries(state.values)) {
    if (value === undefined || value === null || value === '' || (Array.isArray(value) && value.length === 0)) continue;
    if (!listed || state.overridden.has(field as Field)) labels[field] = value;
  }
  const overrides: Record<string, Override> = {};
  for (const o of listOverrides(state)) overrides[o.field] = { worked_out: o.workedOut, owner: o.owner };
  return {
    link: state.link,
    file: state.file,
    kind: state.kind,
    listing: state.listing,
    title: state.title || null,
    spot: Object.keys(state.spot).length ? state.spot : null,
    labels,
    overrides,
    wikipedia: state.wikipedia || null,
  };
}

// ---------- choice lists (R2.1) ----------

export interface Choice {
  value: string;
  label: string;
}
export interface ChoiceGroup {
  label: string;
  choices: Choice[];
}
export interface Choices {
  kinds: Choice[];
  genres: ChoiceGroup[];
  firstShownOn: Choice[];
  countries: Choice[];
  ratings: Choice[];
  audiences: Choice[];
  formats: Choice[];
}

const KIND_NAMES: Record<string, string> = { show: 'TV show', film: 'Film', event: 'Event' };

const plain = (values: string[]): Choice[] => values.map((v) => ({ value: v, label: v }));

/** The choice lists from a /api/lookups answer: nothing typed into the page, so a value a migration adds appears. */
export function choicesFrom(lookups: Lookups): Choices {
  return {
    kinds: lookups.kinds.map((k) => ({ value: k, label: KIND_NAMES[k] ?? k })),
    genres: lookups.genres.map((g) => ({
      label: g.name,
      choices: [{ value: g.name, label: g.name }, ...g.subs.map((s) => ({ value: s, label: `${g.name} › ${s}` }))],
    })),
    firstShownOn: plain(lookups.first_shown_on_channels),
    countries: plain(lookups.countries),
    ratings: plain(lookups.ratings),
    audiences: plain(lookups.audiences),
    formats: plain(lookups.formats),
  };
}
