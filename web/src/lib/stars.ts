/**
 * Favourites: persistent, per-preset favourites of a title (a show/film) or one of its episodes. The star symbol is
 * the toggle; a favourite is keyed by title (and, for an episode favourite, by an episode discriminator), never by
 * an airing's channel:start. They live in localStorage under `favourites:<presetId>`, siloed per preset, surviving
 * refreshes and profile switches. When a preset's loop is rebuilt the scheduler's build stamp changes and that
 * preset's favourites are wiped (R6).
 */

import type { Chapter } from './schedule';
import { nameKey } from './titles';

/** A favourite: a show (key only, matches every episode) or an episode (key + ep). */
export interface Fav {
  key: string;
  ep?: string;
}

/** What a star button acts on: a title (show-level) or a title's episode, in a given preset. */
export interface FavTarget {
  presetId: string;
  key: string;
  /** An episode discriminator; absent for a show/title-level favourite. */
  ep?: string;
  /** For the button's label. */
  label: string;
  /** Visible but not clickable (a catalogue title this preset doesn't carry). */
  disabled?: boolean;
  /**
   * How to toggle, when it isn't the plain title/episode toggle: the show-level toggle ticks all its episodes too
   * (setShowFav). Given, it is called instead of the default and must return the new favourited state.
   */
  onToggle?: () => boolean;
}

interface Store {
  stamp: string | null;
  items: Fav[];
}

const storeKey = (presetId: string) => `favourites:${presetId}`;

function read(presetId: string): Store {
  try {
    const raw = localStorage.getItem(storeKey(presetId));
    if (!raw) return { stamp: null, items: [] };
    const parsed = JSON.parse(raw) as Partial<Store>;
    return { stamp: parsed.stamp ?? null, items: Array.isArray(parsed.items) ? parsed.items : [] };
  } catch {
    return { stamp: null, items: [] };
  }
}

function write(presetId: string, store: Store): void {
  try {
    localStorage.setItem(storeKey(presetId), JSON.stringify(store));
  } catch {
    /* storage can be unavailable (private windows): favourites just aren't kept */
  }
  notify();
}

/** Normalise an episode label to a stable discriminator; an empty or missing label is a show-level favourite. */
export function epKey(label: string | undefined | null): string | undefined {
  const k = (label ?? '').trim().toLowerCase();
  return k || undefined;
}

/** An episode's key by the catalogue's numbers, the same on every page: "3x3" (season 0 for a special). */
export function episodeNumberKey(season: number | null | undefined, episode: number): string {
  return `${season ?? 0}x${episode}`;
}

/**
 * The episode key for a guide airing: by the catalogue's season and episode numbers (stamped on its chapter's
 * info), so it matches a star made on the title page; an airing without them goes by its episode label.
 */
export function chapterEpKey(c: Chapter): string | undefined {
  const n = c.info?.episode;
  return n === undefined ? epKey(c.episode) : episodeNumberKey(c.info?.season, n);
}

/**
 * The title key for a guide airing: its name as the catalogue keys titles. A film airing's title carries the year
 * it's shown with ("Zulu (1964)") while the catalogue and title page key the film by its bare name ("Zulu"), so a
 * trailing "(year)" is dropped to keep the three surfaces keying the same favourite.
 */
export function titleKeyOf(b: { title: string }): string {
  return nameKey(b.title.replace(/\s*\([12]\d{3}\)\s*$/, ''));
}

/** The current favourites of a preset. */
export function favsFor(presetId: string): Fav[] {
  return read(presetId).items;
}

/**
 * Whether a title (or a specific episode of it) is favourited in a preset. A show favourite (no ep) matches any
 * episode of that title; an episode favourite matches only its own ep. Asking about a show (no ep) is true only
 * when the whole show is favourited.
 */
export function isFav(presetId: string, key: string, ep?: string): boolean {
  const items = read(presetId).items;
  if (ep === undefined) return items.some((f) => f.key === key && f.ep === undefined);
  return items.some((f) => f.key === key && (f.ep === undefined || f.ep === ep));
}

/** Toggle a show (title-level) favourite; returns its new state. Does not touch any episode favourites. */
export function toggleTitleFav(presetId: string, key: string): boolean {
  const store = read(presetId);
  const on = !store.items.some((f) => f.key === key && f.ep === undefined);
  const items = on ? [...store.items, { key }] : store.items.filter((f) => !(f.key === key && f.ep === undefined));
  write(presetId, { ...store, items });
  return on;
}

/** Toggle one episode favourite; returns its new state. */
export function toggleEpisodeFav(presetId: string, key: string, ep: string): boolean {
  const store = read(presetId);
  const on = !store.items.some((f) => f.key === key && f.ep === ep);
  const items = on ? [...store.items, { key, ep }] : store.items.filter((f) => !(f.key === key && f.ep === ep));
  write(presetId, { ...store, items });
  return on;
}

/**
 * Favourite or unfavourite a whole show. Favouriting ticks the show and all its listed episodes; unticking clears
 * the show favourite and every episode favourite of that title.
 */
export function setShowFav(presetId: string, key: string, on: boolean, episodeEps: string[] = []): void {
  const store = read(presetId);
  const others = store.items.filter((f) => f.key !== key);
  const items = on ? [...others, { key }, ...episodeEps.map((ep) => ({ key, ep }))] : others;
  write(presetId, { ...store, items });
}

/** Forget a preset's favourites (its loop was rebuilt). */
export function wipeFavs(presetId: string): void {
  write(presetId, { stamp: read(presetId).stamp, items: [] });
}

/** The build stamp the preset's favourites were made under, or null. */
export function storedStamp(presetId: string): string | null {
  return read(presetId).stamp;
}

/** Record the build stamp the current favourites belong to. */
export function setStamp(presetId: string, stamp: string | null): void {
  write(presetId, { ...read(presetId), stamp });
}

/**
 * Reconcile the stored favourites against the schedule's current build stamp (R6.2): on a mismatch the loop was
 * rebuilt, so the favourites key onto airings that no longer hold — wipe them. When the stamps match (or there is
 * nothing to compare because the file carries no stamp and none was stored) the favourites are kept and the stamp
 * noted. Returns true when it wiped.
 */
export function reconcileStamp(presetId: string, currentStamp: string | null): boolean {
  const store = read(presetId);
  if (currentStamp === null) return false; // the schedule carries no stamp: nothing to compare against
  if (store.stamp === currentStamp) return false;
  if (store.stamp === null && store.items.length === 0) {
    // Fresh: no favourites made yet, just adopt the current stamp.
    write(presetId, { stamp: currentStamp, items: [] });
    return false;
  }
  if (store.stamp === null) {
    // Favourites made before stamps existed (or before this preset was reconciled): adopt the stamp, keep them.
    write(presetId, { stamp: currentStamp, items: store.items });
    return false;
  }
  write(presetId, { stamp: currentStamp, items: [] });
  return true;
}

/**
 * Fetch the current preset's build stamp and reconcile stored favourites against it, once per page. `fetchStamp`
 * reads the stamp (the `built` field of the preset's stats.json); any failure leaves favourites untouched.
 */
export async function ensureFreshFavs(presetId: string, fetchStamp: () => Promise<string | null>): Promise<void> {
  try {
    const stamp = await fetchStamp();
    reconcileStamp(presetId, stamp);
  } catch {
    /* can't read the stamp: leave the favourites as they are */
  }
}

/** Called after any favourite changes, so every guide/list on the page can redraw. */
const listeners: (() => void)[] = [];
export function onFavChange(fn: () => void): void {
  listeners.push(fn);
}
function notify(): void {
  listeners.forEach((fn) => fn());
}
