import { EPOCH } from './schedule';

/** "19:30" for a moment in seconds since EPOCH, in the viewer's time zone. */
export function fmtTime(sec: number): string {
  return new Date(EPOCH + sec * 1000).toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' });
}

/** "1h 05m" or "25m". */
export function fmtDur(sec: number): string {
  const h = Math.floor(sec / 3600);
  const m = Math.round((sec % 3600) / 60);
  return h ? `${h}h ${String(m).padStart(2, '0')}m` : `${m}m`;
}

/** "Sun 01 Nov" */
export function fmtDay(d: Date): string {
  return d.toLocaleDateString('en-GB', { weekday: 'short', day: '2-digit', month: 'short' }).replace(',', '');
}

/** Programme names without the uploader's "(channel, October 26, 2002)" notes; film years like "(1971)" stay. */
export function progTitle(t: string): string {
  return (
    t
      .replace(/\s*\((?![12]\d{3}\))[^)]*\)/g, '')
      .replace(/\s+/g, ' ')
      .trim() || t
  );
}

/** A tape's title without "(PAL …)"/"(VHS …)" notes. */
export function shortTitle(t: string): string {
  return t
    .replace(/\s*\((PAL|VHS)[^)]*\)\s*/gi, ' ')
    .replace(/\s+/g, ' ')
    .trim();
}

const words = (s: string) =>
  s
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, ' ')
    .trim();

/** The episode line without the programme's name repeated at its start ("Sharpe: Sharpe's Eagle" -> "Sharpe's Eagle"). */
export function episodeOf(programme: string, episode = ''): string {
  const name = words(programme);
  if (!name || !words(episode).startsWith(name)) return episode;
  // drop as many leading characters as the name takes up, punctuation and all
  let i = 0;
  let seen = '';
  while (i < episode.length && words(seen) !== name) seen += episode[i++];
  const rest = episode.slice(i);
  if (/^['’]?[a-z0-9]/i.test(rest)) return episode; // "Sharpe's Eagle": the name runs on into another word
  return rest.replace(/^[\s\-–:|,.()]+/, '');
}

/** Chapters guessed from an untimed running order get a "≈" in front of their times. */
export function approx(c: { approx?: boolean } | undefined): string {
  return c?.approx ? '≈' : '';
}
