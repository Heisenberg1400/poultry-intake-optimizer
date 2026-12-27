# Poultry Live-Intake Scheduling & Routing Optimizer

[![CI](https://github.com/Heisenberg1400/poultry-intake-optimizer/actions/workflows/ci.yml/badge.svg)](https://github.com/Heisenberg1400/poultry-intake-optimizer/actions/workflows/ci.yml)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![OR-Tools CP-SAT](https://img.shields.io/badge/solver-OR--Tools%20CP--SAT-0F9D58)](https://developers.google.com/optimization)
[![FastAPI](https://img.shields.io/badge/API-FastAPI-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Docker](https://img.shields.io/badge/container-Docker-2496ED?logo=docker&logoColor=white)](Dockerfile)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

> 🇹🇷 [Türkçe Dokümantasyon (README.tr.md)](README.tr.md)

An end-to-end **combinatorial optimization engine** powered by **Google OR-Tools CP-SAT** that jointly optimizes **field catching-team routing** and **plant processing-line scheduling** for live poultry intake operations.

It ships with four interfaces over the same verified core engine:
- **FastAPI REST API** (`/api/v1/optimize`, `/api/v1/optimize/excel`, interactive Swagger UI at `/docs`)
- **CLI** (`app.py`) with automated **Gantt chart** export
- **Offline Desktop GUI** (Tkinter with Windows drag-and-drop)
- **Extensible Python API** (`extra_constraints` hook for custom resource limits such as yard parking capacity)

---

## Sample Optimized Schedule

Running the solver on `samples/sample_input.xlsx` (3 farms, 7 trips, 19,600 birds, 2 processing lines, 2 field teams) proves an **OPTIMAL** schedule in under 0.1 seconds:

![Sample Optimized Schedule Gantt Chart](docs/sample_schedule_gantt.png)

| Metric | Optimal Result |
| --- | --- |
| Solver Status | `OPTIMAL` |
| Objective Score | `367,212` |
| Makespan (Final Completion) | `112 min` (0 min overtime) |
| Total Gate Waiting | `48 truck-min` |
| Soft Quota Excess (`H02`) | `5,300 birds` |

---

## Architecture

```mermaid
flowchart LR
    A["Excel (.xlsx) / JSON / GUI"] --> B["Domain Validation\n(domain.py)"]
    B --> C["CP-SAT Solver Engine\n(solver.py)\n• Multiple Circuit Routing\n• No-Overlap Line Scheduling\n• Piecewise-Linear Thermal Stress"]
    C --> D["Independent Solution Verifier\n(verify.py)"]
    D --> E["Excel Report\n(excel.py)"]
    D --> F["Gantt Chart PNG\n(visualize.py)"]
    D --> G["FastAPI JSON / File Response\n(api.py)"]
```

### Key Engineering Highlights
- **Joint Routing + Scheduling Formulation:** Uses `add_multiple_circuit` with depot arcs and window-pruned directed transitions for catching teams, coupled with `new_optional_interval_var` + `add_no_overlap` for processing lines (avoiding quadratic Big-M pairwise precedence variables).
- **Exact Piecewise-Linear Thermal Stress:** Models time-varying ambient heat stress across waiting intervals using cumulative breakpoint interpolation with zero floating-point rounding error.
- **Multi-Objective Optimization:** Minimizes a weighted combination of thermal stress ($\lambda_1$), gate-wait threshold excess ($\lambda_2$), shift overtime ($\lambda_3$), soft line-quota excess ($\lambda_4$), and makespan ($\varepsilon$), supporting `hard`, `soft`, and `off` quota modes.
- **Independent Verification Gate:** Every feasible/optimal schedule is independently audited from scratch by `verify.py` (checking routes, transition lags, time windows, line overlaps, stress integration, and exact objective recomputation) before any report or API response is emitted.
- **Plugin Constraint Hook:** Inject custom CP-SAT constraints (e.g., cumulative yard parking limits) via `solve(problem, extra_constraints=(...,))` without modifying the core solver.

---

## Quick Start

### 1. Install

```bash
git clone https://github.com/Heisenberg1400/poultry-intake-optimizer.git
cd poultry-intake-optimizer
pip install -e ".[api,viz,dev]"
```

### 2. Run via CLI (Excel + Gantt Chart)

```bash
python app.py samples/sample_input.xlsx -o plan.xlsx --chart schedule.png
```

### 3. Run the FastAPI Service

```bash
uvicorn intake_optimizer.api:app --reload
```

Open interactive API documentation at `http://127.0.0.1:8000/docs`.

Example Excel upload via `curl`:

```bash
curl -X POST "http://127.0.0.1:8000/api/v1/optimize/excel?output_format=json" \
  -F "file=@samples/sample_input.xlsx"
```

### 4. Run with Docker

```bash
docker build -t poultry-intake-optimizer .
docker run -p 8000:8000 poultry-intake-optimizer
```

### 5. Run Desktop GUI (Windows / Local Tk)

```bash
python app.py
```

---

## Extending the Model in Python

```python
from intake_optimizer import ConstraintContext, solve
from intake_optimizer.excel import read_problem

def yard_parking_limit(model, ctx: ConstraintContext, capacity: int = 3):
    waits = []
    for trip in ctx.problem.trips:
        wait = model.new_int_var(0, ctx.horizon, f"park_wait_{trip.id}")
        interval = model.new_interval_var(
            ctx.arrivals[trip.id], wait, ctx.entries[trip.id], f"park_{trip.id}"
        )
        waits.append(interval)
    model.add_cumulative(waits, [1] * len(waits), capacity)

problem = read_problem("samples/sample_input.xlsx")
result = solve(problem, extra_constraints=[yard_parking_limit])
print(result["status"], result["objective"])
```

---

## Project Structure

```text
poultry-intake-optimizer/
├── intake_optimizer/
│   ├── domain.py        # Immutable data contract, horizon bounds & pre-checks
│   ├── solver.py        # OR-Tools CP-SAT routing & scheduling model
│   ├── verify.py        # Solver-independent schedule & objective auditor
│   ├── excel.py         # Strict Excel workbook reader & atomic report writer
│   ├── workflow.py      # End-to-end orchestration pipeline
│   ├── api.py           # FastAPI REST service (JSON & Excel endpoints)
│   ├── visualize.py     # Two-panel Matplotlib Gantt chart generator
│   ├── gui.py           # Offline Tkinter desktop interface
│   └── win_drop.py      # Native Windows WM_DROPFILES drag-and-drop support
├── samples/
│   ├── sample_input.xlsx
│   └── sample_plan.xlsx
├── docs/
│   └── sample_schedule_gantt.png
├── tests/
│   ├── test_scheduling.py   # Exact optimum vs brute-force enumeration & edge cases
│   ├── test_extension.py    # Custom cumulative constraint plugin tests
│   ├── test_workflow.py     # Excel round-trip & atomic write safety tests
│   └── test_api_and_viz.py  # FastAPI & Gantt visualization tests
├── app.py
├── Dockerfile
├── pyproject.toml
└── .github/workflows/ci.yml
```

---

## Running Tests & Linting

```bash
pytest
ruff check intake_optimizer tests app.py
```

The regression suite includes an **exact brute-force enumeration check** verifying that the CP-SAT solver matches the provable global optimum, corruption tests for `verify.py`, atomic Excel overwrite protection, custom constraint injection, and FastAPI endpoint tests.

---

## License

Released under the [MIT License](LICENSE). All included datasets in `samples/` are 100% synthetic.
