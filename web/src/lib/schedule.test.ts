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
