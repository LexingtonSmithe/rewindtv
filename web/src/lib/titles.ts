// The catalogue's titles: every show, film and tape wanted or found, written by tools/catalogue.py tag as
// catalogue.json (the list) and titles/<slug>.json (one title's page). Shared by the catalogue and title pages.

/** What kind of title: a show (series, serials, news), a film, an event (a one-off broadcast), or a segment (an
 * off-air tape, or a reel of ads and continuity) */
export type TitleType = 'show' | 'film' | 'event' | 'segment';
export const TYPE_NAMES: Record<TitleType, string> = { show: 'Show', film: 'Film', event: 'Event', segment: 'Segment' };

/** How a title is found in a profile's listings.json: shows, news and films by name, tapes and reels by id. */
export interface Join {
  names: string[];
  ids: string[];
}

/** One line of the catalogue. */
export interface TitleSummary {
  slug: string;
  name: string;
  type: TitleType;
  year: number | null;
  /** The first two genres, as "Comedy › Sitcom" */
  tags: string[];
  join: Join;
  /** How much of it there is to watch, 0–100: a show's listed episodes with a copy; a film or segment 100 or 0;
   * 0 with nothing to watch. */
  completeness: number;
  /** A guess: nothing to measure it against, so a point per copy to watch (100 from 100 copies up) */
  estimated: boolean;
  /** Whether there's anything to watch (a copy not known to be broken) */
  playable: boolean;
  /** Whether TVmaze lists its episodes */
  listed: boolean;
  /** How many copies have been found, and how many of those couldn't be put to an episode */
  copies: number;
  unplaced: number;
}

export interface Episode {
  season: number;
  number: number;
  title: string | null;
  aired: string | null;
  seasonal: string[];
  available: boolean;
  /** Where to watch it (its archive.org page), when there's a copy */
  watch: string | null;
}

/** A series ("Series 3"), a year of a soap ("1994"), or the specials */
export interface EpisodeGroup {
  label: string;
  available: number;
  total: number;
  episodes: Episode[];
}

/** Everything about one title, for its page. */
export interface Title {
  slug: string;
  name: string;
  type: TitleType;
  year: number | null;
  years: [number, number] | null;
  genres: string[];
  subjects: string[];
  /** "12", or "18*" when it was worked out rather than given */
  rating: string;
  rating_estimated: boolean;
  estimate_note: string;
  first_shown_on: string | null;
  countries: string[];
  format: string | null;
  audience: string | null;
  animated: boolean;
  language: string | null;
  wanted_by: string[];
  summary: string | null;
  summary_source: string | null;
  summary_link: string | null;
  links: { name: string; url: string }[];
  join: Join;
  listed: number | null;
  available: number | null;
  completeness: number;
  completeness_estimated: boolean;
  groups?: EpisodeGroup[];
  /** Copies found that couldn't be put to an episode */
  unplaced?: number;
  /** A film's or tape's copies */
  copies?: { link: string; playable: boolean | null; checked: string | null }[];
}

/** Where the catalogue's files are: the site's own folder, the same whichever profile is chosen. */
export const titlesUrl = (file: string) => file;

/**
 * A name as the tools compare names (listings_tv.name_key): accents and apostrophes dropped, "&" as "and", and
 * anything else that isn't a letter or digit a space.
 */
export function nameKey(name: string): string {
  return name
    .normalize('NFKD')
    .replace(/[\u0300-\u036f]/g, '')
    .replace(/['’‘`]/g, '')
    .toLowerCase()
    .replace(/&/g, 'and')
    .replace(/[^a-z0-9]+/g, ' ')
    .trim();
}

/** The mark on a guess, as on a guessed rating ("18*"): tools/rewind/tags.ESTIMATE_MARK */
export const ESTIMATE_MARK = '*';

/** "35%", or "25%*" for a guess. */
export function completenessText(t: Pick<TitleSummary, 'completeness' | 'estimated'>): string {
  return `${t.completeness}%${t.estimated ? ESTIMATE_MARK : ''}`;
}

/** Why it's a guess, for its tooltip; nothing to add otherwise. */
export function completenessWhy(t: Pick<TitleSummary, 'estimated' | 'listed'>): string {
  if (!t.estimated) return '';
  return t.listed
    ? 'A guess: its copies couldn’t be matched to episodes, so it counts a point per copy, all of it from 100'
    : 'A guess: there’s no episode list to measure against, so it counts a point per copy, all of it from 100';
}
