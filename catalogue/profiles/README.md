# Configuring a profile

A **profile** is one version of the schedule: five channels, each a set of rules over the tagged catalogue. The
scheduler (`python -I tools/catalogue.py schedule`) reads each `catalogue/profiles/<id>_profile.json` and writes that
profile's channels to `web/public/schedules/<id>/`. `preset_0` is Classic; `preset_1`–`preset_5` are the themed
presets. On the site, the profile dropdown switches between them.

This is the authoritative guide to every field, what it does, and how to express common intents. The schema is
enforced by `tools/rewind/library/profile_v2.py`: a wrong value **fails the build with a named error** rather than
quietly emptying a channel, so if the scheduler rejects a profile, read the message, it names the channel and field.

---

## Shape of a profile file

```json
{
  "version": 2,
  "name": "Classic",
  "settings": { ...global layout knobs... },
  "channels": [ { "number": 1, ...channel settings... }, ... ]
}
```

- `version` must be `2`.
- `name` is shown in the profile dropdown.
- `settings` are the **layout knobs** (tuning), inherited by every channel; a channel may override any of them.
- `channels` is a list of 1–5 channels, each with a unique `number` 1–5.

A setting left out (absent, or explicitly `null`) takes its **default**. `null` means "no filter / inherit the
default", it never means "match nothing" (except where noted for the rating band).

---

## How a channel picks what it shows

For each title in the catalogue, a channel keeps it if it **passes the channel's filters** (genres, network,
audience, year, …) **and** there is something to watch. On top of that, the channel's **`include`** list is added
**whatever the filters** (an include is always shown, even outside the year window or genres). The channel's
**`exclude`** list and **`exclude_genres`** remove titles.

So the mental model is:

```
shown = (titles that pass the filters)  -  (exclude / exclude_genres)  +  (include, always)
```

Two important consequences:

- **Empty `genres` means "no genre filter"**, i.e. a genre doesn't narrow the channel. It does **not** mean "nothing".
  If a channel has empty `genres` and no other filter either, it would take the whole catalogue. To make a channel
  **includes-only**, see the pattern below.
- **`include` ignores the filters.** A title you name in `include` is shown even if it falls outside the channel's
  year window, genres, audience, etc. Use `include` for "always carry these specific titles".

### The "includes-only" pattern (`exclude_genres: ["All"]`)

To make a channel show **only** its `include` list and nothing the filters would otherwise pull in, declare it
explicitly:

```json
"genres": [],
"exclude_genres": ["All"],
"include": ["Red Dwarf", "Fawlty Towers", "Blackadder"]
```

`"All"` is a special genre that matches **every** title, so putting it in `exclude_genres` removes everything the
filters picked, leaving only the `include` list. This is the clean, declarative way to say "this is a hand-picked
channel", rather than relying on the absence of filters. (A year window or any other filter on such a channel is then
irrelevant to selection; the includes come through regardless.)

---

## Channel fields

### What the channel carries

| field | type / values | default | what it does |
|---|---|---|---|
| `number` | 1–5 | (required) | the channel number; unique within the profile |
| `name` | text | the number | the channel's name on the site |
| `films` | `"yes"` / `"no"` / `"only"` | `"yes"` | `yes`: films mixed in among shows; `no`: no films; `only`: a films-only channel, films back-to-back, no shows/segments |
| `include` | list of title names | `[]` | titles always carried, whatever the filters (see note on aliases/years below) |
| `exclude` | list of title names | `[]` | titles never carried, even if the filters would |

### Genre filters

| field | type / values | default | what it does |
|---|---|---|---|
| `genres` | list of genre entries | `[]` (no genre filter) | a title must match **at least one** to qualify; empty = no genre constraint |
| `exclude_genres` | list of genre entries | `[]` | a title matching **any** is removed, even if `genres` let it in; `["All"]` removes everything (includes-only) |

Genre entries are from the genre vocabulary (two levels: a parent, or `"Parent: Sub"`). The parents are:
`Comedy`, `Drama`, `Soap`, `Crime`, `Sci-Fi & Fantasy`, `Action & Adventure`, `Horror & Thriller`, `Children's`,
`Family`, `Game Show & Quiz`, `Entertainment & Variety`, `Music`, `Documentary & Factual`, `Sport`, `News`, and more
(see `tools/rewind/library/tags.py` `GENRES` for the full set and sub-genres). Use a **parent** to cast wide
(`"Horror & Thriller"` = any horror or thriller), or `"Parent: Sub"` to narrow (`"Crime: Detective"`). `"All"` is the
match-everything keyword for `exclude_genres` (or `genres`, to take literally everything).

