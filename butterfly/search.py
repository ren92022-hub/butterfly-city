"""Single-signal search space shared by the adaptive planner and Claude's tools."""
from __future__ import annotations

import re
from dataclasses import dataclass

from butterfly.city import DIRS

ACTION_TYPES = ("green_shift", "offset", "cycle")
RECOVERY = 0.85
SECOND_UNIT = r"(?:s(?:ec(?:ond)?s?)?\b|秒)"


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
        q = question.lower().replace("\u2013", "-")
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
        q = re.sub(rf"(?:cycle(?: length)? fixed at|周期(?:长度)?(?:保持|固定[在为]?|维持))\s*\d+\s*{SECOND_UNIT}",
                   "fixed cycle", q)
        amount = re.search(rf"([+-]?\d+(?:\.\d+)?)\s*{SECOND_UNIT}", q)
        if amount and "." in amount[1]:
            raise ValueError("Choose a whole number of seconds.")
        limit = abs(int(amount[1])) if amount else 16
        strict = amount and re.search(r"\bunder\b|less than|fewer than|小于|少于", q)
        if strict:
            limit -= 1
        if not 1 <= limit <= 30:
            raise ValueError("Choose a timing change from 1 to 30 seconds.")
        ew = re.search(r"east[ -]?(?:west|bound)|westbound|\be-?w\b|东西|东向|西向", q)
        ns = re.search(r"north[ -]?(?:south|bound)|southbound|\bn-?s\b|南北|北向|南向", q)
        fixed_cycle = bool(re.search(
            r"fixed[ -]cycle|cycle(?: length)? (?:fixed|unchanged|constant|the same)|"
            r"(?:without changing|do not change|don't change) (?:the )?cycle|"
            r"周期(?:长度)?(?:保持)?(?:不变|固定)|(?:固定|不改|不改变|不调整)周期", q))
        action = None
        if ew or ns:
            action = "green_shift"
        elif re.search(r"offset|phase shift|shift (?:the )?phase|相位|偏移", q):
            action = "offset"
        elif not fixed_cycle and re.search(r"\bcycle\b|周期", q):
            action = "cycle"
        elif re.search(r"green|绿灯", q):
            action = "green_shift"
        sign = -1 if ew else 1 if ns else 0
        shorter = re.search(r"shorten|(?:reduce|cut) (?:the )?(?:[\w-]+ ){0,2}(?:green|cycle|offset)|less green|缩短", q)
        if shorter or (amount and amount[1].startswith("-")):
            sign = -(sign or 1)
        elif not sign and amount and amount[1].startswith("+"):
            sign = 1
        elif not sign and action == "cycle" and re.search(r"lengthen|extend|increase|延长", q):
            sign = 1
        bound = strict or re.search(r"at most|no more|up to|within|or less|limit|cap\b|以内|最多|不超过|不超|上限", q)
        exact = bool(node and amount and sign and action and not bound)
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


def recommend(request, rows, base, clean):
    best = min(rows, key=lambda row: (row["mean_delay"], row["cost"]))
    if request.exact:
        return best, "trial"
    if best["mean_delay"] >= base["mean_delay"]:
        return {"plan": [], "cost": 0, **base}, "unchanged"
    if request.fastest:
        return best, "fastest"
    target = base["mean_delay"] - RECOVERY * max(0, base["mean_delay"] - clean["mean_delay"])
    qualified = [r for r in rows if r["mean_delay"] < base["mean_delay"] and r["mean_delay"] <= target and
                 all(x <= y for x, y in zip(r["delays"], base["delays"]))]
    if not qualified:
        return best, "partial"
    return min(qualified, key=lambda r: (r["cost"], r["mean_delay"])), "cheapest"
