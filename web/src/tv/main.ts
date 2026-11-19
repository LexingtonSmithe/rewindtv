// The TV page: five channels playing from the Internet Archive, in step with the clock.
import '../styles/base.css';
import '../styles/tv.css';
import { programmeBlocks } from '../lib/blocks';
import { byId, headerMenu, settings, startClock } from '../lib/dom';
import { currentProfile, fetchBuildStamp } from '../lib/profile';
import { CHANNELS, type ChannelNumber, type Schedule, isChannel, loadSchedule, nowSec } from '../lib/schedule';
import { chapterEpKey, ensureFreshFavs, isFav, titleKeyOf } from '../lib/stars';
import { pageNumbersAfterText, typingPage } from '../lib/teletext';
import { bindMediaKeys, keepScreenAwake, showOnDevice } from './device';
import { type Airing, favouriteOnAir, followWhileWatching } from './follow';
import { MiniGuide } from './miniGuide';
import { Captions, NowPanel } from './now';
import { Player } from './player';
import { ReportButton, tvTarget } from './report';
import { Screen } from './screen';
import { PlayerSize } from './size';
import { onSwipe } from './swipe';
import { Volume } from './volume';
import { Watching, postBeat, tabViewer } from './watching';
import { watchingLabel } from '../lib/watching';

const screen = new Screen();
const player = new Player(screen);
const volume = new Volume();
const size = new PlayerSize();
const nowPanel = new NowPanel();
const captions = new Captions(screen);
const report = new ReportButton();
const schedules = new Map<number, Schedule>();
const presetId = currentProfile().id;

// The full guide links here with ?ch=N; otherwise the channel watched last time.
const asked = Number(new URLSearchParams(location.search).get('ch'));
const remembered = settings.load('channel', 3);
let channel: ChannelNumber = isChannel(asked) ? asked : isChannel(remembered) ? remembered : 3;
let switching = 0;
/** The channel watched before this one: 0 or Backspace goes back to it, as a remote's recall button. */
let previous: ChannelNumber | null = null;

const guide = new MiniGuide(schedules, () => channel);
const watching = new Watching({
  send: postBeat,
  setTimer: (fn, ms) => setTimeout(fn, ms),
  clearTimer: (h) => clearTimeout(h as ReturnType<typeof setTimeout>),
  viewer: tabViewer(),
  preset: presetId,
});
watching.onCount = (n) => (byId('watching').textContent = watchingLabel(n));
document.addEventListener('visibilitychange', () => watching.setVisible(document.visibilityState === 'visible'));

// ---------- wiring ----------

const osdText = () => (volume.muted ? `${channel}  MUTE` : String(channel));
screen.onTuning = () => screen.flashOsd(osdText());
screen.channelLabel = () => String(channel);

player.volumeFor = (slot) => volume.volumeFor(slot.lufs, player.schedule?.loudnessTarget ?? null);
player.muted = volume.muted;
player.onSlot = (at) => {
  captions.slotStarted(at);
  nowPanel.update(at);
  report.update(tvTarget(at));
  guide.render();
};

volume.onChange = (showBar) => {
  player.muted = volume.muted;
  player.updateVolume();
  screen.setHiss(volume.muted ? 0 : volume.level);
  if (showBar && player.tunedIn) screen.flashOsd(osdText(), true);
};
screen.setHiss(volume.muted ? 0 : volume.level);

size.onResize = () => guide.render();
guide.onWatch = (n) => {
  tuneIn();
  setChannel(n);
};

function tuneIn(): void {
  if (player.tunedIn) return;
  player.tunedIn = true;
  byId('tunein').classList.add('hidden');
  screen.powerOn();
  player.tune();
  keepScreenAwake();
  watching.setOn(true);
}

// ---------- channels ----------
// Each channel has its own schedule, all on the same clock, so switching lands mid-programme.

function setChannel(n: ChannelNumber): void {
  const seq = ++switching;
  if (n !== channel) previous = channel;
  channel = n;
  settings.save('channel', n);
  watching.setChannel(n);
  if (player.tunedIn) {
    player.setSchedule(null); // straight to snow while the schedule loads, like a real set retuning
    screen.zap();
    screen.flashOsd(osdText());
  }
  void loadSchedule(n).then((schedule) => {
    if (seq !== switching) return; // already switched again
    schedules.set(n, schedule);
    document.querySelectorAll('[data-chan]').forEach((e) => (e.textContent = schedule.name));
    nowPanel.reset();
    guide.pick(null);
    player.setSchedule(schedule);
    if (!player.tunedIn) {
      const at = schedule.locate(nowSec());
      nowPanel.update(at);
      report.update(tvTarget(at));
      guide.render();
    }
  });
}

function stepChannel(by: 1 | -1): void {
  const i = CHANNELS.indexOf(channel);
  setChannel(CHANNELS[(i + by + CHANNELS.length) % CHANNELS.length]!);
}

// ---------- favourites ----------
// While watching, if the current programme isn't a favourite and a favourite begins on another channel, change to
// it; a favourite you're already watching is left alone (R3.1). On profile change / startup, if a favourite is on
// air now, move to it (R3.2). Only the current preset's favourites drive the TV (R3.3).

/** The programme on air on a loaded channel at `now`, as the guides show it (breaks and closedowns aren't one). */
function programmeOnAir(n: number, now: number) {
  const schedule = schedules.get(n);
  if (!schedule) return undefined;
  return programmeBlocks(schedule, now, now + 1).find((x) => !x.off && x.start <= now && now < x.end);
}

