// Fetching what `vhs-schedule` writes to public/vhs/ (rewind-video design 6), for the shop and the VCR.
import type { Preroll, VhsFilm, Week } from './tape';

async function getJson<T>(file: string): Promise<T | null> {
  try {
    const r = await fetch(`vhs/${file}`, { cache: 'no-cache' });
    return r.ok ? ((await r.json()) as T) : null;
  } catch {
    return null;
  }
}

export async function loadWeeks(): Promise<Week[] | null> {
  return (await getJson<{ weeks: Week[] }>('shelves.json'))?.weeks ?? null;
}

/** Every film on a week written, by key. */
export async function loadFilms(): Promise<Map<string, VhsFilm> | null> {
  const films = (await getJson<{ films: VhsFilm[] }>('films.json'))?.films;
  return films ? new Map(films.map((f) => [f.key, f])) : null;
}

let preroll: Promise<Preroll | null> | null = null;
/** The pre-roll pool, fetched once. */
export function loadPreroll(): Promise<Preroll | null> {
  preroll ??= getJson<Preroll>('preroll.json');
  return preroll;
}
