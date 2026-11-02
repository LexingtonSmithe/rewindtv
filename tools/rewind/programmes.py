"""Popular programmes.

The best-known British programmes of the era, from Wikipedia's decade categories, ranked by how much
their articles are still read. Their infoboxes give the channel and the years they ran. The crawl then
looks for uploads named after them, so channels carry what people actually watched.
"""
import json
import re
import sys
import time
import urllib.error
import urllib.parse

from .archive import fetch_json
from .channels import ON_AIR
from .config import PROGRAMMES, load_json
from .text import batches, clean_description, norm, short, years_in

# Wikipedia files a series under the decade it started, so the long runners that filled daytime
# (Countdown, Antiques Roadshow…) are in the earlier decades. Infoboxes decide who aired in 1990-2005.
PROGRAMME_CATEGORIES = ["1960s British television series", "1970s British television series", "1980s British television series",
                        "1990s British television series", "2000s British television series",
                        "1980s British children's television series", "1990s British children's television series"]
PER_CHANNEL = 250   # the most-read are mostly prime time; going deeper brings in daytime
# Infobox network -> channel. The first one named is where the programme started.
NETWORKS = [
    ("CBBC", r"CBBC|Children's BBC|BBC Children"),
    ("BBC One", r"BBC ?(One|1)\b"),
    ("BBC Two", r"BBC ?(Two|2)\b"),
    ("Channel 4", r"Channel 4\b|\bC4\b"),
    ("ITV", r"\bITV|CITV|Granada|Carlton|Central Independent|Central Television|Thames|LWT|London Weekend|Yorkshire Television"
            r"|Anglia|HTV|Tyne Tees|\bTVS\b|Meridian|Scottish Television|\bSTV\b|GMTV|TV-am|Border Television|Grampian"
            r"|Ulster Television|Westcountry"),
]


def wiki_query(**params):
    """An action-API query, following continuations and merging the results by page."""
    params.update(action="query", format="json", formatversion=2)
    pages, members, cont = {}, [], {}
    while True:
        r = fetch_json("https://en.wikipedia.org/w/api.php?" + urllib.parse.urlencode({**params, **cont}))
        time.sleep(0.2)
        q = r.get("query", {})
        members += q.get("categorymembers", [])
        for p in q.get("pages", []):
            merged = pages.setdefault(p["title"], {})
            for k, v in p.items():
                if isinstance(v, dict) and isinstance(merged.get(k), dict):
                    merged[k].update(v)
                else:
                    merged[k] = v
        if "continue" not in r:
            return members or list(pages.values())
        cont = r["continue"]


def category_pages(root, depth=2):
    """Articles in a category and its British subcategories (dramas, sitcoms, game shows…)."""
    seen, pages, todo = set(), {}, [(f"Category:{root}", 0)]
    while todo:
        cat, d = todo.pop()
        if cat in seen:
            continue
        seen.add(cat)
        for m in wiki_query(list="categorymembers", cmtitle=cat, cmtype="page|subcat", cmlimit=500):
            if m["ns"] == 0:
                pages[m["title"]] = root
            elif d < depth and "British" in m["title"] and "debuts" not in m["title"] and "endings" not in m["title"]:
                todo.append((m["title"], d + 1))
    return pages


def infobox_field(text, *names):
    for name in names:
        m = re.search(r"^\s*\|\s*" + name + r"\s*=\s*(.+)$", text, re.M | re.I)
        if m and m.group(1).strip():
            return m.group(1)
    return ""


def run_years(text):
    first = years_in(infobox_field(text, "first_aired", "released", "first_run", "airdate"))
    last_field = infobox_field(text, "last_aired", "last_run")
    last = years_in(last_field)
    if not first:
        return None, None
    return first[0], 9999 if re.search(r"present", last_field, re.I) or not last else last[0]


