"""Mana costs: parsing them and checking whether they can be paid."""
import re

COLORS = "WUBRG"
COLOR_NAMES = {"White": "W", "Blue": "U", "Black": "B", "Red": "R", "Green": "G"}


def parse_cost(text):
    """'o2oUo(W/B)' -> (2, [{'U'}, {'W','B'}]). X counts as 0."""
    generic, pips = 0, []
    for sym in re.findall(r"o(\([^)]*\)|\d+|[A-Z])", text):
        if sym.isdigit():
            generic += int(sym)
        elif sym != "X":
            # A '2' or 'P' alternative (2/W, W/P) is ignored: only the colored half counts.
            pips.append(set(sym) & set(COLORS + "C"))
    return generic, [p for p in pips if p]


def can_pay(cost, units):
    """units: one set of producible colors per available mana."""
    generic, pips = cost
    if len(units) < generic + len(pips):
        return False
    used = {}

    def place(i, tried):
        for j, unit in enumerate(units):
            if j not in tried and unit & pips[i]:
                tried.add(j)
                if j not in used or place(used[j], tried):
                    used[j] = i
                    return True
        return False

    return all(place(i, set()) for i in range(len(pips)))


def produced(text):
    """Mana one activation yields, as a list of color sets."""
    out = text.split("Add ", 1)[-1].split(".")[0]
    runs = re.findall(r"(?:\{o[WUBRGC]\})+", out)
    if not runs:
        return [set(COLORS)]  # "one mana of any color" and similar
    if len(runs) > 1:  # "{oU} or {oR}"
        return [set(re.findall(r"[WUBRGC]", "".join(runs)))]
    return [{c} for c in re.findall(r"[WUBRGC]", runs[0])]


def action_cost(action):
    generic, pips = 0, []
    for part in action.get("manaCost", []):
        names = [c.split("_")[1] for c in part["color"]]
        colors = {COLOR_NAMES.get(n, "C" if n == "Colorless" else "") for n in names} - {""}
        if colors:
            pips += [colors] * part["count"]
        elif names != ["X"]:
            generic += part["count"]
    return generic, pips
