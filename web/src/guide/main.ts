// The full TV guide: a column per channel down the whole day, with tabs for today and the six days after it.
import '../styles/base.css';
import '../styles/guide.css';
import { type Block, programmeBlocks } from '../lib/blocks';
import { byId, channelTabs, el, headerMenu, isNarrow, onNarrowChange, starButton, startClock } from '../lib/dom';
import { fmtDay, fmtDur, fmtTime } from '../lib/format';
import { type Details, boxLine, descriptionNode, programmeDetails } from '../lib/programmeDetails';
import { currentProfile, fetchBuildStamp } from '../lib/profile';
import { CHANNELS, EPOCH, type Schedule, loadSchedule, nowSec } from '../lib/schedule';
import { type FavTarget, chapterEpKey, ensureFreshFavs, isFav, onFavChange, titleKeyOf } from '../lib/stars';
import { dayKey, fromGuideQuery, toGuideQuery } from './address';

const presetId = currentProfile().id;

/** The favourite target for a guide airing: its episode when it has an episode label, otherwise the whole show. */
const favTarget = (b: Block): FavTarget => ({
  presetId,
  key: titleKeyOf(b),
  ep: chapterEpKey(b.chapter),
  label: b.title,
});

const DAY_MS = 86_400_000;
const MAX_OVERRUN = 6 * 3600; // how far past midnight the listings can run, for the last programmes
const schedules = new Map<number, Schedule>();
let dayStart = 0; // the local midnight (ms) of the day on show
let picked: string | null = null;
let shown: [number, Block] | null = null; // the programme in the details box
let showEarlier = false; // today's programmes that have finished are folded away unless asked for
let viewTop: number | null = null; // the time of day at the top of the listings (seconds after midnight)
/** What the address asks for: a day, a channel (listed at phone width), a programme picked (owner, 17 Nov 2026). */
const wanted = fromGuideQuery(location.search, CHANNELS);
/** At phone width, the one channel listed: ?ch=N if given, else channel 1. */
let listed: number = wanted.ch ?? 1;
let todayStart = 0; // today's local midnight (ms), once the tabs are built

/** The day on show and the programme picked, in the address (replaced, not pushed: Back leaves the guide). */
function keepInAddress(): void {
  const query = toGuideQuery({
    ch: shown ? shown[0] : isNarrow() ? listed : null,
    day: dayStart && dayStart !== todayStart ? dayKey(dayStart) : null,
    at: shown ? shown[1].start : null,
  });
  if ((query ? `?${query}` : '') !== location.search)
    history.replaceState(null, '', query ? `?${query}` : location.pathname);
}

onFavChange(() => {
  render();
  if (shown) byId('dStar').replaceChildren(starButton(favTarget(shown[1])));
});

const hourPx = () => parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--hour'));

/** Tabs for today and the six days after it; returns today's local midnight. */
function buildTabs(): number {
  const today = new Date();
  today.setHours(0, 0, 0, 0);
  for (let d = 0; d < 7; d++) {
    const day = new Date(today);
    day.setDate(today.getDate() + d);
    const tab = el(
      'button',
      day.getTime() === today.getTime() ? 'today' : '',
      day.toLocaleDateString('en-GB', { weekday: 'short' }),
    );
    tab.setAttribute('role', 'tab');
    tab.dataset.start = String(day.getTime());
    tab.append(el('small', '', `${day.getDate()} ${day.toLocaleDateString('en-GB', { month: 'short' })}`));
    tab.addEventListener('click', () => showDay(day.getTime()));
    byId('tabs').append(tab);
  }
  return today.getTime();
}

function showDay(start: number, scrollToNow = false): void {
  dayStart = start;
  document
    .querySelectorAll<HTMLElement>('.tabs button')
    .forEach((b) => b.setAttribute('aria-selected', String(Number(b.dataset.start) === start)));
  render();
  keepInAddress();
  // Open on now; when changing day the page stays where it is, at the same time of day.
  if (scrollToNow && isNarrow()) {
    scrollToLive();
  } else if (scrollToNow) {
    const grid = byId('grid');
    const head = document.querySelector('.guide-head')?.getBoundingClientRect().bottom ?? 0;
    const top = grid.getBoundingClientRect().top + window.scrollY;
    const at = ((nowSec() - (dayStart - EPOCH) / 1000 - (viewTop ?? 0)) / 3600) * hourPx();
    window.scrollTo({ top: Math.max(0, top + at - head - 40) });
  }
}

