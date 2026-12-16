"""The agent: proposes interventions, fans them out as parallel worlds, reads the results, refines."""
from __future__ import annotations

import json
import os
import time

from butterfly.city import DEFAULT_SCENARIO, DIRS, build_network, plan_cost

SEEDS = [0, 1, 2]
MAX_PLANS_PER_ROUND = 140
MAX_ROUNDS = 5
ACTION_TYPES = ("green_shift", "offset", "cycle")

SYSTEM = """You are a traffic engineer agent in charge of a simulated city that is sliding into gridlock.
You cannot remove the incident. You can only retime traffic signals. Find the SMALLEST change that saves the city.

Coordinates are [row, col], row 0 is the north edge, col 0 the west edge.
Each signal has a cycle (s), g_ns (seconds of green for north-south traffic, the rest is east-west green) and an offset.
Atomic actions:
- green_shift: delta seconds moved to north-south green (negative = more east-west green). Cost = |delta|.
- offset: shift the cycle start by delta seconds. Cost = 0.5 * |delta|.
- cycle: lengthen (+) or shorten (-) the cycle by delta seconds, keeping the split. Cost = |delta|.
A plan is 1 to 3 atomic actions. Plan cost is the sum.

You have no simulator in your head. Every claim must come from run_parallel_worlds, which executes each plan as
separate full-city simulations (one per demand seed) in parallel containers on Modal. Use it generously: test
80 to 140 plans per round, using `sweeps` to cover many intersections and deltas compactly.
Work in rounds: (1) broad sweep around the incident and upstream of it, (2) narrow in on what worked and probe
smaller deltas to find the cheapest change that still works, (3) check robustness or combinations if useful.
The traffic system is chaotic, so prefer plans whose worst seed is also good, and distrust isolated lucky results.
Before each tool call, write two or three sentences on what you learned and what you will test next.
When you are confident, call finish with the cheapest plan that brings mean delay close to the no-incident city."""

TOOLS = [
    {
        "name": "run_parallel_worlds",
        "description": "Simulate many intervention plans in parallel on Modal. Each plan runs once per demand seed. "
                       "Returns mean and worst-seed delay per plan, sorted best first.",
        "input_schema": {
            "type": "object",
            "properties": {
                "hypothesis": {"type": "string", "description": "One sentence: what this round is testing."},
                "sweeps": {
                    "type": "array",
                    "description": "Each sweep expands to one single-action plan per (node, delta) pair.",
                    "items": {
                        "type": "object",
                        "properties": {
                            "type": {"type": "string", "enum": list(ACTION_TYPES)},
                            "nodes": {"type": "array", "items": {"type": "array", "items": {"type": "integer"}}},
                            "deltas": {"type": "array", "items": {"type": "integer"}},
                        },
                        "required": ["type", "nodes", "deltas"],
                    },
                },
                "plans": {
                    "type": "array",
                    "description": "Explicit plans, each a list of 1-3 atomic actions.",
                    "items": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "type": {"type": "string", "enum": list(ACTION_TYPES)},
                                "node": {"type": "array", "items": {"type": "integer"}},
                                "delta": {"type": "integer"},
                            },
                            "required": ["type", "node", "delta"],
                        },
                    },
                },
            },
            "required": ["hypothesis"],
        },
    },
    {
        "name": "finish",
        "description": "Commit to the final intervention plan.",
        "input_schema": {
            "type": "object",
            "properties": {
                "plan": {"type": "array", "items": {"type": "object"}},
                "headline": {"type": "string", "description": "One short sentence, e.g. 'Give the light at [5,5] 7 more seconds of east-west green.'"},
                "explanation": {"type": "string", "description": "3-5 sentences: why this works, what evidence supports it, what did not work."},
            },
            "required": ["plan", "headline", "explanation"],
        },
    },
]


def plan_label(plan):
    if not plan:
        return "no change"
    parts = []
    for a in plan:
        sign = "+" if a["delta"] > 0 else ""
        parts.append(f"{a['type']}@{a['node'][0]},{a['node'][1]} {sign}{a['delta']}s")
    return " & ".join(parts)


