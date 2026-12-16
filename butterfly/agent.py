"""The agent: proposes interventions, fans them out as parallel worlds, reads the results, refines."""
from __future__ import annotations

import json
import os
import time

import anthropic

from butterfly.city import DEFAULT_SCENARIO, build_network, plan_cost
from butterfly.search import ACTION_TYPES, RECOVERY, Request, describe, probes, recommend, recovery_target, refine, spillback

SEEDS = [0, 1, 2]
HOLDOUT = [3, 4, 5]
MAX_PLANS_PER_ROUND = 140
MAX_ROUNDS = 5

SYSTEM = """You are a traffic engineer agent in charge of a simulated city that is sliding into gridlock.
You cannot remove the incident. You can only retime traffic signals. Find the SMALLEST change that saves the city.

Coordinates are [row, col], row 0 is the north edge, col 0 the west edge. A1 is [0,0], B1 is [0,1].
Each signal has a cycle (s), g_ns (seconds of green for north-south traffic, the rest is east-west green) and an offset.
Atomic actions:
- green_shift: delta seconds moved to north-south green (negative = more east-west green). Cost = |delta|.
- offset: shift the cycle start by delta seconds. Cost = 0.5 * |delta|.
- cycle: lengthen (+) or shorten (-) the cycle by delta seconds, keeping the split. Cost = |delta|.
A plan is exactly ONE action at ONE signal. The shortest possible green is 8s.

You have no simulator in your head. Every claim must come from run_parallel_worlds, which executes each plan as
separate full-city simulations (one per demand seed) on the selected executor. Use it generously: test
80 to 140 plans per round, using `sweeps` to cover many intersections and deltas compactly.
Work in rounds: (1) broad sweep around the incident and upstream of it, (2) narrow in on what worked and probe
smaller deltas to find the cheapest change that still works, (3) check alternatives if useful.
The traffic system is chaotic, so prefer plans whose worst seed is also good, and distrust isolated lucky results.
Before each tool call, report a short public summary of the measurement and next experiment.
When you are confident, call finish with a tested plan. Unless asked otherwise aim to remove 85% of
incident-induced delay at the lowest cost, without making any demand seed worse than baseline."""

