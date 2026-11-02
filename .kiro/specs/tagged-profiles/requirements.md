# Tagged catalogue and configurable profiles: requirements

## Introduction

Today a profile is either Classic (channels made from the BBC One / BBC Two / ITV / Channel 4 / CBBC catalogue) or a
hand-written list of programmes per channel (Alex). The rules for each are written into the code: Classic's years,
the watershed, news, films, adverts.

This change tags everything in the catalogue (shows, seasons, films, off-air tapes, adverts) and turns a profile into
a set of choices made per channel from those tags, plus named includes and excludes. The presets are Classic, Brother
(today's Alex, renamed), Mum, Dad, Sister and Child, all written in the same way. Only the owner builds profiles for
now (offline, as today); viewers building their own is expected later, so the design shouldn't rule it out.

The site stays static: schedules are still built on the owner's machine and uploaded. Every viewer of a profile sees
the same moment.

## Glossary

- **Show**: a programme with a run of episodes (Red Dwarf). **Season**: one series of it. **Episode**: one
  instalment; **upload**: a file on archive.org that holds one or more episodes.
- **Film**: a feature film. **Off-air tape**: a recording of a stretch of a channel's output (programmes, adverts,
  continuity), kept as its own type. **Advert**: as catalogued today (category, audience, year, country).
- **Tag**: a label from a fixed list that a show can have several of (decades, genres, countries…). **Attribute**: a
  single value a show or season has one of (format, audience, first shown on). **Measure**: a number worked out for a
  show or season (completeness, renown). **Flag**: a yes/no or a level (special, rating).
- **Renown**: how well known a show or film is out in the world, from outside sources (TMDB votes, Wikipedia
  reads). Not **popularity**, a name kept for what the site's own viewers think of it, if a voting system comes
  later.
- **Genre**: a tag from a two-level list: about 20 **genres** (Lifestyle, Sport), most with **sub-genres** under them
  (Lifestyle → Cookery, Gardening, Antiques; Sport → Football, Boxing, Wrestling). A show with a sub-genre has its
  genre too. **Subject**: what a quiz or panel show is about, named from the same list (A Question of Sport: Quiz,
  subject Sport). A subject doesn't make the show that genre.
- **Decade**: a label for when a season began: 50s, 60s, 70s, 80s, 90s, 00s, 10s. Channels choose by **years** (from
  and to); decades are for showing.
- **Profile**: up to five channels, each with its own **channel settings**. **Preset**: a profile shipped with the
  site (Classic, Brother, Mum, Dad, Sister, Child).
- **Rating**: an age rating on a BBFC-style scale: U, PG, 12, 15, 18.

## Requirements

### 1. Shows, seasons and episodes

**User story:** as the owner, I want the catalogue organised as shows, seasons and episodes, so that tags and choices
can apply to a whole show or to one season.

1. WHEN an upload is catalogued as an episode, THE system SHALL record the show, the season and the episode it is,
   where they can be told.
2. THE system SHALL match each show to outside listings where it can: TVmaze (seasons, episode numbers, air dates,
   genres, network, country) and TMDB (ratings, genres; films too). It SHALL record which listing each was matched
   to.
3. WHEN two uploads are the same episode by the outside listing, THE system SHALL count and schedule it once.
4. THE system SHALL order a show's episodes by the outside listing's order where there is one, and by today's
   rules (series and episode numbers, dates, file names) where there isn't.
5. WHEN a show can't be matched to an outside listing, THE system SHALL still catalogue its episodes, with season
   and year from the upload where given, and say so in the show's report.
6. THE owner SHALL be able to correct a match (wrong show of the same name, a reboot) by hand, as overrides do today.

### 2. Years

**User story:** as the owner, I want to give a channel a range of years, inclusively or exclusively, so that a
1990–1999 channel can have all of a show that ran then, or only the seasons that began then.

1. THE system SHALL record for each season the year it first aired, and for each show its first and last.
2. A channel MAY set **years**, from and to (1990–2005). A show qualifies if any of its seasons began in the range,
   and the mode says which of its seasons outside the range come too:

   | Mode | Seasons that began before the range | Seasons that began after it |
   |---|---|---|
   | **exclusive** | no | no |
   | **inclusive** | yes | yes |
   | **inclusive-pre** | yes | no |
   | **inclusive-post** | no | yes |

   1990–1999 exclusive omits TNG's seasons 1–3 (1987–89); inclusive-pre keeps them. Classic is built from these
   same rules (requirement 9.1); there is no mode for one profile alone.
