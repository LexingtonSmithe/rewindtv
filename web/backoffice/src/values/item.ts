// A whole archive.org item on a held show or film (item-links R2, R3): the server's preview of where each video goes,
// and the owner's choices over it (move, skip, use this instead). Pure, so the page and the tests share it.
import type { CopyRow } from './model';

export type ItemAction = 'add' | 'replace' | 'kept' | 'held' | 'unplaced';

/** One video as GET /api/item-preview places it. */
export interface PreviewRow {
  file: string;
  length: number | null;
  season: number | null;
  episode: number | null;
  episode_title: string | null;
  how: string;
  action: ItemAction;
  why: string | null;
  /** The weaker copy it would displace (action replace). */
  replaces: number | null;
  /** The copy already there (action kept). */
  holder: number | null;
}

export interface ItemPreview {
  identifier: string;
  title_key: string;
  rows: PreviewRow[];
  episodes: { season: number | null; episode: number | null; title: string | null }[];
}

/** A row as the owner has it: where it goes, whether it's saved, and the copy it's to stand in for. */
export interface ItemChoice {
  row: PreviewRow;
  season: number | null;
  episode: number | null;
  how: string;
  skip: boolean;
  /** "Use this instead": the copy already there, marked wrong once this one is saved. */
  instead: number | null;
}

/** The row sent to POST /api/item-save. */
export interface SaveRow {
  file: string;
  season: number | null;
  episode: number | null;
  how: string;
  replaces: number | null;
  instead: number | null;
}

export interface ItemResult {
  saved: { file: string; season: number | null; episode: number | null; copy_id: number }[];
  left_out: { file: string; why: string }[];
  marked_wrong: number[];
  copies: CopyRow[];
}

/** Saved by default: what would be added or would displace a weaker copy. Kept, held and unplaced rows are skipped
 * until the owner says otherwise (R2.2, R2.3). */
export function choicesFrom(preview: ItemPreview): ItemChoice[] {
  return preview.rows.map((row) => ({
    row,
    season: row.season,
    episode: row.episode,
    how: row.how,
    skip: !(row.action === 'add' || row.action === 'replace'),
    instead: null,
  }));
}

const spot = (c: { season: number | null; episode: number | null }): string => `${c.season}x${c.episode}`;

export function spotLabel(c: { season: number | null; episode: number | null }): string {
  if (c.season === null && c.episode === null) return 'the film';
  return c.episode === null ? `series ${c.season}` : spot(c);
}

/** Put a row on another episode: placed by the owner (`hand-link`), saved, standing in for nothing. */
export function move(choices: ItemChoice[], file: string, season: number, episode: number): ItemChoice[] {
  return choices.map((c) =>
    c.row.file === file ? { ...c, season, episode, how: 'hand-link', skip: false, instead: null } : c,
  );
}

export function setSkip(choices: ItemChoice[], file: string, skip: boolean): ItemChoice[] {
  return choices.map((c) => (c.row.file === file ? { ...c, skip, instead: skip ? null : c.instead } : c));
}

/** A kept row saved in place of the copy already there (R2.3). */
export function useInstead(choices: ItemChoice[], file: string): ItemChoice[] {
  return choices.map((c) => (c.row.file === file ? { ...c, skip: false, instead: c.row.holder } : c));
}

/** Whether a row can be saved where it is: a show's needs an episode. */
export function placed(c: ItemChoice, kind: string): boolean {
  return kind !== 'show' || (c.season !== null && c.episode !== null);
}

/** The episodes two or more chosen rows are going to (R2.4): only one can be saved there. */
export function clashes(choices: ItemChoice[]): Set<string> {
  const count = new Map<string, number>();
  for (const c of choices) if (!c.skip && c.episode !== null) count.set(spot(c), (count.get(spot(c)) ?? 0) + 1);
  return new Set([...count].filter(([, n]) => n > 1).map(([s]) => s));
}

export const chosen = (choices: ItemChoice[]): ItemChoice[] => choices.filter((c) => !c.skip);

/** Why Save is held back, or null when it can go. */
export function holdBack(choices: ItemChoice[], kind: string): string | null {
  const picked = chosen(choices);
  if (!picked.length) return 'Choose at least one video.';
  if (clashes(choices).size) return `Two videos are going to ${[...clashes(choices)].join(', ')}: skip or move one.`;
  if (picked.some((c) => !placed(c, kind))) return 'Each chosen video needs an episode: choose one, or skip it.';
  return null;
}

export function toRows(choices: ItemChoice[]): SaveRow[] {
  return chosen(choices).map((c) => ({
    file: c.row.file,
    season: c.season,
    episode: c.episode,
    how: c.how,
    // (a moved row stands in for nothing the preview planned; the weaker copy is displaced only where it was found)
    replaces: c.how === c.row.how && spot(c) === spot(c.row) ? c.row.replaces : null,
    instead: c.instead,
  }));
}

/** The prompt's lines, and a warning for each copy that will be marked wrong. */
export function saveLines(choices: ItemChoice[]): { lines: string[]; warnings: string[] } {
  const rows = toRows(choices);
  const n = (k: number, one: string, many: string): string => `${k} ${k === 1 ? one : many}`;
  const replacing = rows.filter((r) => r.replaces !== null).length;
  const lines = [
    `Save ${n(rows.length, 'video', 'videos')} as copies, each checked first (plays, in English).`,
    ...(replacing ? [`${n(replacing, 'displaces a weaker copy', 'displace weaker copies')}.`] : []),
    `${n(choices.length - rows.length, 'video is', 'videos are')} skipped.`,
  ];
  const warnings = rows
    .filter((r) => r.instead !== null)
    .map((r) => `⚠ The copy on ${spotLabel(r)} will be marked wrong, in favour of ${r.file}.`);
  return { lines, warnings };
}

/** "Saved 4 · left out 1" */
export function resultLine(r: ItemResult): string {
  return [
    `Saved ${r.saved.length}`,
    r.left_out.length ? `left out ${r.left_out.length}` : '',
    r.marked_wrong.length ? `${r.marked_wrong.length} marked wrong` : '',
  ]
    .filter(Boolean)
    .join(' · ');
}