/** Each loaded channel's programme on air at `now`, with whether it's a favourite of the current preset. */
function airingsNow(now: number): Airing[] {
  const out: Airing[] = [];
  for (const n of CHANNELS) {
    const b = programmeOnAir(n, now);
    if (!b) continue;
    out.push({ channel: n, start: b.start, fav: isFav(presetId, titleKeyOf(b), chapterEpKey(b.chapter)) });
  }
  return out;
}

/** The on-air programme's name on a channel, for the caption: "Bergerac", "Brassed Off (1996)". */
function onAirTitle(n: number, now: number): string {
  return programmeOnAir(n, now)?.title ?? `Channel ${n}`;
}

let lastFollowTick = nowSec();

function followFavourites(): void {
  const now = nowSec();
  const prevTick = lastFollowTick;
  lastFollowTick = now;
  const to = followWhileWatching(channel, airingsNow(now), now, prevTick);
  if (to !== null && isChannel(to) && to !== channel) {
    setChannel(to);
    screen.caption(`★ ${onAirTitle(to, now)}`);
  }
}

/** On startup / profile change: if a favourite is on air now, move to it (R3.2). */
function moveToOnAirFavourite(): void {
  const now = nowSec();
  const to = favouriteOnAir(airingsNow(now));
  if (to !== null && isChannel(to) && to !== channel) {
    setChannel(to);
    screen.caption(`★ ${onAirTitle(to, now)}`);
  }
}

// ---------- controls and keys ----------

byId('tunein').addEventListener('click', tuneIn);
byId('muteBtn').addEventListener('click', () => (player.tunedIn ? volume.toggleMute() : tuneIn()));
byId('volUp').addEventListener('click', () => (player.tunedIn ? volume.step(1) : tuneIn()));
byId('volDown').addEventListener('click', () => (player.tunedIn ? volume.step(-1) : tuneIn()));
byId('chUp').addEventListener('click', () => (tuneIn(), stepChannel(1)));
byId('chDown').addEventListener('click', () => (tuneIn(), stepChannel(-1)));

/** The key list over the set (?), closed by ? or Escape. */
function showKeys(on: boolean): void {
  byId('keysHelp').hidden = !on;
}

pageNumbersAfterText(); // (here the digits change channel: a page number follows T)

document.addEventListener('keydown', (e) => {
  const target = e.target as HTMLElement;
  if (typingPage()) return; // (a teletext page number is being typed: lib/teletext has the keys)
  if (target.matches?.('input, button') && [' ', 'Enter'].includes(e.key)) return;
  if (e.key === 'Escape' && !byId('keysHelp').hidden) return showKeys(false);
  if (e.key === 'Escape' && size.escape()) return;
  if (e.key === '?') return showKeys(byId('keysHelp').hidden === true);
  if (!player.tunedIn) return tuneIn();
  const k = e.key.toLowerCase();
  size.wake();
  if (target.matches?.('input')) return;
  if (k === 'arrowup' || k === 'arrowdown') {
    e.preventDefault();
    volume.nudge(k === 'arrowup' ? 0.05 : -0.05);
  } else if (k === 'm') volume.toggleMute();
  else if (k === 'f') size.set('fullscreen');
  else if (k === 's') size.toggleLarge();
  else if (k === 'r') player.tune();
  else if (k === 'g') location.href = `guide.html?ch=${channel}`;
  else if (k === '0' || k === 'backspace') {
    e.preventDefault();
    if (previous !== null) setChannel(previous);
  } else if (isChannel(Number(k))) setChannel(Number(k) as ChannelNumber);
  else if (k === 'pageup' || k === '+' || k === '=') {
    e.preventDefault();
    stepChannel(1);
  } else if (k === 'pagedown' || k === '-') {
    e.preventDefault();
    stepChannel(-1);
  }
});

// ---------- start ----------

startClock();
headerMenu();
onSwipe(byId('tv'), (by) => (tuneIn(), stepChannel(by))); // (a phone: flick the picture to change channel)
bindMediaKeys({
  step: (by) => (tuneIn(), stepChannel(by)),
  muted: () => volume.muted,
  setMuted: (on) => {
    if (volume.muted !== on) volume.toggleMute();
  },
});
// Stale favourites (from before the loop was rebuilt) are wiped first, so they never move the TV.
const favsChecked = ensureFreshFavs(presetId, fetchBuildStamp);
setInterval(() => {
  followFavourites();
  showOnDevice(
    player.tunedIn,
    channel,
    schedules.get(channel)?.name ?? `Channel ${channel}`,
    onAirTitle(channel, nowSec()),
  );
  if (!player.current) return;
  nowPanel.update(player.current); // moves on to the next chapter as it starts
  report.update(tvTarget(player.current));
  captions.tick(player.current);
}, 1000);
setChannel(channel);
// Every channel's schedule, for the guide (and so switching is instant). Once they're all in, a one-shot
// move to a favourite on air now (R3.2), once stale favourites are gone: the page reloads on profile change, so
// this runs then too.
let loadedChannels = 0;
for (const n of CHANNELS)
  void loadSchedule(n).then((s) => {
    schedules.set(n, s);
    guide.render();
    if (++loadedChannels === CHANNELS.length) void favsChecked.then(moveToOnAirFavourite);
  });
