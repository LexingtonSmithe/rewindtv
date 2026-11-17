import { describe, expect, it } from 'vitest';
import { searchingText } from './screen';

describe("the set's display while it searches", () => {
  it('shows the channel and SEARCHING, its dots stepping on and round', () => {
    expect(searchingText('3', 0)).toBe('3  SEARCHING');
    expect(searchingText('3', 1)).toBe('3  SEARCHING.');
    expect(searchingText('3', 3)).toBe('3  SEARCHING...');
    expect(searchingText('3', 4)).toBe('3  SEARCHING');
  });
});