3. A film SHALL be in range by its year, and an off-air tape by its recording date.
4. WHEN a channel sets no years, THE system SHALL not filter by year.
5. THE system SHALL also label each show with the decades its seasons began in (TNG: 80s, 90s), for showing and for
   choosing from later; channels choose by years, not decades.

### 3. Genre

**User story:** as the owner, I want shows and films tagged by genre from a fixed list with two levels, so that I can
build a broad channel (Sport) or a narrow one (Boxing) from the same tags (and, later, viewers can pick from the same
list).

1. THE system SHALL tag each show and film from one fixed list of genres, two levels deep: about 20 genres, most with
   sub-genres under them. (Animation is a separate flag: requirement 11.) The starting list:

   | Genre | Sub-genres |
   |---|---|
   | Comedy | Sitcom, Sketch, Stand-up, Panel Show\*, Satire |
   | Drama | Period, Medical, Legal, Teen |
   | Soap | |
   | Crime | Detective, Police, Spy |
   | Sci-Fi & Fantasy | Science Fiction, Fantasy, Supernatural |
   | Action & Adventure | Superhero, Martial Arts, Western, War |
   | Horror & Thriller | Horror, Thriller |
   | Children's | |
   | Family | |
   | Game Show & Quiz | Quiz\*, Game Show, Dating |
   | Entertainment & Variety | Chat Show, Talent Show, Magic, Hidden Camera, Pro Wrestling |
   | Music | Chart Show, Live Music, Classical, Music Videos |
   | Documentary & Factual | Nature & Wildlife, History, Science & Technology, Current Affairs, Arts |
   | Lifestyle | Cookery, Gardening, Property, Antiques, DIY & Home, Travel, Fashion & Beauty, Motoring |
   | Reality | Docusoap, Reality Competition |
   | Sport | Football, Rugby, Cricket, Tennis, Golf, Snooker, Darts, Boxing, Wrestling, Athletics, Motor Racing, Horse Racing, Winter Sports |
   | News | |

   \* takes a **subject** (requirement 3.4).

   The list SHALL be kept in one place, so the owner can add a genre or sub-genre, or mark a sub-genre as taking a
   subject, without changing any other code. Every sub-genre SHALL belong to exactly one genre, and no two entries
   SHALL share a name.
2. A show or film SHALL be tagged with the sub-genres that fit it, and with a genre alone where it fits that genre
   but no single sub-genre. A show covering several sports (Grandstand) is Sport, with no sub-genre. A sub-genre
   SHALL carry its genre with it: a Gardening show is a Lifestyle show.
3. A show or film MAY have genres under more than one genre where it truly is both (Red Dwarf: Sitcom and Science
   Fiction). It SHALL be tagged by what it is, not by what it's about:
   - WWF, WCW and the like (American sports entertainment) are Pro Wrestling (Entertainment & Variety), not Sport.
   - Wrestling shown as sport is Wrestling (Sport), staged or not: amateur and Olympic wrestling, and British
     wrestling on World of Sport.
   - Antiques Roadshow is Antiques (Lifestyle), not Documentary & Factual. Top Gear is Motoring (Lifestyle).
4. A show whose sub-genre takes a subject (Quiz, Panel Show) MAY have a **subject**: what it's about, named from the
   same list. Have I Got News For You is Panel Show with the subject Current Affairs; A Question of Sport is Quiz with
   the subject Sport; Never Mind the Buzzcocks is Panel Show with the subject Music. A subject SHALL NOT give the
   show that genre: A Question of Sport is not a Sport show, and HIGNFY is not News or Documentary & Factual. A
   subject carries its genre as a sub-genre does (a quiz about football is a quiz about sport).
5. THE system SHALL take genres and subjects from the outside listings and summary where it can, mapped onto the
   fixed list.
