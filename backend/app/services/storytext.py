"""Deterministic (non-AI) reading of a story's text.

Used only when no language model is configured. Everything here is derived from the uploaded text:
who the characters are (proper names and role nouns such as "the king", with aliases merged), what the
text says they look like, how they are related, where the story happens, which sentences carry the plot,
and how it ends. Nothing is invented. Where the text says nothing, the result says so.

It is much weaker than a model, and the UI labels it "Heuristic text analysis (non-AI)".
"""
from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field

SENT_RE = re.compile(r"(?<=[.!?])[\"”’]?\s+(?=[\"“A-Z])")
QUOTE_RE = re.compile(r"[\"“]([^\"”]{2,400})[\"”]")
SAID = r"(?:said|says|cried|asked|replied|answered|whispered|shouted|called|exclaimed|thought|murmured|sobbed)"

ROLE_NOUNS = {
    # people by occupation, rank or relation; deliberately generic, not tied to any one story
    "king", "queen", "prince", "princess", "emperor", "empress", "pope", "bishop", "priest", "monk", "nun", "abbot",
    "angel", "duke", "duchess", "lord", "lady", "knight", "squire", "page", "jester", "fool", "courtier", "clerk",
    "sexton", "steward", "chancellor", "minister", "soldier", "guard", "captain", "general", "sailor", "fisherman",
    "farmer", "shepherd", "shepherdess", "miller", "baker", "tailor", "shoemaker", "cobbler", "smith", "blacksmith",
    "carpenter", "weaver", "merchant", "peddler", "innkeeper", "servant", "maid", "nurse", "doctor", "teacher",
    "scholar", "student", "hunter", "woodcutter", "beggar", "thief", "robber", "pirate", "witch", "wizard",
    "magician", "sorcerer", "fairy", "elf", "dwarf", "giant", "ogre", "troll", "goblin", "dragon", "mermaid",
    "ghost", "stranger", "traveller", "traveler", "wife", "husband", "mother", "father", "son", "daughter",
    "brother", "sister", "grandmother", "grandfather", "uncle", "aunt", "stepmother", "child", "boy", "girl",
    "baby", "man", "woman", "customer", "lion", "tiger", "wolf", "fox", "bear", "jackal", "rabbit", "mouse",
    "hen", "cat", "dog", "horse", "donkey", "tortoise", "hare", "crow", "eagle", "frog", "goose", "pig", "camel",
    "alligator", "crocodile", "monkey", "otter", "nightingale", "lark", "gull",
}
IRREGULAR_PLURALS = {"elves": "elf", "fairies": "fairy", "children": "child", "dwarfs": "dwarf", "dwarves": "dwarf",
                     "men": "man", "women": "woman", "wolves": "wolf", "mice": "mouse", "geese": "goose",
                     "courtiers": "courtier", "servants": "servant", "soldiers": "soldier", "monks": "monk",
                     "knights": "knight", "sisters": "sister", "brothers": "brother", "sons": "son",
                     "daughters": "daughter", "giants": "giant", "witches": "witch", "thieves": "thief"}
GROUP_LABEL = {"elf": "The Elves", "fairy": "The Fairies", "dwarf": "The Dwarfs", "courtier": "The Courtiers",
               "monk": "The Monks", "child": "The Children"}
FEMALE_ROLES = {"queen", "princess", "empress", "duchess", "lady", "nun", "maid", "nurse", "witch", "mermaid", "wife",
                "mother", "daughter", "sister", "grandmother", "aunt", "stepmother", "girl", "woman", "shepherdess",
                "hen", "goose"}
YOUNG_ROLES = {"child", "boy", "girl", "baby", "prince", "princess", "page", "student"}
OLD_ROLES = {"grandmother", "grandfather", "abbot", "pope", "sexton"}
DETERMINERS = r"(?:the|his|her|their|a|an|this|that|my|your|our|its|two|three|some|old|little|young|poor|great)"