/** At phone width, brings what's on now into view under the sticky head (today's list opens on it). */
function scrollToLive(): void {
  const live = document.querySelector('#grid .item.live');
  if (!live) return;
  const head = document.querySelector('.guide-head')?.getBoundingClientRect().bottom ?? 0;
  window.scrollTo({ top: Math.max(0, live.getBoundingClientRect().top + window.scrollY - head - 8) });
}

/** The channel numbers along the top, kept in view with the day tabs as the listings scroll. */
function buildChannels(): void {
  const chans = byId('chans');
  chans.append(el('div', 'lbl'));
  for (const n of CHANNELS) {
    const label = el('a', 'lbl', String(n));
    label.href = `index.html?ch=${n}`;
    label.title = `Watch channel ${n}`;
    chans.append(label);
  }
}

/** How much a programme's box has room for, by its height in pixels. */
function sizeClass(height: number): string {
  if (height < 20) return 'tiny'; // a coloured strip
  if (height < 30) return 'short'; // the time and title on one line
  if (height < 54) return 'mid'; // that line and the episode
  return 'tall'; // the title over two lines, and the episode
}

/** A box's line of text (20px at line-height 1.1), and its top and bottom padding: see .prog in guide.css. */
const BOX_LINE = 22;
const BOX_PADDING = 8;

/**
 * How many whole lines a tall box gives its title and its episode line, so neither is cut through the middle of a
 * line: the title up to two, the episode line the rest. (Smaller boxes have fixed one-line layouts.)
 */
function boxLines(height: number): { title: number; episode: number } {
  const rows = Math.max(2, Math.floor((height - BOX_PADDING) / BOX_LINE));
  const title = rows >= 3 ? 2 : 1;
  return { title, episode: rows - title };
}

/** Marks the boxes with anything hidden or cut short, which grow to show it all on hover. */
function markCut(grid: HTMLElement): void {
  const boxes = [...grid.querySelectorAll<HTMLElement>('.prog:not(.off)')];
  // Measure them all, then mark them all, so the page is laid out once
  const cut = boxes.map(
    (p) =>
      p.scrollHeight > p.clientHeight + 1 ||
      [...p.children].some(
        (c) =>
          c instanceof HTMLElement &&
          c.textContent !== '' &&
          (c.offsetParent === null || c.scrollHeight > c.clientHeight + 1 || c.scrollWidth > c.clientWidth + 1),
      ),
  );
  boxes.forEach((p, i) => p.classList.toggle('cut', cut[i]));
}

