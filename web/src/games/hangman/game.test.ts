import { describe, expect, it } from 'vitest';
import {
  LOSSES,
  MISSES,
  type Puzzle,
  clue,
  finished,
  fold,
  guess,
  guessLetter,
  lost,
  newGame,
  newRound,
  next,
  nextPractice,
  points,
  resultLine,
  shownAnswer,
  showClue,
  solved,
  worth,
} from './game';
import { loadToday, saveToday } from './store';

const p = (id: string, answer: string, clueText = 'BBC Two · Sitcom · 1988'): Puzzle => ({
  id,
  kind: 'show',
  answer,
  clue: clueText,
});

const play = (r: ReturnType<typeof newRound>, letters: string) => [...letters].reduce(guessLetter, r);

describe('No Signal: a puzzle', () => {
  it('folds accents to the letter guessed', () => {
    expect(fold('é')).toBe('E');
    expect(fold('ñ')).toBe('N');
    const r = play(newRound(p('a', 'Pokémon')), 'POKEMN');
    expect(solved(r)).toBe(true);
    expect(
      shownAnswer(r)
        .map((c) => c.ch)
        .join(''),
    ).toBe('Pokémon');
  });

  it('a right letter fills every place it comes, spaces and punctuation show from the start', () => {
    const r = guessLetter(newRound(p('a', "Mr. Bean's Bees")), 'e');
    expect(
      shownAnswer(r)
        .map((c) => (c.shown ? c.ch : '_'))
        .join(''),
    ).toBe("__. _e__'_ _ee_");
    expect(r.misses).toBe(0);
  });

  it('a letter tried twice, or not a letter, changes nothing', () => {
    const r = guessLetter(newRound(p('a', 'Red Dwarf')), 'Z');
    expect(guessLetter(r, 'z')).toBe(r);
    expect(guessLetter(r, '7')).toBe(r);
    expect(r.misses).toBe(1);
  });

  it(`is lost at ${MISSES} wrong letters, and takes no more`, () => {
    const r = play(newRound(p('a', 'Red Dwarf')), 'QXZYUIO');
    expect(r.misses).toBe(MISSES);
    expect(lost(r) && finished(r) && !solved(r)).toBe(true);
    expect(guessLetter(r, 'R')).toBe(r);
    expect(points(r)).toBe(0);
  });

  it('scores 10 for each wrong letter not used, half after the clue', () => {
    const clean = play(newRound(p('a', 'Heat')), 'HEAT');
    expect(points(clean)).toBe(70);
    const twoWrong = play(newRound(p('a', 'Heat')), 'XHEZAT');
    expect(points(twoWrong)).toBe(50);
    const clued = play(showClue(newRound(p('a', 'Heat'))), 'XHEAT');
    expect(clued.clued && points(clued) === 30).toBe(true);
    expect(worth(showClue(newRound(p('a', 'Heat'))))).toBe(35);
  });

  it('has no clue to show without one, or once finished', () => {
    const none = newRound({ id: 'x', kind: 'actor', answer: 'Craig Charles' });
    expect(showClue(none)).toBe(none);
    const done = play(newRound(p('a', 'Heat')), 'HEAT');
    expect(showClue(done)).toBe(done);
  });
});

describe('No Signal: a game', () => {
  const day = [p('1', 'Heat'), p('2', 'Hook'), p('3', 'Zulu'), p('4', 'Jaws'), p('5', 'Red Dwarf')];

  it("today's five, one after another, then over", () => {
    let g = newGame('today', day);
    for (const [i, word] of ['HEAT', 'HOK', 'QWXYVBM', 'JAWS', 'REDWAF'].entries()) {
      g = [...word].reduce(guess, g);
      expect(g.outcomes).toHaveLength(i + 1);
      g = next(g);
    }
    expect(g.over).toBe(true);
    expect(g.outcomes.map((o) => o.solved)).toEqual([true, true, false, true, true]);
    expect(g.score).toBe(70 * 4);
    expect(resultLine('2026-11-17', 4, 5, g.score)).toBe('rewind[teletext] No Signal 17/11/2026: 4/5, 280 points');
  });

  it('moves on only once a puzzle is finished', () => {
    const g = guess(newGame('today', day), 'H');
    expect(next(g)).toBe(g);
  });

  it(`practice ends at ${LOSSES} lost`, () => {
    let g = newGame('practice', [p('1', 'Heat')]);
    for (let i = 0; i < LOSSES; i++) {
      g = [...'QWXYVBM'].reduce(guess, g);
      g = next(g, [p(`n${i}`, 'Heat')]);
    }
    expect(g.over).toBe(true);
    expect(g.outcomes.filter((o) => !o.solved)).toHaveLength(LOSSES);
  });

  it('the clue halves the puzzle in play', () => {
    let g = clue(newGame('today', day));
    g = [...'HEAT'].reduce(guess, g);
    expect(g.score).toBe(35);
  });

  it('practice skips puzzles seen lately and those in this game', () => {
    const pool = [p('1', 'Heat'), p('2', 'Hook'), p('3', 'Zulu')];
    expect(nextPractice(pool, ['1'], [pool[1]!])?.id).toBe('3');
    expect(nextPractice(pool, ['1', '2', '3'], [])).toBeNull();
  });
});

describe('No Signal: what this browser keeps', () => {
  const memory = () => {
    const m = new Map<string, string>();
    return { getItem: (k: string) => m.get(k) ?? null, setItem: (k: string, v: string) => void m.set(k, v) };
  };

  it("keeps today's go for its day only", () => {
    const store = memory();
    saveToday({ day: '2026-11-17', score: 70, outcomes: [{ id: '1', solved: true, points: 70 }] }, store);
    expect(loadToday('2026-11-17', store)?.score).toBe(70);
    expect(loadToday('2026-11-18', store)).toBeNull();
  });

  it('plays without storage', () => {
    expect(loadToday('2026-11-17', null)).toBeNull();
    expect(() => saveToday({ day: 'x', score: 0, outcomes: [] }, null)).not.toThrow();
  });
});
