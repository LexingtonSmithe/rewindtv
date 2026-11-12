// The parts every page shares (head, header, footer) are written once, in web/partials/, and put into each page at
// build time (and by the dev server) where it says <!-- rewind:head -->, <!-- rewind:header --> or
// <!-- rewind:footer -->. Spec: .kiro/specs/page-layout (R2). Pure, so it can be tested without files.

export const PARTS = ['head', 'header', 'footer'] as const;
export type Part = (typeof PARTS)[number];
export type Partials = Record<Part, string>;

/** Pages that belong to another page's button: a title's page is part of the catalogue, the VCR of the video shop. */
export const PAGE_OF: Readonly<Record<string, string>> = { 'title.html': 'catalogue.html', 'vhs.html': 'video.html' };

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

/** Puts the shared parts into one page. Every page must carry each marker exactly once. */
export function fillPartials(html: string, page: string, partials: Partials): string {
  for (const part of PARTS) {
    const count = html.split(`<!-- rewind:${part} -->`).length - 1;
    if (count !== 1) throw new Error(`${page}: needs <!-- rewind:${part} --> once, found ${count}`);
  }
  return html.replace(MARKER, (_marker, by: string, name: string) => {
    if (!(PARTS as readonly string[]).includes(name)) throw new Error(`${page}: no partial called ${name}`);
    const part = name as Part;
    const text = part === 'header' ? markCurrent(partials.header, page) : partials[part];
    return indent(text, by);
  });
}
