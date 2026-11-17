// @vitest-environment jsdom
// The Quiz page (teletext-games R8.2): the list, its search and filters, Strike (why needed, then sent) and Lift
// (asked first; No sends nothing).
import { describe, expect, it } from 'vitest';
import type { QuizRow } from '../api';
import { QuizPage, type QuizApi, SHOWN, matching } from './page';

const ROWS: QuizRow[] = [
  {
    id: 'cat:channel:tvmaze:1',
    source: 'catalogue',
    text: 'Which channel first showed Red Dwarf?',
    answer: 'BBC Two',
    struck: null,
  },
  {
    id: 'tta:a1',
    source: 'trivia',
    text: 'Who presented Blockbusters?',
    answer: 'Bob Holness',
    struck: { why: 'too easy', struck_at: '2026-11-17T10:00:00Z' },
  },
];

function fake(rows0: QuizRow[] = ROWS) {
  const calls: unknown[][] = [];
  let rows = structuredClone(rows0);
  const api: QuizApi = {
    getQuiz: () => Promise.resolve({ rows: structuredClone(rows) }),
    postQuizStrike: (id, why) => {
      calls.push(['strike', id, why]);
      rows = rows.map((r) => (r.id === id ? { ...r, struck: { why, struck_at: '2026-11-17T11:00:00Z' } } : r));
      return Promise.resolve({ id, struck: true });
    },
    postQuizLift: (id) => {
      calls.push(['lift', id]);
      rows = rows.map((r) => (r.id === id ? { ...r, struck: null } : r));
      return Promise.resolve({ id, lifted: true });
    },
  };
  return { api, calls };
}

async function mounted(rows?: QuizRow[]) {
  const f = fake(rows);
  const page = new QuizPage(f.api);
  document.body.replaceChildren(page.root);
  await page.start();
  const ids = () => Array.from(page.root.querySelectorAll('tbody tr')).map((tr) => tr.getAttribute('data-id'));
  const prompt = page.root.querySelector<HTMLElement>('.prompt')!;
  const button = (label: string) => page.root.querySelector<HTMLButtonElement>(`button[aria-label="${label}"]`)!;
  return { ...f, page, ids, prompt, button };
}

describe('the Quiz page', () => {
  it('searches questions, answers and reasons, by source and struck', () => {
    expect(matching(ROWS, 'holness').map((r) => r.id)).toEqual(['tta:a1']);
    expect(matching(ROWS, 'TOO EASY').map((r) => r.id)).toEqual(['tta:a1']);
    expect(matching(ROWS, '', 'catalogue').map((r) => r.id)).toEqual(['cat:channel:tvmaze:1']);
    expect(matching(ROWS, '', 'all', 'live').map((r) => r.id)).toEqual(['cat:channel:tvmaze:1']);
    expect(matching(ROWS, '', 'all', 'struck').map((r) => r.id)).toEqual(['tta:a1']);
  });

  it('lists each question with its answer, source and strike', async () => {
    const { page, ids } = await mounted();
    expect(ids()).toEqual(['cat:channel:tvmaze:1', 'tta:a1']);
    const cells = Array.from(page.root.querySelectorAll('tbody tr')[1]!.querySelectorAll('td')).map(
      (t) => t.textContent,
    );
    expect(cells.slice(1, 5)).toEqual(['Bob Holness', 'Trivia API', 'too easy (2026-11-17)', 'Lift']);
    expect(page.root.textContent).toContain('2 questions, 1 struck.');
  });

  it(`shows ${SHOWN} at most`, async () => {
    const many = Array.from({ length: SHOWN + 5 }, (_, i) => ({ ...ROWS[0]!, id: `cat:x:${i}` }));
    const { page, ids } = await mounted(many);
    expect(ids()).toHaveLength(SHOWN);
    expect(page.root.textContent).toContain(`Showing the first ${SHOWN}`);
  });

  it('Strike needs why, then strikes it and reads the list again', async () => {
    const { page, calls, prompt, button } = await mounted();
    button('Strike cat:channel:tvmaze:1').click();
    expect(prompt.hidden).toBe(false);
    expect(prompt.textContent).toContain('Strike “Which channel first showed Red Dwarf?”?');
    await page.answer(true);
    expect(prompt.textContent).toContain('Say why it’s struck.');
    expect(calls).toEqual([]);
    (document.getElementById('quiz-why') as HTMLInputElement).value = 'too easy';
    await page.answer(true);
    expect(calls).toEqual([['strike', 'cat:channel:tvmaze:1', 'too easy']]);
    expect(prompt.hidden).toBe(true);
    expect(page.root.textContent).toContain('2 questions, 2 struck.');
  });

  it('Lift asks first: No sends nothing, Yes lifts it', async () => {
    const { page, calls, button } = await mounted();
    button('Lift the strike on tta:a1').click();
    await page.answer(false);
    expect(calls).toEqual([]);
    button('Lift the strike on tta:a1').click();
    await page.answer(true);
    expect(calls).toEqual([['lift', 'tta:a1']]);
    expect(page.root.textContent).toContain('Lifted: Who presented Blockbusters?');
  });
});
