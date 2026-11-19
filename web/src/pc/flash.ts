// The PC's Flash folder (owner, 19 Nov 2026): cartoons, toys and games of the era from archive.org's Flash collections,
// run by the same loader as the DOS games (its Ruffle path: archive.org's items say `emulator: ruffle-swf`). The list is
// kept by hand in flash.json, like games.json: the collections hold some 21,000 items, adult ones among them, so each
// is picked and checked (one .swf, the era, what it is).
import list from './flash.json';
import { svg } from './programs';

export type FlashKind = 'cartoon' | 'toy' | 'game';

export interface Flash {
  /** The archive.org identifier. */
  id: string;
  name: string;
  year: number;
  kind: FlashKind;
  /** The .swf in bytes. */
  size: number;
  /** Its controls, as a game's ("Mouse", "Press the buttons"). */
  keys: string[][];
  keysFrom: string;
}

export const FLASH: readonly Flash[] = list as Flash[];

/** The folder's icon: a manila folder with a red lightning flash on it. */
export const FOLDER_ICON = svg(
  '<path d="M2 7h10l2 3h16v18H2z" fill="#d8b44a" stroke="#202020"/>' +
    '<path d="M2 12h28v16H2z" fill="#f0d070" stroke="#202020"/>' +
    '<path d="M18 13l-6 8h4l-3 6 8-9h-4l3-5z" fill="#e01010" stroke="#202020" stroke-linejoin="round"/>',
);

/** What a Flash item is, as the folder's foot says it. */
export function kindText(kind: FlashKind): string {
  return kind === 'cartoon' ? 'Cartoon' : kind === 'toy' ? 'Toy' : 'Game';
}

/** How far through the download the loader's progress lines say it is (0 to 1), or null when they don't say:
 * "Downloading Game File (1 of 1)  1.2MB/2.0MB". */
export function loaded(lines: readonly string[]): number | null {
  for (const line of [...lines].reverse()) {
    const m = /([\d.]+)\s*([KM]?B)\s*\/\s*([\d.]+)\s*([KM]?B)/i.exec(line);
    if (!m) continue;
    const bytes = (n: string, unit: string) =>
      Number(n) * (unit.toUpperCase() === 'MB' ? 1e6 : unit.toUpperCase() === 'KB' ? 1e3 : 1);
    const total = bytes(m[3]!, m[4]!);
    if (!total) continue;
    return Math.min(1, Math.max(0, bytes(m[1]!, m[2]!) / total));
  }
  return null;
}
