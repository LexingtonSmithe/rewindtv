// @vitest-environment jsdom
import { describe, expect, it } from 'vitest';
import type { Block } from './blocks';
import type { PanelInfo } from './panel';
import { boxLine, descriptionNode, panelFacts, programmeDetails } from './programmeDetails';

const show: PanelInfo = {
  show: 'Red Dwarf',
  archive: { id: 'rd-3-2' },
  kind: 'show',
  season: 3,
  episode: 2,
  episodeTitle: 'Marooned',
  episodeSummary: 'Rimmer and Lister are stranded.',
  showSummary: 'Three million years from Earth.',
  aired: '1989-11-21',
  rating: 'PG',
  tags: ['Comedy', 'Sitcom'],
  wikipediaLink: 'https://en.wikipedia.org/wiki/Red_Dwarf',
};

const block = (b: Partial<Block>): Block => ({
  start: 0,
  end: 1800,
  title: 'Red Dwarf',
  chapter: { at: 0, title: 'Red Dwarf', episode: 'Red Dwarf 3x02', info: show },
  slot: { id: 'rd-3-2', file: 'rd.mp4', title: null },
  ...b,
});

describe('programmeDetails', () => {
  it('describes a show as P301 does', () => {
    expect(programmeDetails(block({}))).toMatchObject({
      isFilm: false,
      episode: 'S03 E02 · Marooned',
      description: 'Rimmer and Lister are stranded.',
      source: null,
      aired: 'First aired 21-11-1989',
      rating: 'PG',
      estimateNote: '',
      tags: ['Comedy', 'Sitcom'],
      tapeLink: 'https://archive.org/details/rd-3-2',
      showLink: 'https://en.wikipedia.org/wiki/Red_Dwarf',
    });
  });

  it('numbers a special as season 0, and falls back to the show summary', () => {
    const info = { ...show, season: 0, episode: 1, episodeTitle: 'Smeg Ups', episodeSummary: undefined };
    const d = programmeDetails(block({ chapter: { at: 0, title: 'Red Dwarf', info } }));
    expect(d.episode).toBe('S00 E01 · Smeg Ups');
    expect(d.description).toBe('Three million years from Earth.');
  });

  it('describes a film by its year, and marks an estimated rating', () => {
    const info: PanelInfo = {
      show: 'Zulu',
      archive: { id: 'zulu' },
      kind: 'film',
      year: 1964,
      rating: '15',
      ratingEstimated: true,
      tags: ['War'],
    };
    const d = programmeDetails(block({ title: 'Zulu (1964)', film: true, chapter: { at: 0, title: 'Zulu', info } }));
    expect(d).toMatchObject({ name: 'Zulu', isFilm: true, episode: '', aired: '1964', rating: '15*', year: '1964' });
    expect(d.estimateNote).toContain('estimated');
    expect(boxLine(d)).toBe('Film · 1964 · 15*');
  });

  it('keeps what the guides showed for a programme cut from a tape', () => {
    const d = programmeDetails(
      block({
        title: 'Going for a Song',
        chapter: {
          at: 0,
          title: 'Going for a Song',
          episode: 'Going for a Song: 12 March 1996',
          summary: 'Antiques quiz.',
          source: 'Wikipedia',
          link: 'https://en.wikipedia.org/wiki/Going_for_a_Song',
        },
        slot: { id: 'bbc1-1996', file: 'bbc1.mp4', title: 'BBC One Daytime 1996' },
      }),
    );
    expect(d).toMatchObject({
      episode: '12 March 1996',
      description: 'Antiques quiz.',
      source: { name: 'Wikipedia', link: 'https://en.wikipedia.org/wiki/Going_for_a_Song' },
      tapeLink: 'https://archive.org/details/bbc1-1996',
      rating: '',
    });
    const noSummary = programmeDetails(
      block({
        title: 'Neighbours',
        chapter: { at: 0, title: 'Neighbours' },
        slot: { id: 't', file: 't.mp4', title: 'A tape' },
      }),
    );
    expect(noSummary.description).toBe('From: A tape');
  });

  it('gives a show its episode line in a box', () => {
    expect(boxLine(programmeDetails(block({})))).toBe('S03 E02 · Marooned');
  });
});

describe('the details as markup', () => {
  it('lays out the facts, links and note in P301’s order', () => {
    const nodes = panelFacts(programmeDetails(block({})));
    expect(nodes.map((n) => n.className)).toEqual(['factrow', 'about-tape', 'about-show']);
    expect(nodes[0]!.textContent).toBe('First aired 21-11-1989Rated PGComedy · Sitcom');
    expect(nodes[1]!.querySelector('a')!.href).toBe('https://archive.org/details/rd-3-2');
  });

  it('credits a tape chapter’s summary', () => {
    const d = programmeDetails(
      block({
        chapter: { at: 0, title: 'X', summary: 'About X.', source: 'Wikipedia', link: 'https://example.org/x' },
      }),
    );
    expect(descriptionNode(d).textContent).toBe('About X. — via Wikipedia');
  });
});
