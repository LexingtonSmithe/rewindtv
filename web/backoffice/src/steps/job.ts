// The copy search as it runs, and what it found (R7.4, R7.5): its lines, how far it has got, then the episodes now
// with a copy (a film's copy); when it found none, the question that opens the link box.
import type { View } from '../app';
import { el, fill } from '../dom';
import { clockText } from '../text';
import type { JobView } from '../types';

export const NO_COPIES = 'Unable to find copies, do you have a link you would like to attach to this programme data?';

export function progressLine(job: JobView): string {
  const p = job.progress;
  const count = p.total ? `${p.done} of ${p.total} ${p.what}` : p.what;
  const uploads = p.uploads ? ` · ${p.uploads} uploads` : '';
  return [count, uploads].join('') + ` · ${clockText(job.seconds)}`;
}

/** "1st", "2nd", "3rd", "11th", "22nd". */
export function ordinal(n: number): string {
  const teen = n % 100 >= 11 && n % 100 <= 13;
  const end = teen ? 'th' : (({ 1: 'st', 2: 'nd', 3: 'rd' } as Record<number, string>)[n % 10] ?? 'th');
  return `${n}${end}`;
}

/** A queued job's line (R7.10): "Waiting: next in the queue." or "Waiting: 3rd in the queue." */
export function waitingLine(job: JobView): string {
  const p = job.position ?? 1;
  return `Waiting: ${p === 1 ? 'next' : ordinal(p)} in the queue.`;
}

export function resultLines(view: View): string[] {
  const job = view.job;
  if (!job) return [];
  if (job.state === 'queued') return [waitingLine(job), 'You can add another title while it waits.'];
  if (job.state === 'cancelled') return ['Taken out of the queue: nothing was searched for.'];
  if (job.state === 'failed') return [`The search stopped: ${job.error ?? 'something went wrong'}.`];
  const r = job.result;
  if (job.state !== 'done' || !r) return [];
  const c = r.coverage;
  const lines: string[] = [];
  if (r.status === 'held') lines.push(`${r.name} is already held in full: nothing was searched for.`);
  else if (r.copies_added)
    lines.push(`${r.name}: ${r.copies_added} ${r.copies_added === 1 ? 'copy' : 'copies'} saved.`);
  if (c.kind === 'show' && c.listed) {
    lines.push(`Episodes with a copy: ${c.with_copy} of ${c.listed}.`);
    for (const s of c.by_series ?? []) lines.push(`Series ${s.series}: ${s.with_copy} of ${s.listed}`);
  } else if (c.kind !== 'show') {
    lines.push(`${c.copies} ${c.copies === 1 ? 'copy' : 'copies'} to play.`);
  }
  if (r.copies_added === 0 && r.status !== 'held') lines.push(NO_COPIES);
  return lines;
}

export class JobPanel {
  readonly root: HTMLElement;
  private readonly lines: HTMLElement;
  private readonly progress: HTMLElement;
  private readonly result: HTMLElement;

  constructor() {
    this.lines = el('ul', { class: 'lines' });
    this.progress = el('p', { class: 'note', 'aria-live': 'polite' });
    this.result = el('div', { 'aria-live': 'polite' });
    this.root = el(
      'section',
      { class: 'step', id: 'step-job' },
      el('h2', {}, 'Searching for copies'),
      this.lines,
      this.progress,
      this.result,
    );
  }

  update(view: View): void {
    const job = view.job;
    if (!job) return;
    fill(this.lines, ...job.lines.map((l) => el('li', {}, l)));
    fill(this.progress, job.state === 'running' ? progressLine(job) : '');
    fill(this.result, ...resultLines(view).map((l) => el('p', { class: l === NO_COPIES ? 'warning' : '' }, l)));
    if (view.mode === 'held' && !view.held?.listing && job.result?.copies_added === 0) {
      this.result.append(
        el('p', { class: 'note' }, 'Links for a title with no listing are managed on their own page.'),
      );
    }
  }
}
