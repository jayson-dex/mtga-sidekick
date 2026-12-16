"""Card data from the database Arena installs."""

import glob
import os
import re
import sqlite3
from collections import Counter, namedtuple
from contextlib import closing

from sidekick.mana import COLORS, parse_cost, symbols

CREATURE, INSTANT, LAND, SORCERY, FLASH = "2", "4", "5", "10", "7"

# hand: [(cost, text)] of abilities activated by discarding the card; faces: ids of its other faces or halves;
# symbols: the mana cost as printed; kinds: words of its type line, in lower case
Card = namedtuple("Card", "grp name types colors cost instant discount hand faces symbols kinds", defaults=[(), ()])

# shortcut: only lasting, unconditional permissions count, extend for "this turn" effects and "as long as" conditions
FLASH_GRANT = re.compile(
    r"You may cast (?:(?P<all>.+) )?spells as though they had flash\.?"
    r"|The first (?:(?P<first>.+) )?spell you cast each turn (?:costs \{o(?P<less>\d+)\} less to cast and )?"
    r"can be cast as though it had flash\.?"
    r"|You may cast the first (?:(?P<one>.+) )?spell you cast each turn as though it had flash\.?",
    re.IGNORECASE,
)


def hand_abilities(texts):
    """{id: rules text} of one card -> {id: text} of those used by discarding it. Plain cycling is left out."""
    cycled = " ".join(t for t in texts.values() if re.match(r"When you cycle (CARDNAME|this card)", t))
    out = {}
    for aid, text in texts.items():
        if re.search(r"discard (CARDNAME|this card)\b[^:\"]*:", text, re.IGNORECASE):
            out[aid] = text
        elif cycled and re.match(r"[\w ]*cycling\b", text, re.IGNORECASE):
            out[aid] = f"{text}. {cycled}"
    return out


def flash_grant(text):
    """Ability that gives your spells flash -> (kinds of spells, only the first each turn?, discount), else None."""
    m = FLASH_GRANT.fullmatch(text)
    if not m:
        return None
    kinds = re.split(r"(?: spells)?(?:,? and |,? or |, )", (m["all"] or m["first"] or m["one"] or "").lower())
    return kinds, "each turn" in m[0], int(m["less"] or 0)


def covers(kinds, card):
    """Is the card a spell of one of these kinds, like 'dragon', 'noncreature' or '' for any?"""
    return LAND not in card.types and any(
        all(w in card.kinds or w.startswith("non") and w[3:] not in card.kinds for w in kind.split()) for kind in kinds
    )


def readable(text, name):
    """'{2oB}: CARDNAME ...' -> '{2}{B}: <name> ...'"""
    text = text.replace("CARDNAME", name)
    return re.sub(r"\{([^}]+)\}", lambda m: "".join(f"{{{s}}}" for s in m[1].split("o") if s), text)


