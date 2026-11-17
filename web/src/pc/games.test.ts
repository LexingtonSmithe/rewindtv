import { describe, expect, it } from 'vitest';
import { COVER_MAX, COVER_MIN, bootLines, coverSeconds, folder, startLine } from './cover';
import { GAMES, detailsUrl, embedUrl, iconUrl, sizeText } from './games';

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

  it('keeps games small enough to load in a reasonable time', () => {
    for (const g of GAMES) expect(g.size).toBeLessThan(20_000_000);
  });

  it('lists each game and each name once', () => {
    expect(new Set(GAMES.map((g) => g.id)).size).toBe(GAMES.length);
    expect(new Set(GAMES.map((g) => g.name)).size).toBe(GAMES.length);
  });

  it("points at archive.org's embed, page and picture", () => {
    const doom = GAMES.find((g) => g.id === 'The_Ultimate_Doom')!;
    expect(embedUrl(doom)).toBe('https://archive.org/embed/The_Ultimate_Doom');
    expect(detailsUrl(doom)).toBe('https://archive.org/details/The_Ultimate_Doom');
    expect(iconUrl(doom)).toBe('https://archive.org/services/img/The_Ultimate_Doom');
  });

  it('says sizes as DOS would', () => {
    expect(sizeText(5_670_189)).toBe('5.7 MB');
    expect(sizeText(98_275)).toBe('98 KB');
    expect(sizeText(200)).toBe('1 KB');
  });
});

describe('the DOS cover (pc-tab R4a)', () => {
  it('waits longer for a bigger game, within its bounds', () => {
    expect(coverSeconds(100_000)).toBe(COVER_MIN);
    expect(coverSeconds(5_700_000)).toBeGreaterThan(coverSeconds(1_100_000));
    expect(coverSeconds(500_000_000)).toBe(COVER_MAX);
  });

  it("runs the game's program from a folder of eight capitals", () => {
    const g = { id: 'x', name: 'The Lost Vikings', year: 1993, size: 4_900_000, run: 'VIKINGS.EXE' };
    expect(folder(g)).toBe('THELOSTV');
    expect(startLine(g)).toBe('C:\\GAMES\\THELOSTV>VIKINGS.EXE');
    expect(bootLines(g).join('\n')).toContain('VIKINGS.EXE    4.9 MB');
  });
});
