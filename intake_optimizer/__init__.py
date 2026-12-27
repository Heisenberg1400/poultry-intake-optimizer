"""Poultry Live-Intake Scheduling & Routing Optimizer (OR-Tools CP-SAT)."""

from .domain import Farm, Line, Problem, Settings, Trip, duration, horizon, validate
from .solver import ConstraintContext, solve
from .verify import verify
from .workflow import PlanningError, create_plan

__version__ = "3.2.0"

__all__ = [
    "ConstraintContext",
    "Farm",
    "Line",
    "PlanningError",
    "Problem",
    "Settings",
    "Trip",
    "__version__",
    "create_plan",
    "duration",
    "horizon",
    "solve",
    "validate",
    "verify",
]
