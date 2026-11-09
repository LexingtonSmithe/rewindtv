// The back office's page (back-office design 4, revised by R7): find the title, then its form and, where a link is
// part of the request, the link and the episode; review; then save, or save the information and search for copies.
// Each step shows when the one above is settled, over one App.
import { App, type StepName, type View } from './app';
import { BackupNotice } from './backup';
import { el, fill, show } from './dom';
import { pageHeader } from './header';
import { FindStep } from './steps/find';
import { HeldView } from './steps/held';
import { JobPanel } from './steps/job';
import { KindStep } from './steps/kind';
import { LabelsStep } from './steps/labels';
import { LinkStep } from './steps/link';
import { PromptView } from './steps/prompt';
import { QueuePanel } from './steps/queue';
import { ReviewStep } from './steps/review';
import { SavedView } from './steps/saved';
import { SpotStep } from './steps/spot';
import { isActive } from './types';
import './style.css';

const app = new App();
const backup = new BackupNotice();
const queue = new QueuePanel(app);
const steps: [StepName, { root: HTMLElement; update: (v: View) => void }][] = [
  ['find', new FindStep(app)],
  ['held', new HeldView(app)],
  ['kind', new KindStep(app)],
  ['labels', new LabelsStep(app)],
  ['link', new LinkStep(app)],
  ['spot', new SpotStep(app)],
  ['review', new ReviewStep(app)],
  ['job', new JobPanel()],
];
const saved = new SavedView(app);
const prompt = new PromptView(app);
const message = el('p', { class: 'warning', 'aria-live': 'assertive' });
const againButton = el('button', { type: 'button', onclick: () => app.addAnother() }, 'Start again');
const again = el('p', {}, againButton);

const root = document.getElementById('app')!;
fill(
  root,
  el('h1', {}, 'Add a title'),
  backup.root,
  queue.root,
  message,
  ...steps.map(([, step]) => step.root),
  saved.root,
  again,
);
document.body.prepend(pageHeader('add'));
document.body.append(prompt.root);

app.subscribe((view) => {
  const open = app.openSteps(view);
  for (const [name, step] of steps) {
    show(step.root, open.has(name) && !view.saved);
    if (open.has(name)) step.update(view);
  }
  backup.update(view);
  queue.update(view);
  saved.update(view);
  prompt.update(view);
  fill(message, view.message ?? '');
  show(message, !!view.message);
  show(again, view.mode !== 'find' && !view.saved);
  // (a search started for this title carries on in the queue: the owner can go on to the next)
  fill(againButton, isActive(view.job) ? 'Add another title' : 'Start again');
});

void app.start();
