import { describe, expect, it } from 'vitest';
import { brand, fillPartials, markCurrent, presetsOff, type Partials } from '../build/partials';

const partials: Partials = {
  head: '<link rel="icon" />\n',
  header: '<header>\n  <a href="index.html">TV</a>\n  <a href="catalogue.html">Catalogue</a>\n</header>\n',
  footer: '<footer>\n\n  <p>Credit</p>\n</footer>\n',
};
const page = [
  '<head>',
  '    <!-- rewind:head -->',
  '</head>',
  '  <div class="page">',
  '    <!-- rewind:header -->',
  '  </div>',
  '  <!-- rewind:footer -->',
].join('\n');

describe('fillPartials', () => {
  it('puts each partial in at its marker, indented to it', () => {
    expect(fillPartials(page, 'about.html', partials)).toBe(
      [
        '<head>',
        '    <link rel="icon" />',
        '</head>',
        '  <div class="page">',
        '    <header>',
        '      <a href="index.html">TV</a>',
        '      <a href="catalogue.html">Catalogue</a>',
        '    </header>',
        '  </div>',
        '  <footer>',
        '',
        '    <p>Credit</p>',
        '  </footer>',
      ].join('\n'),
    );
  });

  it('refuses a page missing a marker, or carrying one twice', () => {
    expect(() => fillPartials(page.replace('<!-- rewind:footer -->', ''), 'x.html', partials)).toThrow(
      'x.html: needs <!-- rewind:footer --> once, found 0',
    );
    expect(() => fillPartials(`${page}\n<!-- rewind:head -->`, 'x.html', partials)).toThrow('found 2');
  });

  it('refuses a marker with no partial', () => {
    expect(() => fillPartials(`${page}\n<!-- rewind:sidebar -->`, 'x.html', partials)).toThrow(
      'x.html: no partial called sidebar',
    );
  });
});

describe('markCurrent', () => {
  it("marks the page's own button", () => {
    expect(markCurrent(partials.header, 'index.html')).toContain('<a href="index.html" aria-current="page">TV</a>');
  });

  it("marks a title's page as the catalogue", () => {
    const header = markCurrent(partials.header, 'title.html');
    expect(header).toContain('<a href="catalogue.html" aria-current="page">');
    expect(header).not.toContain('index.html" aria-current');
  });

  it('marks nothing for a page with no button', () => {
    expect(markCurrent(partials.header, 'games.html')).toBe(partials.header);
  });
});

describe('brand', () => {
  const header = [
    '<header>',
    '  <a class="logo" href="index.html"><span class="mosaic" aria-hidden="true"><i></i></span>rewind[tv]</a>',
    '  <details class="menu"><summary>Teletext</summary><a href="guide.html">TV Guide</a><a href="games.html">Games</a></details>',
    '</header>',
  ].join('\n');

  it('reads rewind[VHS], and goes to the shop, on the video shop and the VCR', () => {
    for (const page of ['video.html', 'vhs.html']) {
      const out = brand(header, page);
      expect(out).toContain('<a class="logo" href="video.html">');
      expect(out).toContain('</span>rewind[VHS]</a>');
    }
  });

  it('reads rewind[pc], and goes to the PC, on the PC tab', () => {
    const out = brand(header, 'pc.html');
    expect(out).toContain('<a class="logo" href="pc.html">');
    expect(out).toContain('</span>rewind[pc]</a>');
  });

  it("reads rewind[teletext], and still goes to the TV, on the Teletext menu's pages and a game's", () => {
    for (const page of ['guide.html', 'games.html', 'quiz.html']) {
      const out = brand(markCurrent(header, page), page);
      expect(out).toContain('<a class="logo" href="index.html">');
      expect(out).toContain('</span>rewind[teletext]</a>');
    }
  });

  it('is rewind[tv] everywhere else', () => {
    for (const page of ['index.html', 'radio.html']) expect(brand(header, page)).toBe(header);
  });
});

describe('presetsOff', () => {
  const header =
    '<nav><a href="index.html">TV</a><a href="video.html">Video</a>' +
    '<details class="menu"><summary>Teletext</summary><div class="menu-items">' +
    '<a href="guide.html">TV Guide</a><a href="catalogue.html">Catalogue</a><a href="about.html">About</a></div></details>' +
    '<details class="menu" id="profileMenu"><summary>Classic</summary></details></nav>';
  const off = '<details class="menu off" id="profileMenu" aria-disabled="true">';

  it('leaves presets on for the TV and the Teletext pages (a title page counts as the catalogue)', () => {
    for (const page of ['index.html', 'guide.html', 'catalogue.html', 'title.html', 'about.html'])
      expect(presetsOff(header, page)).toBe(header);
  });

  it("turns them off on the video shop's pages and on any tab added later", () => {
    for (const page of ['video.html', 'vhs.html', 'pc.html', 'radio.html'])
      expect(presetsOff(header, page)).toContain(off);
  });

  it('gives a page put in the Teletext menu its presets', () => {
    const more = header.replace('</div></details>', '<a href="radio.html">Radio</a></div></details>');
    expect(presetsOff(more, 'radio.html')).toBe(more);
  });
});
