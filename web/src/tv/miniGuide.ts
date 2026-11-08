import { type Block, programmeBlocks } from '../lib/blocks';
import { byId, channelTabs, el, isNarrow, onNarrowChange, starButton } from '../lib/dom';
import { approx, fmtDur, fmtTime } from '../lib/format';
import { descriptionNode, panelFacts, programmeDetails } from '../lib/programmeDetails';
import { currentProfile } from '../lib/profile';
import { CHANNELS, EPOCH, type ChannelNumber, type Schedule, nowSec } from '../lib/schedule';
import { type FavTarget, chapterEpKey, isFav, onFavChange, titleKeyOf } from '../lib/stars';

const presetId = currentProfile().id;

/** The favourite target for a guide airing: its episode when it has an episode label, otherwise the whole show. */
const favTarget = (b: Block): FavTarget => ({
  presetId,
  key: titleKeyOf(b),
  ep: chapterEpKey(b.chapter),
  label: b.title,
});

const WINDOW = 3 * 3600;

/** P302: the next three hours on every channel, and the details of a programme picked from it. */
export class MiniGuide {
  /** Called when the viewer asks to watch a channel from the guide. */
  onWatch: (n: ChannelNumber) => void = () => {};
  private picked: string | null = null;
  private pickedBlock: [ChannelNumber, Block] | null = null;
  /** At phone width, the channel listed, and the channel being watched when it was chosen (tuning in follows). */
  private listed: [ChannelNumber, ChannelNumber] | null = null;

  constructor(
    private readonly schedules: Map<number, Schedule>,
    private readonly current: () => ChannelNumber,
  ) {
    onFavChange(() => {
      this.render();
      const p = this.pickedBlock;
      if (p) byId('pickStar').replaceChildren(starButton(favTarget(p[1])));
    });
    byId('pickClose').addEventListener('click', (e) => {
      e.preventDefault();
      this.pick(null);
    });
    setInterval(() => this.render(), 30_000);
    onNarrowChange(() => this.render());
  }

  render(): void {
    const t0 = nowSec();
    const t1 = t0 + WINDOW;
    const scale = byId('scale');
    const lanes = byId('lanes');
    scale.replaceChildren();
    lanes.replaceChildren();
    const narrow = isNarrow();
    scale.parentElement!.hidden = narrow;
    if (narrow) {
      this.renderList(lanes, t0, t1);
      return;
    }
    const width = scale.clientWidth;
    const pct = (t: number) => ((t - t0) / WINDOW) * 100;
    const px = (p: number) => (p / 100) * width;

    // half-hour marks
    const now = el('span', '', 'Now');
    now.style.left = '0';
    scale.append(now);
    const marks: number[] = [];
    for (let t = Math.ceil((EPOCH / 1000 + t0) / 1800) * 1800 - EPOCH / 1000; t < t1; t += 1800) {
      marks.push(t);
      if (px(pct(t)) > 48 && px(100 - pct(t)) > 20) {
        const s = el('span', '', fmtTime(t));
        s.style.left = `${pct(t)}%`;
        scale.append(s);
      }
    }

    for (const n of CHANNELS) {
      const row = el('div', `grow${n === this.current() ? ' on' : ''}`);
      const label = el('div', 'ch', String(n));
      label.title = `Watch channel ${n}`;
      label.addEventListener('click', () => this.onWatch(n));
      const lane = el('div', 'lane');
      row.append(label, lane);
      lanes.append(row);

      const schedule = this.schedules.get(n);
      if (!schedule) {
        lane.append(el('div', 'empty', 'Loading…'));
        continue;
      }
      for (const b of programmeBlocks(schedule, t0, t1)) {
        const a = Math.max(b.start, t0);
        const e = Math.min(b.end, t1);
        const key = `${n}:${b.start}`;
        const prog = el('div', `prog${b.off ? ' short' : ''}${key === this.picked ? ' sel' : ''}`);
        prog.dataset.pick = key;
        if (!b.off && isFav(presetId, titleKeyOf(b), chapterEpKey(b.chapter))) prog.classList.add('starred');
        if (!b.off && px(pct(e) - pct(a)) > 30) {
          prog.classList.add('has-star');
          prog.append(starButton(favTarget(b)));
        }
        prog.style.left = `${pct(a)}%`;
        prog.style.width = `${pct(e) - pct(a)}%`;
        const est = b.approx ? '≈' : '';
        prog.title = `${est}${fmtTime(b.start)} · ${b.title} (${est}${fmtDur(b.end - b.start)})`;
        if (px(pct(e) - pct(a)) > 64)
          prog.append(
            el('div', 't', b.title),
            el('div', 's', `${est}${fmtTime(b.start)} · ${est}${fmtDur(b.end - b.start)}`),
          );
        prog.addEventListener('click', () => this.pick(b, n));
        lane.append(prog);
      }
      const ticks = el('div', 'ticks');
      for (const t of marks) {
        const tick = el('i');
        tick.style.left = `${pct(t)}%`;
        ticks.append(tick);
      }
      lane.append(ticks, el('div', 'nowline'));
    }
  }

