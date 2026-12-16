import csv
import gzip
import json
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from butterfly.agent import Run, expand_plans, summarise
from butterfly.city import DEFAULT_SCENARIO, apply_plan, build_network, plan_cost, simulate
from butterfly.executor import ModalExecutor, simulate_world
from butterfly.search import Request, probes, recommend


def green(seconds):
    return [{"type": "green_shift", "node": [5, 5], "delta": -seconds}]


class TrafficTests(unittest.TestCase):
    def test_identical_until_incident_and_real_divergence(self):
        scenario = {"fleet": 1800, "mean_dwell": 200, "duration": 600}
        base = simulate(scenario, seed=10, return_frames=True)
        alt = simulate(scenario, green(7), seed=10, return_frames=True)
        before = DEFAULT_SCENARIO["incident"]["start"] // DEFAULT_SCENARIO["frame_every"]
        for key in ("frames", "flows", "series"):
            self.assertEqual(base[key][:before], alt[key][:before])
        self.assertNotEqual(base["frames"][before:], alt["frames"][before:])

    def test_only_one_signal_changes_without_changing_cycle(self):
        _, _, before = build_network(DEFAULT_SCENARIO)
        after = apply_plan(before, green(7), 12)
        self.assertEqual([i for i in range(len(before)) if before[i] != after[i]], [65])
        self.assertEqual(before[65]["cycle"], after[65]["cycle"])
        self.assertEqual(before[65]["g_ns"] - after[65]["g_ns"], 7)

    def test_queue_conservation_and_terminal_frame(self):
        scene = {"duration": 557, "frame_every": 17, "mean_dwell": 100, "fleet": 650}
        result = simulate(scene, return_frames=True)
        edges, _, _ = build_network(DEFAULT_SCENARIO)
        for frame, sample in zip(result["frames"], result["series"]):
            self.assertEqual(sum(frame), sample["on_road"])
            self.assertLessEqual(sample["on_road"] + sample["waiting"], scene["fleet"])
            self.assertTrue(all(0 <= count <= edge["cap"] for count, edge in zip(frame, edges)))
        self.assertEqual(result["unfinished_trips"], sample["on_road"] + sample["waiting"])
        self.assertEqual(result["completed_trips"], sample["completed"])
        self.assertEqual(result["flows"][-1], [x["crossings"] for x in result["edge_stats"]])

    def test_sampling_frequency_does_not_change_tail_rate(self):
        rates = {simulate({"duration": 592, "fleet": 500, "frame_every": fe})["throughput_last5min_per_min"]
                 for fe in (1, 10, 38, 64)}
        self.assertEqual(len(rates), 1)

    def test_local_modal_function_matches_reference(self):
        # Exercises the decorated entrypoint without creating a cloud run.
        job = {"job_id": "trial:0", "seed": 0, "plan": green(7)}
        worker = simulate_world.local(job)
        local = simulate(plan=green(7), return_frames=True)
        self.assertEqual(worker["mean_delay"], local["mean_delay"])
        self.assertEqual(worker["completed_trips"], local["completed_trips"])
        self.assertNotIn("frames", worker)


