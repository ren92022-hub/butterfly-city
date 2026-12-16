"""Deterministic mesoscopic traffic simulation of a signalised grid city.

Pure Python, no dependencies, so the same code runs locally and in a Modal container.
"""
from __future__ import annotations

import random
from collections import deque

DIRS = {"N": (-1, 0), "S": (1, 0), "E": (0, 1), "W": (0, -1)}

DEFAULT_SCENARIO = {
    "n": 12,
    "city_seed": 7,
    "fleet": 5000,
    "duration": 3000,
    "edge_len_cells": 24,
    "free_flow_time": 14,
    "headway": 2.0,
    "arterials": [2, 5, 9],
    "mean_dwell": 620,
    "downtown": [5, 5],
    "downtown_pull": 0.45,
    "incident": {"node": [5, 5], "dir": "E", "start": 240, "end": 3000, "capacity_factor": 0.25},
    "frame_every": 10,
}


def build_network(sc):
    n = sc["n"]
    rng = random.Random(sc["city_seed"])
    art = set(sc["arterials"])
    edges = []
    edge_index = {}
    for r in range(n):
        for c in range(n):
            for d, (dr, dc) in DIRS.items():
                r2, c2 = r + dr, c + dc
                if not (0 <= r2 < n and 0 <= c2 < n):
                    continue
                on_art = (d in "EW" and r in art) or (d in "NS" and c in art)
                lanes = 2 if on_art else 1
                edge_index[(r * n + c, r2 * n + c2)] = len(edges)
                edges.append({"u": r * n + c, "v": r2 * n + c2, "dir": d, "lanes": lanes,
                              "cap": lanes * sc["edge_len_cells"]})
    signals = []
    for r in range(n):
        for c in range(n):
            cycle = rng.choice([60, 70, 80, 90])
            share = 0.5
            if c in art and r not in art:
                share = 0.62
            elif r in art and c not in art:
                share = 0.38
            share += rng.uniform(-0.04, 0.04)
            signals.append({"cycle": cycle, "g_ns": int(round(cycle * share)),
                            "offset": rng.randrange(cycle)})
    return edges, edge_index, signals


def apply_plan(signals, plan, n):
    """Apply a list of atomic interventions to a copy of the signal table."""
    sig = [dict(s) for s in signals]
    for a in plan or []:
        node = a["node"]
        idx = node[0] * n + node[1] if isinstance(node, (list, tuple)) else int(node)
        s = sig[idx]
        kind = a["type"]
        delta = int(a["delta"])
        if kind == "green_shift":
            s["g_ns"] = max(8, min(s["cycle"] - 8, s["g_ns"] + delta))
        elif kind == "offset":
            s["offset"] = (s["offset"] + delta) % s["cycle"]
        elif kind == "cycle":
            share = s["g_ns"] / s["cycle"]
            s["cycle"] = max(30, min(150, s["cycle"] + delta))
            s["g_ns"] = max(8, min(s["cycle"] - 8, int(round(s["cycle"] * share))))
        else:
            raise ValueError(f"unknown intervention type {kind}")
    return sig


def plan_cost(plan):
    """Disruption cost: seconds of signal timing changed (offset changes are half price)."""
    cost = 0.0
    for a in plan or []:
        w = 0.5 if a["type"] == "offset" else 1.0
        cost += w * abs(int(a["delta"]))
    return cost


def _route(rng, n, src, dst):
    r, c = divmod(src, n)
    r2, c2 = divmod(dst, n)
    moves = []
    vert = [(1 if r2 > r else -1, 0)] * abs(r2 - r)
    horiz = [(0, 1 if c2 > c else -1)] * abs(c2 - c)
    style = rng.random()
    if style < 0.4:
        moves = vert + horiz
    elif style < 0.8:
        moves = horiz + vert
    else:
        moves = vert + horiz
        rng.shuffle(moves)
    path = [src]
    for dr, dc in moves:
        r += dr
        c += dc
        path.append(r * n + c)
    return path


