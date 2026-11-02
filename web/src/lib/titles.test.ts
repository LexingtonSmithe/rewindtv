import { describe, expect, it } from 'vitest';
import { completenessText, completenessWhy, nameKey } from './titles';

describe('nameKey', () => {
  it('compares names the way the tools do', () => {
    expect(nameKey("The Queen's Nose")).toBe('the queens nose');
    expect(nameKey('The Queens Nose')).toBe('the queens nose');
    expect(nameKey('Pokémon')).toBe('pokemon');
    expect(nameKey('Bodger & Badger')).toBe('bodger and badger');
    expect(nameKey('Who Wants to Be a Millionaire?')).toBe('who wants to be a millionaire');
  });
});

describe('completeness', () => {
  it('is a percentage, marked when it is a guess', () => {
    expect(completenessText({ completeness: 35, estimated: false })).toBe('35%');
    expect(completenessText({ completeness: 0, estimated: false })).toBe('0%');
    expect(completenessText({ completeness: 25, estimated: true })).toBe('25%*');
  });
  it('says why it is a guess', () => {
    expect(completenessWhy({ estimated: true, listed: true })).toMatch(/couldn’t be matched to episodes/);
    expect(completenessWhy({ estimated: true, listed: false })).toMatch(/no episode list/);
    expect(completenessWhy({ estimated: false, listed: true })).toBe('');
  });
});
