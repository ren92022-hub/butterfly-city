import json
import unittest
from contextlib import contextmanager
from unittest.mock import patch

from fastapi.testclient import TestClient

from butterfly.executor import ModalExecutor, simulate_world
from butterfly.server import active, api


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

    def test_stream_maps_modal_results_back_to_the_trial(self):
        # A local test double reverses each batch, as unordered .map can do.
        batches = []

        class Worker:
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
                "question": "F6 东西向绿灯延长 7 秒", "executor": "modal", "planner": "adaptive",
            })
        self.assertEqual(response.status_code, 200)
        payloads = [json.loads(line[6:]) for line in response.iter_lines() if line.startswith("data: {")]
        final = payloads[-2]
        self.assertEqual(batches, [6, 3, 6, 1])
        self.assertEqual(final["type"], "final")
        self.assertEqual(final["worlds"], 15)
        self.assertEqual(final["plan"], [{"node": [5, 5], "delta": -7, "type": "green_shift"}])
        self.assertLess(final["metrics"]["mean_delay"], final["baseline"]["mean_delay"])
        self.assertIn("event: end", response.text)
