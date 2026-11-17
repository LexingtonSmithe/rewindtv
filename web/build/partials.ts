// The parts every page shares (head, header, footer) are written once, in web/partials/, and put into each page at
// build time (and by the dev server) where it says <!-- rewind:head -->, <!-- rewind:header --> or
// <!-- rewind:footer -->. Spec: .kiro/specs/page-layout (R2). Pure, so it can be tested without files.

export const PARTS = ['head', 'header', 'footer'] as const;
export type Part = (typeof PARTS)[number];
export type Partials = Record<Part, string>;

/** Pages that belong to another page's button: a title's page is part of the catalogue, the VCR of the video shop, a
 * game of Games. */
export const PAGE_OF: Readonly<Record<string, string>> = {
  'title.html': 'catalogue.html',
  'vhs.html': 'video.html',
  'quiz.html': 'games.html',
  'first.html': 'games.html',
  'hangman.html': 'games.html',
};

/** The video shop's pages, whose logo reads REWIND VIDEO and goes to the shop; every other page is REWIND TV. */
export const VIDEO_PAGES: readonly string[] = ['video.html', 'vhs.html'];

/** Tabs with a logo of their own: each page's word after REWIND and where the logo goes. Every other page is REWIND TV. */
export const BRANDS: Readonly<Record<string, { word: string; href: string }>> = {
  ...Object.fromEntries(VIDEO_PAGES.map((p) => [p, { word: 'VIDEO', href: 'video.html' }])),
  'pc.html': { word: 'PC', href: 'pc.html' },
};

const MARKER = /^([ \t]*)<!-- rewind:([a-z]+) -->[ \t]*$/gm;

/** Indents every non-blank line of a partial to the marker's depth. */
function indent(text: string, by: string): string {
  return text
    .trimEnd()
    .split('\n')
    .map((line) => (line.trim() ? by + line : ''))
    .join('\n');
}

/** Marks the header's link to this page (or the page it belongs to) as the current one. */
export function markCurrent(header: string, page: string): string {
  const href = PAGE_OF[page] ?? page;
  return header.replace(`<a href="${href}">`, `<a href="${href}" aria-current="page">`);
}

/** The logo for this page: REWIND VIDEO (to the shop) on the video shop's pages, REWIND PC on the PC, else REWIND TV. */
export function brand(header: string, page: string): string {
  const own = BRANDS[page];
  if (!own) return header;
  return header.replace(
    /(<a class="logo" href=")index\.html(">.*?)REWIND TV(<\/a>)/,
    `$1${own.href}$2REWIND ${own.word}$3`,
  );
}

/**
 * The preset menu, off on every page but the TV's and the Teletext menu's (owner, 17 Nov 2026): presets choose the TV's
 * schedules, and other tabs (the video shop and the VCR) don't use them. It still shows the preset, dimmed, and won't
 * open (lib/dom headerMenu).
 */
export function presetsOff(header: string, page: string): string {
  // On for the TV and the Teletext menu's pages only, read from the header itself, so a tab added later starts with
  // presets off, and a page put in the Teletext menu gets them (owner, 17 Nov 2026).
  const href = PAGE_OF[page] ?? page;
  const teletext = /<summary>Teletext<\/summary>([\s\S]*?)<\/details>/.exec(header)?.[1] ?? '';
  if (href === 'index.html' || teletext.includes(`href="${href}"`)) return header;
  return header.replace(
    '<details class="menu" id="profileMenu">',
    '<details class="menu off" id="profileMenu" aria-disabled="true">',
  );
}

/** Puts the shared parts into one page. Every page must carry each marker exactly once. */
export function fillPartials(html: string, page: string, partials: Partials): string {
  for (const part of PARTS) {
    const count = html.split(`<!-- rewind:${part} -->`).length - 1;
    if (count !== 1) throw new Error(`${page}: needs <!-- rewind:${part} --> once, found ${count}`);
  }
  return html.replace(MARKER, (_marker, by: string, name: string) => {
    if (!(PARTS as readonly string[]).includes(name)) throw new Error(`${page}: no partial called ${name}`);
    const part = name as Part;
    const text = part === 'header' ? presetsOff(brand(markCurrent(partials.header, page), page), page) : partials[part];
    return indent(text, by);
  });
}