class CardDB:
    def __init__(self, log):
        # Arena writes its own install folder into the first lines of its log.
        with open(log, encoding="utf-8", errors="replace") as f:
            found = re.search(r"Mono path\[0\] = '(.+)/Managed'", f.read(5000))
        if not found:
            raise FileNotFoundError("Arena install folder not in log")
        self.files = os.path.join(glob.escape(found[1]), "Downloads", "Raw", "Raw_CardDatabase_*.mtga")
        self.cards, self.texts = {}, {}
        self.query("select GrpId from Cards limit 1")  # fails while Arena is updating

    def query(self, sql, args=()):
        """Opens the file per lookup: a lasting handle would stop Arena replacing it in an update."""
        files = glob.glob(self.files)
        if not files:
            raise FileNotFoundError(self.files)
        path = max(files, key=os.path.getmtime).replace("\\", "/")
        with closing(sqlite3.connect(f"file:{path}?mode=ro", uri=True)) as con:
            return con.execute(sql, args).fetchall()

    def loc(self, loc_id):
        rows = self.query("select Loc from Localizations_enUS where LocId=? order by Formatted", (loc_id,))
        return re.sub(r"<[^>]+>", "", rows[0][0]) if rows and rows[0][0] else ""

    def ability(self, aid):
        if aid not in self.texts:
            rows = self.query("select TextId, LoyaltyCost from Abilities where Id=?", (aid,))
            self.texts[aid] = (self.loc(rows[0][0]), bool(rows[0][1])) if rows else ("", False)
        return self.texts[aid]

    def card(self, grp):
        if grp not in self.cards:
            rows = self.query(
                "select TitleId, Types, Colors, OldSchoolManaText, AbilityIds, LinkedFaceGrpIds, TypeTextId, SubtypeTextId "
                "from Cards where GrpId=?",
                (grp,),
            )
            if not rows:
                return None
            title, types, colors, mana, abilities, faces, *type_line = rows[0]
            types = types.split(",")
            ids = [a.split(":")[0] for a in abilities.split(",") if a]
            cost = parse_cost(mana)
            discount = 0
            for a in ids:
                m = re.search(r"This spell costs \{o(\w+)\} less to cast( for each)?", self.ability(int(a))[0])
                if m:
                    discount = cost[0] if m[2] or not m[1].isdigit() else int(m[1])
            hand = [
                (parse_cost(self.query("select OldSchoolManaText from Abilities where Id=?", (a,))[0][0] or ""), text)
                for a, text in hand_abilities({int(a): self.ability(int(a))[0] for a in ids}).items()
            ]
            self.cards[grp] = Card(
                grp,
                self.loc(title),
                types,
                {COLORS[int(c) - 1] for c in colors.split(",") if c},
                cost,
                INSTANT in types or FLASH in ids,
                discount,
                hand,
                [int(f) for f in (faces or "").split(",") if f],
                symbols(mana),
                set(" ".join(map(self.loc, type_line)).lower().split()),
            )
        return self.cards[grp]

    def pool(self, set_code, bonus=()):
        """Cards of a set's boosters by name, without lands that only tap for mana or the like.
        bonus: those from other sets, as 'SET:collector number'."""
        sheets = sorted({b.split(":")[0] for b in bonus})
        # Some sheets are tagged like SPG-FRA, but so are Alchemy cards (Y26-FRA), which no booster has.
        # Others have neither tag nor collector numbers; those are in the boosters as a whole.
        rows = self.query(
            "select GrpId from Cards where IsToken=0 and IsPrimaryCard=1 and (ExpansionCode=? "
            "or DigitalReleaseSet = ExpansionCode || '-' || ? and ExpansionCode not like 'Y__' "
            f"or ExpansionCode || ':' || CollectorNumber in ({','.join('?' * len(bonus))}) "
            "or CollectorNumber = '0' and ifnull(DigitalReleaseSet, '') = '' "
            f"and ExpansionCode in ({','.join('?' * len(sheets))})) order by ExpansionCode=?",
            (set_code, set_code, *bonus, *sheets, set_code),
        )
        return self.with_halves([r[0] for r in rows])

    def named(self, names):
        """The same for a list of card names. Prefers the original to Alchemy's rebalanced version of the same name.
        Not only primary cards: Arena doesn't mark some that it renamed, like those of Through the Omenpaths."""
        rows = self.query(
            "select Loc, GrpId from Cards join Localizations_enUS on LocId=TitleId where IsToken=0 "
            f"and Loc in ({','.join('?' * len(names))}) order by IsPrimaryCard, ExpansionCode like 'Y__' desc",
            names,
        )
        return self.with_halves(list(dict(rows).values()))

    def with_halves(self, grps):
        """-> {name: card} without lands, with the cards' other halves"""
        cards = {c.name: c for c in map(self.card, grps)}
        # Halves castable from hand: split 5, Adventure 7, modal back 9, Omen 17. They borrow the whole card's image.
        halves = self.query(
            "select GrpId, LinkedFaceGrpIds from Cards where IsToken=0 and IsPrimaryCard=0 "
            "and LinkedFaceType in (5, 7, 9, 17)"
        )
        for grp, whole in halves:
            whole = int((whole or "0").split(",")[0])
            if whole in grps:
                half = self.card(grp)
                cards.setdefault(half.name, half._replace(grp=whole))
        return {n: c for n, c in cards.items() if LAND not in c.types or c.hand}

    def as_displayed(self, grps):
        """A draft pack's card ids in the order Arena shows them. Those it has no order for go last."""
        rows = self.query(
            "select GrpId, Order_MythicToCommon, Order_LandLast, Order_ColorOrder from Cards "
            f"where Order_MythicToCommon is not null and GrpId in ({','.join('?' * len(grps))})",
            grps,
        )
        order = {grp: (*keys, grp) for grp, *keys in rows}
        return sorted(grps, key=lambda grp: (grp not in order, order.get(grp, ())))

    def set_of(self, grps):
        """The set more than half of these cards belong to, None for a cube."""
        rows = self.query(f"select GrpId, ExpansionCode from Cards where GrpId in ({','.join('?' * len(grps))})", grps)
        sets = dict(rows)
        codes = [sets[g] for g in grps if g in sets]
        code, count = Counter(codes).most_common(1)[0] if codes else (None, 0)
        return code if count > len(codes) / 2 else None
