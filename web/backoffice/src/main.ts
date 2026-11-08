// The back office's "add by link" page (back-office design 4): the steps top to bottom, each opening when the one
// above is settled, over one App.
import { App, type StepName } from './app';
import { BackupNotice } from './backup';
import { el, fill, show } from './dom';
import { KindStep } from './steps/kind';
import { LabelsStep } from './steps/labels';
import { LinkStep } from './steps/link';
import { ListingStep } from './steps/listing';
import { PromptView } from './steps/prompt';
import { ReviewStep } from './steps/review';
import { SavedView } from './steps/saved';
import { SpotStep } from './steps/spot';
import './style.css';

const app = new App();
const backup = new BackupNotice();
const steps: [StepName, { root: HTMLElement; update: (v: typeof app.view) => void }][] = [
  ['link', new LinkStep(app)],
  ['kind', new KindStep(app)],
  ['listing', new ListingStep(app)],
  ['labels', new LabelsStep(app)],
  ['spot', new SpotStep(app)],
  ['review', new ReviewStep(app)],
];
const saved = new SavedView(app);
const prompt = new PromptView(app);
const message = el('p', { class: 'warning', 'aria-live': 'assertive' });

const root = document.getElementById('app')!;
fill(
  root,
  el('h1', {}, 'Back office: add by link'),
  backup.root,
  message,
  ...steps.map(([, step]) => step.root),
  saved.root,
);
document.body.append(prompt.root);

app.subscribe((view) => {
  const open = app.openSteps(view);
  for (const [name, step] of steps) {
    show(step.root, open.has(name) && !view.saved);
    if (open.has(name)) step.update(view);
  }
  backup.update(view);
  saved.update(view);
  prompt.update(view);
  fill(message, view.message ?? '');
  show(message, !!view.message);
});

void app.start();
