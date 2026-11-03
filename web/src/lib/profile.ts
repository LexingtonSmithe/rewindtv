// Profiles: which set of schedules the site shows. Each profile is a version 2 preset (catalogue/profiles/
// <id>_profile.json), built by tools/catalogue.py into a folder of its own at web/public/schedules/<id>/, with its
// files named <id>_schedule_N.json, <id>_listings.json and <id>_stats.json. preset_0 is Classic.

export interface Profile {
  id: string;
  /** Shown to the viewer (the profile file's `name`): "Classic", "Preset 1"… */
  name: string;
}

/** Keep in step with catalogue/profiles/: preset_0 (Classic) first, then preset_1…preset_5. */
export const PROFILES: readonly Profile[] = [
  { id: 'preset_0', name: 'Classic' },
  { id: 'preset_1', name: 'Preset 1' },
  { id: 'preset_2', name: 'Preset 2' },
  { id: 'preset_3', name: 'Preset 3' },
  { id: 'preset_4', name: 'Preset 4' },
  { id: 'preset_5', name: 'Preset 5' },
];

const DEFAULT = 'preset_0';
const KEY = 'profile';

export function profileById(id: string): Profile {
  return PROFILES.find((p) => p.id === id) ?? PROFILES[0]!;
}

/** The profile chosen in this browser (Classic until another is picked; storage can be unavailable). */
export function currentProfile(): Profile {
  try {
    return profileById(localStorage.getItem(KEY) ?? DEFAULT);
  } catch {
    return PROFILES[0]!;
  }
}

/**
 * The address of one of the current profile's data files, by its base name. The files are named for the profile
 * and live in its folder: dataUrl('listings.json') -> 'schedules/preset_0/preset_0_listings.json'.
 */
export function dataUrl(file: string, profile: Profile = currentProfile()): string {
  return `schedules/${profile.id}/${profile.id}_${file}`;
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
