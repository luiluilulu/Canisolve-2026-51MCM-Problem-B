"""
甘特图绘制 — 为 Q1/Q2/Q3 生成中文化调度甘特图 (matplotlib).

三个对外函数 plot_q1_gantt / plot_q2_gantt / plot_q3_gantt
共享同一个内部实现 _plot_schedule_gantt().
"""
from __future__ import annotations

from collections.abc import Callable, Sequence
from pathlib import Path
import warnings

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager

from models.schedule import Q1Result, Q2Result, Q3Result


_EQUIP_TYPE_CN = {
    "Automated Conveying Arm": "自动化输送臂",
    "Industrial Cleaning Machine": "工业清洗机",
    "Precision Filling Machine": "精密灌装机",
    "Automatic Sensing Multi-Function Machine": "自动传感多功能机",
    "High-speed Polishing Machine": "高速抛光机",
}

_WORKSHOP_COLORS = {
    "A": "#4C78A8",
    "B": "#F58518",
    "C": "#54A24B",
    "D": "#B279A2",
    "E": "#E45756",
}

Q2_TIGHT_LB_SECONDS = 163534
Q2_TIGHT_LB_TIME = "45:25:34"
Q2_OPT_SECONDS = 163764
Q2_OPT_TIME = "45:29:24"


def _to_chinese_label(equip_id: str) -> str:
    """Replace English equipment type prefix with Chinese in an equipment ID."""
    for en, cn in _EQUIP_TYPE_CN.items():
        if equip_id.startswith(en):
            return equip_id.replace(en, cn, 1)
    return equip_id


def plot_q1_gantt(result: Q1Result, output_path: str | Path) -> None:
    title_suffix = "计入初始转运" if result.include_initial_travel else "不计初始转运"
    _plot_schedule_gantt(
        rows=list(result.schedule_rows),
        output_path=output_path,
        title=f"B题问题一调度甘特图（{title_suffix}）",
        labels=[_to_chinese_label(row.equipment_id) for row in result.schedule_rows],
        colors={"A1": "#4C78A8", "A2": "#F58518", "A3": "#54A24B"},
        color_key=lambda row: row.process_id,
        summary=f"最短完成时间：{result.makespan_seconds} 秒（{result.makespan_time}）",
        figsize=(10, 5.0),
        font_size=10,
        bar_height=0.55,
        x_padding=0.4,
        ylabel="设备编号",
        legend=False,
    )


def plot_q2_gantt(result: Q2Result, output_path: str | Path) -> None:
    opt_gap = (result.makespan_seconds - Q2_OPT_SECONDS) / Q2_OPT_SECONDS
    lb_gap = (result.makespan_seconds - Q2_TIGHT_LB_SECONDS) / Q2_TIGHT_LB_SECONDS
    summary = (
        f"总完成时间：{result.makespan_seconds} 秒（{result.makespan_time}）；"
        f"双机松弛下界：{Q2_TIGHT_LB_SECONDS} 秒（{Q2_TIGHT_LB_TIME}），差距 {lb_gap:.2%}；"
        f"CP-SAT最优：{Q2_OPT_SECONDS} 秒（{Q2_OPT_TIME}），gap {opt_gap:.2%}"
    )
    _plot_schedule_gantt(
        rows=list(result.schedule_rows),
        output_path=output_path,
        title="B题问题二RKGA+SGS最优调度甘特图",
        labels=[f"{row.sequence}. {_to_chinese_label(row.equipment_id)}" for row in result.schedule_rows],
        colors=_WORKSHOP_COLORS,
        color_key=lambda row: row.workshop,
        summary=summary,
        figsize=(13, max(8.0, 0.28 * len(result.schedule_rows) + 2.0)),
        font_size=8,
        bar_height=0.62,
        x_padding=1.0,
        ylabel="设备-工序片段",
        legend=True,
    )