6. THE owner SHALL be able to add or remove a show's or film's genres, sub-genres and subjects by hand.
7. A channel MAY choose any number of genres and sub-genres, mixed. A show or film SHALL qualify if it has any one of
   them:
   - choosing a genre takes everything under it (Sport takes Grandstand and every Boxing show);
   - choosing a sub-genre takes only that sub-genre (Boxing takes neither Grandstand nor Football);
   - choosing a sub-genre with a subject, written `Quiz: Sport`, takes only shows that are both: A Question of Sport,
     and a football quiz, but not Mastermind. `Panel Show: Current Affairs` takes HIGNFY. This is how a Sport
     channel takes sport quizzes as well (`["Sport", "Quiz: Sport", "Panel Show: Sport"]`).
   - Choosing `Quiz` or `Panel Show` takes them whatever their subject.
8. A channel MAY also **exclude** genres, sub-genres and subjects (`Quiz: Sport`), with the same meanings. A show or
   film with any excluded one SHALL NOT qualify, even if it has a chosen one: Comedy without Sci-Fi & Fantasy leaves
   out Red Dwarf; Sport without Boxing leaves out boxing shows but keeps Grandstand (which has no sub-genre). Excluding
   a genre SHALL NOT exclude shows that only have it as a subject: excluding Sport keeps A Question of Sport, and
   excluding `Quiz: Sport` leaves it out. Shows and films named in the channel's includes SHALL still go on
   (requirement 8.2).
9. A genre or sub-genre SHALL be usable however few shows have it; a niche channel is allowed, and the catalogue
   grows.
10. Some genres SHALL bring their own scheduling, wherever they're chosen (today these are special cases of Classic):
    - **News**: not a run in order but a pool of editions, a random one now and then in the early evening (today's
      `NEWS_GAP` and hours). A show with News only as its subject (HIGNFY) is not news and isn't scheduled as news.
    - **Soap**: episodes in order, going out in the early evening, and shown from the channel's chosen years rather
      than the soap's first episode (Coronation Street from 1990, not 1960).
    THE owner SHALL be able to set these rules per channel (how often news comes round, for instance).
11. Sport is a genre, not a kind of title: it comes as shows, events, segments and films alike. A sport title MAY
    later have **competitions** (Premier League, Champions League, FA Cup, the Olympics), a label of their own like
    subjects: a channel MAY choose `Football: Premier League` or `Sport: Olympics`. (Phase 5, once there is sport
    enough to tag.)

### 4. Country of origin

**User story:** as the owner, I want shows and films tagged by where they were made, so that I can make a UK comedy
channel.

1. THE system SHALL tag each show and film with its country (or countries) of origin, from the outside listing,
   Wikipedia or, for Classic's catalogue, its British channel.
2. A channel MAY choose countries; WHEN it does, only shows and films from one of them SHALL qualify.

### 5. Age rating and the watershed

**User story:** as the owner, I want everything rated for age, so that a children's channel shows nothing unsuitable
and nothing for adults goes out before 9pm.

1. THE system SHALL give each show and film a rating (U, PG, 12, 15, 18), and each season the show's unless set
   otherwise.
2. THE rating SHALL be a British one, worked out from what is known, in this order:
   - an official rating from TMDB (free API key): the British certificate where it has one, otherwise the American
     one (TV-Y…TV-MA, G…R) converted to the British scale. Only the British rating is kept, with where it came from;
   - otherwise genre and summary (children's and pre-school are U; post-watershed dramas, explicit content and horror
     are 18) and the nudity and horror checks used today.
   THE system SHALL record where each rating came from.
3. THE owner SHALL be able to set the rating of a show, season or film by hand, and a hand rating SHALL win.
4. WHEN viewers' NSFW reports are acted on, THE affected episode SHALL be rated 18 (an episode-level exception to
   requirement 1).
5. A channel MAY set a **maximum rating**; nothing rated above it SHALL go out on that channel.
6. WHEN a channel has the **watershed** on, nothing rated 18 SHALL start before 21:00 UK time, and SHALL finish by
   05:30. (12 and 15 are unaffected.)

### 6. Specials

**User story:** as the owner, I want to choose whether a channel shows specials, meaning things outside a show's
regular run (Red Dwarf's Smeg Ups, spin-off one-offs), not a special episode within it (The Simpsons' Treehouse of
Horror).

