"""Çözüm dışa aktarılmadan önce çizelgeyi kaynak verilerden yeniden hesaplar."""

from bisect import bisect_right

from .domain import Problem


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _integer(value, field):
    _require(type(value) is int, f"{field} tam sayı olmalıdır.")
    return value


def _stress_between(start, end, bands, breakpoints):
    """Bekleme aralığının her hava dilimiyle kesişimini dakika cinsinden al."""
    total = 0
    for index in range(bisect_right(breakpoints, start) - 1, len(bands)):
        left, rate = bands[index]
        if left >= end:
            break
        right = bands[index + 1][0] if index + 1 < len(bands) else end
        total += max(0, min(end, right) - max(start, left)) * rate
    return total


def verify(problem: Problem, result: dict) -> None:
    """Geçerli bir uygulanabilir çözümde döner, ilk tutarsızlıkta ValueError verir."""
    try:
        _check_schedule(problem, result)
    except (KeyError, TypeError, AttributeError, IndexError) as exc:
        raise ValueError(f"Çözüm kaydı eksik veya biçimi hatalı ({exc}).") from exc


def _check_schedule(problem, result):
    _require(result["status"] in ("OPTIMAL", "FEASIBLE"), "Denetlenecek uygulanabilir çözüm yok.")
    farms = {farm.id: farm for farm in problem.farms}
    lines = {line.id: line for line in problem.lines}
    starts = result["starts"]
    routes = result["routes"]
    settings = problem.settings
    _require(set(starts) == set(farms), "Yükleme başlangıçları kümeslerle eşleşmiyor.")
    _require(len(routes) <= settings.teams, "Mevcut ekip sayısı aşıldı.")
    visits = [farm_id for route in routes for farm_id in route]
    _require(len(visits) == len(farms) and set(visits) == set(farms), "Her kümes bir kez ziyaret edilmelidir.")
    for farm in problem.farms:
        start = _integer(starts[farm.id], f"{farm.id} başlangıcı")
        finish = start + farm.count * farm.load
        _require(farm.earliest <= start and finish <= farm.latest, f"{farm.id} yükleme penceresi ihlal edildi.")
    for route in routes:
        _require(bool(route), "Boş ekip rotası bulundu.")
        for origin, destination in zip(route, route[1:]):
            farm = farms[origin]
            available = starts[origin] + farm.count * farm.load + problem.transitions[origin, destination]
            _require(starts[destination] >= available, f"{origin} → {destination} ekip geçişi ihlal edildi.")

    records = result["trips"]
    _require(set(records) == {trip.id for trip in problem.trips}, "Sefer kayıtları girdilerle eşleşmiyor.")
    slots = {line.id: [] for line in problem.lines}
    quantities = dict.fromkeys(lines, 0)
    makespan = 0
    horizon = max(
        max(farm.latest + farm.travel for farm in problem.farms),
        max(line.opening for line in problem.lines),
    )
    objective = 0
    breakpoints = [minute for minute, _ in problem.stress]
    for trip in problem.trips:
        record = records[trip.id]
        farm = farms[trip.farm]
        for field in ("arrival", "start", "end", "wait", "stress", "excess"):
            _integer(record[field], f"{trip.id} {field}")
        line_id = record["line"]
        _require(line_id in lines and problem.allowed.get((farm.id, line_id)) == 1, f"{trip.id} hat ataması uygunsuz.")
        line = lines[line_id]
        arrival = starts[farm.id] + trip.rank * farm.load + farm.travel
        start = record["start"]
        duration = (60 * trip.quantity + line.rate - 1) // line.rate
        end = start + duration
        _require(record["arrival"] == arrival and start >= arrival, f"{trip.id} varış zamanı ihlal edildi.")
        _require(start >= line.opening and record["end"] == end, f"{trip.id} kesim zamanları geçersiz.")
        wait = start - arrival
        stress = _stress_between(arrival, start, problem.stress, breakpoints)
        excess = max(0, wait - settings.wait_limit)
        _require((record["wait"], record["stress"], record["excess"]) == (wait, stress, excess),
                 f"{trip.id} bekleme, stres veya eşik aşımı hatalı.")
        slots[line_id].append((start, end))
        quantities[line_id] += trip.quantity
        makespan = max(makespan, end)
        objective += trip.weight * (settings.lambda1 * stress + settings.lambda2 * excess)
        horizon += max(
            (60 * trip.quantity + candidate.rate - 1) // candidate.rate
            for candidate in problem.lines if problem.allowed.get((farm.id, candidate.id))
        )

    _require(makespan <= horizon, "Sonlu zaman ufku aşıldı.")
    for line_id, intervals in slots.items():
        intervals.sort()
        for previous, following in zip(intervals, intervals[1:]):
            _require(previous[1] <= following[0], f"{line_id} üzerinde kesim aralıkları çakışıyor.")
    overtime = max(0, makespan - settings.shift_end)
    quota_excess = {line.id: max(0, quantities[line.id] - line.quota) for line in problem.lines}
    if settings.quota_mode == "hard":
        _require(not any(quota_excess.values()), "Katı hat kotası aşıldı.")
    if settings.quota_mode == "soft":
        objective += settings.lambda4 * sum(quota_excess.values())
    objective += settings.lambda3 * overtime + settings.epsilon * makespan
    totals = result["totals"]
    _require(_integer(totals["makespan"], "Bitiş") == makespan, "Toplam bitiş zamanı hatalı.")
    _require(_integer(totals["overtime"], "Fazla mesai") == overtime, "Fazla mesai hatalı.")
    for value in totals["quota_excess"].values():
        _integer(value, "Kota aşımı")
    _require(totals["quota_excess"] == quota_excess, "Hat kota aşımı hatalı.")
    _require(_integer(result["objective"], "Amaç değeri") == objective, "Amaç değeri yeniden hesaplamayla uyuşmuyor.")
