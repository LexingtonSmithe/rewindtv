import { describe, expect, it } from 'vitest';
import {
  applyWorkedOut,
  choicesFrom,
  emptyForm,
  listOverrides,
  overrideMessages,
  putAllBack,
  putBack,
  setValue,
  toJson,
  type FormState,
} from './form';
import type { Lookups, PreviewLabels } from './types';

const WORKED: Partial<PreviewLabels> = {
  genres: ['Comedy'],
  countries: ['GB'],
  rating: 'PG',
  audience: 'adult',
  first_shown_on: 'Other',
  format: 'one-off',
  animated: false,
  year: 2002,
};

function listedSpecial(): FormState {
  const s = { ...emptyForm('film'), link: '0708-1_202607', listing: { source: 'tmdb-movie' as const, id: 24491 } };
  return applyWorkedOut(s, WORKED, 'film');
}

describe('worked-out values and overrides', () => {
  it('fills every field from what the listing worked out, nothing overridden', () => {
    const s = listedSpecial();
    expect(s.values.rating).toBe('PG');
    expect(s.kind).toBe('film');
    expect(s.overridden.size).toBe(0);
  });

  it('marks a changed field overridden, and the same value again clears it', () => {
    let s = setValue(listedSpecial(), 'rating', '15');
    expect([...s.overridden]).toEqual(['rating']);
    s = setValue(s, 'rating', 'PG');
    expect(s.overridden.size).toBe(0);
  });

  it('compares lists whatever their order', () => {
    const s = setValue(applyWorkedOut(listedSpecial(), { ...WORKED, genres: ['Comedy', 'Stand-up'] }), 'genres', [
      'Stand-up',
      'Comedy',
    ]);
    expect(s.overridden.has('genres')).toBe(false);
  });

  it('puts one field back', () => {
    const s = putBack(setValue(setValue(listedSpecial(), 'rating', '15'), 'kind', 'event'), 'rating');
    expect(s.values.rating).toBe('PG');
    expect([...s.overridden]).toEqual(['kind']);
  });

  it('puts every overridden field back (the prompt says N)', () => {
    let s = listedSpecial();
    s = setValue(s, 'kind', 'event');
    s = setValue(s, 'rating', '15');
    s = setValue(s, 'first_shown_on', 'Channel 4');
    s = setValue(s, 'genres', ['Stand-up']);
    s = putAllBack(s);
    expect(s.overridden.size).toBe(0);
    expect([s.kind, s.values.rating, s.values.first_shown_on, s.values.genres]).toEqual([
      'film',
      'PG',
      'Other',
      ['Comedy'],
    ]);
  });

  it('keeps the owner’s overrides when a new preview arrives', () => {
    const s = applyWorkedOut(setValue(listedSpecial(), 'rating', '15'), { ...WORKED, rating: '12' }, 'film');
    expect(s.values.rating).toBe('15');
    expect(s.workedOut.rating).toBe('12');
    expect(s.overridden.has('rating')).toBe(true);
  });

  it('a field nothing worked out is never an override (an unlisted event)', () => {
    const s = setValue(emptyForm('event'), 'rating', '15');
    expect(s.overridden.size).toBe(0);
  });
});

describe('the prompt and the request', () => {
  it('lists every override as the prompt says it', () => {
    let s = setValue(listedSpecial(), 'kind', 'event');
    s = setValue(s, 'rating', '15');
    expect(listOverrides(s).map((o) => o.field)).toEqual(['kind', 'rating']);
    expect(overrideMessages(s)).toEqual([
      'Kind has been overridden: event, worked out as film.',
      'Rating has been overridden: 15, worked out as PG.',
    ]);
  });

  it('sends a listed title only the labels the owner overrode, with the overrides', () => {
    const json = toJson(setValue(setValue(listedSpecial(), 'kind', 'event'), 'first_shown_on', 'Channel 4'));
    expect(json.kind).toBe('event');
    expect(json.labels).toEqual({ first_shown_on: 'Channel 4' });
    expect(json.overrides).toEqual({
      kind: { worked_out: 'film', owner: 'event' },
      first_shown_on: { worked_out: 'Other', owner: 'Channel 4' },
    });
  });

  it('sends an unlisted event every label it has, and no overrides', () => {
    let s = { ...emptyForm('event'), link: 'holyfield-lewis-i', title: 'Holyfield v Lewis' };
    s = setValue(setValue(setValue(s, 'genres', ['Boxing']), 'countries', ['GB']), 'rating', '');
    s = { ...s, spot: { who: 'Holyfield v Lewis I', date: '1999-03-13' } };
    const json = toJson(s);
    expect(json.labels).toEqual({ genres: ['Boxing'], countries: ['GB'] });
    expect(json.overrides).toEqual({});
    expect(json.listing).toBeNull();
  });
});

describe('choice lists', () => {
  const lookups: Lookups = {
    kinds: ['show', 'film', 'event'],
    genres: [
      { name: 'Comedy', subs: ['Sitcom', 'Stand-up'] },
      { name: 'Sport', subs: ['Football'] },
    ],
    first_shown_on_channels: ['BBC One', 'ITV', 'Other'],
    countries: ['GB', 'US'],
    ratings: ['U', 'PG', '12', '15', '18'],
    audiences: ['family', 'adult'],
    formats: ['series', 'one-off'],
    seasonal_kinds: ['Christmas'],
  };

  it('are built from the lookups answer', () => {
    const c = choicesFrom(lookups);
    expect(c.kinds).toEqual([
      { value: 'show', label: 'TV show' },
      { value: 'film', label: 'Film' },
      { value: 'event', label: 'Event' },
    ]);
    expect(c.genres[0]).toEqual({
      label: 'Comedy',
      choices: [
        { value: 'Comedy', label: 'Comedy' },
        { value: 'Sitcom', label: 'Comedy › Sitcom' },
        { value: 'Stand-up', label: 'Comedy › Stand-up' },
      ],
    });
    expect(c.firstShownOn.map((x) => x.value)).toEqual(['BBC One', 'ITV', 'Other']);
    expect(c.ratings).toHaveLength(5);
  });

  it('take a value a migration adds with no change to the page', () => {
    expect(choicesFrom({ ...lookups, countries: ['GB', 'US', 'FR'] }).countries.map((x) => x.value)).toContain('FR');
  });
});
