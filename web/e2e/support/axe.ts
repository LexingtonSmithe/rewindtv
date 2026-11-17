// Accessibility checks with axe-core: WCAG 2.2 A and AA, as Playwright sees the page.
import AxeBuilder from '@axe-core/playwright';
import { type Page, expect } from '@playwright/test';

/** The rules axe runs: WCAG 2.0, 2.1 and 2.2 at levels A and AA. */
export const WCAG = ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22a', 'wcag22aa'];

/** Every page of the site, with something on it that shows it has drawn its data. */
export const PAGES = [
  { name: 'TV', path: '/', ready: '#nowTitle' },
  { name: 'TV Guide', path: '/guide.html', ready: '.panel' },
  { name: 'Catalogue', path: '/catalogue.html', ready: '.panel' },
  { name: 'Title', path: '/title.html?t=tvmaze-e2e-red-dwarf', ready: '.panel' },
  { name: 'Games', path: '/games.html', ready: '.panel' },
  { name: 'Quickfire', path: '/quiz.html', ready: '.quiz-card' },
  { name: 'Which came first?', path: '/first.html', ready: '.quiz-title' },
  { name: 'No Signal', path: '/hangman.html', ready: '.quiz-card' },
  { name: 'Stats', path: '/stats.html', ready: '#channels tr' },
  { name: 'Customise', path: '/customise.html', ready: '#themes input' },
  { name: 'About', path: '/about.html', ready: '#rDay' },
  { name: 'Rewind Video', path: '/video.html', ready: 'button.box' },
  { name: 'VCR', path: '/vhs.html', ready: '#noTape' },
  { name: 'Rewind PC', path: '/pc.html', ready: '.icon' },
] as const;

/** One line per failing node: rule, what's wrong and where, so a failure reads without the HTML report. */
function describe(violations: Awaited<ReturnType<AxeBuilder['analyze']>>['violations']): string[] {
  return violations.flatMap((v) =>
    v.nodes.map(
      (n) =>
        `${v.id} (${v.impact ?? 'n/a'}): ${n.target.join(' ')} — ${n.failureSummary?.split('\n')[1]?.trim() ?? v.help}`,
    ),
  );
}

/** Runs axe over the page (or just `rules`) and fails the test with a line per problem. */
export async function expectAccessible(page: Page, opts: { rules?: string[]; label?: string } = {}): Promise<void> {
  const builder = new AxeBuilder({ page }).withTags(WCAG);
  if (opts.rules) builder.withRules(opts.rules);
  const { violations } = await builder.analyze();
  expect(describe(violations), opts.label ?? 'accessibility problems').toEqual([]);
}
