"""Canlı kabul çizelgeleme veri sözleşmesi ve çözücüden bağımsız ön kontroller."""

from collections import Counter, defaultdict
from dataclasses import dataclass


@dataclass(frozen=True)
class Farm:
    id: str
    count: int
    load: int
    travel: int
    earliest: int
    latest: int


@dataclass(frozen=True)
class Trip:
    id: str
    farm: str
    rank: int
    quantity: int
    weight: int


@dataclass(frozen=True)
class Line:
    id: str
    rate: int
    opening: int
    quota: int


@dataclass(frozen=True)
class Settings:
    teams: int
    shift_end: int
    wait_limit: int
    quota_mode: str
    lambda1: int
    lambda2: int
    lambda3: int
    lambda4: int
    epsilon: int
    time_limit: int
    workers: int


@dataclass(frozen=True)
class Problem:
    farms: tuple[Farm, ...]
    trips: tuple[Trip, ...]
    lines: tuple[Line, ...]
    allowed: dict[tuple[str, str], int]
    transitions: dict[tuple[str, str], int]
    stress: tuple[tuple[int, int], ...]
    settings: Settings


def duration(quantity: int, rate: int) -> int:
    """Tavan(60 Q / H), kayan nokta yuvarlama hatası olmadan."""
    return (60 * quantity + rate - 1) // rate


def horizon(problem: Problem) -> int:
    """Geçerli girdilerde, tüm işler sırayla görülse bile yeterli olan ufuk."""
    slowest_rate = {
        f.id: min(line.rate for line in problem.lines if problem.allowed[f.id, line.id])
        for f in problem.farms
    }
    last_release = max(f.latest + f.travel for f in problem.farms)
    last_open = max(line.opening for line in problem.lines)
    return max(last_release, last_open) + sum(
        duration(t.quantity, slowest_rate[t.farm]) for t in problem.trips
    )


# CP-SAT uses a signed int64 and reserves headroom for domain arithmetic.
_DOMAIN_MAX = (2**63 - 1) // 2


def _integer(value: int, label: str, lower: int = 0, upper: int = _DOMAIN_MAX) -> None:
    if type(value) is not int or not lower <= value <= upper:
        raise ValueError(f"{label} için {lower} ile {upper} arasında tam sayı gerekli.")


def _ids(records, label: str) -> set[str]:
    if not records:
        raise ValueError(f"{label} tablosu boş.")
    ids = set()
    for row in records:
        if not isinstance(row.id, str) or not row.id.strip():
            raise ValueError(f"{label} tablosunda boş veya geçersiz kimlik var.")
        if row.id in ids:
            raise ValueError(f"{label} tablosunda tekrarlanan kimlik: {row.id}")
        ids.add(row.id)
    return ids


def _matrices(problem: Problem, farms: set[str], lines: set[str]) -> None:
    for key, value in problem.allowed.items():
        if (not isinstance(key, tuple) or len(key) != 2
                or key[0] not in farms or key[1] not in lines):
            raise ValueError(f"Uygunluk tablosunda tanımsız kümes/hat çifti: {key}")
        _integer(value, f"Uygunluk {key}", 0, 1)
    for f in problem.farms:
        for line in problem.lines:
            if (f.id, line.id) not in problem.allowed:
                raise ValueError(f"Uygunluk tablosunda {f.id} → {line.id} eksik.")
        if not any(problem.allowed[f.id, line.id] for line in problem.lines):
            raise ValueError(f"{f.id} kümesine uygun kesim hattı yok.")
    for key, value in problem.transitions.items():
        if (not isinstance(key, tuple) or len(key) != 2
                or key[0] not in farms or key[1] not in farms):
            raise ValueError(f"Geçiş tablosunda tanımsız kümes çifti: {key}")
        _integer(value, f"Geçiş {key}")
    for f in problem.farms:
        for g in problem.farms:
            if f.id != g.id and (f.id, g.id) not in problem.transitions:
                raise ValueError(f"Geçiş tablosunda {f.id} → {g.id} eksik.")


def _quota_checks(problem: Problem) -> None:
    if sum(t.quantity for t in problem.trips) > sum(line.quota for line in problem.lines):
        raise ValueError("Sert kota: toplam piliç sayısı hat kotalarının toplamını aşıyor.")
    mandatory = Counter()
    for trip in problem.trips:
        possible = [line for line in problem.lines
                    if problem.allowed[trip.farm, line.id] and line.quota >= trip.quantity]
        if not possible:
            raise ValueError(f"Sert kota: {trip.id} seferi uygun hatların hiçbirine sığmıyor.")
        if len(possible) == 1:
            mandatory[possible[0].id] += trip.quantity
    for line in problem.lines:
        if mandatory[line.id] > line.quota:
            raise ValueError(f"Sert kota: {line.id} hattına zorunlu seferler kotayı aşıyor.")


