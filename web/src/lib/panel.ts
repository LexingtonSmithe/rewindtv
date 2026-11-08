// What P301 ("what's on now") shows for one programme, and the rules for filling it in. Spike for the
// enrichment-display spec: `PanelInfo` is what the rebuilt scheduler must write for each programme on air, and
// `panelView` is the one place the fallbacks live. Each field names the catalogue column it comes from.

export interface PanelInfo {
  /** titles.kind: a film is labelled as one, and its summary is its own, not "about the show"; an event is shown like a show. */
  kind?: 'show' | 'film' | 'event' | 'segment';
  /** titles.name */
  show: string;
  /** episodes.season_number, episodes.episode_number: absent for a film or a tape. */
  season?: number;
  episode?: number;
  /** episodes.title */
  episodeTitle?: string;
  /** episodes.summary */
  episodeSummary?: string;
  /** titles.summary: the show's (or film's) own description, used when the episode has none. */
  showSummary?: string;
  /** episodes.aired, "YYYY-MM-DD". */
  aired?: string;
  /** titles.year: the fallback for `aired`. */
  year?: number;
  /** titles.rating, the show's. */
  rating?: string;
  /** Whether the show's rating was guessed (titles.rating_source == "guess"): shown with a trailing "*". */
  ratingEstimated?: boolean;
  /** Every tag of the show (title_genres). */
  tags?: string[];
  /** titles.wikipedia_link */
  wikipediaLink?: string;
  /** The copy playing: archive_items.identifier and archive_items.description. */
  archive: { id: string; description?: string };
}

/** What the panel draws; every empty field is left out. */
export interface PanelView {
  show: string;
  isFilm: boolean;
  /** "S02 E05" */
  number: string;
  episodeTitle: string;
  description: string;
  /** "14-03-1996", or just "1996" when only the year is known. */
  aired: string;
  /** The rating, with a trailing "*" when it was guessed (e.g. "PG*"); empty when there is none. */
  rating: string;
  /** The disclaimer shown when the rating carries a "*", else empty. */
  estimateNote: string;
  tags: string[];
  /** The archive.org page of the copy playing. */
  tapeLink: string;
  showLink: string;
}

/** Shown beside an estimated (guessed) rating, which carries a trailing "*". */
export const ESTIMATE_NOTE = '* rating estimated, not an official certificate';

const pad = (n: number) => String(n).padStart(2, '0');

/** "1996-03-14" -> "14-03-1996" (day first, never month first). Anything that isn't a full date gives "". */
export function fmtAired(iso: string | undefined): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso ?? '');
  return m ? `${m[3]}-${m[2]}-${m[1]}` : '';
}

/** "S02 E05", "S02", "E05" or "" for whichever of season and episode there is. */
export function fmtNumber(season?: number, episode?: number): string {
  return [season == null ? '' : `S${pad(season)}`, episode == null ? '' : `E${pad(episode)}`].filter(Boolean).join(' ');
}

export function panelView(i: PanelInfo): PanelView {
  const episode = i.episodeSummary?.trim() ?? '';
  const show = i.showSummary?.trim() ?? '';
  // A guessed rating carries a trailing "*" and brings the disclaimer up; a confirmed rating shows plain.
  const estimated = Boolean(i.rating && i.ratingEstimated);
  return {
    show: i.show,
    isFilm: i.kind === 'film',
    number: fmtNumber(i.season, i.episode),
    episodeTitle: i.episodeTitle ?? '',
    description: episode || show,
    // A film shows just its year, with no label.
    aired: i.kind === 'film' ? (i.year ? String(i.year) : '') : fmtAired(i.aired) || (i.year ? String(i.year) : ''),
    rating: i.rating ? (estimated ? `${i.rating}*` : i.rating) : '',
    estimateNote: estimated ? ESTIMATE_NOTE : '',
    tags: i.tags ?? [],
    tapeLink: `https://archive.org/details/${i.archive.id}`,
    showLink: i.wikipediaLink ?? '',
  };
}
