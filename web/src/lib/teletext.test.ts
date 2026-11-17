import { describe, expect, it } from 'vitest';
import { PAGES, shown, typeDigit } from './teletext';

describe('teletext page numbers', () => {
  it('builds a number a digit at a time and finishes it on the third', () => {
    expect(typeDigit('', '3')).toEqual({ typed: '3', page: null });
    expect(typeDigit('3', '0')).toEqual({ typed: '30', page: null });
    expect(typeDigit('30', '3')).toEqual({ typed: '303', page: 303 });
  });

  it('ignores anything that is not a digit', () => {
    expect(typeDigit('30', 'x')).toEqual({ typed: '30', page: null });
    expect(typeDigit('', 'Enter')).toEqual({ typed: '', page: null });
  });

  it('shows the number as a set does', () => {
    expect(shown('')).toBe('P---');
    expect(shown('30')).toBe('P30-');
    expect(shown('303')).toBe('P303');
  });

  it("knows every page's number, as each page's teletext bar shows it", () => {
    expect(PAGES[303]).toBe('guide.html');
    expect(PAGES[304]).toBe('catalogue.html');
    expect(PAGES[200]).toBe('stats.html');
    expect(PAGES[197]).toBe('about.html#p197');
    expect(PAGES[100]).toBe('index.html');
    expect(PAGES[501]).toBe('quiz.html');
    expect(PAGES[123]).toBeUndefined();
  });
});
