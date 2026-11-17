// The DOS cover over a game's window (pc-tab R4a): archive.org's loading screen is hidden behind a DOS screen.
//   1. booting: lines scroll, then the loader's real progress, as DOS would print it;
//   2. the game is running (the loader says so) but held: "PRESS ANY KEY TO START";
//   3. a key or a click lifts the cover, lets the sound out and gives the game the keyboard.
import { type Game, sizeText } from './games';

/** Seconds of loading before the cover offers archive.org's own page as well (the load carries on). */
export const SLOW_NOTE = 45;

/** What scrolls past first. */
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

/** The program at the prompt, once the game is running. */
export function startLine(game: Game): string {
  return `C:\\GAMES\\${folder(game)}>${game.run}`;
}

/** The game's keys as DOS would list them: the key padded into a column, both in capitals. */
export function keyLines(game: Game): string[] {
  const width = Math.max(...game.keys.map(([key = '']) => key.length)) + 2;
  return game.keys.map(([key = '', what = '']) => `  ${key.toUpperCase().padEnd(width)}${what.toUpperCase()}`);
}

/** The loader's progress lines, as DOS would print them. */
export function dosProgress(lines: readonly string[]): string[] {
  return lines.map((l) => l.toUpperCase());
}

/** The game's folder, as DOS would have it: eight capitals at most. */
export function folder(game: Game): string {
  return (game.name.toUpperCase().replace(/[^A-Z0-9]/g, '') || 'GAME').slice(0, 8);
}
