# End-to-end fixtures

The site only reads what the scheduler writes, so each fixture preset stands for an awkward **profile shape**, laid
out the way `tools/rewind/services/schedule.py` lays that shape out. `make.ts` writes them; run it from `web/` after
changing it, and commit what it writes:

```bash
node e2e/fixtures/make.ts
```

`tests/e2e-fixtures.test.ts` reads them all through the site's own parsers. Every loop is whole days from EPOCH
(2026-01-01 00:00 UTC, GMT in London), so a time on the loop reads the same in the guides. Tests start at **20:10**.

| Preset     | Imagined profile                                                             | What it produces                                                                                                                                                                                                                                                                                   |
| ---------- | ---------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `preset_0` | Classic-like: five networks, 1990–2005                                       | Ch1 BBC One: chaptered daytime tape, soap, news, drama, film straight through, continuity. Ch2 BBC Two: Red Dwarf, panel show, film. Ch3 ITV: soap, adverts, The Bill (estimated rating), Zulu in two parts. Ch4 Channel 4: a **two-day** loop. Ch5 CBBC: `hours` 07:00–19:00, so closed at 20:10. |
| `preset_1` | `films: only`, `exclude_genres: ["All"]` (includes only), `include` one film | Ch1: Zulu back-to-back nine times with breaks, then half-hour closedowns. Ch2–4: nothing selected, a whole day of closedown. Ch5: no file ("No signal").                                                                                                                                           |
| `preset_2` | `year_from`/`year_to` 1993–1993                                              | Ch1: one show of three episodes, back-to-back all day. Ch2: two shows of two episodes, taking turns. Ch3–5: no file.                                                                                                                                                                               |
| `preset_3` | `include` only advert and continuity reels                                   | Ch1: advert reels as tapes, with breaks cut from the same reels between. Ch2: continuity reels back-to-back, no breaks.                                                                                                                                                                            |
| `preset_4` | `hours` 18:00–02:00, `watershed`, adverts                                    | Ch1: closed 02:00–18:00, Gladiators at 20:10, an 18-rated film after 21:00.                                                                                                                                                                                                                        |
| `preset_5` | never built                                                                  | No folder: every channel "No signal", no stats, no listings.                                                                                                                                                                                                                                       |

What's on at 20:10 (day one):

| Preset     | Ch1                         | Ch2                     | Ch3       | Ch4        | Ch5       |
| ---------- | --------------------------- | ----------------------- | --------- | ---------- | --------- |
| `preset_0` | Bergerac                    | Have I Got News for You | The Bill  | Father Ted | closedown |
| `preset_1` | Zulu                        | closedown               | closedown | closedown  | No signal |
| `preset_2` | Desmond’s (ep 2)            | Drop the Dead Donkey    | No signal | No signal  | No signal |
| `preset_3` | 1994 ITV Advert Compilation | BBC One Continuity 1990 | No signal | No signal  | No signal |
| `preset_4` | Gladiators                  | No signal               | No signal | No signal  | No signal |

**Rewind Video** (`public/vhs/`): two weeks of shelves either side of the tests' clock, the week begun Friday 26
December 2025 (Toy Story, Babe, Hook, Jumanji with a guessed PG, GoldenEye, Heat, and Alien out of stock) and the
next from Friday 2 January (The Fugitive alone); one Looney Tunes cartoon and one advert in the pre-roll pool, no
trailers. A rented tape of Hook runs warning, cartoon, advert, feature card, film (`e2e/support/video.ts`).

**Quickfire** (`public/games/`): three days of ten questions (31 December 2025, 1 and 2 January 2026, GMT). Today's
question n has its right answer at A, B, C, D in turn (n % 4); the first ("Which channel first showed Red Dwarf?") has
an explanation and a catalogue link, the third no hint. One practice pool file of 30 questions.

**No Signal** (`public/games/hangman_*`): three days; today's five are Red Dwarf (a show with a clue and a link), Heat,
Zulu, Jaws and the actor Craig Charles. A practice pool of 20 puzzles, all "Heat". **Which came first?**
(`first_pool.json`): Red Dwarf 1988, Bergerac 1981, Zulu 1964, Heat 1995.