def simulate(scenario=None, plan=None, seed=0, return_frames=False, with_incident=True):
    sc = dict(DEFAULT_SCENARIO)
    sc.update(scenario or {})
    n = sc["n"]
    T = sc["duration"]
    fft = sc["free_flow_time"]
    edges, edge_index, base_signals = build_network(sc)
    signals = apply_plan(base_signals, plan, n)
    E = len(edges)
    rng = random.Random(1000 + seed)

    nodes = n * n
    dr0, dc0 = sc["downtown"]
    weights = []
    for i in range(nodes):
        r, c = divmod(i, n)
        dist = abs(r - dr0) + abs(c - dc0)
        weights.append(1.0 + sc["downtown_pull"] * max(0, 8 - dist))
    node_ids = list(range(nodes))

    incoming = [[] for _ in range(nodes)]
    for i, e in enumerate(edges):
        incoming[e["v"]].append(i)

    headway = [sc["headway"] / e["lanes"] for e in edges]
    inc = sc.get("incident") if with_incident else None
    inc_edge = -1
    if inc:
        ir, ic = inc["node"]
        dr, dc = DIRS[inc["dir"]]
        inc_edge = edge_index[((ir - dr) * n + (ic - dc), ir * n + ic)]

    queues = [deque() for _ in range(E)]
    next_release = [0.0] * E
    caps = [e["cap"] for e in edges]

    fleet = sc["fleet"]
    car_pos = [rng.randrange(nodes) for _ in range(fleet)]
    car_path = [None] * fleet
    car_step = [0] * fleet
    car_start = [0] * fleet
    car_ff = [0] * fleet
    # departure schedule: bucket by second
    departures = {}
    for cid in range(fleet):
        t0 = int(rng.expovariate(1.0 / sc["mean_dwell"]))
        departures.setdefault(t0, []).append(cid)
    waiting = [deque() for _ in range(nodes)]

    completed = 0
    total_trip_time = 0
    total_delay = 0.0
    crossings = [0] * E
    full_time = [0] * E
    first_full = [-1] * E
    frames = []
    series = []
    fe = sc["frame_every"]

    def new_trip(cid, t):
        src = car_pos[cid]
        dst = src
        while dst == src:
            dst = rng.choices(node_ids, weights)[0]
        p = _route(rng, n, src, dst)
        car_path[cid] = [edge_index[(p[i], p[i + 1])] for i in range(len(p) - 1)]
        car_step[cid] = 0
        car_start[cid] = t
        car_ff[cid] = fft * len(car_path[cid])
        waiting[src].append(cid)

    for t in range(T):
        for cid in departures.pop(t, ()):
            new_trip(cid, t)

        # signalised discharge
        for v in range(nodes):
            s = signals[v]
            ns_green = ((t - s["offset"]) % s["cycle"]) < s["g_ns"]
            for ei in incoming[v]:
                q = queues[ei]
                if not q:
                    continue
                d = edges[ei]["dir"]
                if (d in "NS") != ns_green:
                    continue
                hw = headway[ei]
                if ei == inc_edge and inc["start"] <= t < inc["end"]:
                    hw = hw / inc["capacity_factor"]
                while q and next_release[ei] <= t:
                    ready, cid = q[0]
                    if ready > t:
                        break
                    path = car_path[cid]
                    k = car_step[cid] + 1
                    if k >= len(path):
                        q.popleft()
                        crossings[ei] += 1
                        completed += 1
                        tt = t - car_start[cid]
                        total_trip_time += tt
                        total_delay += tt - car_ff[cid]
                        car_pos[cid] = v
                        car_path[cid] = None
                        dw = t + 1 + int(rng.expovariate(1.0 / sc["mean_dwell"]))
                        if dw < T:
                            departures.setdefault(dw, []).append(cid)
                    else:
                        ne = path[k]
                        if len(queues[ne]) >= caps[ne]:
                            break
                        q.popleft()
                        crossings[ei] += 1
                        car_step[cid] = k
                        queues[ne].append((t + fft, cid))
                    next_release[ei] = max(next_release[ei], t - 1) + hw

        # cars entering the network from kerbside
        for v in range(nodes):
            w = waiting[v]
            if not w:
                continue
            cid = w[0]
            e0 = car_path[cid][0]
            if len(queues[e0]) < caps[e0]:
                w.popleft()
                queues[e0].append((t + fft, cid))

        for ei in range(E):
            if len(queues[ei]) >= caps[ei]:
                full_time[ei] += 1
                if first_full[ei] < 0:
                    first_full[ei] = t

        if t % fe == 0:
            occ = [len(q) for q in queues]
            jammed = sum(1 for i in range(E) if occ[i] >= 0.9 * caps[i])
            series.append({"t": t, "on_road": sum(occ), "jammed": jammed,
                           "waiting": sum(len(w) for w in waiting), "completed": completed})
            if return_frames:
                frames.append(occ)

    # delay accrued by unfinished trips
    unfinished = 0
    for cid in range(fleet):
        if car_path[cid] is not None:
            unfinished += 1
            total_delay += max(0, (T - car_start[cid]) - car_ff[cid] * (car_step[cid] + 1) / len(car_path[cid]))

    trips = completed + unfinished
    last = series[-1]
    tail = series[-max(1, 300 // fe):]
    tail_rate = (tail[-1]["completed"] - tail[0]["completed"]) / max(1, tail[-1]["t"] - tail[0]["t"]) * 60
    result = {
        "seed": seed,
        "completed_trips": completed,
        "unfinished_trips": unfinished,
        "mean_trip_time": round(total_trip_time / completed, 1) if completed else None,
        "mean_delay": round(total_delay / max(1, trips), 1),
        "total_delay_veh_hours": round(total_delay / 3600, 1),
        "jammed_edges_end": last["jammed"],
        "jammed_edges_peak": max(s["jammed"] for s in series),
        "jammed_fraction_end": round(last["jammed"] / E, 3),
        "throughput_last5min_per_min": round(tail_rate, 1),
        "series": series,
    }
    if return_frames:
        result["frames"] = frames
        result["edge_stats"] = [{"crossings": crossings[i], "full_time": full_time[i],
                                 "first_full": first_full[i]} for i in range(E)]
    return result


def describe_network(scenario=None):
    sc = dict(DEFAULT_SCENARIO)
    sc.update(scenario or {})
    edges, _, signals = build_network(sc)
    return {"n": sc["n"], "edges": edges, "signals": signals, "scenario": sc}