def build_programmes():
    pages = {}
    for root in PROGRAMME_CATEGORIES:
        found = category_pages(root)
        print(f"  {root}: {len(found)} articles", file=sys.stderr)
        for title, r in found.items():
            pages.setdefault(title, set()).add(r)

    views = {}
    for batch in batches(pages, 50):
        for p in wiki_query(prop="pageviews", pvipdays=60, titles="|".join(batch)):
            views[p["title"]] = sum(v or 0 for v in (p.get("pageviews") or {}).values())
    ranked = sorted(pages, key=lambda t: -views.get(t, 0))[:6000]

    found = []
    for batch in batches(ranked, 50):
        for p in wiki_query(prop="revisions", rvprop="content", rvslots="main", titles="|".join(batch)):
            text = (p.get("revisions") or [{}])[0].get("slots", {}).get("main", {}).get("content", "")
            if "{{infobox television" not in text.lower() or re.search(r"\bnews\b", infobox_field(text, "genre"), re.I):
                continue
            network = re.sub(r"<!--.*?-->", "", infobox_field(text, "network", "channel"))
            hits = [(m.start(), ch) for ch, pattern in NETWORKS for m in [re.search(pattern, network, re.I)] if m]
            if not hits:
                continue
            channel = min(hits)[1]
            kids = (any("children" in r for r in pages[p["title"]])
                    or bool(re.search(r"children", infobox_field(text, "genre"), re.I)))
            if kids and channel in ("BBC One", "BBC Two"):
                channel = "CBBC"
            start, end = run_years(text)
            earliest = 1984 if kids else 1990
            if not start or start > 2005 or end < earliest:
                continue
            name = re.sub(r"\s*\([^)]*\)$", "", p["title"])
            if len(norm(name)) < 4:
                continue
            found.append({"name": name, "page": p["title"], "channel": channel, "start": start, "end": end,
                          "kids": kids, "views": views.get(p["title"], 0)})

    chosen = []
    for ch in ON_AIR:
        chosen += sorted((p for p in found if p["channel"] == ch), key=lambda p: -p["views"])[:PER_CHANNEL]
    for batch in batches([p["page"] for p in chosen], 20):
        for p in wiki_query(prop="extracts", exintro=1, explaintext=1, exsentences=3, titles="|".join(batch)):
            for prog in chosen:
                if prog["page"] == p["title"] and p.get("extract"):
                    prog["summary"] = short(p["extract"])
                    prog["link"] = "https://en.wikipedia.org/wiki/" + urllib.parse.quote(p["title"].replace(" ", "_"))
    PROGRAMMES.write_text(json.dumps(chosen, indent=1, ensure_ascii=False), encoding="utf-8")
    for ch in ON_AIR:
        top = [p["name"] for p in chosen if p["channel"] == ch]
        print(f"{ch}: {len(top)} programmes, e.g. {', '.join(top[:8])}", file=sys.stderr)


# News bulletins of the era. Wikipedia's popularity ranking suits programmes people watch as a run, not the news,
# so these are listed by hand. The schedule drops one in every now and then, a random edition from the era: a look
# back at what was news one day in 1997, rather than a series run in order.
NEWS_PROGRAMMES = [
    ("BBC One", ["Six O'Clock News", "Nine O'Clock News", "One O'Clock News", "BBC News at Ten", "Breakfast News",
                 "Look North", "Midlands Today", "Points West", "Newsroom South East", "Look East", "Reporting Scotland"]),
    ("BBC Two", ["Newsnight"]),
    ("ITV", ["News at Ten", "ITV Evening News", "ITV Lunchtime News", "ITN Evening News", "London Tonight", "Granada Reports",
             "Central News", "Meridian Tonight", "Tyne Tees Today", "Anglia News", "Calendar News"]),
    ("Channel 4", ["Channel 4 News"]),
    ("CBBC", ["Newsround"]),
]


