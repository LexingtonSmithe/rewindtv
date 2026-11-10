// @vitest-environment jsdom
// The Excluded page (upload-excludes R4.2–R4.4): the list and its search, excluding by link (asked first, its copies
// listed), and Lift (asked first; N sends nothing).
import { describe, expect, it } from 'vitest';
import type { ExcludeRow } from '../api';
import { matching, ExcludedPage, type ExcludedApi } from './page';

const ROWS: ExcludeRow[] = [
  { identifier: 'fan-edit', reason: 'a fan edit', source: 'hand', set_at: '2026-11-10T09:00:00+00:00', note: null },
  {
    identifier: 'perfect-strangers-S1',
    reason: 'the American programme',
    source: 'file',
    set_at: '2026-11-09T09:00:00+00:00',
    note: 'by name',
  },
];

function fake() {
  const calls: unknown[][] = [];
  let rows = structuredClone(ROWS);
  const api: ExcludedApi = {
    getExcludes: () => Promise.resolve({ rows: structuredClone(rows) }),
    getExcludeCopies: (identifier) => {
      calls.push(['copies', identifier]);
      return Promise.resolve({
        copies: [
          {
            id: 7,
            title_key: 'tvmaze:1',
            title_name: 'Red Dwarf',
            kind: 'show',
            season: 3,
            episode: 1,
            episode_title: 'Backwards',
            file_name: 'a.mp4',
          },
        ],
      });
    },
    postExclude: (link, reason, note) => {
      calls.push(['exclude', link, reason, note]);
      rows = [
        { identifier: 'new-one', reason, source: 'hand', set_at: '2026-11-10T10:00:00+00:00', note: note ?? null },
        ...rows,
      ];
      return Promise.resolve({ identifier: 'new-one', marked: [7] });
    },
    postExcludeLift: (identifier) => {
      calls.push(['lift', identifier]);
      rows = rows.filter((r) => r.identifier !== identifier);
      return Promise.resolve({ identifier, lifted: true });
    },
  };
  return { api, calls };
}

async function mounted() {
  const f = fake();
  const page = new ExcludedPage(f.api);
  document.body.replaceChildren(page.root);
  await page.start();
  const rows = () => Array.from(page.root.querySelectorAll('tbody tr')).map((tr) => tr.querySelector('a')?.textContent);
  const prompt = page.root.querySelector<HTMLElement>('.prompt')!;
  return { ...f, page, rows, prompt };
}

const settle = () => new Promise((r) => setTimeout(r, 0));

describe('the Excluded page', () => {
  it('searches identifiers, reasons and notes', () => {
    expect(matching(ROWS, 'AMERICAN').map((r) => r.identifier)).toEqual(['perfect-strangers-S1']);
    expect(matching(ROWS, 'by name').map((r) => r.identifier)).toEqual(['perfect-strangers-S1']);
    expect(matching(ROWS, ' ')).toHaveLength(2);
  });

  it('lists every exclude, linked to archive.org, with where it came from', async () => {
    const { page, rows } = await mounted();
    expect(rows()).toEqual(['fan-edit', 'perfect-strangers-S1']);
    expect(page.root.querySelector('tbody a')?.getAttribute('href')).toBe('https://archive.org/details/fan-edit');
    const cells = Array.from(page.root.querySelectorAll('tbody tr')[1]!.querySelectorAll('td')).map(
      (t) => t.textContent,
    );
    expect(cells.slice(1, 4)).toEqual(['the American programme · by name', '2026-11-09', 'uploads.json']);
    expect(page.root.textContent).toContain('2 excluded.');
  });

  it('Lift asks first: N sends nothing, Y lifts it and the list is read again', async () => {
    const { page, calls, rows, prompt } = await mounted();
    page.root.querySelector<HTMLButtonElement>('button[aria-label="Lift the exclude on fan-edit"]')!.click();
    expect(prompt.hidden).toBe(false);
    expect(prompt.textContent).toContain('Lift the exclude on fan-edit?');
    await page.answer(false);
    expect(calls).toEqual([]);
    page.root.querySelector<HTMLButtonElement>('button[aria-label="Lift the exclude on fan-edit"]')!.click();
    await page.answer(true);
    expect(calls).toEqual([['lift', 'fan-edit']]);
    expect(rows()).toEqual(['perfect-strangers-S1']);
    expect(page.root.textContent).toContain('Lifted: fan-edit may be found again.');
  });

  it('excluding by link needs why, then asks, naming the copies it marks wrong', async () => {
    const { page, calls, rows, prompt } = await mounted();
    const form = page.root.querySelector('form')!;
    const set = (id: string, value: string) => ((document.getElementById(id) as HTMLInputElement).value = value);
    set('exclude-link', 'https://archive.org/details/new-one');
    form.dispatchEvent(new Event('submit'));
    await settle();
    expect(page.root.textContent).toContain('Say why it’s never to be used.');
    expect(calls).toEqual([]);
    set('exclude-why', 'a fan edit');
    set('exclude-note', 'seen on Red Dwarf');
    form.dispatchEvent(new Event('submit'));
    await settle();
    expect(prompt.textContent).toContain('Marked wrong with it: Red Dwarf 3x1.');
    await page.answer(true);
    expect(calls).toEqual([
      ['copies', 'https://archive.org/details/new-one'],
      ['exclude', 'https://archive.org/details/new-one', 'a fan edit', 'seen on Red Dwarf'],
    ]);
    expect(rows()[0]).toBe('new-one');
    expect(page.root.textContent).toContain('Excluded new-one: 1 copy marked wrong.');
    expect((document.getElementById('exclude-link') as HTMLInputElement).value).toBe('');
  });
});