class PlannerTests(unittest.TestCase):
    def test_english_and_chinese_exact_trials(self):
        edges, _, signals = build_network(DEFAULT_SCENARIO)
        for text in ("What if we give east-west traffic 7s more green at F6?",
                     "Keep the cycle fixed, try 7s more east-west green at F6.",
                     "Keep the cycle fixed at 70 seconds. Give F6 east-west 7s more green.",
                     "周期保持 70 秒不变，F6 东西向绿灯延长 7 秒。",
                     "测试 F6 路口东西向绿灯延长 7 秒。", "试试[5,5]延长东西向绿灯7秒"):
            with self.subTest(text=text):
                request = Request.parse(text, 12)
                options = probes(request, DEFAULT_SCENARIO, edges, [])
                self.assertEqual(expand_plans(options, 12, request, signals, {}), [green(7)])

    def test_limits_are_distinct_from_exact_trials(self):
        self.assertEqual(Request.parse("under 5s", 12).limit, 4)
        self.assertEqual(Request.parse("at most 5 seconds", 12).limit, 5)
        self.assertFalse(Request.parse("F6 东西向最多延长7秒", 12).exact)
        for invalid in ("Change Z6", "A0", "F100", "7.5 seconds", "0s", "32s", "under 1s"):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                Request.parse(invalid, 12)

    def test_fixed_cycle_never_becomes_a_cycle_change(self):
        _, _, signals = build_network(DEFAULT_SCENARIO)
        choices = [[{"type": kind, "node": [5, 5], "delta": 3}]
                   for kind in ("green_shift", "offset", "cycle")]
        for question, allowed in [
            ("Keep the cycle fixed at F6", choices[:2]),
            ("F6 周期不变，最多调整 7 秒绿灯", choices[:1]),
            ("Adjust green at F6 without changing the cycle", choices[:1]),
        ]:
            request = Request.parse(question, 12)
            self.assertEqual(expand_plans({"plans": choices}, 12, request, signals, {}), allowed)
        self.assertEqual([plan_cost(p) for p in choices], [3, 1.5, 3])

    def test_negative_duration_shortens_the_named_direction(self):
        for question in ("Reduce the east-west green at F6 by 7s", "F6 东西向绿灯 -7 秒",
                         "F6 东西向绿灯减少七秒", "F6 东西向绿灯少七秒"):
            self.assertEqual(Request.parse(question, 12), Request(7, (5, 5), "green_shift", 1, exact=True))

    def test_spoken_durations_and_offset_direction(self):
        for question, kind, delta in [
            ("Give F6 seven more seconds of east-west green", "green_shift", -7),
            ("F6 东西向绿灯延长七秒能减少拥堵吗？", "green_shift", -7),
            ("保持70秒周期不变，F6东西向绿灯延长十二秒", "green_shift", -12),
            ("Try a 7-second reduction in east-west green at F6", "green_shift", 7),
            ("Increase the offset by 3 seconds at F6", "offset", 3),
            ("Advance the phase at F6 by four seconds", "offset", -4),
            ("F6 的相位提前 3 秒", "offset", -3),
            ("F6 相位推迟两秒", "offset", 2),
            ("Delay the offset at F6 by 3s", "offset", 3),
            ("F6 路口提前三秒", "offset", -3),
            ("Give east-west traffic at F6 seven seconds less green", "green_shift", 7),
            ("Shorten the cycle at F6 by three seconds", "cycle", -3),
        ]:
            with self.subTest(question=question):
                request = Request.parse(question, 12)
                self.assertTrue(request.exact)
                self.assertEqual(request.trial_action(), {"type": kind, "node": [5, 5], "delta": delta})
        self.assertEqual(Request.parse("At most twelve seconds", 12).limit, 12)
        self.assertTrue(Request.parse("No cycle changes, green only at F6", 12).fixed_cycle)

    def test_model_cannot_expand_duplicates_multiple_signals_or_overspend(self):
        _, _, signals = build_network(DEFAULT_SCENARIO)
        args = {"plans": [green(2), green(2), green(3) + green(1), green(12), [{"node": [-1, 0]}]],
                "sweeps": [{"type": "green_shift", "nodes": [[5, 5], [5, 6]], "deltas": [-1, -2, -3]}]}
        req = Request.parse("At most 3s at F6", 12)
        plans = expand_plans(args, 12, req, signals, {json.dumps(green(1), sort_keys=True)})
        self.assertEqual(plans, [green(2), green(3)])

    def test_ranking_distinguishes_cost_speed_and_failure(self):
        base = {"mean_delay": 100, "delays": [100] * 3}
        clean = {"mean_delay": 20}
        rows = [{"mean_delay": m, "cost": c, "delays": [m] * 3} for m, c in [(28, 10), (32, 6), (44, 3)]]
        self.assertEqual(recommend(Request(), rows, base, clean), (rows[1], "cheapest"))
        self.assertEqual(recommend(Request(fastest=True), rows, base, clean), (rows[0], "fastest"))
        self.assertEqual(recommend(Request(), rows[2:], base, clean)[1], "partial")
        self.assertEqual(recommend(Request(), [dict(rows[1], mean_delay=124)], base, clean)[0]["plan"], [])

    def test_reordered_jobs_stay_paired_by_seed(self):
        def shuffled(jobs, order_outputs):
            self.assertFalse(order_outputs)
            return reversed(jobs)

        executor = ModalExecutor(SimpleNamespace(map=shuffled))
        jobs = [{"seed": s, "mean_delay": d, "throughput_last5min_per_min": 1,
                 "jammed_fraction_end": 0, "completed_trips": 10} for s, d in enumerate([4, 8, 3])]
        self.assertEqual(summarise(list(executor.run(jobs)))["delays"], [4, 8, 3])

    def test_model_must_run_a_tool_before_finishing(self):
        def answer(name, payload):
            block = SimpleNamespace(type="tool_use", id=name, name=name, input=payload)
            return SimpleNamespace(content=[block])

        def execute(jobs):
            for job in reversed(jobs):
                result = simulate(job["scenario"], job["plan"], job["seed"], job.get("frames", False),
                                  job.get("with_incident", True))
                yield {**result, "job_id": job["job_id"], "container": "test"}

        replies = [
            answer("finish", {"plan": green(12)}),
            answer("run_parallel_worlds", {"plans": [green(4), green(8)], "hypothesis": "Two green splits"}),
            answer("run_parallel_worlds", {"plans": [green(5)], "hypothesis": "Try a smaller split"}),
            answer("finish", {"plan": green(30), "explanation": "Untested recommendation"}),
        ]
        events = []
        with patch("butterfly.agent.anthropic.Anthropic") as client:
            client.return_value.messages.create.side_effect = replies
            Run(SimpleNamespace(run=execute, name="local"), events.append, "Find the cheapest change",
                scenario={"duration": 320, "fleet": 150}, use_llm=True).go()
        final = events[-1]
        self.assertEqual(final["plans"], 3)
        self.assertEqual(final["rounds"], 2)
        self.assertIn(final["plan"], [[], green(4), green(8), green(5)])
        self.assertNotIn("Untested", final["explanation"])
        first = next(ev for ev in events if ev["type"] == "round_done")
        feedback = client.return_value.messages.create.call_args.kwargs["messages"]
        table = next(msg["content"][0]["content"] for msg in feedback if msg["role"] == "user"
                     and isinstance(msg["content"], list) and not msg["content"][0].get("is_error"))
        self.assertIn(str(first["rows"][0]["delays"]), table)
        self.assertIn("target", table.lower())


