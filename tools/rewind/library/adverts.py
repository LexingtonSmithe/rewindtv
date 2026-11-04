"""Adverts: one catalogue of adverts of the era (1990-2008, British and American) that every profile's breaks come from.

The crawl finds advert uploads on archive.org (ADVERT_QUERY in archive) and catalogues each as kind "advert", with:

    category   what it's for: toys, cars, insurance, food… ("general" when it can't be told), from its name
    audience   "children" when it aired around children's television (a CITV or Fox Kids break), else "general"
    country    "uk" or "us" where the upload says

An upload that lists its adverts (timed lines in the description, or a file each) has a category for each one too, on
its chapters or its files. Off-air tapes of breaks (Classic's advert reels) are tagged the same way when the schedule
reads them (`tags`). Each channel then says which adverts it takes (`suits`): Alex's children's channel only those
from a children's source or for toys, sweets and so on, and never alcohol, betting or anything adult.
"""
import re

from .channels import ITV_RE
from .listings import STAMP, parse_chapters
from .programme_match import EXTRA, NOT_ENGLISH
from .text import file_label, find_date, seconds, years_in

YEARS = (1990, 2008)
ADVERT = re.compile(r"\badverts?\b|\badvertisements?\b|\bcommercials?\b|\bad ?breaks?\b|\btv ads?\b|\bads\b"
                    r"|\badvertising\b", re.I)
# Not adverts but programmes recorded with theirs ("Saturday morning cartoons with commercials", "WOC"), or about them
NOT_AN_ADVERT = re.compile(r"with (the )?(original )?(commercials|adverts|ads)|\bwoc\b|\bepisodes?\b|full (movie|show|episode)"
                           r"|\b(shows?|programmes?|programs?)\b|\bfake\b|\bytp\b|youtube poop|\bspoof\b|\bparody\b"
                           r"|banned|bloopers|\bmaking of\b|documentary|\bnews\b(?! (summary|update|headlines))", re.I)
NOT_UK_OR_US = re.compile(r"Korea|Australia|Aussie|New Zealand|Canad|Philippin|Ireland's|RT[EÉ]\b|India|Japan|Brazil|Mexic"
                          r"|Malaysia|Singapore|South Africa|German|French|Dutch|Spanish|Ital"
                          r"|(Channel|Network) (Nine|Seven|Ten)\b"
                          # Australian stations go by call sign and channel number: "ADS-10", "TVQ-10", "ATV-10"
                          # (the hyphen and number keep out Britain's ATV)
                          r"|\b(ADS|ATV|TVQ|NWS|ATN|TCN|GTV|HSV|BTQ|QTQ|TVW|STW|SAS|NBN|WIN|NEW|TEN|SKA|SES|TNT)-\d{1,2}\b",
                          re.I)
UK = re.compile(r"\bUK\b|British|Britain|England|Scotland|Wales|\bITV|Channel 4|\bC4\b|\bSky\b|CITV|GMTV|\bBBC", re.I)
US = re.compile(r"\bUS\b|\bUSA\b|America|\b(NBC|CBS|ABC|Fox|UPN|WB|TBS|TNT|USA Network|Kids'? ?WB|Nick at Nite)\b"
                r"|\b[KW][A-Z]{3}\b")
# Aired around children's television: a break on a children's channel or in a children's block
CHILDREN = re.compile(r"\bCITV\b|Children'?s ITV|\bCBBC\b|Fox Kids|Kids'? ?WB|Nickelodeon|\bNick\b|Nick Jr|Cartoon Network"
                      r"|Disney Channel|Toon ?Disney|Boomerang|Saturday morning|\bSMTV\b|Live (and|&) Kicking|GMTV Kids"
                      r"|\bWacaday\b|\bTV-am\b.*kids|children'?s (tv|television|adverts|ads|breaks?|block)|\bkids'?\b"
                      r"|\btoy (adverts|ads|commercials)", re.I)
