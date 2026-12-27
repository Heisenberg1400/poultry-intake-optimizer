"""Canlı kabul çizelgeleme için tam sayı dakikalı OR-Tools CP-SAT motoru."""

from bisect import bisect_right
from dataclasses import dataclass
from os import cpu_count

from ortools.sat.python import cp_model

from .domain import Problem, duration, horizon, validate


@dataclass(frozen=True)
class ConstraintContext:
    """Kaynak eklentilerinin mevcut modele kısıt eklerken kullanabileceği alanlar."""

    problem: Problem
    farm_starts: dict[str, cp_model.IntVar]
    arrivals: dict[str, cp_model.LinearExpr]
    entries: dict[str, cp_model.IntVar]
    ends: dict[str, cp_model.IntVar]
    assignments: dict[str, dict[str, cp_model.IntVar]]
    horizon: int


class _StressProfile:
    """Kümülatif stresin yalnızca eğiminin değiştiği noktalarını saklar."""

    def __init__(self, stress, limit):
        self.starts = []
        self.rates = []
        self.prefix = []
        for minute, rate in stress:
            if minute >= limit:
                break
            if self.rates and rate == self.rates[-1]:
                continue
            self.prefix.append(self.value(minute) if self.starts else 0)
            self.starts.append(minute)
            self.rates.append(rate)

    def value(self, minute):
        segment = bisect_right(self.starts, minute) - 1
        return self.prefix[segment] + (minute - self.starts[segment]) * self.rates[segment]

    def expression(self, model, time, low, high, name):
        if low == high:
            return self.value(low)
        first = bisect_right(self.starts, low) - 1
        # Her parçanın sağ ucundaki kümülatif değer komşu parçayla aynıdır.
        last = bisect_right(self.starts, high - 1) - 1

        def linear(segment):
            return self.prefix[segment] + self.rates[segment] * (time - self.starts[segment])

        if first == last:
            return linear(first)
        target = model.new_int_var(self.value(low), self.value(high), name)
        choices = []
        for segment in range(first, last + 1):
            selected = model.new_bool_var(f"{name}_dilim{segment}")
            if segment > first:
                model.add(time >= self.starts[segment]).only_enforce_if(selected)
            if segment < last:
                model.add(time < self.starts[segment + 1]).only_enforce_if(selected)
            model.add(target == linear(segment)).only_enforce_if(selected)
            choices.append(selected)
        model.add_exactly_one(choices)
        return target


def _field_routes(model, problem):
    farms = problem.farms
    starts = {
        farm.id: model.new_int_var(farm.earliest, farm.latest - farm.count * farm.load, f"S_{farm.id}")
        for farm in farms
    }
    arcs = {}
    for node, farm in enumerate(farms, start=1):
        arcs[0, node] = model.new_bool_var(f"depo_{node}")
        arcs[node, 0] = model.new_bool_var(f"{node}_depo")
        for nxt, dest in enumerate(farms, start=1):
            if nxt == node:
                continue
            lag = farm.count * farm.load + problem.transitions[farm.id, dest.id]
            if farm.earliest + lag > dest.latest - dest.count * dest.load:
                continue
            arc = model.new_bool_var(f"yay_{node}_{nxt}")
            arcs[node, nxt] = arc
            model.add(starts[dest.id] >= starts[farm.id] + lag).only_enforce_if(arc)
    model.add_multiple_circuit([(i, j, var) for (i, j), var in arcs.items()])
    model.add(sum(arcs[0, j] for j in range(1, len(farms) + 1)) <= problem.settings.teams)
    return starts, arcs


def _read_routes(solver, farms, arcs):
    first_nodes = []
    following = {}
    for (i, j), arc in arcs.items():
        if solver.value(arc):
            if i == 0:
                first_nodes.append(j)
            else:
                following[i] = j
    routes = []
    for node in first_nodes:
        route = []
        while node:
            route.append(farms[node - 1].id)
            node = following[node]
        routes.append(route)
    return routes