TOOLS = [
    {
        "name": "run_parallel_worlds",
        "description": "Simulate many intervention plans in parallel. Each plan runs once per demand seed. "
                       "Returns paired delays, recovery target, cost, throughput and congestion, sorted by delay.",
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
                    "description": "Explicit plans, each a list containing one atomic action.",
                    "items": {
                        "type": "array",
                        "minItems": 1,
                        "maxItems": 1,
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
    if not isinstance(raw, list) or len(raw) != 1 or not isinstance(raw[0], dict):
        return []
    a = raw[0]
    node = a.get("node")
    if not isinstance(node, (list, tuple)) or len(node) != 2 or not all(type(i) is int and 0 <= i < n for i in node):
        return []
    if a.get("type") not in ACTION_TYPES or type(a.get("delta")) is not int or not a["delta"]:
        return []
    return [{"type": a["type"], "node": list(node), "delta": a["delta"]}]


def expand_plans(args, n, request, signals, history):
    plans, seen = [], set(history)

    def add(p):
        p = _clean_plan(p, n)
        if not p:
            return
        r, c = p[0]["node"]
        if not request.accepts(p[0], signals[r * n + c]):
            return
        key = json.dumps(p, sort_keys=True)
        if key not in seen and len(plans) < MAX_PLANS_PER_ROUND:
            seen.add(key)
            plans.append(p)

    for p in args.get("plans") or []:
        add(p)
    for sw in args.get("sweeps") or []:
        if not isinstance(sw, dict) or not all(isinstance(sw.get(k), list) for k in ("nodes", "deltas")):
            continue
        for node in sw["nodes"]:
            for d in sw["deltas"]:
                if len(plans) == MAX_PLANS_PER_ROUND:
                    return plans
                add([{"type": sw.get("type"), "node": node, "delta": d}])
    return plans


def summarise(results):
    delays = [r["mean_delay"] for r in sorted(results, key=lambda x: x["seed"])]
    return {
        "delays": delays,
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
        f"Incident: from t={inc['start']} s to t={inc['end']} s the approach into {inc['node']} travelling {inc['dir']} "
        f"keeps only {int(inc['capacity_factor'] * 100)}% of its discharge capacity. The schedule is fixed.",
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
    def __init__(self, executor, emit, question, scenario=None, use_llm=False, request=None):
        self.ex = executor
        self.emit = emit
        self.question = question
        self.sc = dict(DEFAULT_SCENARIO)
        self.sc.update(scenario or {})
        self.n = self.sc["n"]
        self.request = request or Request.parse(question, self.n)
        self.use_llm = use_llm and not self.request.exact
        self.round = 0
        self.total_worlds = 0
        self.containers = {}
        self.render_calls = 0
        self.batch_seconds = self.render_seconds = 0.0
        self.history = {}
        self.preview = None

    # ---- execution -------------------------------------------------------
    def _run_jobs(self, jobs, phase):
        out = []
        start = time.monotonic()
        for res in self.ex.run(jobs):
            self.total_worlds += 1
            worker = self.containers.setdefault(res["container"], len(self.containers) + 1)
            out.append(res)
            # Keep return order for the trace. Ranking below still pairs by seed.
            self.emit({"type": "world", "phase": phase, "round": self.round if phase == "search" else None,
                       "job_id": res["job_id"], "delay": res["mean_delay"], "worker": worker,
                       "sim_seconds": res.get("sim_seconds"), "elapsed": round(time.monotonic() - self.started, 3),
                       "containers": len(self.containers), "worlds": self.total_worlds})
        self.batch_seconds += time.monotonic() - start
        return out

    def replay(self, plan, with_incident=True):
        if self.preview and plan == self.preview["plan"]:
            return self.preview
        job = {"scenario": self.sc, "plan": plan, "seed": 0, "frames": True, "job_id": "replay",
               "with_incident": with_incident}
        # Rendering the same world again is not an additional experiment.
        start = time.monotonic()
        self.preview, = self.ex.run([job])
        self.render_seconds += time.monotonic() - start
        self.render_calls += 1
        self.preview["plan"] = plan
        return self.preview

    def expand(self, args):
        return expand_plans(args, self.n, self.request, self.signals, self.history)

    def evaluate(self, plans, hypothesis):
        self.round += 1
        rid = self.round
        jobs = [{"scenario": self.sc, "plan": p, "seed": s, "job_id": f"{i}:{s}"}
                for i, p in enumerate(plans) for s in SEEDS]
        self.emit({"type": "round_start", "round": rid, "hypothesis": hypothesis, "plans": len(plans),
                   "worlds": len(jobs), "executor": self.ex.name,
                   "labels": [plan_label(p) for p in plans], "actions": [p[0] for p in plans], "seeds": len(SEEDS)})
        t0 = time.monotonic()
        results = self._run_jobs(jobs, "search")
        by_plan = {}
        for r in results:
            by_plan.setdefault(int(r["job_id"].split(":")[0]), []).append(r)
        rows = []
        for i, p in enumerate(plans):
            s = summarise(by_plan[i])
            row = {"plan": p, "label": plan_label(p), "cost": plan_cost(p), **s}
            rows.append(row)
            self.history[json.dumps(p, sort_keys=True)] = row
        rows.sort(key=lambda r: (r["mean_delay"], r["cost"]))
        self.emit({"type": "round_done", "round": rid, "seconds": round(time.monotonic() - t0, 1),
                   "top": rows[:8], "rows": rows, "containers": len(self.containers), "worlds": self.total_worlds})
        return rows

    # ---- main loop -------------------------------------------------------
    def go(self):
        self.started = time.monotonic()
        edges, _, signals = build_network(self.sc)
        self.signals = signals
        self.emit({"type": "city", "n": self.n, "edges": edges, "signals": signals, "scenario": self.sc,
                   "executor": self.ex.name, "question": self.question, "request": vars(self.request),
                   "search_seeds": SEEDS, "holdout_seeds": HOLDOUT, "recovery": RECOVERY,
                   "dashboard": getattr(self.ex, "dashboard", None)})
        jobs = [{"scenario": self.sc, "plan": [], "seed": s, "frames": s == 0, "job_id": f"base:{s}"} for s in SEEDS]
        jobs += [{"scenario": self.sc, "plan": [], "seed": s, "job_id": f"clean:{s}", "with_incident": False} for s in SEEDS]
        self.emit({"type": "status", "phase": "reference", "jobs": len(jobs),
                   "text": "Simulating the city with and without the incident"})
        res = self._run_jobs(jobs, "reference")
        base = summarise([r for r in res if r["job_id"].startswith("base")])
        clean = summarise([r for r in res if r["job_id"].startswith("clean")])
        frames = next(r for r in res if r["job_id"] == "base:0")
        chain = spillback(self.sc, edges, frames["edge_stats"])
        self.base, self.clean = base, clean
        self.emit({"type": "baseline", "metrics": base, "clean": clean, "frames": frames["frames"],
                   "flows": frames["flows"], "series": frames["series"], "chain": chain,
                   "target": recovery_target(base, clean),
                   "worlds": self.total_worlds, "containers": len(self.containers)})

        if self.use_llm:
            brief = city_brief(self.sc, frames, clean, base)
            brief += f"\nConstraints (inclusive cap, zero-based node): {vars(self.request)}"
            final = self.llm_loop(brief)
        else:
            final = self.adaptive_loop(edges, chain)
        self.finish(final)

    def finish(self, final):
        if not self.history:
            raise ValueError("No feasible single-signal change. Try a smaller change or another junction.")
        row, reason = recommend(self.request, self.history.values(), self.base, self.clean)
        plan = row["plan"]
        # Keep the model's rationale only if it describes the measured winner.
        explanation = final.get("explanation") if final and plan == final.get("plan") else None
        if not explanation:
            explanation = {
                "trial": "This is the requested test, not an optimised recommendation.",
                "unchanged": "None of the tested changes improved mean delay.",
                "fastest": "This gave the lowest mean delay in the search.",
                "partial": "No change met the recovery target. This was the best measured improvement.",
                "cheapest": f"Lowest tested cost to remove at least {RECOVERY:.0%} of incident delay without worsening any search seed.",
            }[reason]
        # Lock the selection before any holdout result is visible.
        decision = {"plan": plan, "label": plan_label(plan), "cost": plan_cost(plan), "metrics": row,
                    "headline": describe(plan), "explanation": explanation, "reason": reason}
        self.emit({"type": "decision", **decision})
        holdout = None
        if plan:
            jobs = [{"scenario": self.sc, "plan": p, "seed": s, "job_id": f"{tag}:{s}"}
                    for tag, p in (("base", []), ("alt", plan)) for s in HOLDOUT]
            self.emit({"type": "status", "phase": "validation", "jobs": len(jobs),
                       "text": "Checking the decision on three unseen demand patterns"})
            trials = self._run_jobs(jobs, "validation")
            holdout = {tag: summarise([r for r in trials if r["job_id"].startswith(tag)])
                       for tag in ("base", "alt")}
        rep = self.replay(plan)
        self.emit({"type": "final", **decision, "render_calls": self.render_calls,
                   "baseline": self.base, "clean": self.clean, "frames": rep["frames"], "flows": rep["flows"],
                   "series": rep["series"], "holdout": holdout, "plans": len(self.history),
                   "batch_seconds": round(self.batch_seconds, 3), "render_seconds": round(self.render_seconds, 3),
                   "seconds": round(time.monotonic() - self.started, 1),
                   "worlds": self.total_worlds, "containers": len(self.containers), "rounds": self.round})

    def show_best(self, rows):
        best = rows[0]
        rep = self.replay(best["plan"])
        self.emit({"type": "candidate", "plan": best["plan"], "label": best["label"], "metrics": best,
                   "frames": rep["frames"], "flows": rep["flows"], "series": rep["series"]})

    def tool_result(self, rows):
        lines = [f"Baseline with incident: {self.base['mean_delay']} s. No-incident city: {self.clean['mean_delay']} s.",
                 f"Recovery target: mean <= {recovery_target(self.base, self.clean):.2f}s and no seed worse "
                 f"than its paired baseline {self.base['delays']}.",
                 "plan | cost | mean delay s | seed delays s | worst seed s | trips/min at end | jammed %"]
        for r in rows:
            lines.append(f"{r['label']} | {r['cost']:g} | {r['mean_delay']} | {r['delays']} | "
                         f"{r['worst_delay']} | {r['throughput_end']} | {r['jammed_end'] * 100:.1f}")
        return "\n".join(lines)

    def llm_loop(self, brief):
        client = anthropic.Anthropic(timeout=60, max_retries=1)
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
                    if block.name == "finish" and self.history:
                        return block.input
                    plans = self.expand(block.input) if block.name == "run_parallel_worlds" and self.round < MAX_ROUNDS else []
                    if not plans:
                        results.append({"type": "tool_result", "tool_use_id": block.id, "is_error": True,
                                        "content": "Run new feasible single-action plans before finishing. Respect the constraints."})
                        continue
                    rows = self.evaluate(plans, block.input.get("hypothesis", ""))
                    best_rows = sorted(best_rows + rows, key=lambda r: r["mean_delay"])[:5]
                    self.show_best(best_rows)
                    results.append({"type": "tool_result", "tool_use_id": block.id, "content": self.tool_result(rows)})
            if not results:
                messages.append({"role": "user", "content": "Use run_parallel_worlds to test plans, or call finish."})
            else:
                messages.append({"role": "user", "content": results})
        return None

    def adaptive_loop(self, edges, chain):
        self.emit({"type": "planner", "kind": "trial" if self.request.exact else "adaptive", "model": None})
        plans = self.expand(probes(self.request, self.sc, edges, chain))
        if not plans:
            return
        rows = self.evaluate(plans, "Test the requested change" if self.request.exact else
                             "Compare single-signal changes along the measured queue")
        finer = self.expand(refine(self.request, rows))
        if finer:
            self.show_best(rows)
            best = rows[0]
            question = ("Can finer adjustments reduce the delay further?" if self.request.fastest else
                        "Can a smaller adjustment keep most of that gain?")
            self.emit({"type": "thought", "text": f"{describe(best['plan'])}: {best['mean_delay']}s average delay. {question}"})
            self.evaluate(finer, "Retest the two leading approaches in one-second steps")