# What an advert is for, from its name; the first that matches. Brands as well as words, as most adverts go by brand.
CATEGORIES = [
    ("alcohol", r"\b(beer|lager|ale|bitter|cider|wine|whisk(e)?y|vodka|gin|rum|alcohol|carling|fosters|foster's|stella|"
                r"heineken|guinness|boddingtons|tennent'?s|carlsberg|budweiser|bud light|miller lite|coors|smirnoff|"
                r"bacardi|baileys|martini|archers|hooch|reef|bulmers|strongbow|john smith'?s|castlemaine|kronenbourg)\b"),
    ("tobacco", r"\b(cigarettes?|tobacco|marlboro|camel|benson|silk cut|rothmans|lambert)\b"),
    ("betting", r"\b(betting|bookmakers?|bingo|casino|ladbrokes|william hill|coral|lottery|lotto|scratchcards?|gambl\w*)\b"),
    ("adult", r"\b(chat ?lines?|adult|sexy|erotic|condoms?|durex|lingerie|dating|18 ?certificate|rated r)\b|\b0898\b|\b0891\b"),
    ("toys", r"\b(toys?|lego|duplo|barbie|sindy|action man|furby|tamagotchi|hot wheels|matchbox|polly pocket|"
             r"my little pony|care bears|transformers|he-?man|masters of the universe|thundercats|power rangers|"
             r"turtles|ninja turtles|hasbro|mattel|tomy|kenner|bandai|galoob|tyco|micro machines|mighty max|"
             r"beanie babies|nerf|playmobil|meccano|scalextric|k'?nex|play-?doh|g\.?i\.? joe|teddy|doll|"
             r"board game|monopoly|mousetrap|buckaroo|kerplunk|connect 4|top trumps|pogs|yo-?yo|"
             r"crayola|spirograph|etch a sketch|tracy island|thunderbirds|stretch armstrong|pokemon cards|"
             r"beyblade|bratz|zhu zhu|baby born|tiny tears|cabbage patch)\b"),
    ("games", r"\b(nintendo|super nintendo|snes|n64|gamecube|game ?boy|sega|mega ?drive|genesis|master system|"
              r"dreamcast|saturn|playstation|ps1|ps2|psx|xbox|video ?games?|computer games?|atari|amiga)\b"),
    ("cereal", r"\b(cereal|kellogg'?s|frosties|coco pops|rice krispies|corn flakes|cornflakes|weetabix|cheerios|"
               r"shreddies|ricicles|golden grahams|sugar puffs|honey monster|cap'?n crunch|lucky charms|trix|"
               r"froot loops|cinnamon toast crunch|ready brek)\b"),
    ("sweets", r"\b(sweets|candy|chocolate|cadbury'?s?|mars|snickers|marathon|twix|kitkat|kit kat|wispa|"
               r"crunchie|dairy milk|milky way|galaxy|maltesers|smarties|kinder|haribo|skittles|starburst|"
               r"opal fruits|chewits|refreshers|chupa chups|push pop|ring pop|crisps|walkers|pringles|monster munch|"
               r"wotsits|quavers|doritos|hula hoops|lunchables|dunkaroos|gum|bubblicious|hubba bubba|m&m'?s)\b"),
    ("fast food", r"\b(mcdonald'?s|happy meal|burger king|kfc|kentucky fried|pizza hut|domino'?s|subway|wimpy|"
                  r"taco bell|wendy'?s)\b"),
    ("drinks", r"\b(coca[- ]?cola|coke|pepsi|tango|irn[- ]bru|fanta|sprite|7 ?up|lilt|lucozade|ribena|sunny ?d|"
               r"robinsons|vimto|um bongo|capri[- ]?sun|kool[- ]aid|tea|coffee|nescafe|tetley|pg tips|"
               r"yorkshire tea|kenco|mellow birds|horlicks|ovaltine|milkshake|nesquik|yazoo)\b"),
    ("food", r"\b(food|heinz|baked beans|bisto|oxo|birds eye|findus|mcvitie'?s|jaffa cakes|yoghurts?|yogurt|"
             r"muller|petits filous|dairylea|cheese|bread|hovis|warburtons|butter|flora|anchor|pasta|"
             r"dolmio|uncle ben'?s|pot noodle|super noodles|pizza|chips|mccain|turkey twizzlers|fish fingers|"
             r"soup|ketchup|sauce|frozen)\b"),
    ("cars", r"\b(cars?|vauxhall|ford|renault|peugeot|citroen|nissan|toyota|honda|volkswagen|vw|fiat|rover|"
             r"mini|bmw|mercedes|audi|volvo|skoda|hyundai|kia|mazda|chevrolet|chevy|dodge|chrysler|jeep|"
             r"motors?|garage|kwik[- ]fit|halfords|tyres?)\b"),
    ("insurance", r"\b(insurance|insure|assurance|direct line|churchill|admiral|norwich union|aviva|prudential|"
                  r"geico|allstate|state farm|esure|privilege|saga)\b"),
    ("finance", r"\b(banks?|banking|loans?|mortgages?|building society|credit cards?|savings|pensions?|"
                r"barclays|natwest|halifax|lloyds|tsb|hsbc|midland|abbey national|nationwide|first direct|"
                r"egg|visa|mastercard|american express)\b"),
    ("phones", r"\b(phones?|mobiles?|telephone|bt|british telecom|mercury|orange|vodafone|one ?2 ?one|cellnet|o2|"
               r"t-mobile|at&t|internet|aol|freeserve|broadband|dial-?up)\b"),
    ("shops", r"\b(argos|woolworths|woolies|tesco|sainsbury'?s|asda|safeway|morrisons|iceland|kwik save|"
              r"currys|dixons|comet|boots|superdrug|marks (and|&) spencer|m&s|debenhams|toys ?r ?us|"
              r"littlewoods|walmart|kmart|target|sears|sale|store|catalogue)\b"),
    ("household", r"\b(persil|ariel|daz|bold|fairy|flash|domestos|cif|jif|mr muscle|dettol|harpic|andrex|"
                  r"kleenex|lenor|comfort|vanish|finish|calgon|hoover|dyson|washing|cleaning|cleaner|"
                  r"detergent|furniture|sofas?|dfs|b&q|homebase|diy|paint|dulux|carpets?)\b"),
    ("health & beauty", r"\b(shampoo|conditioner|l'?oreal|pantene|head (and|&) shoulders|timotei|sunsilk|"
                        r"colgate|aquafresh|macleans|toothpaste|nivea|dove|lynx|impulse|deodorant|razor|gillette|"
                        r"wilkinson sword|make-?up|lipstick|perfume|fragrance|calpol|lemsip|nurofen|anadin|"
                        r"medicine|plasters|optician|specsavers|vision express)\b"),
    ("films", r"\b(films?|movies?|cinemas?|in cinemas|at the cinema|on video|on dvd|out now on|video release|"
              r"now showing|blockbuster)\b"),
    ("music", r"\b(albums?|singles?|cds?|music|now that'?s what i call|hits|compilation album|on tour)\b"),
    ("travel", r"\b(holidays?|travel|airlines?|airways|flights?|easyjet|ryanair|thomson|thomas cook|lunn poly|"
               r"butlins|center parcs|eurostar|railway|rail|ferr(y|ies)|theme park|alton towers|thorpe park|"
               r"disneyland|legoland)\b"),
    ("tv", r"\b(trailers?|promos?|coming (up|soon)|next on|tonight on|idents?|tv times|radio times)\b"),
    ("public information", r"\b(public information|pif|road safety|green cross|clunk click|drink[- ]driv\w*|"
                           r"anti-?smoking|think!|coi|government|charity|appeal|nspcc|barnardo'?s|unicef)\b"),
]
CATEGORY_RES = [(name, re.compile(pattern, re.I)) for name, pattern in CATEGORIES]
CATEGORY_NAMES = tuple(name for name, _ in CATEGORIES) + ("general",)   # what a channel's advert_categories picks from
# Never on a children's channel, whatever the source
NOT_FOR_CHILDREN = {"alcohol", "tobacco", "betting", "adult"}
# What a children's channel takes from a general source
FOR_CHILDREN = {"toys", "games", "cereal", "sweets", "fast food", "drinks", "food"}
VIDEO = re.compile(r"\.(mp4|m4v|mkv|avi|mpe?g|mov|wmv|webm|ts|flv|vob)$", re.I)
SHORTEST = 10       # an advert can be ten seconds
MAX_FILES = 60      # per upload


