import { progTitle } from './format';
import { type At, type Chapter, type Media, type Schedule, type Slot, isFilmPart } from './schedule';

/** One programme as the guides show it. */
export interface Block {
  start: number;
  end: number;
  title: string;
  chapter: Chapter;
  slot?: Media;
  film?: boolean;
  /** Not a programme: closedown, or a break. */
  off?: boolean;
  /** A break between programmes: adverts, or continuity on the BBC. */
  brk?: boolean;
  approx?: boolean;
}

/**
 * Whether film part `next` carries on the same showing as `prev`: the same film, from further into the file. A film
 * shown again straight after itself (a films-only channel with one film) starts again from the beginning, so its
 * parts don't run on from the last showing's.
 */
export function continuesFilm(prev: Slot, next: Slot): boolean {
  return isFilmPart(prev) && isFilmPart(next) && prev.id === next.id && (next.start ?? 0) > (prev.start ?? 0);
}

// Chapters on a tape that are the bits between programmes rather than programmes
const FILLER =
  /^(adverts?|ad break|commercials?|continuity|ident|trailers?|promo|junction|closedown|break|sting|weather)\b/i;
const MIN_PROGRAMME = 180;

/** The chapters of a slot: its listing, or the whole slot as one. */
export function chaptersOf(s: Media): Chapter[] {
  return s.chapters?.length ? s.chapters : [{ at: 0, title: s.title ?? '' }];
}

export function chapterIndex(s: Media, offset: number): number {
  const ch = chaptersOf(s);
  let i = 0;
  while (i + 1 < ch.length && ch[i + 1]!.at <= offset) i++;
  return i;
}

export function chapterEnd(s: Media & { duration: number }, i: number): number {
  const ch = chaptersOf(s);
  return i + 1 < ch.length ? ch[i + 1]!.at : s.duration;
}

/**
 * The programmes on a channel between two moments (seconds since EPOCH), and the breaks between them ("Ads", or
 * "Continuity" on the BBC). A film shown in parts is one programme, the breaks between its parts included;
 * back-to-back closedowns are one, and a recorded tape is split into the programmes on it.
 */
export function programmeBlocks(schedule: Schedule, t0: number, t1: number): Block[] {
  let at = schedule.locate(t0);
  // Start from the beginning of a film already under way, so it appears whole (this showing only, not the one
  // before it on a channel that shows a film back-to-back).
  let part = isFilmPart(at.slot) ? at.slot : null;
  while (isFilmPart(at.slot) || at.slot.break) {
    const prev = schedule.step(at, -1);
    if (prev.index === at.index || t0 - prev.startsAt > 6 * 3600) break;
    if (isFilmPart(prev.slot)) {
      if (part && !continuesFilm(prev.slot, part)) break;
      part = prev.slot;
    } else if (!prev.slot.break) break;
    at = prev;
  }
  const out: Block[] = [];
  let lastPart: Slot | null = null; // the latest part of the film block being built
  const last = () => out[out.length - 1];
  const extend = (end: number) => {
    const b = last();
    if (b) b.end = end;
  };
  for (let t = at.startsAt; t < t1; at = schedule.step(at, 1), t = at.startsAt) {
    const s = at.slot;
    const end = t + s.duration;
    const prev = last();
    if (s.break) {
      const next = schedule.step(at, 1).slot;
      if (prev?.film && lastPart && continuesFilm(lastPart, next))
        extend(end); // between a film's parts
      else if (prev?.brk)
        prev.end = end; // a break of several pieces of reel
      else {
        const title = s.title === 'Continuity' ? 'Continuity' : 'Ads';
        out.push({ start: t, end, off: true, brk: true, title, chapter: { at: 0, title } });
      }
    } else if (s.closedown) {
      if (prev?.off && !prev.brk) prev.end = end;
      else out.push({ start: t, end, off: true, title: 'Closedown', chapter: { at: 0, title: 'Closedown' } });
    } else if (prev?.film && lastPart && continuesFilm(lastPart, s)) {
      prev.end = end;
      lastPart = s;
    } else if ((s.chapters?.length ?? 0) > 1) {
      const ch = s.chapters!;
      ch.forEach((c, j) => {
        const cs = t + c.at;
        const ce = j + 1 < ch.length ? t + ch[j + 1]!.at : end;
        if ((ce - cs < MIN_PROGRAMME || FILLER.test(c.title)) && out.length) extend(ce);
        else out.push({ start: cs, end: ce, slot: s, chapter: c, title: progTitle(c.title), approx: !!c.approx });
      });
    } else {
      const c = s.chapters?.[0] ?? { at: 0, title: s.title ?? '' };
      const film = isFilmPart(s);
      lastPart = film ? s : null;
      out.push({
        start: t,
        end,
        slot: s,
        chapter: c,
        film,
        title: film ? (s.title ?? '').replace(/^Film: /, '') : progTitle(c.title),
      });
    }
  }
  return out.filter((b) => b.end > t0 && b.start < t1);
}

/**
 * The parts of the showing a film part belongs to, first and last (breaks between them are skipped over). Stops at
 * the loop's end and at another showing of the same film.
 */
function showingOf(at: At): { first: At; last: At; part: number } {
  const { schedule } = at;
  let first = at;
  let last = at;
  let part = 1;
  for (let p = schedule.step(at, -1); p.index !== at.index; p = schedule.step(p, -1)) {
    if (p.slot.break) continue;
    if (!continuesFilm(p.slot, first.slot)) break;
    first = p;
    part++;
  }
  for (let n = schedule.step(at, 1); n.index !== at.index; n = schedule.step(n, 1)) {
    if (n.slot.break) continue;
    if (!continuesFilm(last.slot, n.slot)) break;
    last = n;
  }
  return { first, last, part };
}

/** Start and end of the whole showing of a film a part belongs to, the breaks between its parts included. */
export function filmSpan(at: At): [number, number] {
  const { first, last } = showingOf(at);
  return [first.startsAt, last.startsAt + last.slot.duration];
}

/** Which part of its showing of a film this slot is (1 for the first). */
export function partNumber(at: At): number {
  return showingOf(at).part;
}