function render(): void {
  const grid = byId('grid');
  grid.replaceChildren();
  const t0 = (dayStart - EPOCH) / 1000;
  const t1 = t0 + DAY_MS / 1000;
  const now = nowSec();

  // The day's programmes; the last ones run on past midnight in full, and the listings run on with them.
  const blocks = CHANNELS.map((n) => {
    const schedule = schedules.get(n);
    if (!schedule) return [];
    // A malformed slot must not blank the whole guide: one bad channel degrades to empty, the rest still render.
    try {
      return programmeBlocks(schedule, t0, t1).filter((b) => b.start < t1);
    } catch (err) {
      console.error(`Channel ${n} listings could not be built`, err);
      return [];
    }
  });

  // Today, the listings start with what's on now: everything that finished earlier is folded away.
  const today = now >= t0 && now < t1;
  const onNow = blocks.flat().filter((b) => !b.off && b.start <= now && now < b.end);
  const top = today && !showEarlier && onNow.length ? Math.max(t0, Math.min(...onNow.map((b) => b.start))) : t0;
  const earlier = byId('earlier');
  earlier.hidden = !today || !onNow.length;
  earlier.textContent = showEarlier ? '▼ Hide earlier programmes' : '▲ Show earlier programmes';
  const narrow = isNarrow();
  grid.classList.toggle('glist', narrow);
  byId('chans').hidden = narrow;
  byId('listTabs').hidden = !narrow;
  if (narrow) {
    renderList(grid, blocks, top, now);
    viewTop = null;
    return;
  }
  const y = (sec: number) => ((sec - top) / 3600) * hourPx();
  const until = Math.min(
    t1 + MAX_OVERRUN,
    Math.max(
      t1,
      ...blocks
        .flat()
        .filter((b) => !b.off)
        .map((b) => b.end),
    ),
  );
  grid.style.height = `${y(until)}px`;
  // Keep the same time of day on screen when the top moves: a programme finishing, showing the earlier ones, or
  // changing day
  if (viewTop !== null && window.scrollY > 0) window.scrollBy(0, ((viewTop - (top - t0)) / 3600) * hourPx());
  viewTop = top - t0;

  // The times down the left
  const ruler = el('div', 'ruler');
  for (let h = Math.ceil((top - t0) / 1800); h * 1800 < until - t0; h++) {
    const mark = el(
      'span',
      [h % 2 && 'half', h >= 48 && 'after'].filter(Boolean).join(' '),
      `${String(Math.floor(h / 2) % 24).padStart(2, '0')}:${h % 2 ? '30' : '00'}`,
    );
    mark.style.top = `${y(t0 + h * 1800)}px`;
    ruler.append(mark);
  }
  grid.append(ruler);

  for (const [i, n] of CHANNELS.entries()) {
    const col = el('div', 'col');
    grid.append(col);
    for (const b of blocks[i] ?? []) {
      if (b.end <= top) continue;
      const a = Math.max(b.start, top);
      const e = Math.min(b.end, until);
      const key = airingKey(n, b);
      const prog = el(
        'div',
        ['prog', b.off && 'off', b.brk && 'brk', b.film && 'film', b.end <= now && 'past', key === picked && 'sel']
          .filter(Boolean)
          .join(' '),
      );
      const height = y(e) - y(a);
      prog.style.top = `${y(a)}px`;
      prog.style.setProperty('--h', `${height}px`);
      // What fits: the start time and title, then the episode, then a star. Anything cut off shows on hover.
      const size = sizeClass(height);
      prog.classList.add(size);
      if (size === 'tall') {
        const lines = boxLines(height);
        prog.style.setProperty('--t-lines', String(lines.title));
        prog.style.setProperty('--e-lines', String(lines.episode));
      }
      const est = b.approx ? '≈' : '';
      // A programme's second line and hover title say more from its details (R3); a break or closedown, nothing.
      const d = b.off ? null : programmeDetails(b);
      prog.title = [`${est}${fmtTime(b.start)} ${b.title}`, d?.episode, d?.rating].filter(Boolean).join(' · ');
      const t = el('div', 't');
      t.append(el('span', 's', `${est}${fmtTime(b.start)}`), ` ${b.title}`);
      prog.append(t, el('div', 'e', d ? boxLine(d) : ''));
      if (!b.off && isFav(presetId, titleKeyOf(b), chapterEpKey(b.chapter))) prog.classList.add('starred');
      if (!b.off && b.end > now) {
        prog.classList.add('has-star');
        prog.append(starButton(favTarget(b)));
      }
      if (!b.off) {
        prog.tabIndex = 0;
        prog.addEventListener('keydown', (ev) => {
          if (ev.key === 'Enter' && ev.target === prog) prog.click();
        });
      }
      if (!b.off)
        prog.addEventListener('click', () => {
          picked = key;
          showDetail(n, b);
          render();
        });
      col.append(prog);
    }
  }
  markCut(grid);
  // The current time, on today's page
  if (today) {
    const line = el('div', 'nowline');
    line.style.top = `${y(now)}px`;
    line.append(el('b', '', fmtTime(now)));
    grid.append(line);
  }
}

/**
 * At phone width: one channel down the day as a list, a row a programme, each as tall as its text needs (the time
 * grid's fixed heights cut short programmes off), with tabs above to list another channel. Breaks are left out.
 */