PLACE_NOUNS = {
    "house", "home", "room", "chamber", "forest", "wood", "woods", "village", "town", "city", "castle", "palace",
    "shop", "workshop", "kitchen", "garden", "orchard", "field", "fields", "river", "sea", "shore", "beach",
    "mountain", "mountains", "cottage", "hut", "church", "chapel", "cathedral", "abbey", "monastery", "market",
    "square", "street", "road", "bridge", "cave", "tower", "school", "farm", "barn", "stable", "inn", "tavern",
    "ship", "boat", "island", "valley", "hill", "bedroom", "hall", "court", "courtyard", "throne", "dungeon",
    "prison", "lake", "pond", "meadow", "desert", "jungle", "camp", "harbour", "harbor", "port", "gate", "gates",
    "well", "mill", "bakery", "library", "nursery", "attic", "cellar", "yard", "pasture", "swamp", "marsh",
}
PLACE_PREPS = {"of", "in", "at", "to", "from", "into", "near", "across", "toward", "towards", "through", "over"}
LANGUAGES = {"Latin", "English", "French", "German", "Greek", "Spanish", "Italian", "Hebrew", "Arabic", "Dutch",
             "Russian", "Chinese", "Japanese", "Persian", "Sanskrit"}
CALENDAR = {"January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
            "November", "December", "Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday",
            "Christmas", "Easter"}
STOP = {
    "The", "A", "An", "And", "But", "Then", "When", "There", "They", "He", "She", "It", "We", "I", "You", "His",
    "Her", "Their", "Our", "My", "Your", "Once", "One", "So", "As", "At", "In", "On", "Of", "To", "For", "If", "No",
    "Yes", "Oh", "O", "This", "That", "These", "Those", "What", "Who", "How", "Why", "Where", "Mr", "Mrs", "Miss",
    "Chapter", "Part", "God", "Lord", "Heaven", "Just", "Each", "Every", "Now", "After", "Before", "All", "Some",
    "Not", "With", "From", "By", "Up", "Down", "Out", "Over", "Under", "Yet", "Still", "Thou", "Thee", "Thy",
    "Art", "Ye", "Him", "Them", "Us", "Me", "Is", "Was", "Do", "Did", "Let", "Come", "Go", "Here", "Well", "Ah",
    "Alas", "Good", "Very", "Never", "Ever", "Even", "Only", "Again", "Presently", "Suddenly", "Soon", "Perhaps",
    "Instead", "Meanwhile", "While", "Because", "Although", "Though", "Whose", "Which", "Whom", "Any", "Many",
    "Much", "More", "Most", "Such", "Too", "Also", "Both", "Either", "Neither", "Nor", "Or", "Off", "Away",
    "Back", "Bright", "Happily", "Promptly", "Tap", "Open", "Behold", "Amen", "Sir", "Madam",
}
TITLES = {"King", "Queen", "Prince", "Princess", "Sir", "Lady", "Lord", "Duke", "Count", "Captain", "Father",
          "Mother", "Brother", "Sister", "Saint", "St", "Dr", "Mr", "Mrs", "Miss", "Uncle", "Aunt"}

CLOTHING = r"dressed|wore|wearing|robes?|garments?|cloak|coats?|gown|motley|rags|ragged|crown(?:ed)?|cap|" \
           r"hat|apron|boots|slippers|armou?r|tunic|uniform|jacket|clad|veil|mantle|ermine|velvet"
HAIR = r"hair|beard(?:ed)?|bald|curls|locks|braids?|moustache|mustache|whiskers"
FACE = r"face|eyes|nose|cheeks|complexion|brow|lips|features|countenance"
BODY = r"tall|stout|fat|thin|slender|lean|tiny|huge|bent|hunchbacked|graceful|handsome|ugly|radiant|" \
       r"shining|naked|figure"
AGE = r"old|young|aged|elderly|youth(?:ful)?|grey-haired|gray-haired|white-haired|years old"
TRAITS = ("proud", "selfish", "humble", "kind", "gentle", "cruel", "wicked", "good", "wise", "foolish", "brave",
          "cowardly", "greedy", "generous", "honest", "lazy", "clever", "cunning", "patient", "angry", "furious",
          "jealous", "vain", "merry", "cheerful", "sad", "bitter", "hard", "loving", "faithful", "loyal", "grateful",
          "curious", "stubborn", "timid", "bold", "poor", "rich", "industrious", "hardworking", "sly", "boastful",
          "meek", "mighty", "learned", "frightened", "terrible", "beautiful", "lonely", "kindly")
