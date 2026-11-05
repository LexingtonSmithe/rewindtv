// One title's page: what it is (its genres, rating and the rest, its summary and links), and what there is of it.
// A show's episodes come a series at a time (a soap's a year at a time), each a line like "Series 3 · 7/20
// episodes" that opens to the episodes, with a tick for each one there's a copy of. From titles/<slug>.json,
// written by tools/catalogue.py tag.
import '../styles/base.css';
import '../styles/catalogue.css';
import '../styles/title.css';
import { byId, el, headerMenu, starButton, startClock } from '../lib/dom';
import { currentProfile, fetchBuildStamp } from '../lib/profile';
import { ensureFreshFavs, epKey, isFav, onFavChange, setShowFav } from '../lib/stars';
import { TYPE_NAMES, type Episode, type EpisodeGroup, type Title, nameKey, titlesUrl } from '../lib/titles';

const presetId = currentProfile().id;

/** The episode discriminator for a title's episode: its title, else "<season>x<number>". */
const episodeEp = (e: Episode): string => epKey(e.title ?? `${e.season}x${e.number}`) ?? `${e.season}x${e.number}`;

/** "15 Feb 1988" */
function fmtDate(iso: string | null): string {
  if (!iso) return '';
  const d = new Date(`${iso}T12:00:00Z`);
  return Number.isNaN(d.getTime())
    ? iso
    : d.toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC' });
}

/** One line of the facts: a label and its value, left out when there's nothing to say. */
function fact(dl: HTMLElement, label: string, value: string | Node | null | undefined): void {
  if (value === null || value === undefined || value === '') return;
  dl.append(el('dt', '', label));
  const dd = el('dd');
  dd.append(value);
  dl.append(dd);
}

function episodeRow(e: Episode, yearly: boolean, key: string): HTMLTableRowElement {
  const tr = el('tr');
  if (!e.available) tr.className = 'missing';
  const star = el('td', 'tick fav');
  star.append(starButton({ presetId, key, ep: episodeEp(e), label: e.title ?? `Episode ${e.number}` }));
  const tick = el('td', 'tick');
  if (e.available && e.watch) {
    const a = el('a', '', '✓');
    a.href = e.watch;
    a.target = '_blank';
    a.rel = 'noopener';
    a.title = 'There is a copy: open it on archive.org';
    a.setAttribute('aria-label', `Episode ${e.number}: there is a copy, open it on archive.org`);
    tick.append(a);
  } else {
    tick.textContent = e.available ? '✓' : '';
    tick.setAttribute('aria-label', e.available ? 'There is a copy' : 'Not found yet');
  }
  const title = el('td', '', e.title ?? '');
  for (const s of e.seasonal) title.append(el('span', 'seasonal', s));
  tr.append(
    star,
    tick,
    // In a soap's year the series number says nothing: its episode number within the year's list does
    el('td', 'n', yearly ? String(e.number) : `${e.season > 0 ? `${e.season}x` : ''}${e.number}`),
    title,
    el('td', 'n date', fmtDate(e.aired)),
  );
  return tr;
}

function group(g: EpisodeGroup, yearly: boolean, key: string): HTMLDetailsElement {
  const d = el('details', 'group');
  const summary = el('summary');
  summary.append(
    el('span', 'label', g.label),
    el('span', 'have', ` · ${g.available}/${g.total} episode${g.total === 1 ? '' : 's'}`),
  );
  const bar = el('span', 'bar');
  bar.setAttribute('aria-hidden', 'true');
  const fill = el('i');
  fill.style.width = `${g.total ? Math.round((g.available / g.total) * 100) : 0}%`;
  bar.append(fill);
  summary.append(bar);
  d.append(summary);
  // The episodes are only drawn when the group is first opened: a soap can list thousands. A show-level favourite
  // change (from the heading toggle) re-ticks the rows, so an open group redraws to follow it.
  const draw = () => {
    const table = el('table', 'episodes');
    const head = el('tr');
    head.append(
      el('th', '', 'Favourite'),
      el('th', '', ''),
      el('th', 'n', '#'),
      el('th', '', 'Title'),
      el('th', 'n', 'First shown'),
    );
    const thead = el('thead');
    thead.append(head);
    const body = el('tbody');
    body.append(...g.episodes.map((e) => episodeRow(e, yearly, key)));
    table.append(thead, body);
    const old = d.querySelector('table');
    if (old) old.replaceWith(table);
    else d.append(table);
  };
  d.addEventListener('toggle', () => {
    if (!d.open || d.querySelector('table')) return;
    draw();
  });
  onFavChange(() => {
    if (d.open) draw();
  });
  return d;
}

