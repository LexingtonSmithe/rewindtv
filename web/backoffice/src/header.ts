// The back office's header bar, on every page: its name, and a button for each page (the one shown marked).
import { el } from './dom';

export type Page = 'add' | 'titles' | 'excluded' | 'reports' | 'quiz';

const PAGES: [Page, string, string][] = [
  ['add', './index.html', 'Add a title'],
  ['titles', './titles.html', 'Titles'],
  ['excluded', './excluded.html', 'Excluded'],
  ['reports', './reports.html', 'Reports'],
  ['quiz', './quiz.html', 'Quiz'],
];

export function pageHeader(current: Page): HTMLElement {
  return el(
    'header',
    { class: 'bar' },
    el('span', { class: 'brand' }, 'rewind[box]', el('span', { class: 'sub' }, ' back office')),
    el(
      'nav',
      { class: 'pages', 'aria-label': 'Pages' },
      ...PAGES.map(([page, href, name]) =>
        el(
          'a',
          { href, class: page === current ? 'page current' : 'page', 'aria-current': page === current ? 'page' : null },
          name,
        ),
      ),
    ),
  );
}