KIN = ("brother", "sister", "wife", "husband", "son", "daughter", "father", "mother", "uncle", "aunt", "cousin",
       "nephew", "niece", "grandmother", "grandfather", "friend", "servant", "master", "mistress", "enemy", "lover",
       "bride", "companion", "teacher", "pupil", "jester", "subject", "guest", "host")


def sentences(text: str) -> list[str]:
    return [s.strip() for s in SENT_RE.split(re.sub(r"\s+", " ", text)) if len(s.strip()) > 2]


def _strip_possessive(w: str) -> str:
    return re.sub(r"(?:'s|’s|'|’)$", "", w)


@dataclass
class CastMember:
    name: str
    kind: str  # "proper" | "role"
    proper_forms: set[str] = field(default_factory=set)  # case-sensitive name tokens
    roles: set[str] = field(default_factory=set)  # singular role nouns
    mentions: int = 0

    def pattern(self) -> re.Pattern[str]:
        parts = [rf"\b{re.escape(p)}(?:'s|’s)?\b" for p in sorted(self.proper_forms, key=len, reverse=True)]
        for r in sorted(self.roles):
            plural = next((p for p, s in IRREGULAR_PLURALS.items() if s == r), r + "s")
            parts.append(rf"(?i:\b{DETERMINERS}\s+(?:[a-z\-]+\s+){{0,2}}?(?:{re.escape(r)}|{re.escape(plural)})\b)")
        return re.compile("|".join(parts) or r"(?!x)x")


def _proper_candidates(ss: list[str]) -> tuple[Counter[str], Counter[str], set[str]]:
    counts: Counter[str] = Counter()
    place_hits: Counter[str] = Counter()
    titled: set[str] = set()
    initial: Counter[str] = Counter()
    for s in ss:
        words = re.findall(r"[A-Za-z’'\-]+", s)
        for i, raw in enumerate(words):
            w = _strip_possessive(raw)
            if (not w[:1].isupper() or w in STOP or w in LANGUAGES or w in CALENDAR or len(w) < 3 or w.isupper()
                    or w.lower() in ROLE_NOUNS or w.lower() in IRREGULAR_PLURALS):
                continue
            if i == 0:
                initial[w] += 1
                continue
            counts[w] += 1
            prev = words[i - 1]
            if prev.lower() in PLACE_PREPS:
                place_hits[w] += 1
            if prev in TITLES:
                titled.add(w)
    for w, n in initial.items():  # sentence-initial occurrences count only for words seen mid-sentence too
        if w in counts:
            counts[w] += n
    return counts, place_hits, titled


def _role_counts(text: str) -> Counter[str]:
    c: Counter[str] = Counter()
    for m in re.finditer(rf"\b{DETERMINERS}\s+(?:[a-z\-]+\s+){{0,2}}?([a-z]+)\b", text, flags=re.IGNORECASE):
        w = m.group(1).lower()
        base = IRREGULAR_PLURALS.get(w) or (w[:-1] if w.endswith("s") and w[:-1] in ROLE_NOUNS else w)
        if base in ROLE_NOUNS:
            c[base] += 1
    return c


