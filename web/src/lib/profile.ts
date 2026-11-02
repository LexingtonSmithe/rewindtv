// Profiles: which set of schedules the site shows. Classic is the original five channels; the others are themed
// channels of hand-picked programmes (catalogue/profiles/*.json), written by tools/catalogue.py to a folder each.

export interface Profile {
  id: string;
  name: string;
  /** Where its schedule-N.json, listings.json and stats.json are, relative to the site. */
  dir: string;
}

/** Keep in step with catalogue/profiles/: Classic, then one per profile file. */
export const PROFILES: readonly Profile[] = [
  { id: 'classic', name: 'Classic', dir: '' },
  { id: 'alex', name: 'Alex', dir: 'alex/' },
];

const KEY = 'profile';

export function profileById(id: string): Profile {
  return PROFILES.find((p) => p.id === id) ?? PROFILES[0]!;
}

/** The profile chosen in this browser (Classic until another is picked; storage can be unavailable). */
export function currentProfile(): Profile {
  try {
    return profileById(localStorage.getItem(KEY) ?? 'classic');
  } catch {
    return PROFILES[0]!;
  }
}

/** The address of one of the current profile's data files, e.g. dataUrl('listings.json'). */
export function dataUrl(file: string, profile: Profile = currentProfile()): string {
  return `${profile.dir}${file}`;
}

/** Change profile: stars belong to the old schedule's times, so they go, and the page starts again. */
export function chooseProfile(id: string): void {
  try {
    localStorage.setItem(KEY, profileById(id).id);
    sessionStorage.removeItem('stars');
    sessionStorage.removeItem('followedStar');
  } catch {
    /* nothing kept, nothing to clear */
  }
  location.reload();
}
