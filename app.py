"""Canlı kabul optimizasyon uygulamasının komut satırı (CLI) ve masaüstü giriş noktası."""

import argparse
import sys
from pathlib import Path


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Canlı Kabul Çizelgeleme ve Rotalama Optimizasyonu (OR-Tools CP-SAT)"
    )
    parser.add_argument("girdi", nargs="?", type=Path, help="Girdi Excel dosyası (.xlsx)")
    parser.add_argument("-o", "--output", type=Path, help="Çıktı Excel plan dosyası (.xlsx)")
    parser.add_argument(
        "--chart",
        type=Path,
        help="İsteğe bağlı Gantt şeması çıktı yolu (.png)",
    )
    args = parser.parse_args(argv)
    if args.girdi is None and (args.output is not None or args.chart is not None):
        parser.error("-o veya --chart kullanıldığında girdi Excel dosyası gereklidir.")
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
            print(f"Gantt şeması kaydedildi: {args.chart.resolve()}")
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
