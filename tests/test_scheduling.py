"""Çizelgenin, amaç fonksiyonunun ve veri kontrollerinin regresyon testleri."""

import copy
import unittest
from dataclasses import replace
from itertools import product

from intake_optimizer.domain import Farm, Line, Problem, Settings, Trip, validate
from intake_optimizer.solver import solve
from intake_optimizer.verify import verify


def small_problem():
    settings = Settings(1, 6, 1, "soft", 2, 5, 7, 4, 1, 10, 1)
    farms = (Farm("A", 1, 1, 0, 0, 3), Farm("B", 1, 1, 0, 1, 4))
    trips = (Trip("T1", "A", 1, 3, 2), Trip("T2", "B", 1, 2, 1))
    lines = (Line("X", 60, 4, 3), Line("Y", 120, 5, 1))
    return Problem(
        farms,
        trips,
        lines,
        {("A", "X"): 1, ("A", "Y"): 0, ("B", "X"): 1, ("B", "Y"): 1},
        {("A", "B"): 0, ("B", "A"): 2},
        ((0, 2), (3, 7), (5, 3)),
        settings,
    )


def enumerate_small_objective(problem):
    """Bu sabit iki seferli örneğin tüm saha, hat ve başlangıç kararlarını say."""
    best = None
    for farm_a, farm_b, line_b in product(range(3), range(1, 4), problem.lines):
        if not (farm_a + 1 <= farm_b or farm_b + 3 <= farm_a):
            continue
        arrival_a, arrival_b = farm_a + 1, farm_b + 1
        duration_b = 2 if line_b.id == "X" else 1
        for start_a, start_b in product(
            range(max(4, arrival_a), 8),
            range(max(line_b.opening, arrival_b), 11 - duration_b),
        ):
            end_a, end_b = start_a + 3, start_b + duration_b
            if line_b.id == "X" and start_a < end_b and start_b < end_a:
                continue
            final = max(end_a, end_b)
            rates = [2, 2, 2, 7, 7, 3, 3, 3, 3, 3]
            weighted_stress = 2 * sum(rates[arrival_a:start_a]) + sum(rates[arrival_b:start_b])
            weighted_excess = 2 * max(0, start_a - arrival_a - 1) + max(0, start_b - arrival_b - 1)
            quota_excess = 2 if line_b.id == "X" else 1
            value = (
                2 * weighted_stress
                + 5 * weighted_excess
                + 7 * max(0, final - 6)
                + 4 * quota_excess
                + final
            )
            best = value if best is None else min(best, value)
    return best


class SchedulingTests(unittest.TestCase):
    def test_exact_optimum_against_enumeration(self):
        problem = small_problem()
        result = solve(problem)
        self.assertEqual(result["status"], "OPTIMAL")
        self.assertEqual(result["objective"], enumerate_small_objective(problem))
        verify(problem, result)

    def test_only_immediate_team_transition_is_enforced(self):
        sample = small_problem()
        farms = tuple(Farm(name, 1, 1, 0, 2 * idx, 2 * idx + 1) for idx, name in enumerate("ABC"))
        trips = tuple(Trip(name, name, 1, 1, 1) for name in "ABC")
        transitions = {(i, j): 99 for i in "ABC" for j in "ABC" if i != j}
        transitions.update({("A", "B"): 1, ("B", "C"): 1})
        problem = replace(
            sample,
            farms=farms,
            trips=trips,
            lines=(Line("X", 60, 0, 3),),
            allowed={(name, "X"): 1 for name in "ABC"},
            transitions=transitions,
        )
        result = solve(problem)
        verify(problem, result)
        self.assertEqual(result["routes"], [["A", "B", "C"]])

    def test_zero_weights_leave_all_reported_metrics_exact(self):
        sample = small_problem()
        settings = replace(
            sample.settings,
            quota_mode="off",
            lambda1=0,
            lambda2=0,
            lambda3=0,
            lambda4=50,
            epsilon=0,
        )
        problem = replace(
            sample,
            farms=(Farm("A", 2, 1, 0, 0, 2),),
            trips=(Trip("T1", "A", 1, 1, 1), Trip("T2", "A", 2, 1, 1)),
            lines=(Line("X", 60, 6, 0),),
            allowed={("A", "X"): 1},
            transitions={},
            settings=settings,
        )
        result = solve(problem)
        verify(problem, result)
        self.assertEqual(result["objective"], 0)
        self.assertEqual(result["totals"]["quota_excess"], {"X": 2})
        self.assertEqual(sorted(row["arrival"] for row in result["trips"].values()), [1, 2])
        invalid = copy.deepcopy(result)
        for trip in problem.trips:
            arrival = trip.rank
            invalid["trips"][trip.id].update(
                start=6,
                end=7,
                wait=6 - arrival,
                excess=5 - arrival,
                stress=sum([2, 2, 2, 7, 7, 3][arrival:6]),
            )
        with self.assertRaisesRegex(ValueError, "çakışıyor"):
            verify(problem, invalid)

    def test_hard_quota_and_total_capacity_precheck(self):
        sample = small_problem()
        problem = replace(
            sample,
            lines=(Line("X", 60, 0, 3), Line("Y", 120, 0, 2)),
            settings=replace(sample.settings, quota_mode="hard"),
        )
        result = solve(problem)
        verify(problem, result)
        self.assertEqual(result["trips"]["T2"]["line"], "Y")
        with self.assertRaises(ValueError):
            validate(replace(problem, lines=(problem.lines[0], replace(problem.lines[1], quota=1))))

    def test_valid_data_can_still_have_infeasible_team_windows(self):
        sample = small_problem()
        problem = replace(
            sample, farms=tuple(replace(farm, earliest=0, latest=1) for farm in sample.farms)
        )
        result = solve(problem)
        self.assertEqual(result["status"], "INFEASIBLE")
        self.assertIsNone(result["objective"])

    def test_input_checks(self):
        sample = small_problem()
        cases = [
            replace(sample, trips=(replace(sample.trips[0], rank=2), sample.trips[1])),
            replace(sample, allowed={key: 0 for key in sample.allowed}),
            replace(sample, transitions={("A", "B"): 0}),
            replace(sample, farms=(replace(sample.farms[0], latest=0), sample.farms[1])),
            replace(sample, stress=((0, 1), (2, 0))),
        ]
        for problem in cases:
            with self.subTest(case=problem), self.assertRaises(ValueError):
                validate(problem)

    def test_corrupt_solution_is_rejected(self):
        problem = small_problem()
        result = solve(problem)
        for field in ("arrival", "stress", "end"):
            broken = copy.deepcopy(result)
            broken["trips"]["T1"][field] += 1
            with self.subTest(field=field), self.assertRaises(ValueError):
                verify(problem, broken)
        broken = copy.deepcopy(result)
        broken["routes"][0].append("A")
        with self.assertRaises(ValueError):
            verify(problem, broken)
        broken = copy.deepcopy(result)
        broken["objective"] -= 1
        with self.assertRaises(ValueError):
            verify(problem, broken)


if __name__ == "__main__":
    unittest.main()