A film is tagged with its own genres; a channel's genre filter applies to films too (a films-only channel still
honours `genres`/`exclude_genres`).

### The other filters (a title must satisfy each one that is set)

| field | type / values | default | what it does |
|---|---|---|---|
| `countries` | list of 2-letter codes, e.g. `["GB"]` | `null` | the title's country must be one of these |
| `first_shown_on` | list from the network list | `null` | **shows only**: the channel a show first aired on (`BBC One`, `BBC Two`, `ITV`, `Channel 4`, `Channel 5`, `CBBC`, …). A film carries none, so this never rules a film out |
| `format` | list: `series` / `serial` / `one-off` / `short` | `null` | **shows only**: the show's format |
| `audience` | list: `children` / `pre-school` / `teen` / `family` / `general` | `null` | the title's audience must be one of these |
| `animated` | `true` / `false` | `null` | require animated (`true`) or live-action (`false`); `null` = either |
| `min_completeness` | 0–1 | `null` | **shows only**: at least this share of the show's episodes available |
| `min_renown` | whole number | `null` | at least this renown score |
| `source` | list: `off-air` / `vhs` / `dvd` / `hd` | `null` | restrict to these source kinds |

`first_shown_on`, `format` and `min_completeness` are **show-only**: a film or segment carries none of them, so those
filters never exclude a film. (That's why a films channel is filtered by `genres`, `audience`, year and rating, not by
`first_shown_on`.)

### Years

| field | type | default | what it does |
|---|---|---|---|
| `year_from` | year or `null` | `null` | start of the channel's year window |
| `year_to` | year or `null` | `null` | end of the window |
| `years_mode` | `exclusive` / `inclusive` / `inclusive-pre` / `inclusive-post` | `inclusive` | how a show's boundary seasons are treated |

- For a **film**, the window is a simple test: the film's year must fall in `[year_from, year_to]`. **`years_mode`
  is ignored for films** (it only governs shows).
- For a **show**, a show qualifies if any season began in the window; `years_mode` then says which of its *other*
  seasons come too: `exclusive` only the in-window seasons; `inclusive` the ones either side as well; `inclusive-pre`
  the earlier ones too; `inclusive-post` the later ones too.
- A title named in `include` is carried **regardless of the year window**.
- Set only one of `year_from`/`year_to` for an open-ended window. Both `null` = no year filter.

### Ratings

| field | values | default | what it does |
|---|---|---|---|
| `max_rating` | `U` / `PG` / `12` / `15` / `18` | `null` | ceiling: drop anything rated **above** this |
| `min_rating` | `U` / `PG` / `12` / `15` / `18` | `null` | floor: drop anything rated **below** this |

- Together they form a band `[min, max]`. `min == max` means **only** that exact rating.
- Ratings order weakest→strongest: `U < PG < 12 < 15 < 18`.
- A title with **no** rating is kept by both (the band is about known ratings; "unknown" isn't treated as too strong
  or too weak).
- `min_rating` above `max_rating` is rejected at build time.
- Applies to films and show episodes alike.

### Suitability and the watershed

| field | type | default | what it does |
|---|---|---|---|
| `watershed` | `true` / `false` | `false` | when true, an 18-rated item is held to the night (21:00+); independent of `max_rating` |
| `nsfw` | `true` / `false` | `true` | show items viewers reported NSFW? **`false` on a children's channel** keeps them off entirely; otherwise they're held to the night |

### Adverts, continuity and segments