# Soap operas: each channel had its own, but the long runners aren't in Wikipedia's decade categories (EastEnders is
# filed under its 1985 debut), so they're listed by hand, with the years they ran. Unlike other programmes that began
# before the era, a soap is shown from 1990 rather than its first episode (Coronation Street began in 1960): it's the
# era that's wanted, not the whole run. They go out in the early evening (see schedule.parts_for).
SOAP_PROGRAMMES = [
    ("BBC One", [("EastEnders", 1985, 9999), ("Eldorado", 1992, 1993)]),
    ("ITV", [("Coronation Street", 1960, 9999), ("Emmerdale", 1972, 9999), ("Crossroads", 1964, 2003)]),
    ("Channel 4", [("Brookside", 1982, 2003), ("Hollyoaks", 1995, 9999)]),
]
# One word, but no other programme is called that: a year from the era is enough to go on ("EastEnders 1995"). Not
# Crossroads or Eldorado, which are ordinary words (and a 2002 film).
DISTINCT_NAMES = {"EastEnders", "Emmerdale", "Brookside", "Hollyoaks"}


def soap_programmes():
    return [{"name": name, "channel": channel, "start": start, "end": end, "kids": False, "views": 0, "soap": True,
             **({"distinct": True} if name in DISTINCT_NAMES else {})}
            for channel, soaps in SOAP_PROGRAMMES for name, start, end in soaps]


# Programmes missing from Wikipedia's lists that are wanted all the same, with the years they ran. (These move to
# catalogue/wanted.json with the tagged-profiles change.)
HAND_PROGRAMMES = [
    ("BBC Two", [("Red Dwarf", 1988, 2020)]),
]
# The owner's favourites: everything about them is welcome, and whatever isn't an episode (Red Dwarf's Smeg Ups, its
# making-of documentaries, the Children in Need sketch) is kept as a special rather than turned away as an extra.
FAVOURITES = {"Red Dwarf"}
DISTINCT_NAMES.add("Red Dwarf")


def hand_programmes():
    return [{"name": name, "channel": channel, "start": start, "end": end, "kids": False, "views": 0,
             **({"distinct": True} if name in DISTINCT_NAMES else {})}
            for channel, names in HAND_PROGRAMMES for name, start, end in names]


def news_programmes():
    return [{"name": name, "channel": channel, "start": 1960, "end": 9999, "kids": channel == "CBBC", "views": 0, "news": True}
            for channel, names in NEWS_PROGRAMMES for name in names]


def load_programmes():
    """The popular programmes from Wikipedia, the news bulletins and the soaps."""
    progs = load_json(PROGRAMMES, [])
    for flag, hand in (("news", news_programmes()), ("soap", soap_programmes()), ("hand", hand_programmes())):
        listed = {p["name"]: p for p in hand}
        for p in progs:
            if p["name"] in listed:   # on Wikipedia's list too (Newsround): still news, or a soap
                p[flag] = True
                del listed[p["name"]]
        progs += listed.values()
    for p in progs:
        p["norm"] = f" {norm(p['name'])} "
    return sorted(progs, key=lambda p: -len(p["norm"]))   # "Bad Girls" before "Girls"


def match_programme(title, progs):
    t = f" {norm(title)} "
    return next((p for p in progs if p["norm"] in t), None)


# ---------- which uploads count as episodes ----------

TITLE_HINT = re.compile(r"\bBBC|CBBC|CITV|Channel 4|\bC4\b|\bITV|British|\bUK\b|VHS|off.air|recording|broadcast", re.I)
UPLOADS_PER_PROGRAMME = 25
PROFILE_UPLOADS = 60        # ...for a profile's programmes
PROFILE_SEARCH_PAGES = 5
SEARCH_PAUSE = 1.0          # seconds between searches
MODERN_RIP = re.compile(r"web-?dl|web-?rip|\b(720|1080|2160)p\b|iplayer|\bITVX\b|britbox|\bnetflix\b|\bamzn\b", re.I)
# Straight after the programme's name: "MasterChef Au", "Supermarket Sweep USA"
FOREIGN_VERSION = re.compile(r"^(au|aus|us|usa|nz|australia|australian|america|american|canada|canadian|new zealand)\b")
# American game show uploads: an archive's numbering ("Supermarket Sweep (April 18, 1990 | #1_1055)",
# "Episode #0809"), or the contestant pairs as the title ("Danny & Candace/Lisa & Shaneen/Evangeline & Sandra")
US_GAME_SHOW = re.compile(r"\|\s*#\d+_\d+|#\d{3,4}\b|\w+ & \w+/\w+ & \w+")
EPISODE_MARK = re.compile(r"\bS\d+\s?E\d+\b|\bseries \d|\bepisode \d|\bep\.? ?\d", re.I)
# Words that may come before a programme's name in an upload's title: channels, dates, numbers.
PREFIX_WORD = re.compile(r"^(bbc\w*|itv\w*|channel|c4|cbbc|citv|uk|british|vhs|tv|one|two|four|\d+|"
                         r"jan\w*|feb\w*|mar\w*|apr\w*|may|jun\w*|jul\w*|aug\w*|sep\w*|oct\w*|nov\w*|dec\w*|"
                         r"mon\w*|tue\w*|wed\w*|thu\w*|fri\w*|sat\w*|sun\w*|st|nd|rd|th)$")