def find_cast(text: str, limit: int = 10) -> list[CastMember]:
    """Characters in order of prominence, with proper names merged with the role nouns that refer to them."""
    ss = sentences(text)
    counts, place_hits, titled = _proper_candidates(ss)
    people: dict[str, CastMember] = {}
    for w, n in counts.items():
        if n < 2:
            continue
        if place_hits[w] / n >= 0.5 and w not in titled:
            continue  # "of Sicily", "to Rome": a place, not a person
        people[w] = CastMember(name=w, kind="proper", proper_forms={w}, mentions=n)
    roles = {r: n for r, n in _role_counts(text).items() if n >= 2}
    # merge role nouns into the proper name they describe: "a king named Robert", "King Robert", "Robert, the king"
    for r in sorted(roles, key=roles.get, reverse=True):
        target = None
        for p in sorted(people, key=lambda k: -people[k].mentions):
            pr, rr = re.escape(p), re.escape(r)
            if re.search(rf"\b{rr}\s+(?:named|called)\s+{pr}\b|\b{rr.title()}\s+{pr}\b|\b{pr},\s+(?:the|a|an)\s+"
                         rf"(?:[a-z]+\s+)?{rr}\b|\b{pr}\s+(?:was|is)\s+(?:the|a|an)\s+(?:[a-z]+\s+){{0,2}}{rr}\b",
                         text, flags=re.IGNORECASE):
                target = people[p]
                break
        if target is not None:
            target.roles.add(r)
            target.mentions += roles[r]
        else:
            plural = next((p for p, sg in IRREGULAR_PLURALS.items() if sg == r), r + "s")
            label = GROUP_LABEL.get(r) if re.search(rf"\b{plural}\b", text, re.IGNORECASE) else None
            name = label or f"The {r.title()}"
            people[name] = CastMember(name=name, kind="role", roles={r}, mentions=roles[r])
    # "X and his wife ... her husband": the husband is X
    if "The Husband" in people:
        for m in sorted(people.values(), key=lambda m: -m.mentions):
            if m.name != "The Husband" and re.search(m.pattern().pattern + r"\s+and\s+his\s+wife", text):
                h = people.pop("The Husband")
                m.roles.add("husband")
                m.mentions += h.mentions
                break
    for name, m in list(people.items()):  # "his brothers", "the soldiers": a crowd, not one character
        if m.kind == "role" and name not in GROUP_LABEL.values():
            r = next(iter(m.roles))
            plural = next((p for p, sg in IRREGULAR_PLURALS.items() if sg == r), r + "s")
            n_pl = len(re.findall(rf"\b{plural}\b", text, re.IGNORECASE))
            family = r in {"brother", "sister", "son", "daughter", "mother", "father", "uncle", "aunt", "cousin"}
            if n_pl * 2 > m.mentions or (family and n_pl * 4 >= m.mentions):
                people.pop(name)
    # generic nouns ("the man", "the woman", "the boy") are only kept if they are frequent
    generic = {"man", "woman", "boy", "girl", "child", "baby", "stranger"}
    cast = [m for m in people.values() if not (m.kind == "role" and m.roles <= generic and m.mentions < 4)]
    cast.sort(key=lambda m: -m.mentions)
    return cast[:limit]


def mentions(member: CastMember, ss: list[str]) -> list[str]:
    pat = member.pattern()
    return [s for s in ss if pat.search(s)]


def _clauses(sentence: str, cue: str, subject: re.Pattern[str], solo: bool, near_only: bool = False
             ) -> list[str]:
    """Clauses that contain a descriptive cue *and* refer to the character (by name, or by pronoun when the
    sentence mentions no one else)."""
    out = []
    pron = re.compile(r"\b(he|she|his|her|him|its)\b", re.IGNORECASE)
    for clause in re.split(r"[;:,]\s+|\s+—\s+|--", QUOTE_RE.sub("", sentence)):
        if not re.search(rf"\b(?:{cue})\b", clause, re.IGNORECASE):
            continue
        if near_only:
            ok = any(re.search(rf"\b(?:{cue})\b", clause[max(0, m.start() - 25): m.start()], re.IGNORECASE)
                     or re.match(rf"\s+(?:was|were|is|looked|seemed)\s+(?:very\s+|quite\s+|so\s+)?(?:{cue})\b",
                                 clause[m.end():], re.IGNORECASE)
                     for m in subject.finditer(clause))
        else:
            ok = bool(subject.search(clause) or (solo and pron.search(clause)))
        if ok:
            c = clause.strip(" ,.\"“”'")
            if 3 <= len(c.split()) <= 22:
                out.append(c)
    return out


