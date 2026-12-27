"""CP-SAT canlı kabul optimizasyon motorunu sunan FastAPI REST servisi."""

from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal

from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from starlette.background import BackgroundTask

from . import __version__
from .domain import Farm, Line, Problem, Settings, Trip
from .excel import read_problem
from .solver import solve
from .verify import verify
from .workflow import PlanningError, create_plan

app = FastAPI(
    title="Canlı Kabul Çizelgeleme ve Optimizasyon API",
    description=(
        "Google OR-Tools CP-SAT tabanlı çok amaçlı kombinatoryal optimizasyon servisi. "
        "Saha yakalama ekiplerinin kümes rotalarını ve kesim hatlarının araç çizelgelerini "
        "eşzamanlı olarak optimize eder ve bağımsız olarak doğrular."
    ),
    version=__version__,
)


class FarmSchema(BaseModel):
    id: str = Field(..., examples=["K01"], description="Kümes kimliği")
    count: int = Field(..., ge=1, description="Kümesten çıkacak toplam araç/sefer sayısı")
    load: int = Field(..., ge=1, description="Tek araç yükleme süresi (dakika)")
    travel: int = Field(..., ge=0, description="Kümesten tesise yol süresi (dakika)")
    earliest: int = Field(..., ge=0, description="Yükleme penceresi en erken başlangıcı (dk)")
    latest: int = Field(..., ge=1, description="Yükleme penceresi en geç bitişi (dk)")


class TripSchema(BaseModel):
    id: str = Field(..., examples=["S01"], description="Benzersiz sefer kimliği")
    farm: str = Field(..., examples=["K01"], description="Bağlı olduğu kümes kimliği")
    rank: int = Field(..., ge=1, description="Kümes içi 1'den başlayan yükleme sırası")
    quantity: int = Field(..., ge=1, description="Seferdeki piliç adedi")
    weight: int = Field(..., ge=1, description="Amaç fonksiyonu öncelik ağırlığı")


class LineSchema(BaseModel):
    id: str = Field(..., examples=["H01"], description="Kesim hattı kimliği")
    rate: int = Field(..., ge=1, description="Saatlik kesim kapasitesi (adet/saat)")
    opening: int = Field(..., ge=0, description="Hattın açılış dakikası")
    quota: int = Field(..., ge=0, description="Vardiya kotası (adet)")


class EligibilitySchema(BaseModel):
    farm: str = Field(..., description="Kümes kimliği")
    line: str = Field(..., description="Hat kimliği")
    allowed: int = Field(..., ge=0, le=1, description="Uygunluk durumu (1=uygun, 0=değil)")


class TransitionSchema(BaseModel):
    origin: str = Field(..., description="Önceki kümes kimliği")
    destination: str = Field(..., description="Sonraki kümes kimliği")
    minutes: int = Field(..., ge=0, description="Yönlü ekip geçiş süresi (dakika)")


class StressBandSchema(BaseModel):
    start_minute: int = Field(..., ge=0, description="Stres dilimi başlangıç dakikası")
    factor: int = Field(..., ge=1, description="Dakika başına termal stres katsayısı")


class SettingsSchema(BaseModel):
    teams: int = Field(..., ge=1, description="Kullanılabilecek azami ekip sayısı")
    shift_end: int = Field(..., ge=0, description="Normal mesai bitiş dakikası")
    wait_limit: int = Field(..., ge=0, description="Araç başı bekleme eşiği (dakika)")
    quota_mode: Literal["hard", "soft", "off"] = Field("soft", description="Kota modu")
    lambda1: int = Field(1, ge=0, description="Termal stres ağırlığı")
    lambda2: int = Field(500, ge=0, description="Bekleme eşiği aşım ağırlığı")
    lambda3: int = Field(175000, ge=0, description="Fazla mesai ağırlığı")
    lambda4: int = Field(15, ge=0, description="Yumuşak kota aşım ağırlığı")
    epsilon: int = Field(1, ge=0, description="Son kesim bitiş zamanı ağırlığı")
    time_limit: int = Field(20, ge=1, description="Çözücü zaman sınırı (saniye)")
    workers: int = Field(2, ge=1, description="Paralel çözücü iş parçacığı sayısı")


