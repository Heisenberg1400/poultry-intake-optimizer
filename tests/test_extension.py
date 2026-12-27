"""İsteğe bağlı bir park kapasitesi kısıtının modelle bütünleşmesini sınar."""

import unittest
from dataclasses import replace

from intake_optimizer.domain import Farm, Line, Problem, Settings, Trip
from intake_optimizer.solver import ConstraintContext, solve


def zero_parking(model, context: ConstraintContext):
    waits = []
    for trip in context.problem.trips:
        wait = model.new_int_var(0, context.horizon, f"park_suresi_{trip.id}")
        interval = model.new_interval_var(
            context.arrivals[trip.id], wait, context.entries[trip.id], f"park_{trip.id}"
        )
        waits.append(interval)
    model.add_cumulative(waits, [1] * len(waits), 0)


class ExtensionTests(unittest.TestCase):
    def test_zero_parking_capacity_with_and_without_forced_wait(self):
        problem = Problem(
            (Farm("F", 1, 1, 0, 0, 1),),
            (Trip("T", "F", 1, 1, 1),),
            (Line("L", 60, 2, 1),),
            {("F", "L"): 1},
            {},
            ((0, 1),),
            Settings(1, 20, 10, "off", 1, 0, 0, 0, 1, 5, 1),
        )
        self.assertEqual(solve(problem)["trips"]["T"]["wait"], 1)
        self.assertEqual(solve(problem, extra_constraints=[zero_parking])["status"], "INFEASIBLE")

        early_open = replace(problem, lines=(Line("L", 60, 1, 1),))
        result = solve(early_open, extra_constraints=[zero_parking])
        self.assertEqual(result["status"], "OPTIMAL")
        self.assertEqual(result["trips"]["T"]["wait"], 0)