EXTRA = re.compile(r"trailer|\bpromo\b|\bclips?\b|behind the scenes|making of|reunion|interview|\bintro\b|opening|"
                   r"theme (tune|song|music)|title sequence|end credits|bloopers|outtakes|reaction|\breview\b|remake|"
                   r"parody|gameplay|let'?s play|soundtrack|audio ?book|music video|tribute|\bcomic\b"
                   r"|\bgame\b.*\b(pc|ps\d|nes|amiga)"
                   r"|\b(cd32|mod showcase|tycoon|walkthrough|longplay|playthrough|speedrun|minecraft|roblox|fortnite)\b", re.I)
NOT_ENGLISH = re.compile(r"\bdub(bed)?\b|arabic|hindi|urdu|turkish|portugu|dublad|doblad|doblaje|deutsch|fran[cç]ais|latino|"
                         r"español|castellano|italiano|polsk|[Ѐ-ӿ]", re.I)
YEAR_QUERY = "(" + " OR ".join(str(y) for y in range(1960, 2009)) + ")"
HINT_QUERY = "(" + " OR ".join([str(y) for y in range(1960, 2009)]
                               + ["BBC", "BBC1", "BBC2", "CBBC", "CITV", "ITV", '"Channel 4"', "VHS", "recording", "broadcast"]
                               ) + ")"
RUN_GRACE = 2008   # a programme that ended by then is shown to its final episode


def window(prog):
    """The years whose episodes count, so a programme can be watched as a whole. One that began in the era
    keeps its entire run, later series too (Bargain Hunt). One that began earlier is shown from its very
    first series (Only Fools and Horses from 1981) up to 2005, or to its end if it finished soon after;
    a long runner's modern episodes stay out (Antiques Roadshow stops at 2005).
    A profile's programme has the years it was listed with (see profiles)."""
    if prog.get("years"):
        return tuple(prog["years"])
    if prog.get("soap"):
        return max(1990, prog["start"]), min(2005, prog["end"])   # the era's episodes, not the whole run
    if prog.get("name") in FAVOURITES:
        return prog["start"], prog["end"]   # a favourite's whole run
    earliest = 1984 if prog["kids"] else 1990
    if prog.get("news"):
        return earliest, 2005   # news is a look back at the era, not a run to follow
    if prog["start"] >= earliest:
        return prog["start"], prog["end"]
    return prog["start"], max(2005, prog["end"]) if prog["end"] <= RUN_GRACE else 2005


def in_window(text, prog):
    lo, hi = window(prog)
    ys = years_in(text)
    return bool(ys) and all(lo <= y <= hi for y in ys)


def long_running(prog):
    """Programmes whose window stops before they did ('This Morning') have far more modern uploads than
    old ones, so their uploads need a year inside the window."""
    return prog["end"] > window(prog)[1]


def one_word(prog):
    """'Help', 'Coast', 'The Bill': names that turn up in all sorts of unrelated titles (not 'EastEnders', listed as
    `distinct`)."""
    return not prog.get("distinct") and len(prog["norm"].split()) <= 1 + prog["norm"].startswith(" the ")


