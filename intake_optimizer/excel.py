"""Excel dosyası ile alan modeli arasındaki giriş ve çıkış katmanı."""

from collections import Counter
from dataclasses import fields
from pathlib import Path
from tempfile import NamedTemporaryFile
from zipfile import BadZipFile

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.utils.exceptions import InvalidFileException

from .domain import Farm, Line, Problem, Settings, Trip, horizon, validate


HEADERS = {
    "Ayarlar": ("anahtar", "deger"),
    "Kumesler": ("kumes", "arac_sayisi", "dolum_dk", "yol_dk", "erken_dk", "gec_dk"),
    "Seferler": ("sefer", "kumes", "sira", "adet", "agirlik"),
    "Hatlar": ("hat", "kapasite_saat", "acilis_dk", "kota_adet"),
    "Uygunluk": ("kumes", "hat", "uygun"),
    "Gecisler": ("onceki", "sonraki", "gecis_dk"),
    "Stres": ("baslangic_dk", "katsayi"),
}
TEXT_COLUMNS = {"anahtar", "kumes", "sefer", "hat", "onceki", "sonraki"}


def _integer(value, location):
    if type(value) is int or (type(value) is float and value.is_integer()):
        return int(value)
    raise ValueError(f"{location} hücresine tam sayı girin. Okunan değer: {value!r}.")


def _records(book, name):
    """Şablondaki başlıkları adla bulur, kullanıcı sütun sırasını değiştirebilir."""
    sheet = book[name]
    rows = iter(sheet.iter_rows())
    first = next(rows, ())
    labels = [str(c.value).strip() for c in first]
    positions = {}
    for key in HEADERS[name]:
        if labels.count(key) != 1:
            raise ValueError(f"{name} sayfasının 1. satırında '{key}' başlığı bir kez bulunmalıdır.")
        positions[key] = labels.index(key)
    for number, row in enumerate(rows, 2):
        if not any(i < len(row) and row[i].value is not None for i in positions.values()):
            continue
        record = {}
        for key, column in positions.items():
            location = f"{name}!{get_column_letter(column + 1)}{number} ({key})"
            cell = row[column] if column < len(row) else None
            value = cell.value if cell is not None else None
            if value is None or isinstance(value, str) and not value.strip():
                raise ValueError(f"{location} eksik. Değer girin.")
            if cell.data_type in {"f", "e"}:
                raise ValueError(f"{location} formül veya Excel hatası içeriyor. Sabit değer girin.")
            if key in TEXT_COLUMNS or (key == "deger" and record["anahtar"] == "quota_mode"):
                if not isinstance(value, str):
                    raise ValueError(f"{location} için metin girin. Okunan değer: {value!r}.")
                record[key] = value.strip()
            else:
                record[key] = _integer(value, location)
        yield number, tuple(record.values())


def _unique_map(book, sheet):
    """Son sütun değer, önceki sütunlar anahtardır. Yinelenen satırı kaybetme."""
    table = {}
    for number, row in _records(book, sheet):
        key = row[0] if len(row) == 2 else row[:-1]
        if key in table:
            raise ValueError(f"{sheet}, satır {number}: {key!r} birden çok kez girilmiş.")
        table[key] = row[-1]
    return table


def read_problem(path):
    path = Path(path)
    if path.suffix.lower() != ".xlsx":
        raise ValueError("Girdi dosyası .xlsx biçiminde olmalıdır.")
    try:
        book = load_workbook(path, read_only=True, data_only=False, keep_links=False)
    except (BadZipFile, InvalidFileException, KeyError) as error:
        raise ValueError(f"{path.name} geçerli bir Excel çalışma kitabı olarak okunamadı.") from error
    try:
        missing = [name for name in HEADERS if name not in book.sheetnames]
        if missing:
            raise ValueError(f"Eksik Excel sayfaları: {', '.join(missing)}.")
        options = _unique_map(book, "Ayarlar")
        expected = {field.name for field in fields(Settings)}
        if expected != options.keys():
            missing = sorted(expected - options.keys())
            unknown = sorted(options.keys() - expected)
            issues = []
            if missing:
                issues.append("eksik anahtarlar " + ", ".join(missing))
            if unknown:
                issues.append("tanınmayan anahtarlar " + ", ".join(unknown))
            raise ValueError("Ayarlar sayfasında " + ", ".join(issues) + ".")
        problem = Problem(
            farms=tuple(Farm(*r) for _, r in _records(book, "Kumesler")),
            trips=tuple(Trip(*r) for _, r in _records(book, "Seferler")),
            lines=tuple(Line(*r) for _, r in _records(book, "Hatlar")),
            allowed=_unique_map(book, "Uygunluk"),
            transitions=_unique_map(book, "Gecisler"),
            stress=tuple(r for _, r in _records(book, "Stres")),
            settings=Settings(**options),
        )
        validate(problem)
        return problem
    finally:
        book.close()


def _add_sheet(book, name, headers, rows):
    sheet = book.create_sheet(name)
    widths = [len(header) for header in headers]
    sheet.append(headers)
    for column in sheet[1]:
        column.fill = PatternFill("solid", fgColor="314957")
        column.font = Font(name="Arial", bold=True, color="FFFFFF", size=10)
    for row_index, values in enumerate(rows, 2):
        for index, value in enumerate(values):
            # Excel tam sayılarda yalnızca 15 anlamlı basamağı korur.
            if type(value) is int and abs(value) >= 10**15:
                value = str(value)
            cell = sheet.cell(row_index, index + 1, value)
            if isinstance(value, str):
                cell.data_type = "s"
            elif type(value) is int:
                cell.number_format = "#,##0"
            if value is not None:
                widths[index] = max(widths[index], len(str(value)))
    for column, width in enumerate(widths, 1):
        sheet.column_dimensions[get_column_letter(column)].width = max(13, min(width + 4, 90))
    sheet.row_dimensions[1].height = 23
    sheet.sheet_view.showGridLines = False
    sheet.freeze_panes = "A2"
    if name != "Ozet":
        sheet.auto_filter.ref = sheet.dimensions


