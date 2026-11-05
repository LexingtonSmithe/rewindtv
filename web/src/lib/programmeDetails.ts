// What the guides say about a programme, from the same PanelInfo P301 reads (lib/panel.ts), so P301, P302 and the
// full guide never disagree. A programme with no info (one cut from an off-air tape) keeps what the guides showed
// before: its episode label, and the chapter's summary or the tape it's from. Spec: .kiro/specs/guide-details.
import type { Block } from './blocks';
import { el } from './dom';
import { episodeOf } from './format';
import { panelView } from './panel';

export interface Details {
  /** The programme's name as P301 gives it ("Zulu", its year beside it); a no-info one keeps the guide's title */
  name: string;
  isFilm: boolean;
  /** "S03 E02 · Marooned", or the upload's episode label for a programme with no info */
  episode: string;
  description: string;
  /** Where a no-info description came from ("Wikipedia") and its link; the catalogue's needs no credit line */
  source: { name: string; link: string } | null;
  /** "First aired 14-11-1989", or a film's year */
  aired: string;
  /** "12*" (estimated) or "PG"; empty when there's none */
  rating: string;
  estimateNote: string;
  tags: string[];
  /** The copy's archive.org page */
  tapeLink: string;
  /** Its Wikipedia page, or empty */
  showLink: string;
  /** Its year, for a film's box line */
  year: string;
}

/** The details of a programme the guides show. Breaks and closedowns aren't programmes: don't ask about those. */
export function programmeDetails(b: Block): Details {
  const info = b.chapter.info;
  if (info) {
    const v = panelView(info);
    return {
      name: v.show,
      isFilm: v.isFilm,
      episode: [v.number, v.episodeTitle].filter(Boolean).join(' · '),
      description: v.description,
      source: null,
      aired: v.aired && (v.isFilm ? v.aired : `First aired ${v.aired}`),
      rating: v.rating,
      estimateNote: v.estimateNote,
      tags: v.tags,
      tapeLink: v.tapeLink,
      showLink: v.showLink,
      year: info.year ? String(info.year) : '',
    };
  }
  const c = b.chapter;
  return {
    name: b.title,
    isFilm: !!b.film,
    episode: episodeOf(b.title, c.episode),
    description: c.summary || (b.slot && !b.film && b.slot.title ? `From: ${b.slot.title}` : ''),
    source: c.summary && c.source ? { name: c.source, link: c.link || '#' } : null,
    aired: '',
    rating: '',
    estimateNote: '',
    tags: [],
    tapeLink: b.slot?.id ? `https://archive.org/details/${b.slot.id}` : '',
    showLink: '',
    year: '',
  };
}

/** A box's second line in the full guide: "S03 E02 · Marooned", or "Film · 1964 · PG" for a film. */
export function boxLine(d: Details): string {
  return d.isFilm ? ['Film', d.year, d.rating].filter(Boolean).join(' · ') : d.episode;
}

/** A link that opens in a new tab. */
function out(text: string, href: string): HTMLAnchorElement {
  const a = el('a', '', text);
  a.href = href;
  a.target = '_blank';
  a.rel = 'noopener';
  return a;
}

/** The description, with "— via Wikipedia" when it came from a chapter's summary. */
export function descriptionNode(d: Details, className = 'sum'): HTMLElement {
  const p = el('p', className, d.description);
  if (d.source) {
    const small = el('small', '', ' — via ');
    small.append(out(d.source.name, d.source.link));
    p.append(small);
  }
  return p;
}

/**
 * The rest of P301's details, in its order and wording, for a box under the description: first aired and rating
 * beside the tags, the tape and show links, and the note on an estimated rating.
 */
export function panelFacts(d: Details): HTMLElement[] {
  const row = el('div', 'factrow');
  const facts = el('div', 'facts');
  if (d.aired) facts.append(el('div', '', d.aired));
  if (d.rating) facts.append(el('div', '', `Rated ${d.rating}`));
  row.append(facts, el('div', 'tags', d.tags.join(' · ')));
  const nodes: HTMLElement[] = [row];
  if (d.tapeLink) {
    const tape = el('div', 'about-tape', 'About this tape: ');
    tape.append(out('Archive.org', d.tapeLink));
    nodes.push(tape);
  }
  if (d.showLink) {
    const show = el('div', 'about-show', 'About this show: ');
    show.append(out('Wikipedia', d.showLink));
    nodes.push(show);
  }
  if (d.estimateNote) nodes.push(el('div', 'estimate-note', d.estimateNote));
  return nodes;
}
