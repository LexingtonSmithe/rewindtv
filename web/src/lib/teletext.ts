// Teletext page numbers (owner, 17 Nov 2026): type a page's three digits and go there, as on a teletext set. On the TV,
// where the digits change channel, press T first (a set's TEXT button); elsewhere just type. A small box shows the
// number as it's typed ("P30-"); a number with no page says so.

/** Every page with a number, and where it is. P100 is teletext's index: the TV. */
export const PAGES: Readonly<Record<number, string>> = {
  100: 'index.html',
  196: 'about.html#p196',
  197: 'about.html#p197',
  198: 'about.html#p198',
  199: 'about.html',
  200: 'stats.html',
  301: 'index.html',
  302: 'index.html',
  303: 'guide.html',
  304: 'catalogue.html',
  305: 'catalogue.html',
  400: 'customise.html',
  500: 'games.html',
  501: 'quiz.html',
  502: 'first.html',
  503: 'hangman.html',
  600: 'pc.html',
};

export type Typed = { typed: string; page: number | null };

/** The number so far after another key: a digit adds to it, and the third digit finishes it (`page` set). */
export function typeDigit(typed: string, key: string): Typed {
  if (!/^\d$/.test(key)) return { typed, page: null };
  const now = (typed + key).slice(0, 3);
  return { typed: now, page: now.length === 3 ? Number(now) : null };
}

/** How the box shows a number being typed: "P3--", "P30-", "P303". */
export const shown = (typed: string): string => `P${typed.padEnd(3, '-')}`;

let needsText = false;
let entering = false;
let typed = '';
let box: HTMLElement | null = null;
let boxTimer: number | undefined;

/** Whether a page number is being typed (the TV leaves its digit keys alone meanwhile). */
export const typingPage = (): boolean => entering || typed.length > 0;

/** On the TV the digits change channel, so a page number follows T there. Called by the TV page. */
export function pageNumbersAfterText(): void {
  needsText = true;
}

function showBox(text: string, linger = 2500): void {
  if (!box) {
    box = document.createElement('p');
    box.className = 'pg-entry';
    box.setAttribute('role', 'status');
    document.body.append(box);
  }
  box.textContent = text;
  box.hidden = false;
  clearTimeout(boxTimer);
  boxTimer = window.setTimeout(stop, linger);
}

function stop(): void {
  entering = false;
  typed = '';
  if (box) box.hidden = true;
}

/** The page-number keys, once per page (from headerMenu). */
export function installPageKeys(): void {
  document.addEventListener('keydown', (e) => {
    const target = e.target as HTMLElement;
    if (e.ctrlKey || e.metaKey || e.altKey || target.matches?.('input, textarea, select, [contenteditable]')) return;
    if (e.key === 'Escape' && typingPage()) {
      stop();
      return;
    }
    if (needsText && !entering && typed === '') {
      if (e.key.toLowerCase() !== 't') return;
      entering = true;
      e.preventDefault();
      showBox(shown(''));
      return;
    }
    const next = typeDigit(typed, e.key);
    if (next.typed === typed) return; // (not a digit)
    e.preventDefault();
    e.stopImmediatePropagation();
    typed = next.typed;
    if (next.page === null) return showBox(shown(typed));
    const to = PAGES[next.page];
    if (!to) return showBox(`${shown(typed)} NOT FOUND`);
    showBox(shown(typed));
    location.href = to;
  });
}