def plot_q3_gantt(result: Q3Result, output_path: str | Path) -> None:
    summary = (
        f"总完成时间：{result.makespan_seconds} 秒（{result.makespan_time}）；"
        f"下界：{result.lower_bound_seconds} 秒（{result.lower_bound_time}）；"
        f"差距：{result.gap_ratio:.2%}"
    )
    _plot_schedule_gantt(
        rows=list(result.schedule_rows),
        output_path=output_path,
        title="B题问题三双班组协同调度甘特图",
        labels=[
            f"{row.sequence}. 班组{row.crew}-{_to_chinese_label(row.equipment_id)}"
            for row in result.schedule_rows
        ],
        colors=_WORKSHOP_COLORS,
        color_key=lambda row: row.workshop,
        summary=summary,
        figsize=(13.5, max(9.0, 0.27 * len(result.schedule_rows) + 2.0)),
        font_size=8,
        bar_height=0.62,
        x_padding=1.0,
        ylabel="设备-工序片段",
        legend=True,
    )


def _plot_schedule_gantt(
    rows: Sequence,
    output_path: str | Path,
    title: str,
    labels: list[str],
    colors: dict[str, str],
    color_key: Callable,
    summary: str,
    figsize: tuple[float, float],
    font_size: int,
    bar_height: float,
    x_padding: float,
    ylabel: str,
    legend: bool,
) -> None:
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    _configure_chinese_fonts()
    plt.rcParams["font.size"] = font_size
    plt.rcParams["axes.linewidth"] = 1.1

    y_positions = list(range(len(rows)))
    fig, ax = plt.subplots(figsize=figsize)
    for y, row in zip(y_positions, rows):
        start_h = row.start_seconds / 3600
        duration_h = row.duration_seconds / 3600
        ax.barh(
            y,
            duration_h,
            left=start_h,
            height=bar_height,
            color=colors.get(color_key(row), "#72B7B2"),
            edgecolor="black",
            linewidth=0.55,
        )
        ax.text(
            start_h + duration_h / 2,
            y,
            row.process_id,
            ha="center",
            va="center",
            color="white",
            fontsize=max(7, font_size - 1),
            weight="bold",
        )

    ax.set_title(title, fontsize=14 if font_size <= 8 else 13, pad=12)
    ax.set_xlabel("从 00:00:00 起算的时间（小时）")
    ax.set_ylabel(ylabel)
    ax.set_yticks(y_positions)
    ax.set_yticklabels(labels)
    ax.grid(axis="x", linestyle="--", alpha=0.32)
    ax.set_xlim(0, max(row.end_seconds for row in rows) / 3600 + x_padding)
    ax.invert_yaxis()

    if legend:
        handles = [
            plt.Rectangle((0, 0), 1, 1, color=color, label=f"{workshop}车间")
            for workshop, color in colors.items()
        ]
        ax.legend(handles=handles, loc="upper right", ncol=5, fontsize=8, frameon=True)

    fig.text(
        0.5,
        0.01,
        summary,
        ha="center",
        va="bottom",
        fontsize=10,
        weight="bold",
        bbox={"boxstyle": "round,pad=0.4", "facecolor": "#F0F0F0", "edgecolor": "#999999"},
    )
    fig.tight_layout(rect=[0, 0.045 if legend else 0.06, 1, 1])
    fig.savefig(output_path, dpi=300, bbox_inches="tight")
    plt.close(fig)


def _configure_chinese_fonts() -> None:
    preferred = ["SimHei", "Microsoft YaHei", "KaiTi", "STSong"]
    available = {font.name for font in font_manager.fontManager.ttflist}
    selected = next((font for font in preferred if font in available), None)
    if selected:
        plt.rcParams["font.sans-serif"] = [selected, "DejaVu Sans", "Arial Unicode MS", "Arial"]
    else:
        warnings.warn(
            "未检测到常用中文字体，甘特图中文可能显示为方框；建议安装 SimHei 或 Microsoft YaHei。",
            RuntimeWarning,
            stacklevel=2,
        )
        plt.rcParams["font.sans-serif"] = ["DejaVu Sans", "Arial Unicode MS", "Arial"]
    plt.rcParams["axes.unicode_minus"] = False