def _clean_plan(raw, n):
    plan = []
    for a in (raw or [])[:3]:
        node = [int(a["node"][0]), int(a["node"][1])]
        if a.get("type") not in ACTION_TYPES or not (0 <= node[0] < n and 0 <= node[1] < n):
            continue
        delta = max(-40, min(40, int(a["delta"])))
        if delta:
            plan.append({"type": a["type"], "node": node, "delta": delta})
    return plan


def expand_plans(args, n):
    plans, seen = [], set()

    def add(p):
        p = _clean_plan(p, n)
        key = json.dumps(p, sort_keys=True)
        if p and key not in seen and len(plans) < MAX_PLANS_PER_ROUND:
            seen.add(key)
            plans.append(p)

    for p in args.get("plans") or []:
        add(p)
    for sw in args.get("sweeps") or []:
        for node in sw.get("nodes") or []:
            for d in sw.get("deltas") or []:
                add([{"type": sw["type"], "node": node, "delta": d}])
    return plans


def summarise(results):
    delays = [r["mean_delay"] for r in results]
    return {
        "mean_delay": round(sum(delays) / len(delays), 1),
        "worst_delay": max(delays),
        "throughput_end": round(sum(r["throughput_last5min_per_min"] for r in results) / len(results), 1),
        "jammed_end": round(sum(r["jammed_fraction_end"] for r in results) / len(results), 3),
        "completed": round(sum(r["completed_trips"] for r in results) / len(results)),
    }


def city_brief(sc, baseline_frames, clean, base):
    n = sc["n"]
    edges, _, signals = build_network(sc)
    inc = sc["incident"]
    lines = [
        f"City: {n}x{n} signalised grid, {sc['fleet']} vehicles making trips for {sc['duration']} s.",
        f"Two-lane arterials: rows {sc['arterials']} (east-west) and columns {sc['arterials']} (north-south). Other streets have one lane.",
        f"Downtown attractor at {sc['downtown']}.",
        f"Incident: from t={inc['start']} s the approach entering intersection {inc['node']} travelling {inc['dir']} "
        f"keeps only {int(inc['capacity_factor'] * 100)}% of its discharge capacity. It cannot be cleared.",
        f"Without the incident: mean delay {clean['mean_delay']} s/trip, {clean['throughput_end']} trips/min at the end, "
        f"{clean['jammed_end'] * 100:.0f}% of road segments jammed.",
        f"With the incident (baseline to beat): mean delay {base['mean_delay']} s/trip, {base['throughput_end']} trips/min at the end, "
        f"{base['jammed_end'] * 100:.0f}% of road segments jammed.",
        "",
        "Order in which road segments first filled up in the baseline (t, segment 'from->to dir', seconds spent full):",
    ]
    stats = baseline_frames["edge_stats"]
    order = sorted((i for i in range(len(edges)) if stats[i]["first_full"] >= 0), key=lambda i: stats[i]["first_full"])
    for i in order[:40]:
        e = edges[i]
        u, v = divmod(e["u"], n), divmod(e["v"], n)
        lines.append(f"t={stats[i]['first_full']:>4}  [{u[0]},{u[1]}]->[{v[0]},{v[1]}] {e['dir']}  full {stats[i]['full_time']} s")
    lines.append("")
    lines.append("Signals as row,col: cycle/g_ns/offset")
    for r in range(n):
        lines.append("  ".join(f"{r},{c}:{signals[r * n + c]['cycle']}/{signals[r * n + c]['g_ns']}/{signals[r * n + c]['offset']}" for c in range(n)))
    return "\n".join(lines)


