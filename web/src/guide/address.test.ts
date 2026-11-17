import { describe, expect, it } from 'vitest';
import { dayKey, fromGuideQuery, toGuideQuery } from './address';

const CH = [1, 2, 3, 4, 5];

describe("the full guide's view in its address", () => {
  it('says nothing for today with nothing picked', () => {
    expect(toGuideQuery({ ch: null, day: null, at: null })).toBe('');
    expect(fromGuideQuery('', CH)).toEqual({ ch: null, day: null, at: null });
  });

  it('writes a day and a picked programme, and reads them back', () => {
    const view = { ch: 3, day: '2026-11-20', at: 27720000 };
    const q = toGuideQuery(view);
    expect(q).toBe('ch=3&day=2026-11-20&at=27720000');
    expect(fromGuideQuery(`?${q}`, CH)).toEqual(view);
  });

  it('still reads the old ?ch=N links', () => {
    expect(fromGuideQuery('?ch=4', CH)).toEqual({ ch: 4, day: null, at: null });
  });

  it("ignores what isn't a channel, a date or a time", () => {
    expect(fromGuideQuery('?ch=9&day=friday&at=-5', CH)).toEqual({ ch: null, day: null, at: null });
    expect(fromGuideQuery('?at=12.5', CH).at).toBeNull();
  });

  it('writes a day as its local date', () => {
    expect(dayKey(new Date(2026, 10, 20).getTime())).toBe('2026-11-20');
    expect(dayKey(new Date(2026, 0, 5).getTime())).toBe('2026-01-05');
  });
});
