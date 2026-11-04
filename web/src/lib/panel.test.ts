import { describe, expect, it } from 'vitest';
import { ESTIMATE_NOTE, fmtAired, fmtNumber, panelView } from './panel';

const archive = { id: 'x', description: 'Off the telly' };

describe('panel', () => {
  it('writes dates day first', () => {
    expect(fmtAired('1988-03-14')).toBe('14-03-1988');
    expect(fmtAired('1988')).toBe('');
    expect(fmtAired(undefined)).toBe('');
  });

  it('numbers seasons and episodes', () => {
    expect(fmtNumber(2, 5)).toBe('S02 E05');
    expect(fmtNumber(undefined, undefined)).toBe('');
    expect(fmtNumber(1)).toBe('S01');
  });

  it("prefers the episode summary, then the show's, then nothing", () => {
    expect(panelView({ show: 'A', episodeSummary: 'ep', showSummary: 'show', archive }).description).toBe('ep');
    expect(panelView({ show: 'A', showSummary: 'show', archive }).description).toBe('show');
    expect(panelView({ show: 'A', archive }).description).toBe('');
    expect(panelView({ kind: 'film', show: 'F', archive }).isFilm).toBe(true);
  });

  it("falls back from the episode's date to the title's year", () => {
    expect(panelView({ show: 'A', aired: '1991-09-26', year: 1990, archive }).aired).toBe('26-09-1991');
    expect(panelView({ show: 'A', year: 1990, archive }).aired).toBe('1990');
    expect(panelView({ show: 'A', archive }).aired).toBe('');
    expect(panelView({ kind: 'film', show: 'F', aired: '1969-06-02', year: 1969, archive }).aired).toBe('1969');
  });

  it('links the tape and leaves the show link empty when there is no page', () => {
    const v = panelView({ show: 'A', archive });
    expect(v.tapeLink).toBe('https://archive.org/details/x');
    expect(v.showLink).toBe('');
  });

  it('stars an estimated rating and brings up the disclaimer', () => {
    const estimated = panelView({ show: 'A', rating: 'PG', ratingEstimated: true, archive });
    expect(estimated.rating).toBe('PG*');
    expect(estimated.estimateNote).toBe(ESTIMATE_NOTE);

    const confirmed = panelView({ show: 'A', rating: 'PG', archive });
    expect(confirmed.rating).toBe('PG');
    expect(confirmed.estimateNote).toBe('');

    // No rating: no star, no disclaimer, even if the flag is somehow set.
    const none = panelView({ show: 'A', ratingEstimated: true, archive });
    expect(none.rating).toBe('');
    expect(none.estimateNote).toBe('');
  });
});
