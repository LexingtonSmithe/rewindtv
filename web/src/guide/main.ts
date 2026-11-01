// The full TV guide: every channel across a whole day, with tabs for today and the six days after it.
import '../styles/base.css';
import '../styles/guide.css';
import { type Block, programmeBlocks } from '../lib/blocks';
import { byId, el, headerMenu, setSummary, starButton, startClock } from '../lib/dom';
import { episodeOf, fmtDur, fmtTime } from '../lib/format';
import { CHANNELS, EPOCH, type Schedule, loadSchedule, nowSec } from '../lib/schedule';
import { isStarred, onStarsChange, starFor } from '../lib/stars';

const DAY_MS = 86_400_000;
const schedules = new Map<number, Schedule>();
let dayStart = 0; // the local midnight (ms) of the day on show
let picked: string | null = null;
let shown: [number, Block] | null = null; // the programme in the details box

onStarsChange(() => {
  render();
  if (shown) byId('dStar').replaceChildren(starButton(starFor(shown[0], shown[1])));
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
  const scroller = byId('scroller');
  const keep = scroller.scrollLeft;
  dayStart = start;
  document
    .querySelectorAll<HTMLElement>('.tabs button')
    .forEach((b) => b.setAttribute('aria-selected', String(Number(b.dataset.start) === start)));
  render();
  // Open on now; when changing day, stay at the same time of day.
  scroller.scrollLeft = scrollToNow ? Math.max(0, ((Date.now() - dayStart) / 3_600_000) * hourPx() - 60) : keep;
}

function render(): void {
  const grid = byId('grid');
  grid.replaceChildren();
  const t0 = (dayStart - EPOCH) / 1000;
  const t1 = t0 + DAY_MS / 1000;
  const x = (sec: number) => ((sec - t0) / 3600) * hourPx();

  const ruler = el('div', 'ruler');
  const rulerLane = el('div', 'lane');
  ruler.append(el('div', 'lbl', 'Ch'), rulerLane);
  for (let h = 0; h < 48; h++) {
    const mark = el(
      'span',
      h % 2 ? 'half' : '',
      `${String(Math.floor(h / 2)).padStart(2, '0')}:${h % 2 ? '30' : '00'}`,
    );
    mark.style.left = `${(h * hourPx()) / 2}px`;
    rulerLane.append(mark);
  }
  grid.append(ruler);

  const now = nowSec();
  for (const n of CHANNELS) {
    const row = el('div', 'row');
    const label = el('a', 'lbl', String(n));
    label.href = `index.html?ch=${n}`;
    label.title = `Watch channel ${n}`;
    const lane = el('div', 'lane');
    row.append(label, lane);
    grid.append(row);
    const schedule = schedules.get(n);
    if (!schedule) continue;
    for (const b of programmeBlocks(schedule, t0, t1)) {
      const a = Math.max(b.start, t0);
      const e = Math.min(b.end, t1);
      const key = `${n}:${b.start}`;
      const prog = el(
        'div',
        ['prog', b.off && 'off', b.film && 'film', b.end <= now && 'past', key === picked && 'sel']
          .filter(Boolean)
          .join(' '),
      );
      prog.style.left = `${x(a)}px`;
      prog.style.width = `${x(e) - x(a)}px`;
      const est = b.approx ? '≈' : '';
      prog.title = `${est}${fmtTime(b.start)} ${b.title}`;
      prog.append(
        el('div', 't', b.title),
        el('div', 'e', episodeOf(b.title, b.chapter.episode)),
        el('div', 's', `${est}${fmtTime(b.start)} · ${fmtDur(b.end - b.start)}`),
      );
      if (!b.off && isStarred(n, b.start)) prog.classList.add('starred');
      if (!b.off && b.end > now && x(e) - x(a) > 30) {
        prog.classList.add('has-star');
        prog.append(starButton(starFor(n, b)));
      }
      if (!b.off)
        prog.addEventListener('click', () => {
          picked = key;
          showDetail(n, b);
          render();
        });
      lane.append(prog);
    }
  }
  // The current time, on today's page
  if (now >= t0 && now < t1) {
    const line = el('div', 'nowline');
    line.style.left = `calc(var(--label) + ${x(now)}px)`;
    line.append(el('b', '', fmtTime(now)));
    grid.append(line);
  }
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
  byId('dTitle').textContent = b.title;
  byId('dEp').textContent = episodeOf(b.title, b.chapter.episode);
  setSummary(byId('dSum'), b.chapter, b.slot && !b.film ? `From: ${b.slot.title}` : '');
  const watch = byId<HTMLAnchorElement>('dWatch');
  watch.href = `index.html?ch=${n}`;
  watch.textContent = live ? `Watch now on ${n}` : `Go to channel ${n}`;
  byId('dStar').replaceChildren(...(past ? [] : [starButton(starFor(n, b))]));
  shown = [n, b];
  byId('detail').scrollIntoView({ block: 'nearest', behavior: 'smooth' });
}

startClock();
const today = buildTabs();
void Promise.all(CHANNELS.map((n) => loadSchedule(n).then((s) => schedules.set(n, s)))).then(() => {
  byId('loading').hidden = true;
  byId('scroller').hidden = false;
  showDay(today, true);
  setInterval(render, 60_000); // keep the now line and the greyed-out past moving
});
headerMenu();
