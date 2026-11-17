// The DOS cover over a game's window (pc-tab R4a): archive.org's own loading pages are hidden behind a DOS screen. It
// can't know when the game is ready (the embed sends no signal), so it goes in three steps:
//   1. booting: lines scroll while the embed loads;
//   2. "CLICK TO START": the cover lets clicks through to archive.org's own start button beneath it;
//   3. the program "runs" for a time guessed from the game's size, then the cover fades; a click ends it sooner.
import { type Game, sizeText } from './games';

/** The shortest and longest the cover waits once the game is started. */
export const COVER_MIN = 4;
export const COVER_MAX = 20;

/** Seconds after the start before the game is shown: a few, plus about two a megabyte, within the bounds. */
export function coverSeconds(size: number): number {
  const guess = 3 + (size / 1_000_000) * 2;
  return Math.round(Math.min(COVER_MAX, Math.max(COVER_MIN, guess)));
}

/** Seconds the embed may take to load before the cover offers archive.org's page instead. */
export const LOAD_FALLBACK = 20;

/** What scrolls past while the embed loads (step 1). */
export function bootLines(game: Game): string[] {
  return [
    'Starting MS-DOS...',
    '',
    'HIMEM is testing extended memory...done.',
    'C:\\>LH /L:0;1,45456 /S C:\\DOS\\SMARTDRV.EXE',
    'C:\\>MOUSE',
    'Microsoft Mouse Driver installed',
    '',
    `C:\\>CD \\GAMES\\${folder(game)}`,
    `C:\\GAMES\\${folder(game)}>DIR /W`,
    ` ${game.run}    ${sizeText(game.size)}`,
    '',
  ];
}

/** The prompt once the embed has loaded (step 2). */
export function startLine(game: Game): string {
  return `C:\\GAMES\\${folder(game)}>${game.run}`;
}

/** The game's folder, as DOS would have it: eight capitals at most. */
export function folder(game: Game): string {
  return (game.name.toUpperCase().replace(/[^A-Z0-9]/g, '') || 'GAME').slice(0, 8);
}
