"""Doğrulanmış canlı kabul çizelgeleri için Gantt şeması görselleştirme modülü."""

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.patches as mpatches
import matplotlib.pyplot as plt

from .domain import Problem

_PALETTE = [
    "#2563EB",  # Mavi
    "#0D9488",  # Turkuaz
    "#7C3AED",  # Mor
    "#EA580C",  # Turuncu
    "#DB2777",  # Pembe
    "#059669",  # Zümrüt
    "#4F46E5",  # İndigo
    "#D97706",  # Kehribar
]


def save_gantt_chart(problem: Problem, result: dict, output_path: str | Path) -> Path:
    """İki panelli (Kesim Hatları + Saha Ekipleri) Gantt şemasını PNG olarak kaydeder."""
    if result["status"] not in {"OPTIMAL", "FEASIBLE"}:
        raise ValueError("Uygun veya optimum çözüm olmadan Gantt şeması oluşturulamaz.")

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    farms = {f.id: f for f in problem.farms}
    farm_colors = {
        farm.id: _PALETTE[idx % len(_PALETTE)] for idx, farm in enumerate(problem.farms)
    }

    lines = list(problem.lines)
    routes = result["routes"]
    total_wait = sum(t["wait"] for t in result["trips"].values())
    totals = result["totals"]
    status_label = "OPTİMUM" if result["status"] == "OPTIMAL" else "UYGUN ÇÖZÜM"

    fig, (ax_lines, ax_teams) = plt.subplots(
        2,
        1,
        figsize=(12, 6.2),
        sharex=True,
        gridspec_kw={"height_ratios": [max(2, len(lines)), max(1.6, len(routes))]},
    )
    fig.patch.set_facecolor("#FFFFFF")

    # --- Üst Panel: Kesim Hatları ve Kapı Beklemeleri ---
    line_y = {line.id: idx for idx, line in enumerate(lines)}
    for trip in problem.trips:
        rec = result["trips"][trip.id]
        y = line_y[rec["line"]]
        color = farm_colors[trip.farm]

        # Kapı bekleme şeridi (varış -> kesime giriş)
        if rec["wait"] > 0:
            ax_lines.barh(
                y - 0.34,
                rec["wait"],
                left=rec["arrival"],
                height=0.14,
                color="#F59E0B",
                alpha=0.55,
                edgecolor="#B45309",
                hatch="///",
                linewidth=0.7,
                zorder=2,
            )

        # Kesim çubuğu (başlangıç -> bitiş)
        span = rec["end"] - rec["start"]
        ax_lines.barh(
            y + 0.04,
            span,
            left=rec["start"],
            height=0.48,
            color=color,
            edgecolor="#0F172A",
            linewidth=0.9,
            alpha=0.94,
            zorder=3,
        )
        ax_lines.text(
            rec["start"] + span / 2,
            y + 0.04,
            f"{trip.id}\n({trip.farm})",
            ha="center",
            va="center",
            color="#FFFFFF",
            fontsize=8.5,
            fontweight="bold",
            zorder=4,
        )

    ax_lines.axvline(
        problem.settings.shift_end,
        color="#DC2626",
        linestyle="--",
        linewidth=1.4,
        label=f"Mesai bitişi ({problem.settings.shift_end} dk)",
    )
    ax_lines.set_yticks(range(len(lines)))
    ax_lines.set_yticklabels([f"{line.id}\n({line.rate:,}/sa)" for line in lines], fontsize=9.5)
    ax_lines.set_title("Kesim Hatları ve Kapı Beklemeleri", fontsize=11, fontweight="bold", loc="left")
    ax_lines.grid(axis="x", linestyle=":", alpha=0.5)
    ax_lines.spines["top"].set_visible(False)
    ax_lines.spines["right"].set_visible(False)

    # --- Alt Panel: Saha Ekip Rotaları ---
    for team_idx, route in enumerate(routes):
        for farm_id in route:
            farm = farms[farm_id]
            start = result["starts"][farm_id]
            load_span = farm.count * farm.load
            ax_teams.barh(
                team_idx,
                load_span,
                left=start,
                height=0.52,
                color=farm_colors[farm_id],
                edgecolor="#0F172A",
                linewidth=0.9,
                alpha=0.92,
            )
            ax_teams.text(
                start + load_span / 2,
                team_idx,
                f"{farm_id} ({farm.count}x{farm.load} dk)",
                ha="center",
                va="center",
                color="#FFFFFF",
                fontsize=8.5,
                fontweight="bold",
            )

    ax_teams.set_xlim(left=0)
    ax_teams.axvline(problem.settings.shift_end, color="#DC2626", linestyle="--", linewidth=1.4)
    ax_teams.set_yticks(range(len(routes)))
    ax_teams.set_yticklabels([f"Ekip {i + 1}" for i in range(len(routes))], fontsize=9.5)
    ax_teams.set_xlabel("Operasyon Başlangıcından İtibaren Süre (dakika)", fontsize=10, fontweight="bold")
    ax_teams.set_title("Saha Yakalama Ekibi Rotaları", fontsize=11, fontweight="bold", loc="left")
    ax_teams.grid(axis="x", linestyle=":", alpha=0.5)
    ax_teams.spines["top"].set_visible(False)
    ax_teams.spines["right"].set_visible(False)

    # Gösterge (Legend)
    handles = [
        mpatches.Patch(color=farm_colors[f.id], label=f"Kümes {f.id}") for f in problem.farms
    ]
    handles.append(
        mpatches.Patch(
            facecolor="#F59E0B",
            alpha=0.55,
            edgecolor="#B45309",
            hatch="///",
            label="Kapı beklemesi",
        )
    )
    handles.append(
        plt.Line2D([0], [0], color="#DC2626", linestyle="--", linewidth=1.4, label="Mesai bitişi")
    )
    fig.legend(
        handles=handles,
        loc="upper center",
        bbox_to_anchor=(0.5, 0.935),
        ncol=min(len(handles), 6),
        frameon=False,
        fontsize=9,
    )

    fig.suptitle(
        f"Canlı Kabul Optimizasyon Çizelgesi ({status_label})\n"
        f"Amaç: {result['objective']:,}  |  Son Bitiş: {totals['makespan']} dk  |  "
        f"Kapı Beklemesi: {total_wait} araç-dk  |  Fazla Mesai: {totals['overtime']} dk",
        fontsize=10.5,
        fontweight="bold",
        y=0.98,
        color="#0F172A",
    )

    fig.tight_layout(rect=[0, 0, 1, 0.87])
    fig.savefig(output_path, dpi=180)
    plt.close(fig)
    return output_path
