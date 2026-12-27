"""Masaüstü ve komut satırının kullandığı tek planlama akışı."""

from pathlib import Path


class PlanningError(Exception):
    """Çözücü bir operasyon planı döndüremedi."""


def create_plan(source, destination, progress=None):
    source = Path(source).expanduser().resolve()
    destination = Path(destination).expanduser().resolve()
    if not source.is_file():
        raise ValueError(f"Girdi dosyası bulunamadı: {source}")
    if source.suffix.lower() != ".xlsx" or destination.suffix.lower() != ".xlsx":
        raise ValueError("Girdi ve çıktı dosyaları .xlsx uzantılı olmalıdır.")
    if source == destination or (destination.exists() and source.samefile(destination)):
        raise ValueError("Girdi dosyasını korumak için farklı bir çıktı adı seçin.")
    if not destination.parent.is_dir():
        raise ValueError(f"Çıktı klasörü bulunamadı: {destination.parent}")

    def report(message):
        if progress is not None:
            progress(message)

    report("Excel verileri kontrol ediliyor…")
    from .excel import read_problem, write_report
    problem = read_problem(source)
    report(f"{len(problem.trips)} sefer için plan aranıyor…")
    from .solver import solve
    result = solve(problem)
    status = result["status"]
    if status == "INFEASIBLE":
        raise PlanningError("INFEASIBLE · Bu verilerle uygun plan bulunamayacağı kanıtlandı. "
                            "Ekip geçişlerini, çalışma pencerelerini ve katı kotaları kontrol edin.")
    if status == "UNKNOWN":
        raise PlanningError("UNKNOWN · Arama süresi içinde uygun plan bulunamadı. "
                            "Ayarlar sayfasındaki time_limit değerini artırabilirsiniz.")
    if status not in {"FEASIBLE", "OPTIMAL"}:
        raise PlanningError(f"Çözücü plan üretemedi ({status}).")
    report("Rotalar, hatlar ve amaç değeri doğrulanıyor…")
    from .verify import verify
    verify(problem, result)
    report("Excel planı kaydediliyor…")
    write_report(destination, problem, result)
    return result