function renderList(grid: HTMLElement, blocks: Block[][], top: number, now: number): void {
  grid.style.height = '';
  byId('listTabs').replaceChildren(
    channelTabs(CHANNELS, listed, null, (n) => {
      listed = n;
      render();
      keepInAddress();
    }),
  );
  const n = CHANNELS.find((c) => c === listed) ?? CHANNELS[0];
  const t0 = (dayStart - EPOCH) / 1000;
  let rows = 0;
  for (const b of blocks[CHANNELS.indexOf(n)] ?? []) {
    if (b.brk || b.end <= top) continue;
    const key = airingKey(n, b);
    const live = b.start <= now && now < b.end;
    const item = el(
      'div',
      ['item', b.off && 'off', b.film && 'film', b.end <= now && 'past', live && 'live', key === picked && 'sel']
        .filter(Boolean)
        .join(' '),
    );
    const est = b.approx ? '≈' : '';
    const d = b.off ? null : programmeDetails(b);
    const body = el('div', 'body');
    body.append(el('div', 't', b.title));
    if (d) body.append(el('div', 'e', boxLine(d)));
    // Past midnight the next day's times are dimmed, as on the ruler
    const time = el('span', `s${b.start >= t0 + DAY_MS / 1000 ? ' after' : ''}`, `${est}${fmtTime(b.start)}`);
    item.append(time, body);
    if (live) time.append(el('b', '', 'NOW'));
    if (!b.off) {
      if (isFav(presetId, titleKeyOf(b), chapterEpKey(b.chapter))) item.classList.add('starred');
      if (b.end > now) item.append(starButton(favTarget(b)));
      item.tabIndex = 0;
      item.addEventListener('keydown', (ev) => {
        if (ev.key === 'Enter' && ev.target === item) item.click();
      });
      item.addEventListener('click', () => {
        picked = key;
        showDetail(n, b);
        render();
      });
    }
    grid.append(item);
    rows++;
  }
  if (!rows) grid.append(el('div', 'empty', 'Nothing listed.'));
}

function showDetail(n: number, b: Block): void {
  const now = nowSec();
  const live = b.start <= now && now < b.end;
  const past = b.end <= now;
  byId('detail').hidden = false;
  const tag = byId('dTag');
  tag.textContent = live ? 'NOW' : past ? 'EARLIER' : 'LATER';
  tag.className = `tag${live ? '' : past ? ' past' : ' later'}`;
  const day = new Date(EPOCH + b.start * 1000).toLocaleDateString('en-GB', { weekday: 'long' });
  const est = b.approx ? '≈' : '';
  byId('dMeta').textContent =
    `Channel ${n} · ${day} ${est}${fmtTime(b.start)}–${fmtTime(b.end)} · ${fmtDur(b.end - b.start)}`;
  const d = programmeDetails(b);
  byId('dTitle').textContent = d.name;
  byId('dKind').hidden = !d.isFilm;
  byId('dEp').textContent = d.episode;
  byId('dSum').replaceChildren(...descriptionNode(d).childNodes);
  byId('dFacts').textContent = [d.aired, d.rating && `Rated ${d.rating}`, ...d.tags].filter(Boolean).join(' · ');
  byId('dNote').textContent = d.estimateNote;
  byId('dNote').hidden = !d.estimateNote;
  byId('dLinks').replaceChildren(...links(d));
  showAlsoOn(n, b);
  const watch = byId<HTMLAnchorElement>('dWatch');
  watch.href = `index.html?ch=${n}`;
  watch.textContent = live ? `Watch now on ${n}` : `Go to channel ${n}`;
  byId('dStar').replaceChildren(...(past ? [] : [starButton(favTarget(b))]));
  shown = [n, b];
  keepInAddress();
}

/** "About this tape: Archive.org · About this show: Wikipedia", as P301 words them. */
function links(d: Details): Node[] {
  const out: Node[] = [];
  const add = (label: string, text: string, href: string) => {
    if (!href) return;
    if (out.length) out.push(document.createTextNode(' · '));
    const a = el('a', '', text);
    a.href = href;
    a.target = '_blank';
    a.rel = 'noopener';
    out.push(document.createTextNode(`${label}: `), a);
  };
  add('About this tape', 'Archive.org', d.tapeLink);
  add('About this show', 'Wikipedia', d.showLink);
  return out;
}

/**
 * An airing as "channel:start", the start to the second: worked out from different moments (the day's midnight, or
 * now), the same airing's start can differ by a rounding error.
 */
