"""Single-signal search space shared by the adaptive planner and Claude's tools."""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from butterfly.city import DIRS

ACTION_TYPES = ("green_shift", "offset", "cycle")
RECOVERY = 0.85
SECOND_UNIT = r"(?:s(?:ec(?:ond)?s?)?(?![a-z])|秒)"
NUMBERS = ("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
           "fifteen sixteen seventeen eighteen nineteen").split()
TENS = "twenty thirty forty fifty sixty seventy eighty ninety".split()


def normalise_durations(question):
    q = unicodedata.normalize("NFKC", question).lower().replace("\u2013", "-").replace("\u2212", "-")
    q = " ".join(q.split())

    # Limit word conversion to durations: "one traffic light" isn't a one-second cap.
    def english(match):
        number = match[1].replace("-", " ").split()
        if number[0] in TENS:
            return str(10 * (TENS.index(number[0]) + 2) + (NUMBERS.index(number[1]) if len(number) > 1 else 0))
        return str(NUMBERS.index(number[0]))

    def chinese(match):
        digits = "零一二三四五六七八九"
        ten, sep, unit = match[1].replace("两", "二").partition("十")
        if not sep:
            return str(digits.index(ten))
        return str(10 * digits.index(ten or "一") + digits.index(unit or "零"))

    if re.search(r"\bhalf (?:a )?second\b|[半点百千万][零一二两三四五六七八九十\d]*\s*秒", q):
        raise ValueError("Choose a whole number from 1 to 30 seconds.")
    # Normalise both sides of a shared unit so 'seven or twelve seconds' is not a 12s trial.
    words = rf"(?:{'|'.join(TENS)})(?:[ -](?:{'|'.join(NUMBERS[1:10])}))?|{'|'.join(NUMBERS)}"
    units = r"[ -](?:(?:extra|more|fewer) )?(?:seconds?|secs?|minutes?)\b"
    q = re.sub(rf"\b({words})(?=(?: (?:or|to|and) (?:{words}|\d+))?{units})", english, q)
    numerals = r"[一二两三四五六七八九]?十[一二三四五六七八九]?|[零一二两三四五六七八九]"
    q = re.sub(rf"({numerals})(?=(?:\s*(?:或|到|至)\s*(?:{numerals}|\d+))?\s*(?:秒|分钟))", chinese, q)
    q = re.sub(r"(\d)[ -](more|extra|fewer) (seconds?|secs?)\b", r"\1 \3 \2", q)
    return re.sub(r"(\d)-(seconds?|secs?)\b", r"\1 \2", q)


def junction(node):
    return f"{chr(65 + node[1])}{node[0] + 1}"


def describe(plan):
    if not plan:
        return "Keep the original signals"
    action = plan[0]
    name, delta = junction(action["node"]), action["delta"]
    if action["type"] == "green_shift":
        direction = "east-west" if delta < 0 else "north-south"
        return f"Give {direction} traffic {abs(delta)}s more green at {name}"
    kind = "offset" if action["type"] == "offset" else "cycle"
    return f"Change the {kind} at {name} by {delta:+d}s"


