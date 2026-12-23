// The TV and the device it plays on (owner, 17 Nov 2026): the tab's title says what's on, the system's media controls
// (Windows' media flyout, a phone's lock screen, headphones) show the programme and change channel, and the screen is
// kept awake while it's tuned in. Each is left out quietly where a browser doesn't offer it.

export const SITE = 'rewind[tv]';

/** The tab's title: "▶ 3 · Bergerac · rewind[tv]" once tuned in, else just the site's name. */
export function tabTitle(tunedIn: boolean, channel: number, programme: string): string {
  return tunedIn ? `▶ ${channel} · ${programme} · ${SITE}` : SITE;
}

/** What the system's media controls show: the programme, the channel, the site. */
export function mediaInfo(channel: number, channelName: string, programme: string) {
  return { title: programme, artist: `${channel} · ${channelName}`, album: SITE };
}

export interface Remote {
  /** Next and previous channel (the media keys' next and previous track). */
  step(by: 1 | -1): void;
  /** Whether the TV is muted, and to set it: live TV can't pause, so pause mutes and play unmutes. */
  muted(): boolean;
  setMuted(on: boolean): void;
}

/** The media keys, once: next/previous track change channel, pause/play mute and unmute. */
export function bindMediaKeys(remote: Remote): void {
  if (!('mediaSession' in navigator)) return;
  const on = (action: MediaSessionAction, handler: () => void) => {
    try {
      navigator.mediaSession.setActionHandler(action, handler);
    } catch {
      /* this browser doesn't offer that key */
    }
  };
  on('nexttrack', () => remote.step(1));
  on('previoustrack', () => remote.step(-1));
  on('pause', () => remote.setMuted(true));
  on('play', () => remote.setMuted(false));
}

let shown = '';

/** Put what's on into the tab's title and the system's media controls (only when it has changed). */
export function showOnDevice(tunedIn: boolean, channel: number, channelName: string, programme: string): void {
  const title = tabTitle(tunedIn, channel, programme);
  if (title === shown) return;
  shown = title;
  document.title = title;
  if (!tunedIn || !('mediaSession' in navigator) || typeof MediaMetadata === 'undefined') return;
  navigator.mediaSession.metadata = new MediaMetadata(mediaInfo(channel, channelName, programme));
  navigator.mediaSession.playbackState = 'playing';
}

let awake: WakeLockSentinel | null = null;
let watching = false;

async function holdAwake(): Promise<void> {
  if (!watching || awake || document.visibilityState !== 'visible' || !('wakeLock' in navigator)) return;
  try {
    awake = await navigator.wakeLock.request('screen');
    awake.addEventListener('release', () => (awake = null));
  } catch {
    /* refused (battery saver, or not allowed): the screen sleeps as usual */
  }
}

/** Keep the screen on while tuned in, taking the lock again whenever the tab comes back into view. */
export function keepScreenAwake(): void {
  if (watching) return;
  watching = true;
  document.addEventListener('visibilitychange', () => void holdAwake());
  void holdAwake();
}
