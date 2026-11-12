// @vitest-environment jsdom
// The Reports page: open reports first, filtered and searched; resolving asks first (N sends nothing); the level is
// only offered once measured; checks and pulls run as jobs and say what they found.
import { describe, expect, it } from 'vitest';
import type { ReportUpload, ResolveBody } from '../api';
import type { JobView } from '../types';
import { ReportsPage, shown, suggested, type ReportsApi } from './page';

const REPORT = {
  n: 1,
  report: 'broken:freezes',
  said: 'Broken: Freezes',
  channel: 3,
  where: 'ITV',
  at: 75,
  at_text: '1:15',
  when: '2026-11-02T12:00:00Z',
  video: 'https://archive.org/download/rd/a.mp4#t=75',
  outcome: null,
  handled: null,
};

const UPLOADS: ReportUpload[] = [
  {
    id: 'rd',
    file: 'a.mp4',
    title: 'Red Dwarf III',
    link: 'https://archive.org/details/rd',
    duration: 1800,
    marks: { held: true, broken: null, nsfw: false, lufs: -30 },
    copies: [
      {
        id: 7,
        title_key: 'tvmaze:1',
        title_name: 'Red Dwarf',
        kind: 'show',
        season: 3,
        episode: 1,
        episode_title: 'Backwards',
      },
    ],
    open: 2,
    latest: '2026-11-02T12:00:00Z',
    measured: null,
    reasons: [
      {
        reason: 'broken',
        label: 'Broken',
        open: 1,
        viewers: 1,
        latest: REPORT.when,
        outcome: null,
        handled: null,
        reports: [REPORT],
      },
      {
        reason: 'quality',
        label: 'Quality',
        open: 1,
        viewers: 1,
        latest: REPORT.when,
        outcome: null,
        handled: null,
        reports: [{ ...REPORT, n: 2, report: 'quality:sound', said: 'Quality: Sound' }],
      },
    ],
  },
  {
    id: 'old',
    file: 'b.mp4',
    title: 'Old one',
    link: 'https://archive.org/details/old',
    duration: 1800,
    marks: { held: true, broken: null, nsfw: true, lufs: null },
    copies: [],
    open: 0,
    latest: '2026-11-01T12:00:00Z',
    measured: null,
    reasons: [
      {
        reason: 'nsfw',
        label: 'NSFW',
        open: 0,
        viewers: 1,
        latest: REPORT.when,
        outcome: 'marked NSFW',
        handled: '2026-11-03T09:00:00+00:00',
        reports: [{ ...REPORT, n: 3, report: 'nsfw:gore', said: 'NSFW: Gore', outcome: 'marked NSFW', handled: 'x' }],
      },
    ],
  },
];

function job(result: Record<string, unknown>, state: JobView['state'] = 'done'): JobView {
  return {
    id: '1',
    label: 'x',
    name: 'x',
    state,
    position: null,
    lines: [],
    progress: { what: '', done: 0, total: null, uploads: 0 },
    seconds: 0,
    result: result as unknown as JobView['result'],
    error: state === 'failed' ? 'is wrangler logged in?' : null,
  };
}

function fake() {
  const calls: unknown[][] = [];
  let uploads = structuredClone(UPLOADS);
  let next: JobView = job({});
  const api: ReportsApi = {
    getReports: () => Promise.resolve({ uploads: structuredClone(uploads) }),
    postReportsPull: () => {
      calls.push(['pull']);
      return Promise.resolve({ job: '1' });
    },
    postReportCheck: (id, file) => {
      calls.push(['check', id, file]);
      return Promise.resolve({ job: '1' });
    },
    postReportMeasure: (id, file) => {
      calls.push(['measure', id, file]);
      uploads = uploads.map((u) => (u.id === id ? { ...u, measured: -18 } : u));
      return Promise.resolve({ job: '1' });
    },
    postReportResolve: (body: ResolveBody) => {
      calls.push(['resolve', body]);
      uploads = uploads.map((u) =>
        u.id === body.id ? { ...u, open: u.open - 1, reasons: u.reasons.filter((r) => r.reason !== body.reason) } : u,
      );
      return Promise.resolve({ outcome: 'removed: never loads', resolved: [1], revived: [], uploads });
    },
    getJob: () => Promise.resolve({ job: next }),
  };
  return { api, calls, setJob: (j: JobView) => (next = j) };
}