@dataclass(frozen=True)
class Request:
    limit: int = 16
    node: tuple[int, int] | None = None
    action: str | None = None
    sign: int = 0
    fastest: bool = False
    exact: bool = False
    fixed_cycle: bool = False

    @classmethod
    def parse(cls, question, n):
        q = normalise_durations(question)
        places = re.findall(r"(?<![a-z0-9])([a-z])(\d+)(?![a-z0-9])", q)
        coords = re.findall(r"\[\s*(-?\d+)\s*,\s*(-?\d+)\s*\]", q)
        nodes = {(int(row) - 1, ord(col) - 97) for col, row in places}
        nodes.update((int(row), int(col)) for row, col in coords)
        if len(nodes) > 1:
            raise ValueError("Choose one junction per experiment.")
        node = next(iter(nodes), None)
        if node and not all(0 <= x < n for x in node):
            raise ValueError(f"Choose a junction between A1 and {junction([n - 1, n - 1])}.")
        # A stated fixed cycle is context, not the number of seconds to move.
        duration = rf"\d+\s*{SECOND_UNIT}"
        q = re.sub(rf"(?:cycle(?: length)? fixed at|keep (?:the )?cycle at|周期(?:长度)?(?:保持|固定[在为]?|维持))\s*{duration}|"
                   rf"{duration}\s*(?:cycle (?:fixed|unchanged|constant)|周期(?:保持)?不变)", " fixed cycle ", q)
        if re.search(r"\d\s*(?:minutes?\b|mins?\b|分钟)", q):
            raise ValueError("Specify the timing change in seconds, not minutes.")
        q = re.sub(r"([+-])\s+(?=\d)", r"\1", q)
        amounts = re.findall(rf"((?:[+-]|(?<![a-z0-9.]))(?:\d+(?:\.\d+)?|\.\d+))\s*{SECOND_UNIT}", q)
        if not amounts and re.search(r"[+-]\d|(?:\bby|at most|延长|缩短|增加|减少|调整|提前|推迟|延后)\s*\d", q):
            raise ValueError("Specify the timing change in seconds, for example +7s.")
        if len(amounts) > 1 or re.search(r"(?<![a-z0-9])\d+\s*(?:or|to|and|或|到|至|-)\s*\d+\s*" + SECOND_UNIT, q):
            raise ValueError("Choose one timing change per experiment.")
        amount = amounts[0] if amounts else ""
        if "." in amount:
            raise ValueError("Choose a whole number of seconds.")
        limit = abs(int(amount)) if amount else 16
        strict = amount and re.search(r"\bunder\b|less than|fewer than|小于|少于", q)
        if strict:
            limit -= 1
        if not 1 <= limit <= 30:
            raise ValueError("Choose a timing change from 1 to 30 seconds.")
        ew = re.search(r"east[ /-]?(?:west|bound)|westbound|\be[/-]?w\b|东西|东向|西向", q)
        ns = re.search(r"north[ /-]?(?:south|bound)|southbound|\bn[/-]?s\b|南北|北向|南向", q)
        if ew and ns:
            raise ValueError("Select one green direction. The other direction changes automatically.")
        fixed_cycle = bool(re.search(
            r"fixed[ -]cycle|cycle(?: length)? (?:fixed|unchanged|constant|the same)|"
            r"no cycle changes?|(?:without changing|do not change|don't change) (?:the )?cycle|"
            r"周期(?:长度)?(?:保持)?(?:不变|固定)|(?:固定|不改|不改变|不调整)周期", q))
        offset = re.search(r"offset|phase shift|(?:shift|advance|delay) (?:the )?phase|相位|偏移|提前|推迟|延后", q)
        green = re.search(r"green|绿灯", q)
        cycle = not fixed_cycle and re.search(r"\bcycle\b|周期", q)
        if sum(map(bool, (green, offset, cycle))) > 1:
            raise ValueError("Choose one change: a green split, offset or cycle.")
        action = None
        if offset:
            action = "offset"
        elif cycle:
            action = "cycle"
        elif ew or ns or green:
            action = "green_shift"
        sign = (-1 if ew else 1 if ns else 0) if action == "green_shift" else 0
        shorter = re.search(r"shorten|(?:reduc(?:e|ing|tion in)|cut|decrease) (?:the )?(?:[\w-]+ ){0,2}(?:green|cycle|offset)|"
                            r"less green|seconds? fewer|缩短|减少绿灯|绿灯\s*(?:减少|少)", q)
        if shorter or amount.startswith("-") or (offset and re.search(r"advance|earlier|提前", q)):
            sign = -(sign or 1)
        elif not sign and amount.startswith("+"):
            sign = 1
        elif action in ("offset", "cycle") and re.search(r"lengthen|extend|increas|later|delay (?:the )?(?:phase|offset)|延长|增加|推迟|延后", q):
            sign = 1
        bound = strict or re.search(r"at most|no more|up to|within|or less|limit|cap\b|以内|最多|不超过|不超|上限", q)
        exact = bool(node and amount and not bound)
        if exact and (not action or (green and not (ew or ns))):
            raise ValueError("Specify east-west green, north-south green, offset or cycle for an exact trial.")
        if exact and not sign:
            raise ValueError("Specify a direction (+ or -) or use 'at most' for a search.")
        fastest = bool(re.search(r"lowest delay|fastest|minimi[sz]e (?:mean )?delay|最低延误|最小延误|最快", q))
        return cls(limit, node, action, sign, fastest, exact, fixed_cycle)

    def trial_action(self):
        return {"type": self.action, "node": list(self.node), "delta": self.sign * self.limit}

    def accepts(self, action, signal):
        delta = action["delta"]
        if not 0 < abs(delta) <= self.limit or (self.exact and abs(delta) != self.limit):
            return False
        if self.node and tuple(action["node"]) != self.node:
            return False
        if self.action and action["type"] != self.action:
            return False
        if self.sign and delta * self.sign < 0:
            return False
        if action["type"] == "green_shift":
            return 8 <= signal["g_ns"] + delta <= signal["cycle"] - 8
        if action["type"] == "cycle":
            return not self.fixed_cycle and 30 <= signal["cycle"] + delta <= 150
        return True