def strict(prog):
    if prog.get("profile"):
        return None   # a hand-picked name: searched as it is, and its uploads sorted by title_problem
    return "year" if long_running(prog) else "hint" if one_word(prog) else None


# For a profile's programmes (American shows welcome): the channels and blocks an upload's title may start with,
# and what shows a short name is the programme ("Doug S01E03", "Recess - Episode 4", "Gargoyles 1994").
PROFILE_PREFIX_WORD = re.compile(r"^(fox|kids|nick\w*|cartoon|network|cn|disney|abc|nbc|cbs|wb|toonami|tv|"
                                 r"saturday|morning|cartoons|classic)$")
PROFILE_EXTRA = re.compile(r"commentary|cutscenes?|gamecube|playstation|\bxbox\b|official game|\bfan ?(film|edit|made)\b",
                           re.I)
PROFILE_NOT_ENGLISH = re.compile(r"pel[ií]cula|\bfilme\b|dibujos|completa|tesouro|\båker\b|[ąęłśźżńå]", re.I)
PROFILE_HINT = re.compile(r"\b(season|episode|ep|series|vhs|cartoon|tv)\b|\bS\d+|\b\d{1,2}x\d{1,3}\b", re.I)


# Never the programme itself, even for a favourite: someone else's reaction, review, game or fan film
NOT_THE_PROGRAMME = re.compile(r"reaction|\breview\b|remake|parody|gameplay|let'?s play|audio ?book|music video|\bcomic\b"
                               r"|\bfan[- ]?(made|film|edit)\b|\bgame\b.*\b(pc|ps\d|nes|amiga)"
                               r"|\b(walkthrough|longplay|playthrough|speedrun|minecraft|roblox|fortnite)\b", re.I)
MAKING_OF = re.compile(r"\bmaking of\b", re.I)


def kept_as_special(title, prog):
    """Whether an upload that looks like an extra is kept, as a special: a making-of of any programme, or anything at
    all about a favourite (FAVOURITES), but never someone else's reaction, review, game or fan film."""
    if NOT_THE_PROGRAMME.search(title):
        return False
    return bool(MAKING_OF.search(title)) or prog.get("name") in FAVOURITES


# What's outside a favourite's run, though nothing says "extra": Red Dwarf's Smeg Ups, its night on BBC Two
FAVOURITE_SPECIAL = re.compile(r"\bsmeg ?(ups|outs)\b|\bdocumentary\b|\bnight\b|children in need|comic relief"
                               r"|\b(christmas )?special\b", re.I)


def is_special(title, prog):
    """An upload kept as a special: one that would otherwise have been turned away as an extra, or a favourite's
    Smeg Ups and the like."""
    if not kept_as_special(title, prog):
        return False
    return bool(EXTRA.search(title)) or (prog.get("name") in FAVOURITES and bool(FAVOURITE_SPECIAL.search(title)))