def describe(member: CastMember, ss: list[str], cast: list[CastMember]) -> dict[str, str]:
    """What the text says about one character's look, age, voice and personality (empty when it says nothing)."""
    mine = mentions(member, ss)
    others = [m.pattern() for m in cast if m is not member]
    solo = [s for s in mine if not any(p.search(s) for p in others)]
    pat = member.pattern()
    found: dict[str, list[str]] = defaultdict(list)
    for s in mine[:80]:
        for key, cue in (("clothing", CLOTHING), ("hair", HAIR), ("face", FACE), ("body", BODY)):
            for c in _clauses(s, cue, pat, s in solo, near_only=key == "body"):
                if c not in found[key] and len(found[key]) < 2:
                    found[key].append(c)
    text = " ".join(mine).lower()
    he = len(re.findall(r"\b(he|him|his|himself)\b", text))
    she = len(re.findall(r"\b(she|her|hers|herself)\b", text))
    female = bool(member.roles & FEMALE_ROLES) or (she > he * 1.5 and she >= 2)
    roles_alt = "|".join(sorted(member.roles | member.proper_forms)) or "(?!x)x"
    young = bool(member.roles & YOUNG_ROLES) or bool(re.search(rf"\b(young|youthful)\s+(?:{roles_alt.lower()})\b",
                                                                  text))
    old = bool(member.roles & OLD_ROLES) or bool(re.search(rf"\b(old|aged|elderly|grey-haired|white-haired)\s+"
                                                           rf"(?:{roles_alt.lower()})\b", text))
    near = " ".join(s[max(0, m.start() - 60): m.end() + 60] for s in mine for m in pat.finditer(s)).lower()
    traits = Counter(t for t in TRAITS for _ in re.finditer(rf"\b{t}\b", near))
    role_words = ", ".join(sorted(member.roles))
    gender = "woman" if female else "man"
    if member.roles & {"elf", "fairy", "dwarf", "giant", "angel", "dragon", "lion", "tiger", "wolf", "fox", "bear",
                       "jackal", "rabbit", "mouse", "hen", "cat", "dog", "horse", "tortoise", "crow", "eagle",
                       "frog", "goose", "camel", "alligator", "monkey", "otter", "nightingale", "lark", "gull"}:
        gender = "being"
    age = "young" if young else ("old" if old else "")
    looks = "; ".join(found["clothing"][:1] + found["body"][:1] + found["face"][:1] + found["hair"][:1])
    return {
        "physical_appearance": (f"From the text: {looks}" if looks else
                                "Not described in the text — edit to define the look."),
        "age_appearance": f"{age.title()} (from the text)" if age else "Not stated",
        "facial_features": found["face"][0] if found["face"] else "Not stated",
        "hairstyle": found["hair"][0] if found["hair"] else "Not stated",
        "clothing": "; ".join(found["clothing"]) if found["clothing"] else "Not stated",
        "body_type": found["body"][0] if found["body"] else "Not stated",
        "personality": ", ".join(t for t, _ in traits.most_common(5)) if traits else "Not stated",
        "voice_characteristics": " ".join(x for x in (age, "female" if female else ("male" if gender == "man"
                                                                                       else ""), "voice") if x)
        if (female or he or member.roles) else "Not stated",
        "role_words": role_words,
        "first_mention": next(iter(mine), "")[:240],
    }


def relationships(cast: list[CastMember], ss: list[str], text: str) -> list[tuple[str, str, str]]:
    out: list[tuple[str, str, str]] = []
    pats = {m.name: m.pattern() for m in cast}
    kin_re = re.compile(rf"\b({'|'.join(KIN)})s?\s+(?:of|to)\b", re.IGNORECASE)
    for i, a in enumerate(cast):
        for b in cast[i + 1:]:
            together = [s for s in ss if pats[a.name].search(s) and pats[b.name].search(s)]
            relation = None
            for s in together:
                ma, mb = pats[a.name].search(s), pats[b.name].search(s)
                assert ma and mb
                lo, hi = sorted([ma, mb], key=lambda m: m.start())
                between = s[lo.end():hi.start()]
                k = kin_re.search(between)
                if k and len(between) <= 60:
                    first = a if lo is ma else b
                    second = b if first is a else a
                    relation = f"{first.name} is {k.group(1).lower()} to {second.name} (from the text)"
                    break
            if relation is None:
                for m, other in ((a, b), (b, a)):
                    kin = m.roles & set(KIN)
                    if kin and m.kind == "role" and together and other is cast[0]:
                        relation = f"{m.name} is the {sorted(kin)[0]} of {other.name} (inferred)"
            if relation is None and len(together) >= 2:
                relation = f"appear together in {len(together)} passages"
            if relation:
                out.append((a.name, b.name, relation))
    return out[:12]