def spillback(scenario, edges, stats):
    """Walk upstream from the incident along approaches that actually filled."""
    n = scenario["n"]
    inc = scenario["incident"]
    r, c = inc["node"]
    dr, dc = DIRS[inc["dir"]]
    sink = r * n + c
    source = (r - dr) * n + c - dc
    seen = {sink}
    pending = [sink]
    chain = []
    while pending:
        node = pending.pop(0)
        inbound = [i for i, e in enumerate(edges) if e["v"] == node and e["u"] not in seen
                   and (e["u"] == source if node == sink else stats[i]["first_full"] >= 0)]
        for i in sorted(inbound, key=lambda i: stats[i]["first_full"]):
            upstream = edges[i]["u"]
            seen.add(upstream)
            pending.append(upstream)
            chain.append({"edge": i, "from": junction(divmod(upstream, n)),
                          "to": junction(divmod(node, n)), **stats[i]})
    return chain


def probes(request, scenario, edges, chain):
    if request.exact:
        return {"plans": [[request.trial_action()]]}
    n = scenario["n"]
    root = scenario["incident"]["node"]
    nodes = [root] + [list(divmod(edges[link["edge"]]["u"], n)) for link in chain]
    # Include adjacent controls even if there was no upstream spillback.
    for dr, dc in DIRS.values():
        node = [root[0] + dr, root[1] + dc]
        if node not in nodes and all(0 <= x < n for x in node):
            nodes.append(node)
    nodes = [list(request.node)] if request.node else nodes[:8]
    sweeps = []
    for kind in ACTION_TYPES:
        sizes = (4, 8, request.limit) if kind == "green_shift" else (min(8, request.limit),)
        if request.node:
            sizes = range(1, request.limit + 1)
        deltas = [sign * size for size in sizes for sign in (-1, 1)]
        sweeps.append({"type": kind, "nodes": nodes, "deltas": deltas})
    return {"sweeps": sweeps}


def refine(request, rows):
    """Resolve the two strongest (junction, parameter, direction) families to 1s."""
    sweeps = []
    seen = set()
    for row in rows:
        action = row["plan"][0]
        sign = 1 if action["delta"] > 0 else -1
        key = (tuple(action["node"]), action["type"], sign)
        if key in seen:
            continue
        seen.add(key)
        sweeps.append({"type": action["type"], "nodes": [action["node"]],
                       "deltas": [sign * d for d in range(1, request.limit + 1)]})
        if len(sweeps) == 2:
            break
    return {"sweeps": sweeps}


def recovery_target(base, clean):
    return base["mean_delay"] - RECOVERY * max(0, base["mean_delay"] - clean["mean_delay"])


def recommend(request, rows, base, clean):
    best = min(rows, key=lambda row: (row["mean_delay"], row["cost"]))
    if request.exact:
        return best, "trial"
    if best["mean_delay"] >= base["mean_delay"]:
        return {"plan": [], "cost": 0, **base}, "unchanged"
    if request.fastest:
        return best, "fastest"
    target = recovery_target(base, clean)
    qualified = [r for r in rows if r["mean_delay"] < base["mean_delay"] and r["mean_delay"] <= target and
                 all(x <= y for x, y in zip(r["delays"], base["delays"]))]
    if not qualified:
        return best, "partial"
    return min(qualified, key=lambda r: (r["cost"], r["mean_delay"])), "cheapest"
