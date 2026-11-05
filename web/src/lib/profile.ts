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

/**
 * The current profile's schedule build stamp (the `built` field the scheduler writes into its stats.json), for
 * telling whether its 5-channel loop was rebuilt since a preset's favourites were made (R6). Null when the file
 * can't be read or carries no stamp.
 */
export async function fetchBuildStamp(profile: Profile = currentProfile()): Promise<string | null> {
  try {
    const r = await fetch(dataUrl('stats.json', profile));
    if (!r.ok) return null;
    const stats = (await r.json()) as { built?: string | null };
    return stats.built ?? null;
  } catch {
    return null;
  }
}

/**
 * Change profile and start the page again. Favourites are persistent and siloed per preset, so they are not
 * touched: the new preset simply loads its own, and the TV follows them afresh (the follow state is transient,
 * held in memory for the page, so the reload clears it).
 */
export function chooseProfile(id: string): void {
  try {
    localStorage.setItem(KEY, profileById(id).id);
  } catch {
    /* nothing kept, nothing to clear */
  }
  location.reload();
}
