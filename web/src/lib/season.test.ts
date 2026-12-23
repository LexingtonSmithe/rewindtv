// @vitest-environment jsdom
import { beforeEach, describe, expect, it } from 'vitest';
import {
  PAGE_FLAKES,
  SET_PROPS,
  SITE_SEASONS,
  WALLPAPERS,
  dress,
  easterSunday,
  previewSiteSeason,
  seasonOn,
  siteSeason,
  ukDay,
} from './season';

const day = (year: number, month: number, d: number) => ({ year, month, day: d });

describe('Easter', () => {
  it('falls where library/vhs.easter puts it', () => {
    expect(easterSunday(2026)).toEqual(day(2026, 4, 5));
    expect(easterSunday(2027)).toEqual(day(2027, 3, 28));
    expect(easterSunday(2019)).toEqual(day(2019, 4, 21));
    expect(easterSunday(2038)).toEqual(day(2038, 4, 25));
  });
});

describe('the season on a day', () => {
  it('is Christmas all December and Spooktober all October', () => {
    expect(seasonOn(day(2026, 12, 1))).toBe('christmas');
    expect(seasonOn(day(2026, 12, 31))).toBe('christmas');
    expect(seasonOn(day(2026, 10, 1))).toBe('spooktober');
    expect(seasonOn(day(2026, 10, 31))).toBe('spooktober');
    expect(seasonOn(day(2026, 11, 1))).toBeNull();
    expect(seasonOn(day(2026, 9, 30))).toBeNull();
  });

  it('is Valentine’s on 14 February only', () => {
    expect(seasonOn(day(2027, 2, 14))).toBe('valentines');
    expect(seasonOn(day(2027, 2, 13))).toBeNull();
    expect(seasonOn(day(2027, 2, 15))).toBeNull();
  });

  it('is Easter from Good Friday to Easter Monday', () => {
    expect(seasonOn(day(2027, 3, 25))).toBeNull();
    expect(seasonOn(day(2027, 3, 26))).toBe('easter');
    expect(seasonOn(day(2027, 3, 29))).toBe('easter');
    expect(seasonOn(day(2027, 3, 30))).toBeNull();
  });

  it('has no summer: that’s the shop’s alone', () => {
    expect(seasonOn(day(2027, 8, 1))).toBeNull();
  });
});

describe('the UK day', () => {
  it('goes by UK time, BST included', () => {
    // 23:30 UTC on 30 September is 00:30 on 1 October in BST
    expect(ukDay(new Date('2026-09-30T23:30:00Z'))).toEqual(day(2026, 10, 1));
    // 23:30 UTC on 30 November is still 30 November in GMT
    expect(ukDay(new Date('2026-11-30T23:30:00Z'))).toEqual(day(2026, 11, 30));
  });
});

describe('previewing a season', () => {
  it('takes a season from the address, any case; none and summer preview none; anything else is ignored', () => {
    expect(previewSiteSeason('?season=Christmas')).toBe('christmas');
    expect(previewSiteSeason('?season=spooktober')).toBe('spooktober');
    expect(previewSiteSeason('?season=none')).toBeNull();
    expect(previewSiteSeason('?season=summer')).toBeNull();
    expect(previewSiteSeason('?season=toString')).toBeUndefined();
    expect(previewSiteSeason('')).toBeUndefined();
  });

  it('wins over the date and the viewer’s switch', () => {
    const december = new Date('2026-12-10T12:00:00Z');
    expect(siteSeason('', december, true)).toBe('christmas');
    expect(siteSeason('', december, false)).toBeNull();
    expect(siteSeason('?season=easter', december, false)).toBe('easter');
    expect(siteSeason('?season=none', december, true)).toBeNull();
    expect(siteSeason('', new Date('2026-11-19T12:00:00Z'), true)).toBeNull();
  });
});

describe('dressing a page', () => {
  beforeEach(() => {
    document.documentElement.removeAttribute('data-season');
    document.body.innerHTML =
      '<header><a class="logo"><span class="mosaic"></span>rewind[tv]</a></header><div class="page"></div>';
  });

  it('has a prop and a wallpaper for every season, all our own constant drawings', () => {
    for (const s of SITE_SEASONS) {
      expect(SET_PROPS[s]).toMatch(/^<svg /);
      expect(WALLPAPERS[s]).toMatch(/^<svg /);
    }
  });

  it('puts the season on the page, the logo’s prop, and the shapes behind a teletext page', () => {
    dress('spooktober', false);
    expect(document.documentElement.dataset.season).toBe('spooktober');
    expect(document.querySelectorAll('.mosaic .season-prop.on-logo')).toHaveLength(1);
    const layer = document.querySelector<HTMLElement>('body > .site-falling');
    expect(layer?.getAttribute('aria-hidden')).toBe('true');
    expect(layer?.querySelectorAll('svg.flake')).toHaveLength(PAGE_FLAKES);
  });

  it('lets nothing fall with less motion, keeping the still props', () => {
    dress('christmas', true);
    expect(document.querySelector('.site-falling')).toBeNull();
    expect(document.querySelectorAll('.season-prop')).toHaveLength(1);
  });

  it('dresses afresh each time, and undresses out of season', () => {
    dress('christmas', false);
    dress('valentines', false);
    expect(document.querySelectorAll('.season-prop')).toHaveLength(1);
    expect(document.querySelectorAll('.site-falling')).toHaveLength(1);
    dress(null, false);
    expect(document.documentElement.dataset.season).toBeUndefined();
    expect(document.querySelectorAll('.season-prop, .site-falling')).toHaveLength(0);
  });

  it('sits a prop on the TV set, and nothing falls there', () => {
    document.querySelector('.page')!.innerHTML = '<div id="player"><div class="tv"></div></div>';
    dress('christmas', false);
    expect(document.querySelectorAll('#player > .season-prop.on-set')).toHaveLength(1);
    expect(document.querySelector('.site-falling')).toBeNull();
  });

  it('puts a motif on the PC’s desktop, and a hat on its monitor at Christmas only', () => {
    document.querySelector('.page')!.innerHTML =
      '<section class="pc"><div class="monitor"><div class="screen"><ul class="desktop"></ul></div></div></section>';
    dress('christmas', false);
    expect(document.querySelector('.screen')?.firstElementChild?.classList.contains('wallpaper')).toBe(true);
    expect(document.querySelectorAll('.monitor > .season-prop.on-monitor')).toHaveLength(1);
    dress('spooktober', false);
    expect(document.querySelectorAll('.season-prop.wallpaper')).toHaveLength(1);
    expect(document.querySelector('.on-monitor')).toBeNull();
    expect(document.querySelector('.site-falling')).toBeNull();
  });

  it('leaves the video shop’s own falling shapes alone', () => {
    document.querySelector('.page')!.innerHTML = '<main class="shop"><div class="falling" id="falling"></div></main>';
    dress('christmas', false);
    expect(document.querySelector('.site-falling')).toBeNull();
  });
});
