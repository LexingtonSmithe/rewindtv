import { describe, expect, it } from 'vitest';
import shared from '../rules-cases.json';
import { parseLink, realDate, rules, wholeNumber } from './rules';
import type { FormJson } from './types';

interface Case {
  name: string;
  form: Partial<FormJson>;
  fields: string[];
  messages?: string[];
}

describe('the field rules match the server, case for case (rules-cases.json)', () => {
  for (const c of shared.cases as Case[]) {
    it(c.name, () => {
      const got = rules(c.form);
      expect(got.map((p) => p.field).sort()).toEqual(c.fields);
      if (c.messages) expect(got.map((p) => p.message)).toEqual(c.messages);
    });
  }
});

describe('reading a link', () => {
  it.each([
    ['https://archive.org/details/holyfield-lewis-i', ['holyfield-lewis-i', null]],
    ['http://www.archive.org/details/holyfield-lewis-i/?tab=about', ['holyfield-lewis-i', null]],
    ['https://archive.org/download/f1/Races/03%20Brazilian%20GP.mp4', ['f1', 'Races/03 Brazilian GP.mp4']],
    ['https://archive.org/metadata/holyfield-lewis-i', ['holyfield-lewis-i', null]],
    ['0708-1_202607', ['0708-1_202607', null]],
  ])('%s', (text, want) => {
    expect(parseLink(text)).toEqual(want);
  });

  it('refuses anything else', () => {
    expect(() => parseLink('https://youtube.com/x')).toThrow('not an archive.org link');
    expect(() => parseLink('https://archive.org/details/')).toThrow('not an archive.org link');
  });
});

describe('numbers and dates', () => {
  it('takes whole numbers as numbers or text', () => {
    expect([wholeNumber(3), wholeNumber(' 3 '), wholeNumber('3.5'), wholeNumber(2.5), wholeNumber('x')]).toEqual([
      3,
      3,
      null,
      null,
      null,
    ]);
  });

  it('knows a real date', () => {
    expect([realDate('1998-06-30'), realDate('1998-02-29'), realDate('2000-02-29'), realDate('1998-6-30')]).toEqual([
      true,
      false,
      true,
      false,
    ]);
  });
});
