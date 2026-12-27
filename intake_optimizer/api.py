"""FastAPI REST service wrapping the CP-SAT live-intake optimizer."""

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
    title="Poultry Live-Intake Optimizer API",
    description=(
        "Multi-objective combinatorial optimization API powered by Google OR-Tools CP-SAT "
        "for synchronized field catching-team routing and processing-line scheduling."
    ),
    version=__version__,
)


class FarmSchema(BaseModel):
    id: str = Field(..., examples=["K01"])
    count: int = Field(..., ge=1, description="Number of trucks/trips from this farm")
    load: int = Field(..., ge=1, description="Loading time per truck (minutes)")
    travel: int = Field(..., ge=0, description="Transit time from farm to plant (minutes)")
    earliest: int = Field(..., ge=0, description="Earliest loading window start (minutes)")
    latest: int = Field(..., ge=1, description="Latest loading window completion (minutes)")


class TripSchema(BaseModel):
    id: str = Field(..., examples=["S01"])
    farm: str = Field(..., examples=["K01"])
    rank: int = Field(..., ge=1, description="1-based loading order within the farm")
    quantity: int = Field(..., ge=1, description="Number of birds in the trip")
    weight: int = Field(..., ge=1, description="Objective priority weight")


class LineSchema(BaseModel):
    id: str = Field(..., examples=["H01"])
    rate: int = Field(..., ge=1, description="Processing capacity (birds/hour)")
    opening: int = Field(..., ge=0, description="Line opening time (minutes)")
    quota: int = Field(..., ge=0, description="Shift quota (birds)")


class EligibilitySchema(BaseModel):
    farm: str
    line: str
    allowed: int = Field(..., ge=0, le=1)


class TransitionSchema(BaseModel):
    origin: str
    destination: str
    minutes: int = Field(..., ge=0)


class StressBandSchema(BaseModel):
    start_minute: int = Field(..., ge=0)
    factor: int = Field(..., ge=1)


class SettingsSchema(BaseModel):
    teams: int = Field(..., ge=1)
    shift_end: int = Field(..., ge=0)
    wait_limit: int = Field(..., ge=0)
    quota_mode: Literal["hard", "soft", "off"] = "soft"
    lambda1: int = Field(1, ge=0)
    lambda2: int = Field(500, ge=0)
    lambda3: int = Field(175000, ge=0)
    lambda4: int = Field(15, ge=0)
    epsilon: int = Field(1, ge=0)
    time_limit: int = Field(20, ge=1)
    workers: int = Field(2, ge=1)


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
        lines=tuple(Line(**l.model_dump()) for l in payload.lines),
        allowed={(e.farm, e.line): e.allowed for e in payload.allowed},
        transitions={(tr.origin, tr.destination): tr.minutes for tr in payload.transitions},
        stress=tuple((b.start_minute, b.factor) for b in payload.stress),
        settings=Settings(**payload.settings.model_dump()),
    )


@app.get("/health", tags=["System"])
def health() -> dict[str, str]:
    """Service liveness and version check."""
    return {"status": "ok", "version": __version__}


@app.post("/api/v1/optimize", response_model=OptimizeResponse, tags=["Optimization"])
def optimize_json(payload: ProblemRequest) -> dict:
    """Solve and independently verify a live-intake scheduling problem from JSON."""
    try:
        problem = _to_domain(payload)
        result = solve(problem)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    if result["status"] not in {"OPTIMAL", "FEASIBLE"}:
        raise HTTPException(
            status_code=409,
            detail=f"Solver did not produce a feasible schedule (status={result['status']}).",
        )
    verify(problem, result)
    return result


@app.post("/api/v1/optimize/excel", tags=["Optimization"])
async def optimize_excel(
    file: UploadFile = File(..., description="Input Excel workbook (.xlsx)"),
    output_format: Literal["json", "excel"] = Query(
        "json", description="Return verified JSON result or downloadable Excel plan"
    ),
):
    """Upload an Excel workbook (.xlsx), solve, verify, and return JSON or Excel output."""
    if not file.filename or not file.filename.lower().endswith(".xlsx"):
        raise HTTPException(status_code=422, detail="Uploaded file must be an .xlsx workbook.")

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
                    detail=f"Solver did not produce a feasible schedule (status={result['status']}).",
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