async function mounted() {
  const f = fake();
  const page = new ReportsPage(f.api, { pollDelay: 0 });
  document.body.replaceChildren(page.root);
  await page.start();
  const prompt = page.root.querySelector<HTMLElement>('.prompt')!;
  const button = (text: string, within: ParentNode = page.root) =>
    Array.from(within.querySelectorAll<HTMLButtonElement>('button')).find((b) => b.textContent?.startsWith(text))!;
  const reason = (label: string) =>
    Array.from(page.root.querySelectorAll('details')).find((d) =>
      d.querySelector('summary')?.textContent?.startsWith(label),
    )!;
  return { ...f, page, prompt, button, reason };
}

describe('the Reports page', () => {
  it('shows open uploads, resolved ones or all, searched by title, file and copy', () => {
    expect(shown(UPLOADS, 'open', '').map((u) => u.id)).toEqual(['rd']);
    expect(shown(UPLOADS, 'resolved', '').map((u) => u.id)).toEqual(['old']);
    expect(shown(UPLOADS, 'all', 'B.MP4').map((u) => u.id)).toEqual(['old']);
    expect(shown(UPLOADS, 'all', 'red dwarf').map((u) => u.id)).toEqual(['rd']);
    expect([suggested('broken'), suggested('incorrect_data'), suggested('site')]).toEqual([
      'remove',
      'wrong',
      'dismiss',
    ]);
  });

  it('lists each open reason with its reports and what the copy plays as', async () => {
    const { page } = await mounted();
    expect(page.root.textContent).toContain('Plays as: Red Dwarf 3x1 “Backwards”');
    expect(page.root.textContent).toContain('Broken: 1 open, 1 viewer');
    expect(page.root.textContent).not.toContain('Old one');
    page.setFilter('resolved');
    expect(page.root.textContent).toContain('NSFW: resolved, marked NSFW (2026-11-03 09:00)');
  });

  it('resolving asks first: N sends nothing, Y sends the why and redraws', async () => {
    const { page, calls, prompt, button, reason } = await mounted();
    const broken = reason('Broken');
    const why = broken.querySelector<HTMLInputElement>('input')!;
    why.value = 'never loads';
    why.dispatchEvent(new Event('input'));
    button('Remove the file', broken).click();
    expect(prompt.hidden).toBe(false);
    expect(prompt.textContent).toContain('Remove a.mp4 (Broken, 1 report): never loads?');
    await page.answer(false);
    expect(calls).toEqual([]);
    button('Remove the file', reason('Broken')).click();
    await page.answer(true);
    expect(calls).toEqual([
      ['resolve', { id: 'rd', file: 'a.mp4', reason: 'broken', action: 'remove', why: 'never loads', copy_id: null }],
    ]);
    expect(page.root.textContent).toContain('a.mp4, Broken: removed: never loads.');
    expect(reason('Broken')).toBeUndefined();
  });

  it('offers the level only once the sound is measured', async () => {
    const { page, button, reason, setJob } = await mounted();
    expect(button('Set the level', reason('Quality')).disabled).toBe(true);
    setJob(job({ lufs: -18, on_file: -30 }));
    await page.check(UPLOADS[0]!, 'measure');
    expect(page.root.textContent).toContain('Measures -18.0 LUFS (on file: -30.0 LUFS).');
    const set = button('Set the level', reason('Quality'));
    expect(set.disabled).toBe(false);
    expect(set.textContent).toBe('Set the level to -18.0 LUFS');
  });

  it('checking the file says what it found; a failed pull says why', async () => {
    const { page, calls, setJob } = await mounted();
    setJob(job({ verdict: 'broken', why: 'archive.org answers 404' }));
    await page.check(UPLOADS[0]!, 'check');
    expect(page.root.textContent).toContain('Broken: archive.org answers 404');
    setJob(job({}, 'failed'));
    await page.getNew();
    expect(page.root.textContent).toContain('is wrangler logged in?');
    setJob(job({ pulled: 2 }));
    await page.getNew();
    expect(page.root.textContent).toContain('2 new reports.');
    expect(calls.filter((c) => c[0] === 'pull')).toHaveLength(2);
  });
});
