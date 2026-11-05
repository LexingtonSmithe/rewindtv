// The catalogue's row filters, kept pure (no DOM, no storage) so they can be unit-tested.
import { type TitleSummary, type TitleType, nameKey } from '../lib/titles';

export type Filter = TitleType | 'all';

/** A catalogue entry: a title with the channels the chosen profile shows it on and its schedule keys. */
export interface Entry extends TitleSummary {
  /** The channels the chosen profile shows it on (none: not on this profile's schedule) */
  channels: number[];
  /** What the schedules call it, to find when it's next on */
  keys: string[];
  /** When it's next on (seconds since EPOCH), on whichever of its channels comes first */
  next?: number;
  nextChannel?: number;
}

/**
 * The title-level favourite key for an entry: its name, normalised the way the title page and the guides key a
 * title (lib/stars titleKeyOf), so a title favourited on any of the three surfaces matches on the others.
 */
export const favKeyOf = (e: Entry): string => nameKey(e.name);

/**
 * Whether an entry passes the current filters. `fav` answers whether the entry is a favourite of the current
 * preset — passed in so the predicate stays free of storage.
 */
export function passesFilters(
  e: Entry,
  f: { type: Filter; least: number; search: string; inPreset: boolean; favsOnly: boolean },
  fav: (key: string) => boolean,
): boolean {
  const q = f.search.trim().toLowerCase();
  return (
    (f.type === 'all' || e.type === f.type) &&
    e.completeness >= f.least &&
    (!q || e.name.toLowerCase().includes(q) || e.tags.some((t) => t.toLowerCase().includes(q))) &&
    (!f.inPreset || e.channels.length > 0) &&
    (!f.favsOnly || fav(favKeyOf(e)))
  );
}
