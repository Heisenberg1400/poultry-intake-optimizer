"""Tests for the FastAPI REST service and Gantt chart visualizer."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from intake_optimizer.excel import read_problem
from intake_optimizer.solver import solve
from intake_optimizer.visualize import save_gantt_chart


EXAMPLE = Path(__file__).resolve().parents[1] / "samples" / "sample_input.xlsx"


class VisualizationTests(unittest.TestCase):
    def test_gantt_chart_generation(self):
        problem = read_problem(EXAMPLE)
        result = solve(problem)
        with TemporaryDirectory() as folder:
            chart_path = Path(folder) / "schedule.png"
            saved = save_gantt_chart(problem, result, chart_path)
            self.assertTrue(saved.is_file())
            self.assertGreater(saved.stat().st_size, 5_000)


class ApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            from fastapi.testclient import TestClient
            from intake_optimizer.api import app
        except ImportError as exc:
            raise unittest.SkipTest(f"FastAPI/TestClient not installed: {exc}") from exc
        cls.client = TestClient(app)

    def test_health_endpoint(self):
        resp = self.client.get("/health")
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(body["status"], "ok")
        self.assertIn("version", body)

    def test_optimize_json_endpoint(self):
        payload = {
            "farms": [
                {"id": "A", "count": 1, "load": 1, "travel": 0, "earliest": 0, "latest": 3},
                {"id": "B", "count": 1, "load": 1, "travel": 0, "earliest": 1, "latest": 4},
            ],
            "trips": [
                {"id": "T1", "farm": "A", "rank": 1, "quantity": 3, "weight": 2},
                {"id": "T2", "farm": "B", "rank": 1, "quantity": 2, "weight": 1},
            ],
            "lines": [
                {"id": "X", "rate": 60, "opening": 4, "quota": 3},
                {"id": "Y", "rate": 120, "opening": 5, "quota": 1},
            ],
            "allowed": [
                {"farm": "A", "line": "X", "allowed": 1},
                {"farm": "A", "line": "Y", "allowed": 0},
                {"farm": "B", "line": "X", "allowed": 1},
                {"farm": "B", "line": "Y", "allowed": 1},
            ],
            "transitions": [
                {"origin": "A", "destination": "B", "minutes": 0},
                {"origin": "B", "destination": "A", "minutes": 2},
            ],
            "stress": [
                {"start_minute": 0, "factor": 2},
                {"start_minute": 3, "factor": 7},
                {"start_minute": 5, "factor": 3},
            ],
            "settings": {
                "teams": 1,
                "shift_end": 6,
                "wait_limit": 1,
                "quota_mode": "soft",
                "lambda1": 2,
                "lambda2": 5,
                "lambda3": 7,
                "lambda4": 4,
                "epsilon": 1,
                "time_limit": 10,
                "workers": 1,
            },
        }
        resp = self.client.post("/api/v1/optimize", json=payload)
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(body["status"], "OPTIMAL")
        self.assertEqual(body["totals"]["makespan"], 7)

    def test_optimize_excel_endpoint_json_and_xlsx(self):
        excel_bytes = EXAMPLE.read_bytes()
        resp_json = self.client.post(
            "/api/v1/optimize/excel?output_format=json",
            files={
                "file": (
                    "sample_input.xlsx",
                    excel_bytes,
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
            },
        )
        self.assertEqual(resp_json.status_code, 200)
        self.assertEqual(resp_json.json()["status"], "OPTIMAL")

        resp_xlsx = self.client.post(
            "/api/v1/optimize/excel?output_format=excel",
            files={
                "file": (
                    "sample_input.xlsx",
                    excel_bytes,
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
            },
        )
        self.assertEqual(resp_xlsx.status_code, 200)
        self.assertIn("spreadsheetml", resp_xlsx.headers["content-type"])
        self.assertGreater(len(resp_xlsx.content), 2_000)