1. THE system SHALL flag as a special anything the outside listing places outside the regular seasons (TVmaze's
   special episodes), and anything an override marks as one. Uploads the crawl would turn away as extras are kept
   as specials only when they're a making-of, or about a favourite (Red Dwarf: Smeg Ups and the like). Bloopers,
   outtakes and behind-the-scenes of anything else stay out.
2. Episodes within a regular season SHALL never be flagged as specials, whatever their title.
3. WHEN a channel has specials off, THE system SHALL not schedule anything flagged as a special.

### 7. Channel settings

**User story:** as the owner, I want each of a profile's five channels to have its own settings, so that one profile
can have a children's channel, a sci-fi channel and so on (as Alex does).

1. A profile SHALL have between one and five channels, numbered 1–5 as viewers see them.
2. EACH channel SHALL have its own settings:
   - years, from and to, and the mode: exclusive, inclusive, inclusive-pre or inclusive-post (requirement 2)
   - genres, and genres excluded (3), and countries (4)
   - first shown on, format, animation, audience and source (11), and the least completeness and renown (12)
   - seasonal episodes in or out of season (11)
   - maximum rating and the watershed (5)
   - specials on or off (6)
   - films: yes (one every so often, as now), no, or only (a films channel, such as Child's channel 4)
   - adverts on or off, and which kind (general, children's), as now
   - off-air tapes on or off
   - events on or off (one-off broadcasts: the Olympics, a coronation, Live Aid), once the catalogue has them
   - hours on air (24 hours, or from and to, as CBBC's 06:00–18:00 today)
   - includes and excludes (requirement 8)
3. A channel with no tag settings and only includes SHALL be valid (nothing but Red Dwarf and Star Trek: TNG).
4. A setting a channel leaves out SHALL default to "no filter" (tags) or to today's behaviour (flags).

### 8. Includes and excludes

**User story:** as the owner, I want to name shows and films to add to a channel or take out of it, so that I can make
fully hand-picked channels or trim what the tags bring in.

1. A channel's **includes** SHALL name shows, seasons or films to put on it whatever its tag settings. They are
   written as today's lists: other names after a `|`, years in brackets.
2. A channel's **excludes** SHALL name shows, seasons or films to take out of what its tags brought in (Game Shows,
   but not Supermarket Sweep). Excludes SHALL not remove what is named in includes.
3. Includes SHALL still be subject to the channel's maximum rating and watershed.
4. THE crawl SHALL search archive.org for every name in any preset's includes, as it does for Alex's lists today.

### 9. Presets

**User story:** as the owner, I want Classic and Alex rebuilt as presets, Alex renamed Brother, and Mum, Dad, Sister
and Child added, so that the site keeps what it has and gains a family of profiles.

1. Classic SHALL be a preset whose channels choose by first shown on (BBC One, BBC Two, ITV, Channel 4, CBBC), years
   1990–2005 inclusive-pre (CBBC 1984–2005), built only from rules any profile can use, with today's watershed, news, soaps, films and breaks. Its schedules SHALL stay at
   their current addresses.
2. Brother SHALL be today's Alex, renamed: a preset made of includes, with today's settings (adverts, children's
   adverts on 5, films of the listed shows, no news, no watershed). Its schedules SHALL move to `/brother/`, and a
   browser that had Alex chosen SHALL get Brother.
3. Mum, Dad, Sister and Child SHALL be presets too, each built around a person born in a given year, as Brother is
   (born 1987): Sister 1996, Mum and Dad 1965 (with different genres from each other). What's on them is the owner's
   to decide (tags, includes or both); this change SHALL provide the means, and starting versions for the owner to
   edit. Child SHALL have a maximum rating of PG on every channel, and every channel a children's one in its own way:
   1. children's TV of 1970–1989
   2. children's TV of 1990–2009, animated only
   3. children's TV of 1990–2009, live action only
   4. children's films
   5. pre-school (audience: pre-school)
4. A profile MAY say the year its person was born. THE starting versions SHALL use it to suggest years: what was on
   when they were a child (about 4 to 12) for children's channels, and as a teenager and young adult (about 13 to
   30) for the others. Brother, born 1987, gets children's TV from 1991 to 1999 and the rest from 2000 to 2017.
   The owner SHALL be able to change the suggested years on any channel.
5. Each preset SHALL be a file in `catalogue/profiles/`, and adding one SHALL need no change to the code. (Today the
   site also lists profiles in `web/src/lib/profile.ts`; that SHALL come from the built files instead.)
6. WHEN the schedules are built, THE system SHALL report for each preset channel what qualified (shows, seasons,
   hours, films) and anything named in includes that wasn't found, like today's report.

### 10. Data and migration

**User story:** as the owner, I want to keep what hours of crawling have found, so that the change doesn't mean
crawling again from scratch.

1. THE new structure SHALL be built from the existing database (items, archive.org metadata cache, loudness, web
   cache). Only the outside listings (one cached lookup per show) need fetching.
2. Lookups SHALL be made one at a time with a pause and cached for good, as now.
3. Tags set by hand SHALL be kept in git (as `overrides.json` is), not only in the database.
4. THE system SHALL keep working for Classic and Alex (then Brother) at every step of the change.
5. THE crawl's year limits (today: 1990–2005, children's from 1984; films 1960–2005) SHALL be settings rather than
   fixed in the code, so they can be widened later for what the presets ask for (Child's 70s and 80s; Brother's adult
   channels into the 2010s). Each channel SHALL still keep to its own years, and Classic SHALL be unaffected. Widening
   them, and the crawl that follows, is a later step.

