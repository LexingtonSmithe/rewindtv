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

/** The video shop's pages, whose logo reads rewind[VHS] and goes to the shop. */
export const VIDEO_PAGES: readonly string[] = ['video.html', 'vhs.html'];

/** Tabs with a logo of their own: each page's word in rewind[…] and where the logo goes. The Teletext menu's pages are
 * rewind[teletext], and every other page is rewind[tv]; both go to the TV. The project as a whole is rewind[box]. */
export const BRANDS: Readonly<Record<string, { word: string; href: string }>> = {
  ...Object.fromEntries(VIDEO_PAGES.map((p) => [p, { word: 'VHS', href: 'video.html' }])),
  'pc.html': { word: 'pc', href: 'pc.html' },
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

/** Whether a page (or the page it belongs to) is in the header's Teletext menu, read from the header itself. */
function inTeletext(header: string, page: string): boolean {
  const teletext = /<summary>Teletext<\/summary>([\s\S]*?)<\/details>/.exec(header)?.[1] ?? '';
  // Up to the closing quote only: the current page's link also carries aria-current
  return teletext.includes(`href="${PAGE_OF[page] ?? page}"`);
}

/** The logo for this page: rewind[VHS] (to the shop) on the video shop's pages, rewind[pc] on the PC, rewind[teletext]
 * on the Teletext menu's pages, else rewind[tv]. */
export function brand(header: string, page: string): string {
  const own = BRANDS[page] ?? { word: inTeletext(header, page) ? 'teletext' : 'tv', href: 'index.html' };
  return header.replace(
    /(<a class="logo" href=")index\.html(">.*?)rewind\[tv\](<\/a>)/,
    `$1${own.href}$2rewind[${own.word}]$3`,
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
  if (href === 'index.html' || inTeletext(header, page)) return header;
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