function render(t: Title): void {
  document.title = `${t.name} · Rewind TV Catalogue`;
  byId('svc').textContent = TYPE_NAMES[t.type];
  const root = byId('title');
  const key = nameKey(t.name);
  const allEps = (t.groups ?? []).flatMap((g) => g.episodes.map(episodeEp));
  const head = el('div', 'head');
  const h = el('h2', '', t.name);
  if (t.years)
    h.append(el('span', 'years', t.years[0] === t.years[1] ? ` (${t.years[0]})` : ` (${t.years[0]}–${t.years[1]})`));
  // Favourite the whole show/film: ticks every listed episode; removing it clears them.
  const favBtn = starButton({
    presetId,
    key,
    label: t.name,
    onToggle: () => {
      const on = !isFav(presetId, key);
      setShowFav(presetId, key, on, allEps);
      return on;
    },
  });
  favBtn.classList.add('title-fav');
  onFavChange(() => favBtn.setAttribute('aria-pressed', String(isFav(presetId, key))));
  head.append(favBtn, h);
  const tags = el('p', 'tags');
  tags.append(...t.genres.map((g) => el('span', 'tag', g)));
  for (const s of t.subjects) tags.append(el('span', 'tag subject', `about ${s}`));
  head.append(tags);

  const facts = el('dl', 'facts');
  const rating = el('span', `rating r${t.rating.replace('*', '')}`, t.rating);
  if (t.rating_estimated) rating.title = t.estimate_note;
  fact(facts, 'Rating', t.rating ? rating : null);
  fact(facts, 'First shown on', t.first_shown_on);
  fact(facts, 'From', t.countries.join(', '));
  fact(facts, 'Format', t.format);
  fact(facts, 'For', t.audience);
  fact(facts, 'Animated', t.animated ? 'yes' : null);
  if (t.listed !== null && t.listed !== undefined) {
    fact(facts, 'Episodes', `${t.available ?? 0} of ${t.listed} to watch`);
  }

  const parts: Node[] = [head, facts];
  if (t.summary) {
    const p = el('p', 'summary', t.summary);
    if (t.summary_source) {
      const small = el('small', '', ' — via ');
      if (t.summary_link) {
        const a = el('a', '', t.summary_source);
        a.href = t.summary_link;
        a.target = '_blank';
        a.rel = 'noopener';
        small.append(a);
      } else small.append(t.summary_source);
      p.append(small);
    }
    parts.push(p);
  }
  if (t.links.length) {
    const links = el('p', 'links');
    for (const l of t.links) {
      const a = el('a', '', l.name);
      a.href = l.url;
      a.target = '_blank';
      a.rel = 'noopener';
      links.append(a);
    }
    parts.push(links);
  }

  if (t.groups) {
    const yearly = t.groups.some((g) => /^\d{4}$/.test(g.label));
    parts.push(el('h3', '', yearly ? 'Episodes by year' : 'Episodes'));
    if (!t.groups.length) parts.push(el('p', 'note', 'No episode list for this one: it isn’t on TVmaze.'));
    parts.push(...t.groups.map((g) => group(g, yearly, key)));
    if (t.unplaced) {
      parts.push(
        el('p', 'note', `And ${t.unplaced} cop${t.unplaced === 1 ? 'y' : 'ies'} we couldn’t put to an episode.`),
      );
    }
  } else if (t.copies) {
    parts.push(el('h3', '', 'Copies'));
    if (!t.copies.length) parts.push(el('p', 'note', 'Not found yet.'));
    const list = el('ul', 'copies');
    for (const c of t.copies) {
      const li = el('li');
      const a = el('a', '', 'archive.org');
      a.href = c.link;
      a.target = '_blank';
      a.rel = 'noopener';
      li.append(a, c.playable === false ? ' (didn’t play when last checked)' : '');
      list.append(li);
    }
    parts.push(list);
  }
  if (t.rating_estimated) parts.push(el('p', 'note estimate', `* ${t.estimate_note}`));
  root.replaceChildren(...parts);
}

async function load(): Promise<void> {
  const slug = new URLSearchParams(location.search).get('t') ?? '';
  if (!/^[a-z0-9-]+$/.test(slug)) throw new Error('no title');
  const t = (await fetch(titlesUrl(`titles/${slug}.json`)).then((r) => {
    if (!r.ok) throw new Error(String(r.status));
    return r.json();
  })) as Title;
  render(t);
}

startClock();
ensureFreshFavs(presetId, fetchBuildStamp)
  .then(() => load())
  .catch(() => byId('title').replaceChildren(el('p', 'count', "That title couldn't be found in the catalogue.")));
headerMenu();