class ReplayTests(unittest.TestCase):
    def test_published_trace_joins_every_modal_return_to_its_plan_and_seed(self):
        root = Path(__file__).resolve().parents[1]
        with gzip.open(root / "web" / "replay.json.gz") as f:
            events = json.load(f)
        city, result = events[0], events[-1]
        self.assertEqual(city["executor"], "modal")
        benchmark = city["benchmark"]
        self.assertEqual(city["dashboard"], "https://modal.com/id/" + benchmark["app_id"])
        self.assertEqual(benchmark["function_calls"], result["worlds"] + result["render_calls"])
        self.assertEqual(benchmark["local"]["worlds"], result["worlds"])
        self.assertEqual(benchmark["local"]["commit"], benchmark["commit"])
        batches = [e for e in events if e["type"] == "round_start"]
        rows = [{r["label"]: r for r in e["rows"]} for e in events if e["type"] == "round_done"]
        jobs = [e for e in events if e["type"] == "world"]
        self.assertEqual([b["worlds"] for b in batches], [240, 84])
        self.assertEqual(len({(j["round"], j["job_id"]) for j in jobs}), 324)
        self.assertEqual(len({j["worker"] for j in jobs}), result["containers"])
        with (root / "docs" / "modal-returns.csv").open() as f:
            public = list(csv.DictReader(f))
        with (root / "docs" / "modal-containers.csv").open() as f:
            containers = list(csv.DictReader(f))
        self.assertEqual(len(containers), benchmark["container_records"])
        self.assertEqual(sum(int(c["inputs"]) for c in containers), benchmark["function_calls"])
        aliases = {c["worker_alias"] for c in containers if int(c["inputs"])}
        self.assertEqual(aliases, {r["worker_alias"] for r in public})
        for idx, (job, receipt) in enumerate(zip(jobs, public, strict=True)):
            rnd = job["round"] - 1
            plan, seed = map(int, job["job_id"].split(":"))
            row = rows[rnd][batches[rnd]["labels"][plan]]
            self.assertEqual(job["worlds"], 7 + idx)
            self.assertEqual(row["plan"], [batches[rnd]["actions"][plan]])
            self.assertEqual(row["delays"][seed], job["delay"])
            self.assertEqual(receipt["worker_alias"], f"C{job['worker']:02d}")
            self.assertEqual((int(receipt["round"]), receipt["job_id"], float(receipt["delay_s"])),
                             (job["round"], job["job_id"], job["delay"]))

    def test_recording_matches_fresh_simulations_and_trial_count(self):
        path = Path(__file__).resolve().parents[1] / "web" / "replay.json.gz"
        with gzip.open(path) as f:
            events = json.load(f)
        baseline = next(e for e in events if e["type"] == "baseline")
        final = events[-1]
        for record, plan in ((baseline, []), (final, final["plan"])):
            fresh = simulate(plan=plan, return_frames=True)
            self.assertEqual(record["metrics"]["delays"][0], fresh["mean_delay"])
            self.assertEqual(record["series"], fresh["series"])
            self.assertEqual(record["frames"], fresh["frames"])
            self.assertEqual(record["flows"], fresh["flows"])
        plans = [row for ev in events if ev["type"] == "round_done" for row in ev["rows"]]
        self.assertEqual(final["worlds"], 6 + len(plans) * 3 + 6)
        self.assertIn(final["metrics"], plans)
        with gzip.open(path.with_name("trial.json.gz")) as f:
            trial = json.load(f)[-1]
        self.assertEqual(trial["baseline"], baseline["metrics"])
        self.assertEqual(trial["plan"], green(7))
        self.assertIn(trial["metrics"], plans)


if __name__ == "__main__":
    unittest.main()