def write_report(path, problem, result):
    """Yalnız bulunan planı, eski hedefi kısmen yazılmış dosyaya çevirmeden kaydet."""
    if result["status"] not in {"FEASIBLE", "OPTIMAL"}:
        raise ValueError("Uygun çözüm bulunmadığı için plan raporu oluşturulamadı.")
    path = Path(path)
    if path.suffix.lower() != ".xlsx":
        raise ValueError("Çıktı dosyası .xlsx biçiminde olmalıdır.")
    book = Workbook()
    book.remove(book.active)
    totals = result["totals"]
    plan = result["trips"]
    farms = {f.id: f for f in problem.farms}
    settings = problem.settings
    routes = []
    teams = {}
    for team, route in enumerate(result["routes"], 1):
        previous = None
        for order, farm_id in enumerate(route, 1):
            teams[farm_id] = team
            start = result["starts"][farm_id]
            farm = farms[farm_id]
            finish = start + farm.count * farm.load
            transition = problem.transitions[previous, farm_id] if previous is not None else None
            routes.append((team, order, farm_id, previous, transition, start, finish))
            previous = farm_id

    trip_rows = []
    line_load = Counter()
    line_minutes = Counter()
    line_count = Counter()
    stress_cost = excess_cost = 0
    for trip in sorted(problem.trips, key=lambda t: (plan[t.id]["start"], t.id)):
        record = plan[trip.id]
        line = record["line"]
        farm = farms[trip.farm]
        departure = record["arrival"] - farm.travel
        trip_rows.append((trip.id, teams[farm.id], farm.id, trip.rank, trip.quantity,
                          trip.weight, departure - farm.load, departure, record["arrival"], line,
                          record["start"], record["end"], record["wait"], record["excess"], record["stress"]))
        line_load[line] += trip.quantity
        line_count[line] += 1
        line_minutes[line] += record["end"] - record["start"]
        stress_cost += settings.lambda1 * trip.weight * record["stress"]
        excess_cost += settings.lambda2 * trip.weight * record["excess"]
    quota_excess = totals["quota_excess"]
    quota_cost = settings.lambda4 * sum(quota_excess.values()) if settings.quota_mode == "soft" else 0
    summary = [
        ("Çözüm durumu", result["status"]),
        ("Amaç değeri (puan)", result["objective"]),
        ("Çözücü alt sınırı (puan)", result["best_bound"]),
        ("Çözüm süresi (sn)", round(result["seconds"], 3)),
        ("Zaman referansı", "0 = operasyon başlangıcı. Tüm plan zamanları dakika cinsindendir."),
        ("Planlama ufku (dk)", horizon(problem)), ("Sefer sayısı", len(trip_rows)),
        ("Kullanılan ekip sayısı", len(result["routes"])), ("Toplam piliç (adet)", sum(line_load.values())),
        ("Son kesim bitişi (dk)", totals["makespan"]), ("Fazla mesai (dk)", totals["overtime"]),
        ("Toplam kapı beklemesi (araç-dk)", sum(r["wait"] for r in plan.values())),
        ("En uzun kapı beklemesi (dk)", max(r["wait"] for r in plan.values())),
        ("Kota modu", settings.quota_mode), ("Toplam kota aşımı (adet)", sum(quota_excess.values())),
        ("Stres cezası (puan)", stress_cost), ("Bekleme eşiği aşım cezası (puan)", excess_cost),
        ("Fazla mesai cezası (puan)", settings.lambda3 * totals["overtime"]),
        ("Kota cezası (puan)", quota_cost), ("Bitiş zamanı terimi (puan)", settings.epsilon * totals["makespan"]),
    ]
    _add_sheet(book, "Ozet", ("Gösterge", "Değer"), summary)
    _add_sheet(book, "Sefer_Plani",
               ("Sefer", "Ekip", "Kümes", "Sıra", "Piliç (adet)", "Ağırlık", "Dolum başlangıcı (dk)",
                "Hareket (dk)", "Varış (dk)", "Hat", "Kesime giriş (dk)", "Kesim bitişi (dk)",
                "Bekleme (dk)", "Eşik aşımı (dk)", "Termal stres (skor)"), trip_rows)
    _add_sheet(book, "Ekip_Rotalari",
               ("Ekip", "Ziyaret sırası", "Kümes", "Önceki kümes", "Geçiş süresi (dk)", "Başlangıç (dk)",
                "Bitiş (dk)"), routes)
    _add_sheet(book, "Hat_Ozeti",
               ("Hat", "Açılış (dk)", "Kapasite (adet/saat)", "Sefer sayısı", "İşlenen (adet)",
                "Kota (adet)", "Kota aşımı (adet)", "Kesim süresi (dk)"),
               ((line.id, line.opening, line.rate, line_count[line.id], line_load[line.id], line.quota,
                 quota_excess[line.id], line_minutes[line.id]) for line in problem.lines))
    temp_path = None
    try:
        with NamedTemporaryFile(dir=path.parent, suffix=".xlsx", delete=False) as temp:
            temp_path = Path(temp.name)
        book.save(temp_path)
        temp_path.replace(path)
    finally:
        book.close()
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)
