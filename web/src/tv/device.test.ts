import { describe, expect, it } from 'vitest';
import { SITE, mediaInfo, tabTitle } from './device';

describe('the TV on its device', () => {
  it("names what's on in the tab once tuned in, and only the site before", () => {
    expect(tabTitle(true, 3, 'Bergerac')).toBe('▶ 3 · Bergerac · rewind[tv]');
    expect(tabTitle(false, 3, 'Bergerac')).toBe(SITE);
  });

  it('gives the media controls the programme, the channel and the site', () => {
    expect(mediaInfo(2, 'BBC Two', 'Red Dwarf')).toEqual({
      title: 'Red Dwarf',
      artist: '2 · BBC Two',
      album: 'rewind[tv]',
    });
  });
});
