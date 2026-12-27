"""CLI and desktop entry point for the Poultry Intake Optimizer."""

import argparse
import sys
from pathlib import Path


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Poultry Live-Intake Scheduling & Routing Optimizer (OR-Tools CP-SAT)"
    )
    parser.add_argument("girdi", nargs="?", type=Path, help="Input Excel workbook (.xlsx)")
    parser.add_argument("-o", "--output", type=Path, help="Output Excel plan (.xlsx)")
    parser.add_argument(
        "--chart",
        type=Path,
        help="Optional path to save a Gantt chart visualization (.png)",
    )
    args = parser.parse_args(argv)
    if args.girdi is None and (args.output is not None or args.chart is not None):
        parser.error("An input Excel file is required when using -o or --chart.")
    try:
        if args.girdi is None:
            from intake_optimizer.gui import run

            run()
            return 0
        from intake_optimizer.workflow import create_plan

        target = args.output or args.girdi.with_name(args.girdi.stem + "_Plan.xlsx")
        if args.output is None and target.exists():
            raise ValueError("Varsayılan çıktı zaten var. -o ile çıktı dosyasını belirtin.")
        plan = create_plan(args.girdi, target, progress=print)
        if args.chart is not None:
            from intake_optimizer.excel import read_problem
            from intake_optimizer.visualize import save_gantt_chart

            problem = read_problem(args.girdi)
            save_gantt_chart(problem, plan, args.chart)
            print(f"Gantt chart saved: {args.chart.resolve()}")
        print(f"{plan['status']} | Amaç = {plan['objective']} | {target.resolve()}")
        return 0
    except ImportError as exc:
        print(
            f"Python bağımlılığı yüklenemedi: {exc}. Kurulum için README.md dosyasına bakın.",
            file=sys.stderr,
        )
    except Exception as exc:
        print(str(exc), file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
