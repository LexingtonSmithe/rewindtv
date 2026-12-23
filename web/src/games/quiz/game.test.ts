import { describe, expect, it } from 'vitest';
import type { Store } from '../../lib/storage';
import {
  type Day,
  type Question,
  answer,
  current,
  dayAt,
  newGame,
  next,
  nextPractice,
  resultLine,
  reveal,
  worth,
} from './game';
import { SEEN_KEPT, addSeen, loadBest, loadSeen, loadToday, saveBest, saveToday } from './store';

const q = (id: string, right = 0, hint?: string): Question => ({
  id,
  source: 'catalogue',
  text: `${id}?`,
  answers: ['A', 'B', 'C', 'D'],
  right,
  ...(hint ? { hint } : {}),
});

const ten = Array.from({ length: 10 }, (_, i) => q(`q${i}`, i % 4, 'a hint'));

function memory(): Store & { data: Map<string, string> } {
  const data = new Map<string, string>();
  return { data, getItem: (k) => data.get(k) ?? null, setItem: (k, v) => void data.set(k, v) };
}

describe('the game', () => {
  it('scores ten times the run of right answers, and a wrong one ends the run and costs a life', () => {
    let g = newGame('today', ten);
    g = next(answer(g, 0), []); // right: 10
    g = next(answer(g, 1), []); // right: 20
    g = answer(g, 0); // wrong (right is 2)
    expect([g.score, g.run, g.lives, g.right]).toEqual([30, 0, 2, 2]);
    g = next(g);
    g = answer(g, 3); // right again: 10
    expect(g.score).toBe(40);
  });

  it('ignores a second answer, and moves on only once answered', () => {
    const g = newGame('today', ten);
    expect(next(g)).toBe(g);
    const a = answer(g, 0);
    expect(answer(a, 1)).toBe(a);
    expect(current(next(a))?.id).toBe('q1');
  });

  it('halves a right answer after a reveal, and reveals only a question with a hint', () => {
    let g = newGame('today', ten);
    g = next(answer(g, 0));
    g = reveal(g);
    expect([g.revealed, worth(g)]).toEqual([true, 10]);
    expect(answer(g, 1).score).toBe(20);
    const noHint = newGame('practice', [q('x')]);
    expect(reveal(noHint)).toBe(noHint);
  });

  it('is over with no lives left, or after the tenth question', () => {
    let g = newGame('today', ten);
    for (let i = 0; i < 3; i++) g = next(answer(g, (current(g)!.right + 1) % 4));
    expect([g.over, g.lives, g.at]).toEqual([true, 0, 2]);
    let h = newGame('today', ten);
    for (let i = 0; i < 10; i++) h = next(answer(h, current(h)!.right));
    expect([h.over, h.right, h.score]).toEqual([true, 10, 550]);
  });

  it('runs on in practice as questions are added', () => {
    let g = newGame('practice', [q('a')]);
    g = next(answer(g, 0), [q('b')]);
    expect([g.over, current(g)?.id]).toEqual([false, 'b']);
    expect(next(answer(g, 0)).over).toBe(true);
  });
});

describe('the day', () => {
  const days: Day[] = [
    { day: '2026-03-29', starts: '2026-03-29T00:00:00Z', ends: '2026-03-29T23:00:00Z', questions: [] },
    { day: '2026-03-30', starts: '2026-03-29T23:00:00Z', ends: '2026-03-30T23:00:00Z', questions: [] },
  ];

  it('is the one whose start and end hold the moment, BST and all', () => {
    expect(dayAt(days, Date.parse('2026-03-29T22:59:59Z'))?.day).toBe('2026-03-29');
    expect(dayAt(days, Date.parse('2026-03-29T23:00:00Z'))?.day).toBe('2026-03-30');
    expect(dayAt(days, Date.parse('2026-04-01T12:00:00Z'))).toBeNull();
  });

  it('reads as a line to copy', () => {
    expect(resultLine('2026-11-17', 7, 10, 3)).toBe('rewind[teletext] quiz 17/11/2026: 7/10, 3 lives left');
    expect(resultLine('2026-11-17', 5, 8, 1)).toBe('rewind[teletext] quiz 17/11/2026: 5/8, 1 life left');
    expect(resultLine('2026-11-17', 4, 7, 0)).toBe('rewind[teletext] quiz 17/11/2026: 4/7, out of lives');
  });
});

describe('what this browser keeps', () => {
  it("keeps today's go for its day only", () => {
    const s = memory();
    saveToday({ day: '2026-11-17', score: 30, lives: 2, right: 2, picks: [0, 1, 2] }, s);
    expect(loadToday('2026-11-17', s)?.picks).toEqual([0, 1, 2]);
    expect(loadToday('2026-11-18', s)).toBeNull();
  });

  it('asks nothing again until the last 200 asked have gone by', () => {
    const s = memory();
    for (let i = 0; i < SEEN_KEPT + 5; i++) addSeen(`q${i}`, s);
    const seen = loadSeen(s);
    expect([seen.length, seen[0], seen.includes('q4')]).toEqual([SEEN_KEPT, 'q5', false]);
    const pool = [q('q4'), q('q5'), q('q300')];
    expect(nextPractice(pool, seen, [])?.id).toBe('q4');
    expect(nextPractice(pool, seen, [q('q4')])?.id).toBe('q300');
    expect(nextPractice([q('q5')], seen, [])).toBeNull();
  });

  it('keeps the best practice score', () => {
    const s = memory();
    expect(saveBest(40, s)).toBe(40);
    expect(saveBest(20, s)).toBe(40);
    expect(loadBest(s)).toBe(40);
  });

  it('works without storage, and ignores what it can’t read', () => {
    saveToday({ day: 'd', score: 1, lives: 1, right: 1, picks: [] }, null);
    expect(loadToday('d', null)).toBeNull();
    const s = memory();
    s.data.set('quiz:today', '{not json');
    s.data.set('quiz:seen', '{"no":1}');
    expect([loadToday('d', s), loadSeen(s), loadBest(s)]).toEqual([null, [], 0]);
  });
});
