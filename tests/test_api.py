import json
import unittest
from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from butterfly.city import DEFAULT_SCENARIO, simulate
from butterfly.executor import ModalExecutor, simulate_world
from butterfly.server import Experiment, active, api


class ServerTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(api)

    def test_opening_the_demo_runs_no_jobs(self):
        with patch("butterfly.server.get_executor") as compute:
            for path in ("/", "/api/config", "/replay.json.gz", "/trial.json.gz"):
                self.assertEqual(self.client.get(path).status_code, 200)
            compute.assert_not_called()

    def test_bad_input_and_missing_credentials_never_launch_work(self):
        with (patch("butterfly.server.get_executor") as compute,
              patch("butterfly.server.modal_configured", return_value=False)):
            for q in ["", "  ", "try 50s", "at Q9", "x" * 501]:
                self.assertEqual(self.client.post("/api/run", json={"question": q}).status_code, 422)
            response = self.client.post("/api/run", json={"question": "Find a fix", "executor": "modal"})
            self.assertEqual(response.status_code, 409)
            compute.assert_not_called()

    def test_impossible_trials_are_rejected_before_modal_starts(self):
        with (patch("butterfly.server.get_executor", side_effect=AssertionError) as compute,
              patch("butterfly.server.modal_configured", return_value=True)):
            for q in ("F6 east-west green +30 seconds", "F6 南北向绿灯延长 26 秒",
                      "Try F6 east-west +7s and B3 +2s", "F6 and [1, 2] offset +4s"):
                with self.subTest(question=q):
                    response = self.client.post("/api/run", json={"question": q, "executor": "modal"})
                    self.assertEqual(response.status_code, 422)
            compute.assert_not_called()

    def test_concurrent_run_cannot_start_a_second_executor(self):
        with active, patch("butterfly.server.get_executor") as compute:
            response = self.client.post("/api/run", json={"question": "Find the cheapest change", "executor": "local"})
            self.assertEqual(response.status_code, 409)
            compute.assert_not_called()

    def test_ambiguous_changes_and_missing_approaches_start_no_jobs(self):
        with patch("butterfly.server.get_executor", side_effect=AssertionError) as compute:
            for payload in [
                {"question": "Try 7s or 12s east-west at F6"},
                {"question": "F6 offset +4s and green -2s"},
                {"question": "At F6 extend both east-west and north-south by 7 seconds"},
                {"question": "Lengthen the cycle at F6 by 2 minutes"},
                {"question": "F6 +7s"},
                {"question": "F6 offset 3 seconds"},
                {"question": "F6: try +7 east-west green"},
                {"question": "F6: change east-west green by 7 or 12s"},
                {"question": "Give F6 seven or twelve seconds of east-west green"},
                {"question": "Increase F6 east-west green by .5 seconds"},
                {"question": "F6 east-west green by half a second"},
                {"question": "F6 绿灯延长 7"},
                {"question": "F6 东西向绿灯延长一百二十秒"},
                {"question": "F6 东西向绿灯延长七或十二秒"},
                {"question": "F6 绿灯延长七秒或十二秒"},
                {"question": "Find a fix", "incident_node": [5, 0]},
                {"question": "Find a fix", "incident_node": [12, 5]},
                {"question": "Find a fix", "clear_after_minutes": 60},
            ]:
                with self.subTest(payload=payload):
                    self.assertEqual(self.client.post("/api/run", json=payload).status_code, 422)
            compute.assert_not_called()

    def test_stream_maps_modal_results_back_to_the_trial(self):
        # A local test double reverses each batch, as unordered .map can do.
        batches = []

        class Worker:
            get_current_stats = SimpleNamespace(aio=AsyncMock(
                return_value=SimpleNamespace(num_total_runners=5, num_running_inputs=3)))

            @staticmethod
            def map(jobs, order_outputs):
                batches.append(len(jobs))
                return (simulate_world.local(job) for job in reversed(jobs))

        @contextmanager
        def executor(mode):
            self.assertEqual(mode, "modal")
            yield ModalExecutor(Worker())

        with (patch("butterfly.server.get_executor", executor),
              patch("butterfly.server.modal_configured", return_value=True)):
            response = self.client.post("/api/run", json={
                "question": "F6 东西向绿灯延长 7 秒", "executor": "modal", "planner": "claude",
            })
        self.assertEqual(response.status_code, 200)
        payloads = [json.loads(line[6:]) for line in response.iter_lines() if line.startswith("data: {")]
        final = payloads[-2]
        self.assertEqual(batches, [6, 3, 6, 1])
        self.assertEqual(final["type"], "final")
        self.assertEqual(final["worlds"], 15)
        self.assertEqual(final["plan"], [{"node": [5, 5], "delta": -7, "type": "green_shift"}])
        self.assertLess(final["metrics"]["mean_delay"], final["baseline"]["mean_delay"])
        self.assertEqual(final["render_calls"], 1)
        self.assertEqual(final["worlds"] + final["render_calls"], sum(batches))
        self.assertGreaterEqual(final["total_seconds"], final["startup_seconds"] + final["batch_seconds"])
        self.assertGreater(final["batch_seconds"], 0)
        self.assertGreater(final["render_seconds"], 0)
        capacity = next(e for e in payloads if e.get("type") == "capacity")
        self.assertEqual((capacity["runners"], capacity["running"]), (5, 3))
        self.assertEqual(final["containers"], 1)  # All test jobs ran in this process.
        jobs = [e for e in payloads if e.get("type") == "world"]
        self.assertEqual([e["worlds"] for e in jobs], list(range(1, 16)))
        self.assertEqual([e["phase"] for e in jobs], ["reference"] * 6 + ["search"] * 3 + ["validation"] * 6)
        self.assertEqual([e["job_id"] for e in jobs[6:9]], ["0:2", "0:1", "0:0"])
        decision = next(e for e in payloads if e.get("type") == "decision")
        self.assertEqual(decision["plan"], final["plan"])
        self.assertLess(payloads.index(decision), payloads.index(jobs[9]))
        self.assertIn("event: end", response.text)

    def test_an_incident_can_clear_without_resetting_queues_or_changing_the_default(self):
        sc = Experiment(question="Search", incident_node=(5, 6), clear_after_minutes=10).scenario()
        early = simulate(sc, return_frames=True)
        permanent = simulate({**sc, "incident": {**sc["incident"], "end": sc["duration"]}}, return_frames=True)
        cleared = sc["incident"]["end"] // sc["frame_every"]
        self.assertEqual(early["frames"][:cleared], permanent["frames"][:cleared])
        self.assertNotEqual(early["flows"][-1], permanent["flows"][-1])
        self.assertEqual(DEFAULT_SCENARIO["incident"]["node"], [5, 5])
