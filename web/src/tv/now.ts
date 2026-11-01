import { chapterEnd, chapterIndex, chaptersOf, filmSpan, partNumber } from '../lib/blocks';
import { byId, setSummary } from '../lib/dom';
import { approx, episodeOf, fmtTime, progTitle, shortTitle } from '../lib/format';
import { type At, isFilmPart, nowSec } from '../lib/schedule';
import type { Screen } from './screen';

const PART_WORDS = ['One', 'Two', 'Three', 'Four', 'Five', 'Six', 'Seven', 'Eight'];

/** P301: what's on now, its times, episode and summary, and the uploader's description of the tape. */
export class NowPanel {
  private shown = '';

  update(at: At): void {
    const { slot } = at;
    const i = chapterIndex(slot, nowSec() - at.startsAt);
    const c = chaptersOf(slot)[i]!;
    const key = `${slot.key}#${i}`;
    if (key === this.shown) return; // moves on when the next chapter starts, otherwise nothing to do
    this.shown = key;
    const title = slot.chapters?.length ? progTitle(c.title) : shortTitle(slot.title);
    byId('nowTitle').textContent = title;
    const [s, e] = isFilmPart(slot) ? filmSpan(at) : [at.startsAt + c.at, at.startsAt + chapterEnd(slot, i)];
    byId('nowMeta').textContent = `${approx(c)}${fmtTime(s)}–${fmtTime(e)}${c.approx ? ' · times estimated' : ''}`;
    byId('nowEp').textContent = episodeOf(title, c.episode);
    setSummary(byId('nowSum'), c);
    byId<HTMLAnchorElement>('nowSrc').href = `https://archive.org/details/${slot.id}`;
    byId('tapeTitle').textContent = shortTitle(slot.title);
    byId('tapeDesc').textContent = slot.description || 'No description from the uploader.';
  }

  reset(): void {
    this.shown = '';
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
        ? next.title.replace(/^Film: /, 'The film: ')
        : next.chapters?.length
          ? progTitle(next.chapters[0]!.title)
          : shortTitle(next.title),
    );
  }
}