def find_locations(text: str) -> Counter[str]:
    c: Counter[str] = Counter()
    for m in re.finditer(r"\b(?:in|into|at|to|from|through|on|under|behind|inside|outside|near|across)\s+"
                         r"(?:the|a|an|his|her|their|its)\s+(?:[a-z\-]+\s+)?([a-z]+)\b", text.lower()):
        if m.group(1) in PLACE_NOUNS:
            c[m.group(1).title()] += 1
    ss = sentences(text)
    counts, place_hits, titled = _proper_candidates(ss)
    for w, n in place_hits.items():
        if n >= 1 and counts[w] and place_hits[w] / counts[w] >= 0.5 and w not in titled:
            c[w] += n
    return c


def salient(text: str, names: list[str], k: int) -> list[str]:
    """Extractive summary: the k highest-scoring sentences (content-word frequency, character presence,
    position), returned in story order."""
    ss = [s for s in sentences(text) if len(s.split()) >= 5]
    if len(ss) <= k:
        return ss
    words = re.findall(r"[a-z]{4,}", text.lower())
    common = {"that", "this", "with", "from", "they", "them", "their", "there", "were", "have", "had", "been",
              "said", "into", "when", "what", "which", "then", "than", "would", "could", "should", "very", "upon",
              "your", "will", "shall", "only", "some", "such", "came", "went", "here", "where", "after", "about"}
    freq = Counter(w for w in words if w not in common)
    top = max(freq.values()) if freq else 1
    low_names = [n.lower().replace("the ", "") for n in names]
    scored = []
    for i, s in enumerate(ss):
        toks = set(re.findall(r"[a-z]{4,}", s.lower())) - common
        score = sum(freq[t] / top for t in toks) / math.sqrt(len(s.split()) + 1)
        score += 0.4 * sum(1 for n in low_names if n and n in s.lower())
        if QUOTE_RE.search(s) and len(QUOTE_RE.sub("", s).split()) < 6:
            score *= 0.5  # mostly dialogue
        if i == 0:
            score *= 1.6
        elif i >= len(ss) * 0.9:
            score *= 1.3
        scored.append((score, i, s))
    chosen = sorted(sorted(scored, reverse=True)[:k], key=lambda x: x[1])
    return [s for _, _, s in chosen]


def ending(text: str, min_words: int = 60, max_sentences: int = 5) -> str:
    ss = sentences(text)
    out: list[str] = []
    for s in reversed(ss):
        out.insert(0, s)
        if len(" ".join(out).split()) >= min_words or len(out) >= max_sentences:
            break
    return " ".join(out)