| field | type | default | what it does |
|---|---|---|---|
| `breaks` | `true` / `false` | `false` | cut ad breaks between programmes (era-matched adverts) |
| `advert_categories` | list | `[]` (all) | which advert categories to allow; `[]` = all (less any children's exclusions) |
| `children_adverts` | `true` / `false` | `false` | a children's channel: only child-safe adverts, never alcohol/betting/adult |
| `junctions` | `true` / `false` | `false` | use short continuity junctions between programmes (the BBC style, no adverts) |
| `segments` | `true` / `false` | `false` | show off-air recordings (whole tapes) like films |
| `specials` | `true` / `false` | `false` | include specials (making-of, etc.) as episodes |

### Scheduling shape

| field | type | default | what it does |
|---|---|---|---|
| `hours` | `[open, close]` in 0–24 | `[0, 24]` | hours on air; outside them the channel shows closedown. `[6, 18]` = a daytime channel |
| `dayparts` | list: `morning`/`lunch`/`afternoon`/`evening`/`night` | `null` | restrict the channel to certain parts of the day |
| `soap_hours` | `[open, close]` | `null` | when soaps may air |
| `weight_by_renown` | `true` / `false` | `false` | favour better-known titles when filling airtime |

### include/exclude title names

- Names match a title's name or an alias; put alternatives after `|`: `"Teenage Mutant Ninja Turtles | TMNT"`.
- A trailing year or range disambiguates: `"Friends (1994)"`, `"The Office (2001)"`.
- An `include` is carried even if nothing of it is held yet (it shows as "coming"), so a profile doubles as an
  acquisition wishlist.

---

## The global `settings` (layout knobs)

Set once per profile; any channel may override by naming the same key. These tune pacing, not what a channel carries.

| setting | default | what it does |
|---|---|---|
| `max_share` | `0.06` | the most of a channel's airtime one show may take (so a huge run can't dominate) |
| `films_per_day` | `1.5` | soft target for films a day (`min_film_gap` wins where they conflict) |
| `min_film_gap` | `6` | hard minimum hours between films |
| `max_loop_days` | `365` | ceiling on the loop length (the loop is sized from the runs, capped here) |
| `news_every` | `36` | hours between news editions on a channel with News-genre shows |
| `repeat_gap` | `3` | hours before a show repeats while anything else suits |
| `max_per_day` | `4` | most times a show airs in a day |
| `min_copy_confidence` | `null` | keep a copy below this confidence off the channel: a level (`settled`, `placed`) or `"agrees/basis"` like `"2/3"`; `null` = no floor |

---

## Worked scenarios

**A themed genre channel** (e.g. all comedy, 1990–2005, UK):
```json
{ "number": 2, "name": "Comedy", "genres": ["Comedy"], "countries": ["GB"],
  "year_from": 1990, "year_to": 2005 }
```

**A network channel** (everything that first aired on BBC One, no genre limit):
```json
{ "number": 1, "name": "BBC One", "genres": [], "first_shown_on": ["BBC One"],
  "year_from": 1990, "year_to": 2005, "films": "yes" }
```
(Empty `genres` + a `first_shown_on` filter = "all BBC One shows in range". The network filter is what keeps it from
being the whole catalogue.)

**A hand-picked channel** (only the shows you list, nothing else):
```json
{ "number": 1, "name": "Primetime", "genres": [], "exclude_genres": ["All"],
  "include": ["Friends (1994)", "ER", "The Simpsons"] }
```
(`exclude_genres: ["All"]` removes everything the filters picked; only the `include` list remains.)

**A films-only channel** (action/horror films, 1980–2000):
```json
{ "number": 4, "name": "Movies", "films": "only",
  "genres": ["Action & Adventure", "Horror & Thriller"],
  "year_from": 1980, "year_to": 2000 }
```
(`films: "only"` lays films back-to-back across a loop; the genre/year filters pick which.)

**A children's channel** (kids' cartoons, child-safe, no NSFW, daytime):
```json
{ "number": 5, "name": "Kids & Cartoons", "audience": ["children", "pre-school"],
  "animated": true, "nsfw": false, "children_adverts": true, "breaks": true,
  "year_from": 1992, "year_to": 2005, "films": "no" }
```

**A family films channel capped at PG** (no scary films):
```json
{ "number": 3, "name": "Family Films", "films": "only",
  "exclude_genres": ["Horror & Thriller"], "audience": ["children", "family"],
  "max_rating": "PG", "year_from": 1992, "year_to": 2005 }
```

**An adults-only late channel** (only 18s, held to the night):
```json
{ "number": 4, "name": "After Dark", "min_rating": "18", "max_rating": "18",
  "watershed": true }
```
(`min_rating == max_rating == "18"` means only 18-rated titles.)

---

## Tips

- **If a channel comes out empty or as closedown**, it means nothing in the catalogue matched its filters (e.g. a
  Sport channel when no sport has been acquired), or an includes-only channel's named shows aren't held yet. That's
  correct behaviour (an empty channel shows the test card), not a bug, acquire the content or loosen the filters.
- **If a channel comes out huge** (the whole catalogue), it likely has empty `genres` and no other filter; add a
  filter, or make it includes-only with `exclude_genres: ["All"]`.
- **Always re-run the scheduler after editing a profile**, and only run **one** scheduler process at a time (two at
  once writing the same files corrupts the output). Verify the channels look right before deploying.
- **Validate quickly**: `python -I tools/catalogue.py schedule --profile <id>` builds just that profile and reports
  each channel's size; a wrong value fails with a message naming the channel and field.
