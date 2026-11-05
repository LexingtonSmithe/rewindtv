import { chapterEnd, chapterIndex, chaptersOf, filmSpan, partNumber } from '../lib/blocks';
import { byId } from '../lib/dom';
import { approx, fmtDur, fmtTime, progTitle, shortTitle } from '../lib/format';
import { panelView } from '../lib/panel';
import { type At, type Chapter, isFilmPart, nowSec, type Slot } from '../lib/schedule';
import type { Screen } from './screen';

const PART_WORDS = ['One', 'Two', 'Three', 'Four', 'Five', 'Six', 'Seven', 'Eight'];

/** P301: what's on now, its times, episode and summary, and the uploader's description of the tape. */
export class NowPanel {
  private shown = '';
  /** Start and end of what's on (seconds since EPOCH), for the timeline. */
  private span: [number, number] = [0, 0];

  /** Called every second: the timeline moves on, and the rest when the next chapter starts. */
  update(at: At): void {
    const { slot } = at;
    const i = chapterIndex(slot, nowSec() - at.startsAt);
    const c = chaptersOf(slot)[i]!;
    const key = `${slot.key}#${i}`;
    if (key !== this.shown) {
      this.shown = key;
      this.span = isFilmPart(slot) ? filmSpan(at) : [at.startsAt + c.at, at.startsAt + chapterEnd(slot, i)];
      this.describe(slot, c);
    }
    this.timeline();
  }

  reset(): void {
    this.shown = '';
  }

  /** How far through it is: a bar between its start and end times, and how long it's been on and has left. */
  private timeline(): void {
    const [s, e] = this.span;
    const now = nowSec();
    const done = Math.max(0, Math.min(1, (now - s) / Math.max(1, e - s)));
    byId('tlStart').textContent = fmtTime(s);
    byId('tlEnd').textContent = fmtTime(e);
    byId('tlFill').style.width = `${done * 100}%`;
    byId('tlLeft').textContent = `${fmtDur(Math.max(0, now - s))} in · ${fmtDur(Math.max(0, e - now))} left`;
  }

  private describe(slot: Slot, c: Chapter): void {
    const [s, e] = this.span;
    byId('nowMeta').textContent = `${approx(c)}${fmtTime(s)}–${fmtTime(e)}${c.approx ? ' · times estimated' : ''}`;

    // Ad breaks, continuity and closedown carry no programme info: show the slot's own title and blank the rest.
    if (!c.info) {
      this.blank(shortTitle(slot.title ?? ''));
      return;
    }

    const v = panelView(c.info);

    byId('nowTitle').textContent = v.show;
    byId('nowEp').textContent = [v.number, v.episodeTitle].filter(Boolean).join(' · ');

    byId('nowSum').textContent = v.description;

    byId('nowKind').hidden = !v.isFilm;
    byId('nowAired').textContent = v.aired && (v.isFilm ? v.aired : `First aired ${v.aired}`);
    byId('nowRating').textContent = v.rating && `Rated ${v.rating}`;
    byId('nowTags').textContent = v.tags.join(' · ');

    // The estimated-rating disclaimer shows only when the rating carries a "*" (an estimated certificate).
    byId('nowEstimateNote').textContent = v.estimateNote;
    byId('nowEstimateNote').hidden = !v.estimateNote;

    byId<HTMLAnchorElement>('tapeLink').href = v.tapeLink;

    byId<HTMLAnchorElement>('showLink').href = v.showLink || '#';
    byId('aboutShow').hidden = !v.showLink;
  }

  /** A slot with no programme behind it (a break or closedown): just its title, every programme field cleared. */
  private blank(title: string): void {
    byId('nowTitle').textContent = title;
    byId('nowEp').textContent = '';
    byId('nowSum').textContent = '';
    byId('nowKind').hidden = true;
    byId('nowAired').textContent = '';
    byId('nowRating').textContent = '';
    byId('nowTags').textContent = '';
    byId('nowEstimateNote').textContent = '';
    byId('nowEstimateNote').hidden = true;
    byId<HTMLAnchorElement>('tapeLink').href = '#';
    byId('aboutShow').hidden = true;
  }
}

/**
 * Captions the channel put over the picture: films in parts get "End of part one" / "Part two" either side of a
 * break, as ITV did, and in the last seconds of a break a strip says what's coming up.
 */
export class Captions {
  constructor(private readonly screen: Screen) {}

  /** As a slot starts (not when tuning in halfway through one). */
  slotStarted(at: At): void {
    if (nowSec() - at.startsAt > 15) return;
    const { schedule, slot } = at;
    const prev = schedule.step(at, -1);
    const after = schedule.step(at, 1);
    if (slot.break && isFilmPart(prev.slot) && after.slot.id === prev.slot.id) {
      const n = partNumber(prev);
      this.screen.caption(`End of part ${PART_WORDS[n - 1] ?? n}`);
    } else if (isFilmPart(slot) && slot.start) {
      const n = partNumber(at);
      this.screen.caption(`Part ${PART_WORDS[n - 1] ?? n}`, 2500);
    }
  }

  /** Every second: the "NEXT" strip at the end of a break. */
  tick(at: At): void {
    const left = at.startsAt + at.slot.duration - nowSec();
    const next = left < 14 && left > 1 && at.slot.break ? at.schedule.step(at, 1).slot : null;
    const show = next && !next.break && !next.closedown && !(isFilmPart(next) && next.start);
    if (!show) return this.screen.nextUp(null);
    this.screen.nextUp(
      isFilmPart(next)
        ? (next.title ?? '').replace(/^Film: /, 'The film: ')
        : next.chapters?.length
          ? progTitle(next.chapters[0]!.title)
          : shortTitle(next.title ?? ''),
    );
  }
}