GENRES = [
    ("Fairy tale", r"\b(fairy|fairies|elf|elves|enchant\w*|magic\w*|spell|witch|wizard|giant|once upon a time)\b"),
    ("Legend", r"\b(legend|knight|king|kingdom|emperor|court|throne|castle)\b"),
    ("Religious tale", r"\b(god|angel|church|prayer|pray\w*|heaven|vesper|saint|holy|mass|monk)\b"),
    ("Fable", r"\b(fox|wolf|lion|jackal|tortoise|hare|crow|mouse|hen|tiger|moral)\b"),
    ("Adventure", r"\b(journey|voyage|sail\w*|ship|island|treasure|danger|escape\w*|battle)\b"),
    ("Romance", r"\b(love\w*|marr\w*|wedding|bride|kiss\w*|heart)\b"),
    ("Mystery", r"\b(myster\w*|secret\w*|clue|detective|murder\w*|vanish\w*)\b"),
]
THEMES = [
    ("pride and humility", r"\b(proud|pride|humble|humbl\w*|haughty|arrogan\w*)\b"),
    ("kindness and generosity", r"\b(kind\w*|generous|gift\w*|charity|share\w*)\b"),
    ("greed", r"\b(greed\w*|gold|riches|wealth|miser\w*)\b"),
    ("redemption and forgiveness", r"\b(forgiv\w*|repent\w*|penitent|redeem\w*|pardon\w*)\b"),
    ("faith", r"\b(god|pray\w*|faith\w*|prayer|church|angel)\b"),
    ("honesty", r"\b(honest\w*|lie|lies|truth\w*|deceiv\w*)\b"),
    ("courage", r"\b(brave\w*|courage\w*|fear\w*|afraid)\b"),
    ("family", r"\b(mother|father|brother|sister|wife|husband|son|daughter)\b"),
    ("friendship", r"\b(friend\w*|companion\w*)\b"),
    ("hard work", r"\b(work\w*|labou?r\w*|industr\w*|toil\w*)\b"),
    ("justice", r"\b(just|justice|punish\w*|reward\w*)\b"),
    ("cleverness and trickery", r"\b(clever\w*|trick\w*|cunning|fool\w*|outwit\w*)\b"),
]


def genre_and_themes(text: str) -> tuple[str, list[str], str]:
    low = text.lower()
    n = max(1, len(low.split()))
    g = sorted(((len(re.findall(p, low)) / n * 1000, name) for name, p in GENRES), reverse=True)
    genres = [name for score, name in g if score >= 3][:2]
    th = sorted(((len(re.findall(p, low)) / n * 1000, name) for name, p in THEMES), reverse=True)
    themes = [name for score, name in th if score >= 1.5][:4]
    happy = len(re.findall(r"\b(happy|happily|joy\w*|laugh\w*|glad|smil\w*|merr\w*|bless\w*)\b", low))
    dark = len(re.findall(r"\b(sad|weep\w*|wept|tears|angr\w*|rage|fear\w*|dark\w*|bitter\w*|cruel\w*)\b", low))
    tone = "warm and hopeful" if happy > dark * 1.3 else ("dark and dramatic" if dark > happy * 1.3 else
                                                          "contemplative, moving from conflict to resolution")
    genre = (" / ".join(genres) or "Fiction") + " (estimated from keywords, not AI)"
    return genre, themes, tone


AUDIO = [
    (r"\b(church|choir|chant\w*|vesper|organ|hymn)\b", "church interior reverb, distant choir"),
    (r"\b(bell|bells)\b", "bells ringing"),
    (r"\b(clock|midnight|struck twelve)\b", "clock ticking, chime"),
    (r"\b(hammer\w*|tap\w*|stitch\w*|anvil)\b", "hammering and workshop sounds"),
    (r"\b(horse\w*|ride|rode|gallop\w*|hoof|hooves)\b", "horses' hooves"),
    (r"\b(trumpet\w*|fanfare|procession|herald\w*)\b", "trumpets and procession"),
    (r"\b(crowd|people|courtiers|feast|banquet|market)\b", "murmuring crowd"),
    (r"\b(rain|storm|thunder)\b", "rain and thunder"),
    (r"\b(wind|gale)\b", "wind"),
    (r"\b(sea|waves|shore|ship)\b", "waves on the shore"),
    (r"\b(forest|wood|woods|birds?|meadow)\b", "birdsong, rustling leaves"),
    (r"\b(fire|hearth|candle\w*)\b", "crackling fire"),
    (r"\b(sword\w*|battle|fight\w*)\b", "steel and scuffle"),
    (r"\b(laugh\w*|danc\w*|joy\w*|merr\w*)\b", "light playful music"),
    (r"\b(night|dark)\b", "quiet night ambience"),
    (r"\b(door|doors|knock\w*|pound\w*|beat at)\b", "knocking on a heavy door"),
]


def audio_cues(text: str) -> str:
    low = text.lower()
    cues = [cue for pat, cue in AUDIO if re.search(pat, low)]
    return ", ".join(cues[:4]) or "soft room tone, gentle underscore"