### 11. Further labels

**User story:** as the owner, I want more ways to describe a show than years, genre and country, so that channels can be
built more finely (a Nickelodeon channel, an "as broadcast" channel, Christmas episodes only in December).

Each is recorded at the level it belongs to, and settable by hand like genres.

| Label | Kind | Level | Values | Source |
|---|---|---|---|---|
| **First shown on** | attribute | show (once, even if it moved: Red Dwarf is BBC Two) | one of a short, closed list, easy to pick: BBC One, BBC Two, ITV, Channel 4, Channel 5, CBBC, Sky One, Nickelodeon, Cartoon Network, Disney Channel, Fox Kids, US Networks, Other. Sister channels and companies fold in (ITV2 and Granada are ITV; E4 is Channel 4; Dave is BBC Two; FX and Comedy Central are Sky One) | TVmaze network, Wikipedia; Classic's British channel |
| **Format** | attribute | show | series, serial or mini-series, one-off, short (episodes under 15 minutes) | listing, lengths |
| **Animation** | flag | show | animated or live action | listing genres and type |
| **Audience** | attribute | show | pre-school, children, family, teen, adult | genre, listing, rating |
| **Seasonal** | tag | season or episode | Christmas, Halloween, summer | episode titles and air dates |
| **Daypart** | tag | show | breakfast, daytime, primetime, late | today's rules (`PART_RULES`), and soaps' and news' |
| **Source** | attribute | upload | off-air recording, VHS, DVD, HD rip | upload title and description |
| **Language** | attribute | show and upload | the spoken language (English for now; dubs stay out) | archive.org metadata, listing |

