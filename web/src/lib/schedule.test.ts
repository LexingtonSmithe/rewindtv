import { describe, expect, it } from 'vitest';
import { programmeBlocks, filmSpan, partNumber, chapterIndex } from './blocks';
import { episodeOf, fmtDur, progTitle } from './format';
import { Schedule, type ScheduleFile, nextAirings } from './schedule';

// A two-hour loop: a programme, an ad break, a film in two parts around a break, then closedown.
const file: ScheduleFile = {
  channel: 'Channel 3',
  number: 3,
  loudness_target: -29,
  version: 2,
  media: [
    {
      id: 'show',
      file: 'a.mp4',
      title: 'Gladiators',
      chapters: [{ at: 0, title: 'Gladiators', episode: 'Gladiators: Series 1' }],
    },
    { id: 'ads', file: 'ads.mp4', title: 'Advertisements', break: true },
    { id: 'film', file: 'f.mp4', title: 'Film: Rio Lobo (1970)', lufs: -21 },
    { id: 'closedown', file: '', title: 'Closedown', closedown: true },
  ],
  slots: [
    [0, 1800],
    [1, 180, 30],
    [2, 1500],
    [1, 180, 210],
    [2, 1500, 1500],
    [3, 2040],
  ],
};
const schedule = Schedule.fromFile(file);

describe('Schedule', () => {
  it('expands the compact file into slots with keys and start points', () => {
    expect(schedule.slots).toHaveLength(6);
    expect(schedule.total).toBe(7200);
    expect(schedule.slots[1]).toMatchObject({ id: 'ads', duration: 180, start: 30, break: true });
    expect(schedule.slots[0]!.key).toBe('3/0:show/a.mp4');
    expect(schedule.loudnessTarget).toBe(-29);
  });

  it('finds the slot on air at any moment, looping', () => {
    expect(schedule.locate(0).index).toBe(0);
    expect(schedule.locate(1799).index).toBe(0);
    expect(schedule.locate(1800).index).toBe(1);
    expect(schedule.locate(1980 + 100)).toMatchObject({ index: 2, startsAt: 1980 });
    expect(schedule.locate(7200 + 1800)).toMatchObject({ index: 1, startsAt: 9000 });
    expect(schedule.locate(-1)).toMatchObject({ index: 5, startsAt: 7200 - 2040 - 7200 });
  });

  it('steps forwards and back across the end of the loop', () => {
    const last = schedule.locate(7199);
    expect(schedule.step(last, 1)).toMatchObject({ index: 0, startsAt: 7200 });
    expect(schedule.step(schedule.locate(7200), -1)).toMatchObject({ index: 5, startsAt: 7200 - 2040 });
  });

  it('reads the old one-object-per-slot format too', () => {
    const old = Schedule.fromFile({
      channel: 'Channel 1',
      number: 1,
      items: [{ id: 'x', file: 'x.mp4', title: 'X', duration: 60 }],
    });
    expect(old.total).toBe(60);
  });
});

describe('films in parts', () => {
  it('spans the whole film from either part', () => {
    expect(filmSpan(schedule.locate(2000))).toEqual([1980, 5160]);
    expect(filmSpan(schedule.locate(4000))).toEqual([1980, 5160]);
  });

  it('numbers the parts', () => {
    expect(partNumber(schedule.locate(2000))).toBe(1);
    expect(partNumber(schedule.locate(4000))).toBe(2);
  });
});

// A films-only channel with one film: each showing is a break, part one, a break, part two, then it starts again.
const repeats = Schedule.fromFile({
  channel: 'Channel 1',
  number: 1,
  version: 2,
  media: [
    { id: 'ads', file: 'ads.mp4', title: 'Advertisements', break: true },
    { id: 'film', file: 'f.mp4', title: 'Film: Zulu (1964)' },
  ],
  slots: [
    [0, 180],
    [1, 1000],
    [0, 180, 180],
    [1, 1000, 1000],
    [0, 180, 360],
    [1, 1000],
    [0, 180, 540],
    [1, 1000, 1000],
  ],
});

describe('a film shown back-to-back', () => {
  it('times and numbers each showing on its own', () => {
    expect(filmSpan(repeats.locate(2600))).toEqual([2540, 4720]); // second showing, part one
    expect(filmSpan(repeats.locate(4000))).toEqual([2540, 4720]); // second showing, part two
    expect(filmSpan(repeats.locate(500))).toEqual([180, 2360]);
    expect(partNumber(repeats.locate(2600))).toBe(1);
    expect(partNumber(repeats.locate(4000))).toBe(2);
  });

  it('lists each showing as its own programme, with the break between them', () => {
    expect(programmeBlocks(repeats, 0, 4720).map((b) => [b.title, b.start, b.end])).toEqual([
      ['Ads', 0, 180],
      ['Zulu (1964)', 180, 2360],
      ['Ads', 2360, 2540],
      ['Zulu (1964)', 2540, 4720],
    ]);
  });

  it('starts a showing under way at its own beginning, not the last showing’s', () => {
    expect(programmeBlocks(repeats, 4000, 4100)[0]).toMatchObject({ title: 'Zulu (1964)', start: 2540 });
  });
});