const airingKey = (n: number, b: Block) => `${n}:${Math.round(b.start)}`;

const ALSO_ON = 2;
const WEEK = 7 * 86400;

/**
 * "Also on": the next airings of the same show or film on any channel over the coming week (R4.2), each opening
 * that day in the guide with its details.
 */
function showAlsoOn(n: number, b: Block): void {
  const box = byId('dAlso');
  const key = titleKeyOf(b);
  const now = nowSec();
  const next: [number, Block][] = [];
  for (const c of CHANNELS) {
    const schedule = schedules.get(c);
    if (!schedule) continue;
    for (const x of programmeBlocks(schedule, now, now + WEEK))
      if (!x.off && x.start > now && airingKey(c, x) !== airingKey(n, b) && titleKeyOf(x) === key) next.push([c, x]);
  }
  next.sort((x, y) => x[1].start - y[1].start);
  const shown = next.slice(0, ALSO_ON);
  box.hidden = !shown.length;
  box.replaceChildren(
    ...(shown.length ? [el('span', 'lbl', 'Also on:')] : []),
    ...shown.map(([c, x]) => {
      const when = new Date(EPOCH + x.start * 1000);
      const a = el('a', '', `${fmtDay(when).slice(0, 3)} ${fmtTime(x.start)} on ${c}`);
      a.href = '#';
      a.addEventListener('click', (e) => {
        e.preventDefault();
        const day = new Date(when);
        day.setHours(0, 0, 0, 0);
        picked = airingKey(c, x);
        listed = c; // (at phone width, list the channel it's on)
        showDay(day.getTime());
        showDetail(c, x);
      });
      return a;
    }),
  );
}

byId('dClose').addEventListener('click', (e) => {
  e.preventDefault();
  byId('detail').hidden = true;
  picked = null;
  shown = null;
  render();
  keepInAddress();
});

byId('earlier').addEventListener('click', () => {
  showEarlier = !showEarlier;
  render();
});

// The page header stays at the top with the day tabs and channel numbers under it
const header = document.querySelector('header');
if (header)
  new ResizeObserver(() =>
    document.documentElement.style.setProperty('--header-h', `${header.offsetHeight}px`),
  ).observe(header);

startClock();
void ensureFreshFavs(presetId, fetchBuildStamp);
const today = buildTabs();
todayStart = today;
buildChannels();
/** Unhide the grid so the page is never left blank; the ruler and tabs still show even with no listings. */
function revealGrid(): void {
  byId('loading').hidden = true;
  byId('grid').hidden = false;
  byId('chans').hidden = false;
}

void Promise.all(CHANNELS.map((n) => loadSchedule(n).then((s) => schedules.set(n, s))))
  .then(() => {
    revealGrid();
    // The day the address asks for, if it's one of the tabs; then the programme it names, if it's on that channel
    const asked = [...document.querySelectorAll<HTMLElement>('.tabs button')]
      .map((b) => Number(b.dataset.start))
      .find((start) => wanted.day !== null && dayKey(start) === wanted.day);
    showDay(asked ?? today, true);
    const schedule = wanted.ch !== null && wanted.at !== null ? schedules.get(wanted.ch) : undefined;
    const b =
      schedule &&
      programmeBlocks(schedule, wanted.at!, wanted.at! + 1).find((x) => !x.off && Math.round(x.start) === wanted.at);
    if (b && wanted.ch !== null) {
      picked = airingKey(wanted.ch, b);
      listed = wanted.ch;
      showDetail(wanted.ch, b);
      render();
    }
    setInterval(render, 60_000); // keep the now line and the greyed-out past moving
    addEventListener('resize', () => {
      if (!isNarrow()) markCut(byId('grid')); // wider or narrower columns fit more or less
    });
    onNarrowChange(() => showDay(dayStart, true)); // between the time grid and the one-channel list
  })
  .catch((err) => {
    // Defence in depth: mirror loadSchedule's fall back to off-air. Never leave the viewer on a blank page.
    console.error('The listings could not be loaded', err);
    revealGrid();
    byId('loading').hidden = false;
    byId('loading').textContent = 'Sorry, the listings could not be loaded.';
  });
headerMenu();