class Run:
    def __init__(self, executor, emit, question, scenario=None):
        self.ex = executor
        self.emit = emit
        self.question = question
        self.sc = dict(DEFAULT_SCENARIO)
        self.sc.update(scenario or {})
        self.n = self.sc["n"]
        self.round = 0
        self.total_worlds = 0
        self.containers = set()
        self.history = {}

    # ---- execution -------------------------------------------------------
    def _run_jobs(self, jobs, round_id=None):
        out = []
        for res in self.ex.run(jobs):
            self.total_worlds += 1
            self.containers.add(res.get("container"))
            out.append(res)
            if round_id is not None:
                self.emit({"type": "world", "round": round_id, "job_id": res["job_id"],
                           "delay": res["mean_delay"], "container": res.get("container"),
                           "containers": len(self.containers), "worlds": self.total_worlds})
        return out

    def replay(self, plan, with_incident=True):
        job = {"scenario": self.sc, "plan": plan, "seed": 0, "frames": True, "job_id": "replay",
               "with_incident": with_incident}
        return self._run_jobs([job])[0]

    def evaluate(self, plans, hypothesis):
        self.round += 1
        rid = self.round
        jobs = [{"scenario": self.sc, "plan": p, "seed": s, "job_id": f"{i}:{s}"}
                for i, p in enumerate(plans) for s in SEEDS]
        self.emit({"type": "round_start", "round": rid, "hypothesis": hypothesis, "plans": len(plans),
                   "worlds": len(jobs), "executor": self.ex.name,
                   "labels": [plan_label(p) for p in plans], "seeds": len(SEEDS)})
        t0 = time.time()
        results = self._run_jobs(jobs, rid)
        by_plan = {}
        for r in results:
            by_plan.setdefault(int(r["job_id"].split(":")[0]), []).append(r)
        rows = []
        for i, p in enumerate(plans):
            s = summarise(by_plan[i])
            row = {"plan": p, "label": plan_label(p), "cost": plan_cost(p), **s}
            rows.append(row)
            self.history[json.dumps(p, sort_keys=True)] = row
        rows.sort(key=lambda r: r["mean_delay"])
        self.emit({"type": "round_done", "round": rid, "seconds": round(time.time() - t0, 1),
                   "top": rows[:8], "containers": len(self.containers), "worlds": self.total_worlds})
        return rows

    # ---- main loop -------------------------------------------------------
    def go(self):
        edges, _, signals = build_network(self.sc)
        self.emit({"type": "city", "n": self.n, "edges": edges, "signals": signals, "scenario": self.sc,
                   "executor": self.ex.name, "question": self.question})
        self.emit({"type": "status", "text": "Simulating the city with and without the incident"})
        jobs = [{"scenario": self.sc, "plan": [], "seed": s, "job_id": f"base:{s}"} for s in SEEDS]
        jobs += [{"scenario": self.sc, "plan": [], "seed": s, "job_id": f"clean:{s}", "with_incident": False} for s in SEEDS]
        jobs.append({"scenario": self.sc, "plan": [], "seed": 0, "frames": True, "job_id": "frames"})
        res = self._run_jobs(jobs)
        base = summarise([r for r in res if r["job_id"].startswith("base")])
        clean = summarise([r for r in res if r["job_id"].startswith("clean")])
        frames = next(r for r in res if r["job_id"] == "frames")
        self.base, self.clean = base, clean
        self.emit({"type": "baseline", "metrics": base, "clean": clean, "frames": frames["frames"],
                   "series": frames["series"]})
        brief = city_brief(self.sc, frames, clean, base)

        if os.environ.get("ANTHROPIC_API_KEY"):
            final = self.llm_loop(brief)
        else:
            final = self.scripted_loop()
        self.finish(final)

    def finish(self, final):
        plan = _clean_plan(final["plan"], self.n)
        key = json.dumps(plan, sort_keys=True)
        row = self.history.get(key)
        if row is None:
            row = self.evaluate([plan], "Verifying the final plan")[0]
        rep = self.replay(plan)
        self.emit({"type": "final", "plan": plan, "label": plan_label(plan), "cost": plan_cost(plan),
                   "headline": final["headline"], "explanation": final["explanation"], "metrics": row,
                   "baseline": self.base, "clean": self.clean, "frames": rep["frames"], "series": rep["series"],
                   "worlds": self.total_worlds, "containers": len(self.containers), "rounds": self.round})

    def show_best(self, rows):
        best = rows[0]
        rep = self.replay(best["plan"])
        self.emit({"type": "candidate", "plan": best["plan"], "label": best["label"], "metrics": best,
                   "frames": rep["frames"], "series": rep["series"]})

    def tool_result(self, rows):
        lines = [f"Baseline with incident: {self.base['mean_delay']} s. No-incident city: {self.clean['mean_delay']} s.",
                 "plan | cost | mean delay s | worst seed s | trips/min at end | jammed %"]
        for r in rows:
            lines.append(f"{r['label']} | {r['cost']:g} | {r['mean_delay']} | {r['worst_delay']} | {r['throughput_end']} | {r['jammed_end'] * 100:.0f}")
        return "\n".join(lines)

    def llm_loop(self, brief):
        import anthropic

        client = anthropic.Anthropic()
        model = os.environ.get("ANTHROPIC_MODEL", "claude-sonnet-4-5")
        self.emit({"type": "planner", "kind": "llm", "model": model})
        messages = [{"role": "user", "content": f"Operator request: {self.question}\n\n{brief}"}]
        best_rows = []
        for _ in range(MAX_ROUNDS + 2):
            force_finish = self.round >= MAX_ROUNDS
            resp = client.messages.create(
                model=model, max_tokens=4000, system=SYSTEM, tools=TOOLS, messages=messages,
                tool_choice={"type": "tool", "name": "finish"} if force_finish else {"type": "auto"})
            messages.append({"role": "assistant", "content": resp.content})
            results = []
            for block in resp.content:
                if block.type == "text" and block.text.strip():
                    self.emit({"type": "thought", "text": block.text.strip()})
                elif block.type == "tool_use":
                    if block.name == "finish":
                        return block.input
                    plans = expand_plans(block.input, self.n)
                    if not plans:
                        results.append({"type": "tool_result", "tool_use_id": block.id, "is_error": True,
                                        "content": "No valid plans. Provide sweeps or plans."})
                        continue
                    rows = self.evaluate(plans, block.input.get("hypothesis", ""))
                    best_rows = sorted(best_rows + rows, key=lambda r: r["mean_delay"])[:5]
                    self.show_best(best_rows)
                    results.append({"type": "tool_result", "tool_use_id": block.id, "content": self.tool_result(rows)})
            if not results:
                messages.append({"role": "user", "content": "Use run_parallel_worlds to test plans, or call finish."})
            else:
                messages.append({"role": "user", "content": results})
        best = best_rows[0]
        return {"plan": best["plan"], "headline": best["label"], "explanation": "Round budget exhausted; returning the best tested plan."}

    def scripted_loop(self):
        """Fallback used only when no LLM key is configured: a fixed coarse-to-fine search."""
        self.emit({"type": "planner", "kind": "scripted", "model": None})
        ir, ic = self.sc["incident"]["node"]
        near = [[r, c] for r in range(self.n) for c in range(self.n) if abs(r - ir) + abs(c - ic) <= 2]
        self.emit({"type": "thought", "text": "No LLM key configured, so this run uses a scripted coarse-to-fine search instead of the agent."})
        rows = self.evaluate(expand_plans({"sweeps": [
            {"type": "green_shift", "nodes": near, "deltas": [-16, -8, 8, 16]},
            {"type": "offset", "nodes": near, "deltas": [-15, 15]}]}, self.n),
            "Sweep signal splits and offsets within two blocks of the incident")
        self.show_best(rows)
        top = rows[0]["plan"][0]
        deltas = sorted({int(top["delta"] * f) for f in (0.25, 0.4, 0.5, 0.6, 0.75, 0.9, 1.25, 1.5)} - {0})
        rows2 = self.evaluate(expand_plans({"sweeps": [{"type": top["type"], "nodes": [top["node"]], "deltas": deltas}]}, self.n),
                              "Find the smallest change at the best intersection that still works")
        allrows = sorted(rows + rows2, key=lambda r: r["mean_delay"])
        target = self.clean["mean_delay"] + 0.15 * (self.base["mean_delay"] - self.clean["mean_delay"])
        ok = [r for r in allrows if r["mean_delay"] <= target] or allrows[:1]
        best = min(ok, key=lambda r: r["cost"])
        return {"plan": best["plan"], "headline": best["label"],
                "explanation": "Cheapest tested plan that recovers at least 85% of the delay caused by the incident."}
