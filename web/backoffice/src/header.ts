// The back office's header bar, on both pages: its name, and a button for each page (the one shown marked).
import { el } from './dom';

export type Page = 'add' | 'values';

const PAGES: [Page, string, string][] = [
  ['add', './index.html', 'Add a title'],
  ['values', './values.html', 'Title values'],
];

export function pageHeader(current: Page): HTMLElement {
  return el(
    'header',
    { class: 'bar' },
    el('span', { class: 'brand' }, 'REWIND TV', el('span', { class: 'sub' }, ' back office')),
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
