// The PC's games (pc-tab R5): MS-DOS games on archive.org, each run by archive.org's own emulator in an iframe. The list
// is kept by hand in games.json (the owner asks for a change; there's no back-office page). Only `dosbox` items, and
// small ones, so they load in a reasonable time.
import list from './games.json';

export interface Game {
  /** The archive.org identifier: the embed, the details page and the icon all hang off it. */
  id: string;
  /** The name under its icon and on its window. */
  name: string;
  year: number;
  /** The game's zip in bytes, for how long the cover expects it to take. */
  size: number;
  /** The program the DOS cover "runs" (only for show). */
  run: string;
}

export const GAMES: readonly Game[] = list;

/** archive.org's emulator page for a game, made to sit in a frame. */
export function embedUrl(game: Game): string {
  return `https://archive.org/embed/${encodeURIComponent(game.id)}`;
}

/** The game's own page on archive.org. */
export function detailsUrl(game: Game): string {
  return `https://archive.org/details/${encodeURIComponent(game.id)}`;
}

/** The item's picture on archive.org, for its icon. */
export function iconUrl(game: Game): string {
  return `https://archive.org/services/img/${encodeURIComponent(game.id)}`;
}

/** How big the game is, as DOS would say it: "5.7 MB", "98 KB". */
export function sizeText(bytes: number): string {
  return bytes >= 1_000_000 ? `${(bytes / 1_000_000).toFixed(1)} MB` : `${Math.max(1, Math.round(bytes / 1000))} KB`;
}