  /**
   * At phone width: one channel's next three hours as a list, a row a programme, each as tall as its text needs, with
   * tabs to list another channel. It opens on the channel being watched; breaks are left out.
   */
  private renderList(lanes: HTMLElement, t0: number, t1: number): void {
    const watching = this.current();
    if (this.listed && this.listed[1] !== watching) this.listed = null;
    const shown = this.listed?.[0] ?? watching;
    lanes.append(
      channelTabs(CHANNELS, shown, watching, (n) => {
        this.listed = [n as ChannelNumber, watching];
        this.render();
      }),
    );
    const list = el('div', 'glist');
    lanes.append(list);
    const schedule = this.schedules.get(shown);
    if (!schedule) {
      list.append(el('div', 'empty', 'Loading…'));
      return;
    }
    for (const b of programmeBlocks(schedule, t0, t1)) {
      if (b.brk) continue;
      const key = `${shown}:${b.start}`;
      const live = b.start <= t0;
      const item = el(
        'div',
        ['item', b.off && 'off', b.film && 'film', live && 'live', key === this.picked && 'sel']
          .filter(Boolean)
          .join(' '),
      );
      item.dataset.pick = key;
      const est = b.approx ? '≈' : '';
      const body = el('div', 'body');
      body.append(el('div', 't', b.title), el('div', 'e', `${est}${fmtDur(b.end - b.start)}`));
      item.append(el('span', 's', live ? 'Now' : `${est}${fmtTime(b.start)}`), body);
      if (!b.off) {
        if (isFav(presetId, titleKeyOf(b), chapterEpKey(b.chapter))) item.classList.add('starred');
        item.append(starButton(favTarget(b)));
        item.addEventListener('click', () => this.pick(b, shown));
      }
      list.append(item);
    }
  }

  pick(b: Block | null, channel?: ChannelNumber): void {
    this.picked = b && channel ? `${channel}:${b.start}` : null;
    this.pickedBlock = b && channel ? [channel, b] : null;
    byId('pick').hidden = !b;
    byId('pickStar').replaceChildren(...(b && channel && !b.off ? [starButton(favTarget(b))] : []));
    document
      .querySelectorAll<HTMLElement>('#lanes [data-pick]')
      .forEach((e) => e.classList.toggle('sel', e.dataset.pick === this.picked));
    if (!b || !channel) return;
    const live = b.start <= nowSec();
    const tag = byId('pickTag');
    tag.textContent = live ? 'NOW' : 'LATER';
    tag.classList.toggle('next', !live);
    const est = approx(b);
    byId('pickMeta').textContent =
      `Channel ${channel} · ${est}${fmtTime(b.start)}–${fmtTime(b.end)} · ${est}${fmtDur(b.end - b.start)}` +
      (est ? ' · times estimated from the running order' : '');
    const watch = byId<HTMLAnchorElement>('pickWatch');
    watch.hidden = channel === this.current();
    watch.textContent = live ? `watch on ${channel}` : `go to ${channel}`;
    watch.onclick = (e) => {
      e.preventDefault();
      this.onWatch(channel);
    };
    // The same as P301 shows for it (lib/programmeDetails.ts); a break or closedown just its title.
    const d = b.off ? null : programmeDetails(b);
    byId('pickTitle').textContent = d?.name ?? b.title;
    byId('pickKind').hidden = !d?.isFilm;
    byId('pickEp').textContent = d?.episode ?? '';
    byId('pickSum').replaceChildren(...(d ? descriptionNode(d).childNodes : []));
    byId('pickMore').replaceChildren(...(d ? panelFacts(d) : []));
  }
}