def _numeric_bounds(problem: Problem) -> None:
    end = horizon(problem)
    _integer(end, "Türetilen zaman ufku", 1)
    total_quantity = sum(t.quantity for t in problem.trips)
    _integer(total_quantity, "Toplam piliç sayısı", 1)
    cumulative = 0
    for idx, (start, factor) in enumerate(problem.stress):
        if start >= end:
            break
        stop = problem.stress[idx + 1][0] if idx + 1 < len(problem.stress) else end
        cumulative += (min(stop, end) - start) * factor
    _integer(cumulative, "Kümülatif stres üst sınırı", 1)
    s = problem.settings
    weight = sum(t.weight for t in problem.trips)
    upper = (s.lambda1 * weight * cumulative + s.lambda2 * weight * end
             + s.lambda3 * end + s.epsilon * end)
    if s.quota_mode == "soft":
        # Account for all independent excess variable domains in the objective.
        upper += s.lambda4 * sum(max(0, total_quantity - line.quota) for line in problem.lines)
    if upper > _DOMAIN_MAX:
        raise ValueError("Amaç fonksiyonunun üst sınırı CP-SAT tam sayı aralığını "
                         "aşıyor. Stres ölçeğini veya amaç katsayılarını küçültün.")


def validate(problem: Problem) -> None:
    """Eksik, tutarsız ve kanıtlanabilir biçimde yapılamaz girdileri bildirir."""
    farms = _ids(problem.farms, "Kümesler")
    _ids(problem.trips, "Seferler")
    lines = _ids(problem.lines, "Hatlar")
    s = problem.settings
    _integer(s.teams, "Ekip sayısı", 1)
    _integer(s.time_limit, "Çözüm süresi sınırı (sn)", 1)
    _integer(s.workers, "Çözücü iş parçacığı sayısı", 1, 2**31 - 1)
    if s.quota_mode not in ("hard", "soft", "off"):
        raise ValueError("Kota modu hard, soft veya off olmalı.")
    for field in ("shift_end", "wait_limit", "lambda1", "lambda2", "lambda3", "lambda4", "epsilon"):
        _integer(getattr(s, field), f"Ayar {field}")
    for f in problem.farms:
        _integer(f.count, f"{f.id} araç sayısı", 1)
        _integer(f.load, f"{f.id} yükleme süresi", 1)
        _integer(f.travel, f"{f.id} yol süresi")
        _integer(f.earliest, f"{f.id} en erken başlangıç")
        _integer(f.latest, f"{f.id} en geç bitiş")
        if f.latest - f.earliest < f.count * f.load:
            raise ValueError(f"{f.id} yükleme penceresi yetersiz. {f.count * f.load} dk gerekli.")
    for line in problem.lines:
        _integer(line.rate, f"{line.id} saatlik kapasite", 1)
        _integer(line.quota, f"{line.id} vardiya kotası")
        _integer(line.opening, f"{line.id} açılış zamanı")
    ranks = defaultdict(set)
    for t in problem.trips:
        if t.farm not in farms:
            raise ValueError(f"{t.id} seferinde tanımsız kümes: {t.farm}")
        _integer(t.rank, f"{t.id} sıra numarası", 1)
        _integer(t.quantity, f"{t.id} piliç adedi", 1)
        _integer(t.weight, f"{t.id} ölçekli ağırlık", 1)
        if t.rank in ranks[t.farm]:
            raise ValueError(f"{t.farm} kümesinde {t.rank}. sıra birden fazla sefere verilmiş.")
        ranks[t.farm].add(t.rank)
    for f in problem.farms:
        actual = ranks[f.id]
        if len(actual) != f.count or max(actual, default=0) != f.count:
            raise ValueError(f"{f.id} sefer sıraları tam olarak 1…{f.count} olmalı.")
    _matrices(problem, farms, lines)
    previous = -1
    for row in problem.stress:
        if not isinstance(row, (tuple, list)) or len(row) != 2:
            raise ValueError("Her stres satırında başlangıç dakikası ve katsayı gerekli.")
        start, factor = row
        _integer(start, "Stres dilimi başlangıcı")
        _integer(factor, "Stres katsayısı", 1)
        if start <= previous:
            raise ValueError("Stres dilimlerinin başlangıçları kesin artan sırada olmalı.")
        previous = start
    if not problem.stress or problem.stress[0][0] != 0:
        raise ValueError("İlk stres dilimi 0. dakikada başlamalı.")
    if s.quota_mode == "hard":
        _quota_checks(problem)
    _numeric_bounds(problem)
