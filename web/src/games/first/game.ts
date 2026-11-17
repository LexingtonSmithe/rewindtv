// "Which came first?" (P502, teletext-games R10, design 9): two titles side by side, pick the one that began (or was
// released) first; a right pick keeps the earlier one against a new challenger, a wrong one ends the run. Plain data
// moved on by pure functions; the draws take a `random` so tests can fix them.

/** A title as `quiz` writes it to first_pool.json. */
export interface Entry {
  name: string;
  kind: 'show' | 'film';
  year: number;
  first_shown_on?: string | null;
  link?: string;
}

/** Titles drawn lately, not drawn again until this many others have been (R10.4). */
export const RECENT = 50;

export type Side = 0 | 1;

export interface Round {
  pair: [Entry, Entry];
  run: number;
  /** The side picked, while both years are shown; null while choosing. */
  picked: Side | null;
  over: boolean;
  /** Names drawn lately (newest last). */
  recent: string[];
}

const keyOf = (e: Entry): string => `${e.kind}:${e.name}:${e.year}`;

/** A title from `pool` of another year than every one in `not`, not drawn lately, or null. */
export function draw(
  pool: readonly Entry[],
  not: readonly Entry[],
  recent: readonly string[],
  random: () => number,
): Entry | null {
  const years = new Set(not.map((e) => e.year));
  const skip = new Set([...recent, ...not.map(keyOf)]);
  let choices = pool.filter((e) => !years.has(e.year) && !skip.has(keyOf(e)));
  if (!choices.length) choices = pool.filter((e) => !years.has(e.year) && !not.some((n) => keyOf(n) === keyOf(e)));
  if (!choices.length) return null;
  return choices[Math.floor(random() * choices.length)] ?? null;
}

const remember = (recent: readonly string[], ...es: Entry[]): string[] =>
  [...recent.filter((k) => !es.some((e) => keyOf(e) === k)), ...es.map(keyOf)].slice(-RECENT);

/** A new game: two titles of different years, or null if the pool can't make a pair. */
export function newRound(
  pool: readonly Entry[],
  random: () => number = Math.random,
  recent: string[] = [],
): Round | null {
  const a = draw(pool, [], recent, random);
  const b = a && draw(pool, [a], recent, random);
  if (!a || !b) return null;
  return { pair: [a, b], run: 0, picked: null, over: false, recent: remember(recent, a, b) };
}

/** The side that came first. */
export const earlier = (r: Round): Side => (r.pair[0].year < r.pair[1].year ? 0 : 1);

/** Pick a side: right adds to the run, wrong ends the game. Ignored once picked. */
export function pick(r: Round, side: Side): Round {
  if (r.over || r.picked !== null) return r;
  const right = side === earlier(r);
  return { ...r, picked: side, run: r.run + (right ? 1 : 0), over: !right };
}

export const pickedRight = (r: Round): boolean => r.picked !== null && r.picked === earlier(r);

/** After a right pick: the earlier title stays where it was, a new challenger takes the other side. Over when the pool
 * has no title of another year left. */
export function next(r: Round, pool: readonly Entry[], random: () => number = Math.random): Round {
  if (r.over || r.picked === null) return r;
  const keep = r.pair[earlier(r)];
  const challenger = draw(pool, [keep], r.recent, random);
  if (!challenger) return { ...r, over: true };
  const pair: [Entry, Entry] = earlier(r) === 0 ? [keep, challenger] : [challenger, keep];
  return { ...r, pair, picked: null, recent: remember(r.recent, challenger) };
}

/** "BBC Two · TV show" or "Film". */
export function what(e: Entry): string {
  if (e.kind === 'film') return 'Film';
  return e.first_shown_on ? `${e.first_shown_on} · TV show` : 'TV show';
}