def category(text):
    """What an advert is for, from its name: the first category that matches, or "general"."""
    return next((name for name, pattern in CATEGORY_RES if pattern.search(text or "")), "general")


def unsuitable_for_children(text):
    """Whether anything named here is never for a children's channel (alcohol, betting, adult…)."""
    return any(pattern.search(text or "") for name, pattern in CATEGORY_RES if name in NOT_FOR_CHILDREN)


def audience(text):
    return "children" if CHILDREN.search(text or "") else "general"


def country(text):
    """"uk" or "us" where the upload says, and says only one of them; else None (Classic takes only "uk")."""
    uk, us = bool(UK.search(text) or ITV_RE.search(text)), bool(US.search(text))
    return "uk" if uk and not us else "us" if us and not uk else None


def advert_problem(title, desc, year):
    """Why an upload isn't a catalogue of adverts from 1990-2008, or None if it is."""
    if not ADVERT.search(title):
        return "not adverts"
    if NOT_AN_ADVERT.search(title):
        return "adverts: a programme with its adverts, or about them"
    if EXTRA.search(title) and not re.search(r"\btrailers?\b|\bpromos?\b", title, re.I):
        return "adverts: a clip, review or remake"
    if NOT_ENGLISH.search(title) or NOT_UK_OR_US.search(title + " " + desc[:300]):
        return "adverts: not British or American"
    ys = years_in(title) or ([year] if year else []) or years_in(desc[:300])
    if not ys:
        return "adverts: no year"
    if not (all(1985 <= y <= YEARS[1] for y in ys) and any(YEARS[0] <= y <= YEARS[1] for y in ys)):
        return "adverts: not from 1990-2008"
    return None