def title_problem(title, prog, desc=""):
    """What rules an upload out from its title (and the start of its description), or None."""
    picked = bool(prog.get("profile"))   # a profile's own programme: anything goes but reboots
    if EXTRA.search(title) and not kept_as_special(title, prog):
        return "clip or extra, not an episode"
    if NOT_ENGLISH.search(title):
        return "dubbed or not in English"
    if years_in(title) and not in_window(title, prog):
        if picked:
            return "a year outside the listed years (after 2005: a reboot)"
        return "outside the programme's run up to 2005"
    if picked:
        if PROFILE_EXTRA.search(title):
            return "clip or extra, not an episode"
        if PROFILE_NOT_ENGLISH.search(title):
            return "dubbed or not in English"
        if US_GAME_SHOW.search(title):
            return "American game show recording"
        before = f" {norm(title)} ".split(prog["norm"])[0].split()
        if not all(PREFIX_WORD.match(w) or PROFILE_PREFIX_WORD.match(w) for w in before):
            return "programme name not at the start of the title"
        hints = f"{title} {desc[:600]}"
        if one_word(prog) and not (years_in(hints) or PROFILE_HINT.search(hints) or EPISODE_MARK.search(hints)):
            return "common programme name: no year or episode number in the title"
        return None
    # Uploaders often put the air date in the description rather than the title.
    if long_running(prog) and not years_in(title) and not in_window(desc[:600], prog):
        return "long-running programme: no year up to 2005 in the title or description"
    if US_GAME_SHOW.search(title):
        return "American game show recording"
    if prog["norm"] in f" {norm(title)} " and FOREIGN_VERSION.search(f" {norm(title)} ".split(prog["norm"], 1)[1].strip()):
        return "another country's version"
    if MODERN_RIP.search(title) and not years_in(title):
        return "modern streaming or HD rip with no year"
    # "Coach Trip - S01E18" or "BBC2 - This Life 1996", not "Mark Reads 'Soul Music'".
    before = f" {norm(title)} ".split(prog["norm"])[0].split()
    if not all(PREFIX_WORD.match(w) for w in before):
        return "programme name not at the start of the title"
    if one_word(prog) and not (TITLE_HINT.search(title) or EPISODE_MARK.search(title)):
        return "common programme name: no channel or episode number in the title"
    return None


def programme_search(progs, since=None):
    """Uploads with a programme's name in the title, a few names per query."""
    def results(q, page):
        url = ("https://archive.org/advancedsearch.php?q=" + urllib.parse.quote(q)
               + f"&fl[]=identifier&fl[]=title&fl[]=description&rows=1000&page={page}&output=json")
        for attempt in range(3):
            try:
                r = fetch_json(url, 120)["response"]
                time.sleep(SEARCH_PAUSE)   # one search at a time, with a breather: archive.org is a free service
                return r
            except (urllib.error.URLError, KeyError, TimeoutError, ValueError):
                time.sleep(10 * (attempt + 1))   # archive.org's search has the odd bad minute
        return None

    found = {}
    groups = [[p for p in progs if strict(p) == kind] for kind in ("year", "hint", None)]
    for batch in [b for g in groups for b in batches(g, 10)]:
        names = " OR ".join('"' + re.sub(r"[^\w\s'&]", " ", p["name"]).strip() + '"' for p in batch)
        q = f"mediatype:movies AND title:({names}) AND NOT collection:feature_films"
        q += {"year": f" AND (title:{YEAR_QUERY} OR description:{YEAR_QUERY})", "hint": f" AND title:{HINT_QUERY}",
              None: ""}[strict(batch[0])]
        if since:
            q += f" AND addeddate:[{since} TO 2100-01-01]"
        page = 1
        while True:
            r = results(q, page)
            if r is None:
                print(f"  search failed, skipped for now: {', '.join(p['name'] for p in batch)}", file=sys.stderr)
                for p in batch:
                    p["failed"] = True   # not marked as searched, so the next crawl tries again
                break
            for d in r["docs"]:
                title = str(d.get("title", ""))
                desc = clean_description(d.get("description", ""))
                prog = match_programme(title, batch)
                if prog and not title_problem(title, prog, desc):
                    found.setdefault(prog["name"], []).append((d["identifier"], title))
            # A profile's short names ("Doug") match a lot of titles: a few pages is plenty
            if page * 1000 >= r["numFound"] or (batch[0].get("profile") and page >= PROFILE_SEARCH_PAGES):
                break
            page += 1
    # Only a few episodes of each programme go in a loop, so a few dozen uploads is plenty; a profile's hand-picked
    # programmes are meant to be watched as a whole, so they get more. Off-air recordings first: a channel or year
    # in the title.
    out = set()
    limits = {p["name"]: PROFILE_UPLOADS if p.get("profile") else UPLOADS_PER_PROGRAMME for p in progs}
    for name, hits in found.items():
        hits.sort(key=lambda h: (not TITLE_HINT.search(h[1]), not years_in(h[1]), h[0]))
        out.update(i for i, _ in hits[:limits.get(name, UPLOADS_PER_PROGRAMME)])
    return out
