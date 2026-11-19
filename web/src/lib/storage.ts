// The browser's localStorage, guarded: shared by the video shop's rentals and the games' saved days and scores.

/** Storage as the page has it; a test passes its own. */
export interface Store {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
}

/** The browser's storage, or null where it can't be used (private windows, blocked storage). */
export function browserStore(): Store | null {
  try {
    return typeof localStorage === 'undefined' ? null : localStorage;
  } catch {
    return null;
  }
}