class ProblemRequest(BaseModel):
    farms: list[FarmSchema]
    trips: list[TripSchema]
    lines: list[LineSchema]
    allowed: list[EligibilitySchema]
    transitions: list[TransitionSchema]
    stress: list[StressBandSchema]
    settings: SettingsSchema


class TripPlanSchema(BaseModel):
    line: str
    arrival: int
    start: int
    end: int
    wait: int
    stress: int
    excess: int


class TotalsSchema(BaseModel):
    makespan: int
    overtime: int
    quota_excess: dict[str, int]


class OptimizeResponse(BaseModel):
    status: str
    seconds: float
    best_bound: float | None
    objective: int | None
    routes: list[list[str]]
    starts: dict[str, int]
    trips: dict[str, TripPlanSchema]
    totals: TotalsSchema


def _to_domain(payload: ProblemRequest) -> Problem:
    return Problem(
        farms=tuple(Farm(**f.model_dump()) for f in payload.farms),
        trips=tuple(Trip(**t.model_dump()) for t in payload.trips),
        lines=tuple(Line(**line.model_dump()) for line in payload.lines),
        allowed={(e.farm, e.line): e.allowed for e in payload.allowed},
        transitions={(tr.origin, tr.destination): tr.minutes for tr in payload.transitions},
        stress=tuple((b.start_minute, b.factor) for b in payload.stress),
        settings=Settings(**payload.settings.model_dump()),
    )


@app.get("/health", tags=["Sistem"])
def health() -> dict[str, str]:
    """Servis canlılık ve sürüm kontrolü."""
    return {"status": "ok", "version": __version__}


@app.post("/api/v1/optimize", response_model=OptimizeResponse, tags=["Optimizasyon"])
def optimize_json(payload: ProblemRequest) -> dict:
    """JSON girdisiyle canlı kabul çizelgeleme problemini çözer ve doğrular."""
    try:
        problem = _to_domain(payload)
        result = solve(problem)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    if result["status"] not in {"OPTIMAL", "FEASIBLE"}:
        raise HTTPException(
            status_code=409,
            detail=f"Çözücü uygun bir çizelge üretemedi (durum={result['status']}).",
        )
    verify(problem, result)
    return result


@app.post("/api/v1/optimize/excel", tags=["Optimizasyon"])
async def optimize_excel(
    file: UploadFile = File(..., description="Girdi Excel çalışma kitabı (.xlsx)"),
    output_format: Literal["json", "excel"] = Query(
        "json", description="Doğrulanmış JSON sonuç veya indirilebilir Excel planı döndürür"
    ),
):
    """Excel dosyası (.xlsx) yükler, çözer, doğrular ve JSON ya da Excel çıktısı döndürür."""
    if not file.filename or not file.filename.lower().endswith(".xlsx"):
        raise HTTPException(status_code=422, detail="Yüklenen dosya .xlsx uzantılı olmalıdır.")

    content = await file.read()
    if output_format == "json":
        with TemporaryDirectory() as tmpdir:
            src = Path(tmpdir) / "input.xlsx"
            src.write_bytes(content)
            try:
                problem = read_problem(src)
                result = solve(problem)
            except ValueError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc
            if result["status"] not in {"OPTIMAL", "FEASIBLE"}:
                raise HTTPException(
                    status_code=409,
                    detail=f"Çözücü uygun bir çizelge üretemedi (durum={result['status']}).",
                )
            verify(problem, result)
            return result

    tmpdir_obj = TemporaryDirectory()
    tmpdir = Path(tmpdir_obj.name)
    src = tmpdir / "input.xlsx"
    dst = tmpdir / f"{Path(file.filename).stem}_Plan.xlsx"
    src.write_bytes(content)
    try:
        create_plan(src, dst)
    except ValueError as exc:
        tmpdir_obj.cleanup()
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except PlanningError as exc:
        tmpdir_obj.cleanup()
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    return FileResponse(
        path=dst,
        filename=dst.name,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        background=BackgroundTask(tmpdir_obj.cleanup),
    )