def solve(problem: Problem, *, extra_constraints=()) -> dict:
    """Her eklentiyi (model, ConstraintContext) ile çağırıp çizelgeyi çözer."""
    validate(problem)
    limit = horizon(problem)
    settings = problem.settings
    stress = _StressProfile(problem.stress, limit)
    model = cp_model.CpModel()
    starts, arcs = _field_routes(model, problem)
    farms = {farm.id: farm for farm in problem.farms}
    intervals = {line.id: [] for line in problem.lines}
    line_loads = {line.id: [] for line in problem.lines}
    arrivals = {}
    entries = {}
    ends = {}
    line_choices = {}
    costs = []

    for trip in problem.trips:
        farm = farms[trip.farm]
        offset = trip.rank * farm.load + farm.travel
        arrival = starts[farm.id] + offset
        arrival_low = farm.earliest + offset
        arrival_high = farm.latest - farm.count * farm.load + offset
        lines = [line for line in problem.lines if problem.allowed[farm.id, line.id]]
        spans = {line.id: duration(trip.quantity, line.rate) for line in lines}
        min_span = min(spans.values())
        entry_low = max(arrival_low, min(line.opening for line in lines))
        entry_high = limit - min_span
        entry = model.new_int_var(entry_low, entry_high, f"E_{trip.id}")
        end = model.new_int_var(entry_low + min_span, limit, f"B_{trip.id}")
        model.add(entry >= arrival)
        assignments = {}
        for line in lines:
            chosen = model.new_bool_var(f"Y_{trip.id}_{line.id}")
            assignments[line.id] = chosen
            model.add(entry >= line.opening).only_enforce_if(chosen)
            intervals[line.id].append(model.new_optional_interval_var(
                entry, spans[line.id], end, chosen, f"kesim_{trip.id}_{line.id}"
            ))
            line_loads[line.id].append((trip.quantity, chosen))
        model.add_exactly_one(assignments.values())
        arrivals[trip.id] = arrival
        entries[trip.id] = entry
        ends[trip.id] = end
        line_choices[trip.id] = assignments

        if settings.lambda1 or settings.lambda2:
            wait = model.new_int_var(0, entry_high - arrival_low, f"W_{trip.id}")
            model.add(wait == entry - arrival)
        if settings.lambda1:
            if len(stress.rates) == 1:
                risk = stress.rates[0] * wait
            else:
                at_arrival = stress.expression(model, arrival, arrival_low, arrival_high, f"thetaV_{trip.id}")
                at_entry = stress.expression(model, entry, entry_low, entry_high, f"thetaE_{trip.id}")
                risk = model.new_int_var(0, stress.value(entry_high) - stress.value(arrival_low), f"risk_{trip.id}")
                model.add(risk == at_entry - at_arrival)
            costs.append(settings.lambda1 * trip.weight * risk)
        if settings.lambda2 and entry_high - arrival_low > settings.wait_limit:
            excess = model.new_int_var(0, entry_high - arrival_low - settings.wait_limit, f"O_{trip.id}")
            model.add_max_equality(excess, [0, wait - settings.wait_limit])
            costs.append(settings.lambda2 * trip.weight * excess)

    for line in problem.lines:
        model.add_no_overlap(intervals[line.id])
        loads = line_loads[line.id]
        upper = sum(quantity for quantity, _ in loads)
        if upper <= line.quota:
            continue
        total = sum(quantity * selected for quantity, selected in loads)
        if settings.quota_mode == 'hard':
            model.add(total <= line.quota)
        elif settings.quota_mode == 'soft' and settings.lambda4:
            over = model.new_int_var(0, upper - line.quota, f"Phi_{line.id}")
            model.add_max_equality(over, [0, total - line.quota])
            costs.append(settings.lambda4 * over)

    makespan = model.new_int_var(0, limit, 'C_max')
    model.add_max_equality(makespan, ends.values())
    if settings.epsilon:
        costs.append(settings.epsilon * makespan)
    if settings.lambda3 and limit > settings.shift_end:
        overtime = model.new_int_var(0, limit - settings.shift_end, 'Omega')
        model.add_max_equality(overtime, [0, makespan - settings.shift_end])
        costs.append(settings.lambda3 * overtime)
    model.minimize(sum(costs))

    if extra_constraints:
        context = ConstraintContext(problem, starts, arrivals, entries, ends, line_choices, limit)
        for add_constraints in extra_constraints:
            add_constraints(model, context)

    diagnostic = model.validate()
    if diagnostic:
        raise ValueError(f"CP-SAT modelini kuramadı: {diagnostic}")
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = settings.time_limit
    solver.parameters.num_search_workers = min(settings.workers, cpu_count() or 1)
    code = solver.solve(model)
    status = solver.status_name(code)
    result = dict(status=status, seconds=solver.wall_time, best_bound=None, objective=None,
                  routes=[], starts={}, trips={}, totals={})
    if code not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return result

    result['best_bound'] = solver.best_objective_bound
    result['routes'] = _read_routes(solver, problem.farms, arcs)
    result['starts'] = {key: solver.value(value) for key, value in starts.items()}
    loads = {line.id: 0 for line in problem.lines}
    objective = 0
    for trip in problem.trips:
        line_id = next(key for key, var in line_choices[trip.id].items() if solver.value(var))
        a = solver.value(arrivals[trip.id])
        e = solver.value(entries[trip.id])
        b = solver.value(ends[trip.id])
        wait = e - a
        risk = stress.value(e) - stress.value(a)
        excess = max(0, wait - settings.wait_limit)
        loads[line_id] += trip.quantity
        result['trips'][trip.id] = dict(line=line_id, arrival=a, start=e, end=b,
                                        wait=wait, stress=risk, excess=excess)
        objective += trip.weight * (settings.lambda1 * risk + settings.lambda2 * excess)
    completion = max(trip['end'] for trip in result['trips'].values())
    overtime = max(0, completion - settings.shift_end)
    quota_excess = {line.id: max(0, loads[line.id] - line.quota) for line in problem.lines}
    objective += settings.lambda3 * overtime + settings.epsilon * completion
    if settings.quota_mode == 'soft':
        objective += settings.lambda4 * sum(quota_excess.values())
    result['totals'] = dict(makespan=completion, overtime=overtime, quota_excess=quota_excess)
    result['objective'] = objective
    return result