def classify_advert(identifier, md, files, title, desc):
    """Catalogue entries for an upload of adverts: one per video file (an upload of one advert a file, or a
    compilation), with what each is for; or the reason it isn't one."""
    try:
        year = int(str(md.get("year") or md.get("date") or "")[:4])
    except ValueError:
        year = None
    problem = advert_problem(title, desc, year)
    if problem:
        return problem
    videos = [f for f in files if VIDEO.search(f["name"])]
    picks = []
    for orig in (f for f in videos if f.get("source") == "original"):
        pick = next((f for f in videos if f.get("source") == "derivative" and f.get("original") == orig["name"]
                     and f["name"].lower().endswith(".mp4")), None)
        if not pick and orig["name"].lower().endswith((".mp4", ".m4v")):
            pick = orig
        length = seconds((pick or {}).get("length") or orig.get("length") or 0)
        if pick and length >= SHORTEST:
            picks.append((pick, length))
    if not picks:
        return "adverts: no browser-playable video"
    picks.sort(key=lambda p: p[0]["name"])
    many = len(picks) > 1
    text = f"{title} {desc[:600]}"
    who = audience(text)
    years = years_in(title) or ([year] if year else []) or years_in(desc[:300])
    stamped = not many and len(STAMP.findall(desc)) >= 3
    entries = []
    for pick, length in picks[:MAX_FILES]:
        label = file_label(pick["name"]) if many else title
        chapters = parse_chapters(desc, length) if stamped else []
        for c in chapters:
            c["category"] = category(c["title"])
        region = ITV_RE.search(text)
        entries.append({
            "id": identifier,
            "key": f"{identifier}/{pick['name']}" if many else identifier,
            "kind": "advert",
            "status": "ok",
            "title": f"{title}: {label}" if many else title,
            "category": category(label) if many else category(title),
            "audience": who,
            "country": country(text),
            "region": region.group(0) if region else None,
            "date": find_date(title) or find_date(desc[:600]),
            "year": next(iter(years_in(label) or years), None),
            "file": pick["name"],
            "duration": round(length, 2),
            "description": desc[:4000],
            "timing": "exact" if chapters else "none",
            "chapters": chapters,
        })
    return entries


# ---------- which adverts a channel shows ----------

# Not a reel of adverts but a tape of programmes with adverts on it ("ITV shows plus adverts recorded in…")
PROGRAMME_TAPE = re.compile(r"\b(shows?|programmes?|programs?|episodes?|films?|movies?|plus|compilation of programmes)\b"
                            r"|\bnews\b(?! (summary|update|headlines))", re.I)
BREAK_CHAPTER = re.compile(r"advert|commercial|\bads?\b|break|continuity|ident|trailer|promo|junction|closedown|"
                           r"sponsor|sting|start of tape|weather|\bpif\b", re.I)
LONGEST_BREAK_CHAPTER = 5 * 60


def is_break_reel(t):
    """An off-air tape that's only breaks: no programmes named in its title, and no programme-length part of its
    listing that isn't adverts or continuity."""
    if PROGRAMME_TAPE.search(t["title"]):
        return False
    ch = t.get("chapters") or []
    for i, c in enumerate(ch):
        end = ch[i + 1]["at"] if i + 1 < len(ch) else t["duration"]
        if end - c["at"] > LONGEST_BREAK_CHAPTER and not BREAK_CHAPTER.search(c["title"]) and category(c["title"]) == "general":
            return False
    return True


def tags(t, start=0.0, end=None):
    """The categories of what plays in part of an advert upload or reel (from its listing where it has one, else the
    whole upload), its audience, and whether anything named in it is unsuitable for children."""
    end = t["duration"] if end is None else end
    text = f"{t['title']} {(t.get('description') or '')[:600]}"
    ch = t.get("chapters") or []
    inside = [c for i, c in enumerate(ch) if c["at"] < end and (ch[i + 1]["at"] if i + 1 < len(ch) else t["duration"]) > start]
    cats = {c.get("category") or category(c["title"]) for c in inside} or {t.get("category") or category(t["title"])}
    names = " ".join(c["title"] for c in inside)
    return {"categories": cats, "audience": t.get("audience") or audience(text),
            "unsuitable": bool(cats & NOT_FOR_CHILDREN) or unsuitable_for_children(f"{text} {names}")}


def suits(piece, rule):
    """Whether a piece of advert reel suits a channel: "children" (from a children's source or for toys, sweets…,
    and nothing unsuitable named anywhere in it) or "general" (anything not from a children's source)."""
    if rule == "children":
        if piece["unsuitable"]:
            return False
        cats = piece["categories"] - {"general"}
        return piece["audience"] == "children" or (bool(cats) and cats <= FOR_CHILDREN)
    return piece["audience"] != "children"


# ---------- reels the schedule cuts breaks from ----------

COMMERCIAL = {"ITV", "Channel 4"}   # channels with ad breaks
AD_REEL = re.compile(r"advert|commercial|ad break|\bads\b", re.I)
JUNCTION_REEL = re.compile(r"continuity|trailers?|junctions?|presentation|promos?|idents?", re.I)
