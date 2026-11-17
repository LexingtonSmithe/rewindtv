import { describe, expect, it } from 'vitest';
import { bootLines, dosProgress, folder, keyLines, startLine } from './cover';
import { BROWSERFS_URL, LOADER_URL, frameDoc, loadFailed, progressLines } from './emulator';
import { GAMES, detailsUrl, iconUrl, sizeText } from './games';

describe('the games list (pc-tab R5)', () => {
  it('has archive.org identifiers, a name, a year and a size each', () => {
    for (const g of GAMES) {
      expect(g.id).toMatch(/^[A-Za-z0-9._-]+$/);
      expect(g.name.trim()).toBe(g.name);
      expect(g.name).not.toBe('');
      expect(Number.isInteger(g.year) && g.year >= 1980 && g.year <= 2005).toBe(true);
      expect(g.size).toBeGreaterThan(0);
      expect(g.run).toMatch(/^[A-Z0-9_~-]{1,8}\.(EXE|COM|BAT)$/);
    }
  });

  it("says every game's keys, a key and what it does each, and where they came from", () => {
    for (const g of GAMES) {
      expect(g.keys.length).toBeGreaterThan(0);
      for (const pair of g.keys) {
        expect(pair).toHaveLength(2);
        for (const part of pair) expect(part.trim()).not.toBe('');
      }
      expect(g.keysFrom.trim()).not.toBe('');
    }
  });

  it('keeps games small enough to load in a reasonable time', () => {
    for (const g of GAMES) expect(g.size).toBeLessThan(20_000_000);
  });

  it('lists each game and each name once', () => {
    expect(new Set(GAMES.map((g) => g.id)).size).toBe(GAMES.length);
    expect(new Set(GAMES.map((g) => g.name)).size).toBe(GAMES.length);
  });

  it("points at archive.org's page and picture", () => {
    const doom = GAMES.find((g) => g.id === 'The_Ultimate_Doom')!;
    expect(detailsUrl(doom)).toBe('https://archive.org/details/The_Ultimate_Doom');
    expect(iconUrl(doom)).toBe('https://archive.org/services/img/The_Ultimate_Doom');
  });

  it('says sizes as DOS would', () => {
    expect(sizeText(5_670_189)).toBe('5.7 MB');
    expect(sizeText(98_275)).toBe('98 KB');
    expect(sizeText(200)).toBe('1 KB');
  });
});

describe("the emulator's frame (pc-tab R4)", () => {
  it("loads archive.org's loader and fills the frame with the canvas, its shape kept", () => {
    const doc = frameDoc();
    expect(doc).toContain(`<script src="${BROWSERFS_URL}"></script>`);
    expect(doc).toContain(`<script src="${LOADER_URL}"></script>`);
    expect(doc).toContain('<canvas id="canvas"');
    expect(doc).toContain('width:100%!important;height:100%!important;object-fit:contain');
  });

  it("reads the loader's progress as lines", () => {
    expect(
      progressLines(' Downloading game data... ', [
        ['Game File (1 of 1)', ' 2.1MB/5.7MB '],
        ['', ''],
      ]),
    ).toEqual(['Downloading game data...', 'Game File (1 of 1)  2.1MB/5.7MB']);
  });

  it('knows when the loader gave up', () => {
    expect(loadFailed('Failed to download game data!')).toBe(true);
    expect(loadFailed('Non-system disk or disk error')).toBe(true);
    expect(loadFailed('Invalid media, track 0 bad or unusable')).toBe(true);
    expect(loadFailed('Downloading game data...')).toBe(false);
    expect(loadFailed('Launching Emulator')).toBe(false);
  });
});

describe('the DOS cover (pc-tab R4a)', () => {
  it("runs the game's program from a folder of eight capitals", () => {
    const g = { ...GAMES[0]!, name: 'The Lost Vikings', size: 4_900_000, run: 'VIKINGS.EXE' };
    expect(folder(g)).toBe('THELOSTV');
    expect(startLine(g)).toBe('C:\\GAMES\\THELOSTV>VIKINGS.EXE');
    expect(bootLines(g).join('\n')).toContain('VIKINGS.EXE    4.9 MB');
  });

  it('lists the keys in a column, in capitals', () => {
    const g = {
      ...GAMES[0]!,
      keys: [
        ['Ctrl', 'Fire'],
        ['Alt + arrows', 'Step sideways'],
      ],
    };
    expect(keyLines(g)).toEqual(['  CTRL          FIRE', '  ALT + ARROWS  STEP SIDEWAYS']);
  });

  it('prints the progress in capitals', () => {
    expect(dosProgress(['Launching Emulator'])).toEqual(['LAUNCHING EMULATOR']);
  });
});