describe('programmeBlocks', () => {
  it('shows breaks between programmes, joins film parts (and the break between them) and keeps closedown', () => {
    const blocks = programmeBlocks(schedule, 0, 7200);
    expect(blocks.map((b) => [b.title, b.start, b.end, !!b.brk])).toEqual([
      ['Gladiators', 0, 1800, false],
      ['Ads', 1800, 1980, true],
      ['Rio Lobo (1970)', 1980, 5160, false],
      ['Closedown', 5160, 7200, false],
    ]);
  });

  it('shows a film under way from its start', () => {
    const [first] = programmeBlocks(schedule, 4000, 5000);
    expect(first).toMatchObject({ title: 'Rio Lobo (1970)', start: 1980 });
  });

  it('takes a null-title slot’s name from its chapter over a full day without throwing', () => {
    // The scheduler writes media with a null top-level title; identity lives on chapters[0] (PanelInfo contract).
    const day = new Schedule(1, 'Channel 1', [
      {
        id: '1991-05-28',
        file: '1991 05 28.mp4',
        title: null,
        duration: 43200,
        key: 'k1',
        chapters: [{ at: 0, title: 'EastEnders', episode: '28th May 1991' }],
      },
      {
        id: 'film',
        file: 'f.mp4',
        title: 'Film: Zulu (1964)',
        duration: 43200,
        key: 'k2',
      },
    ]);
    let blocks: ReturnType<typeof programmeBlocks> = [];
    expect(() => (blocks = programmeBlocks(day, 0, 86400))).not.toThrow();
    expect(blocks.map((b) => [b.title, !!b.film])).toEqual([
      ['EastEnders', false], // name comes from the chapter, not the blank media title
      ['Zulu (1964)', true], // the film branch is unchanged
    ]);
  });

  it('splits a recorded tape into its programmes, folding short bits into the one before', () => {
    const tape = new Schedule(1, 'Channel 1', [
      {
        id: 'tape',
        file: 't.mp4',
        title: 'BBC1 evening 1996',
        duration: 3600,
        key: 'k',
        chapters: [
          { at: 0, title: 'Neighbours (BBC1, 1996)' },
          { at: 1500, title: 'Continuity' },
          { at: 1560, title: 'Six O’Clock News' },
        ],
      },
    ]);
    expect(programmeBlocks(tape, 0, 3600).map((b) => [b.title, b.start, b.end])).toEqual([
      ['Neighbours', 0, 1560],
      ['Six O’Clock News', 1560, 3600],
    ]);
  });
});

describe('formatting', () => {
  it('drops uploaders’ notes from titles but keeps film years', () => {
    expect(progTitle('Who Wants to Be a Millionaire? (ITV, October 26, 2002)')).toBe('Who Wants to Be a Millionaire?');
    expect(progTitle('Bedknobs and Broomsticks (1971)')).toBe('Bedknobs and Broomsticks (1971)');
  });

  it('drops the programme name from the start of an episode line', () => {
    expect(episodeOf('Randall & Hopkirk (Deceased)', 'Randall & Hopkirk (Deceased) S01E05 - A Man')).toBe(
      'S01E05 - A Man',
    );
    expect(episodeOf('Sharpe', "Sharpe's Eagle")).toBe("Sharpe's Eagle");
    expect(episodeOf('Sharpe', "Sharpe: Sharpe's Eagle")).toBe("Sharpe's Eagle");
    expect(episodeOf('Top Gear', 'Series 3: Episode 2')).toBe('Series 3: Episode 2');
  });

  it('formats durations', () => {
    expect(fmtDur(25 * 60)).toBe('25m');
    expect(fmtDur(3900)).toBe('1h 05m');
  });

  it('finds the chapter playing', () => {
    const tape = {
      id: 't',
      file: 't',
      title: 't',
      chapters: [
        { at: 0, title: 'A' },
        { at: 100, title: 'B' },
      ],
    };
    expect(chapterIndex(tape, 99)).toBe(0);
    expect(chapterIndex(tape, 100)).toBe(1);
  });
});

describe('nextAirings', () => {
  it('finds when each programme, film and reel next goes out, round the loop', () => {
    const next = nextAirings(schedule, 2000); // during the film's first part
    expect(next.get('Film: Rio Lobo (1970)')).toBe(2000); // on now
    expect(next.get('ads')).toBe(3480); // the break between the film's parts
    expect(next.get('Gladiators')).toBe(7200); // next time round the loop
    expect(next.has('closedown')).toBe(false);
  });
});