1. A channel MAY choose values of any of these, and only what has one of them SHALL qualify. A flag MAY be asked for
   either way: animated only, or live action only (a live-action children's channel). A channel choosing
   **source: off-air** SHALL prefer and then require off-air copies of each episode.
2. Seasonal episodes SHALL go out only in their season (Christmas episodes in December) on a channel that asks for
   that, and anywhere on one that doesn't.
3. Daypart SHALL stay a tie-breaker for when something goes out (as today), not a filter, unless a channel asks for
   it as a filter.

### 12. Measures

**User story:** as the owner, I want to know how complete and how well known each show is, so that a channel can leave
out shows with a handful of episodes or favour the famous ones.

1. THE system SHALL work out for each show and season its **completeness**: the share of its episodes (by the outside
   listing) that are on archive.org and playable.
2. THE system SHALL work out for each show and film its **renown**: how well known it is from outside sources, kept
   per source so more can be added. TMDB's vote count is the main one (every show and film has it), with Wikipedia
   pageviews where today's programme list has them. The name **popularity** is kept for the site's own viewers'
   votes, should a voting system come later, so the two are never mixed up.
3. A channel MAY set a least completeness or renown, and MAY weight airtime by renown.
4. THE reports SHALL show both.

### 13. Requests

**User story:** as the owner, I want to ask for something to be added ("Alan Titchmarsh's gardening shows") and have
it found, tagged and shown on every channel it suits, so that growing the catalogue doesn't mean editing lists and
profiles by hand.

1. THE system SHALL keep one **wanted list** in git (`catalogue/wanted.json`) of every show and film the crawl looks
   for, each saying how it got there: the popular-programme list, a request, a preset's includes. The hand lists now
   in the code (news bulletins, soaps) SHALL move into it.
2. A **request** SHALL be able to name:
   - shows or films by title;
   - a person (presenter, actor, writer), optionally narrowed by genre, years, country or channel ("Alan Titchmarsh",
     Lifestyle);
   - or a channel or network and genre ("ITV game shows of the 90s").
3. FOR a request naming a person or a group, THE system SHALL look up the matching shows and films in the outside
   listings (TMDB credits, TVmaze), and list them with their years, channel and genres, for the owner to confirm
   before anything is added.
4. WHEN a request is confirmed, THE system SHALL add each show or film to the wanted list with its tags from the
   listings, and the owner's request saved with it.
5. THE crawl SHALL be able to search for only what's new on the wanted list (`crawl --new`): its uploads found,
   sorted, tagged and link-checked, without the routine full crawl.
6. WHEN the schedules are next built, every preset channel whose settings it matches SHALL take it, with no change to
   the profile. A request MAY also name channels to add it to as an include ("and put it on Mum's channel 3").
7. THE system SHALL report on each request: what was found on archive.org (episodes, hours, seasons), what wasn't,
   and which preset channels it went on.
8. Requests SHALL be made from the command line (the owner, or the assistant on the owner's behalf). A form on the
   site is a later change.

## Decided

- Tags and ratings apply to shows and seasons (and films). Episodes carry only what is about them alone: special or
  not, seasonal (a Christmas episode in an ordinary season), and a rating raised by viewers' reports.
- Only the owner builds profiles for now, offline. Viewer-built profiles are a later change.
- Five channels at most per profile, each with its own settings.
- The watershed concerns 18 only.
- Off-air tapes stay their own type, without genres, for now.
- Ratings come first from TMDB (free API key), then from genre and summary.
- News and Soap are genres any channel can choose, with their scheduling rules attached. Soap stays a genre of its
  own, not a sub-genre of Drama, so choosing Drama doesn't bring in the soaps and their scheduling.
- Genres are two levels: genre and sub-genre, no deeper. A show may have only the genre (Grandstand: Sport), and may
  cross genres where it truly is both (Red Dwarf). It's tagged by what it is, not what it's about (WWF is
  entertainment, World of Sport wrestling is sport; Antiques Roadshow and Top Gear are lifestyle). Thin tags are fine.
- What a quiz or panel show is about is a subject, not a genre: `Quiz: Sport` is chosen on purpose, and choosing or
  excluding Sport doesn't touch it.
- Channels can exclude genres, sub-genres and subjects as well as choose them (Comedy without Sci-Fi & Fantasy; Sport
  without Boxing). An exclude wins over a chosen genre; a named include wins over both.
- The presets are Classic, Brother (today's Alex), Mum, Dad, Sister and Child.
- All the further labels are in (requirement 11), with completeness and renown as measures (12), not tags.
- Renown (outside sources: TMDB votes, Wikipedia) is named apart from popularity, which is kept for viewers' own
  votes later.
- First shown on is once per show, even where a show moved channel.
- Presets are built around a person's birth year: Brother 1987, Sister 1996, Mum and Dad 1965.
- Child goes no higher than PG.
- Animation is a flag, usable either way (animated only, live action only).
- The TMDB key is in the `TMDB_API_KEY` user environment variable on the owner's machine, never in git.
- Child has no birth year: five children's channels of different flavours (requirement 9.3).
- Channels choose by years (from and to), not decades; decades are a label only.
- Year modes are exclusive, inclusive, inclusive-pre and inclusive-post. Classic is 1990–2005 inclusive-pre: no
  profile has rules of its own. Against today, Classic drops seasons after 2005 of shows that began in the era
  (Bargain Hunt, Doctors) and the 2008 grace for shows that ended soon after 2005.
- Ratings are stored as British ones only; American ratings are converted when they're looked up.
- Films per channel are yes, no or only.
- Requests (13) come before widening the crawl: the system first learns to add things by request; the wider crawl
  of the 70s, 80s and 2010s comes after, as a later step.

## Open questions

None for the requirements. The design follows.
