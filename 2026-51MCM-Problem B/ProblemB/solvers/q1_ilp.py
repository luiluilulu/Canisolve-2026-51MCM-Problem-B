"""
Q1 精确求解 — A车间单班组, 三道工序严格串行, MILP 退化为关键路径计算.
输出两种口径: 不计初始转运 (41400s) / 计入初始转运 (41600s).
"""
from __future__ import annotations

import csv
from pathlib import Path
import re
import sys


PACKAGE_ROOT = Path(__file__).resolve().parents[1]
if str(PACKAGE_ROOT) not in sys.path:
    sys.path.insert(0, str(PACKAGE_ROOT))

from data.data_loader import ProblemBData, load_problem_b_data
from models.equipment import EquipmentUnit
from models.process import Process
from models.schedule import Q1Result, ScheduleRow
from utils.gantt import _to_chinese_label


def solve_q1(data: ProblemBData, include_initial_travel: bool = False) -> Q1Result:
    

    processes = _a_workshop_processes(data)
    if len(processes) != 3:
        raise ValueError(f"Expected 3 A-workshop operations, got {len(processes)}")

    initial_travel = 0
    if include_initial_travel:
        first_process = processes[0]
        initial_travel = max(
            data.initial_travel_seconds(
                crew=1,
                workshop=first_process.workshop,
                speed_m_per_s=_first_equipment(data, 1, requirement.equipment_type).speed_m_per_s,
            )
            for requirement in first_process.requirements
        )

    current_start = initial_travel
    schedule_rows: list[ScheduleRow] = []
    sequence = 1

    for process in processes:
        operation_end = current_start
        for requirement in process.requirements:
            equipment = _first_equipment(data, 1, requirement.equipment_type)
            duration = requirement.processing_seconds(process.workload)
            end_time = current_start + duration
            operation_end = max(operation_end, end_time)

            schedule_rows.append(
                ScheduleRow(
                    sequence=sequence,
                    equipment_id=equipment.equipment_id,
                    equipment_type=equipment.equipment_type,
                    crew=equipment.crew,
                    process_id=process.process_id,
                    process_name=process.process_name,
                    start_seconds=current_start,
                    end_seconds=end_time,
                    duration_seconds=duration,
                )
            )
            sequence += 1

        current_start = operation_end

    return Q1Result(
        include_initial_travel=include_initial_travel,
        initial_travel_seconds=initial_travel,
        makespan_seconds=current_start,
        schedule_rows=tuple(schedule_rows),
    )


def write_q1_schedule_csv(result: Q1Result, path: str | Path) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8-sig") as file:
        writer = csv.DictWriter(
            file,
            fieldnames=[
                "序号",
                "设备编号",
                "起始时间",
                "结束时间",
                "持续工作时间(s)",
                "工序编号",
            ],
        )
        writer.writeheader()
        for row in result.schedule_rows:
            writer.writerow(
                {
                    "序号": row.sequence,
                    "设备编号": _to_chinese_label(row.equipment_id),
                    "起始时间": row.start_time,
                    "结束时间": row.end_time,
                    "持续工作时间(s)": row.duration_seconds,
                    "工序编号": row.process_id,
                }
            )


def write_q1_summary(results: list[Q1Result], path: str | Path) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ["B题问题一计算结果", ""]
    for result in results:
        label = "计入初始转运" if result.include_initial_travel else "不计初始转运"
        lines.extend(
            [
                f"情形：{label}",
                f"初始转运时间：{result.initial_travel_seconds} s",
                f"最短完成时间：{result.makespan_seconds} s ({result.makespan_time})",
                "调度表：",
            ]
        )
        for row in result.schedule_rows:
            lines.append(
                f"  {row.sequence}. {row.process_id} | {row.equipment_id} | "
                f"{row.start_time}-{row.end_time} | {row.duration_seconds} s"
            )
        lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")


def print_q1_result(result: Q1Result) -> None:
    label = "计入初始转运" if result.include_initial_travel else "不计初始转运"
    print(f"[Q1] {label}: makespan = {result.makespan_seconds} s ({result.makespan_time})")
    for row in result.schedule_rows:
        print(
            f"  {row.sequence:>2}. {row.process_id:<2} {row.equipment_id:<45} "
            f"{row.start_time} -> {row.end_time} ({row.duration_seconds}s)"
        )


def run_q1(base_dir: str | Path | None = None) -> list[Q1Result]:
    base_dir = Path(base_dir) if base_dir else PACKAGE_ROOT
    data = load_problem_b_data(base_dir)
    return [
        solve_q1(data, include_initial_travel=False),
        solve_q1(data, include_initial_travel=True),
    ]


def _a_workshop_processes(data: ProblemBData) -> list[Process]:
    processes = [
        process
        for process in data.processes
        if process.workshop == "A" and process.process_id.upper().startswith("A")
    ]
    return sorted(processes, key=lambda process: _process_index(process.process_id))


def _process_index(process_id: str) -> int:
    match = re.search(r"\d+", process_id)
    if not match:
        raise ValueError(f"Cannot determine process order from {process_id!r}")
    return int(match.group(0))


def _first_equipment(data: ProblemBData, crew: int, equipment_type: str) -> EquipmentUnit:
    units = data.crew_equipment(crew, equipment_type)
    if not units:
        available = sorted(
            candidate_type
            for (candidate_crew, candidate_type), units_for_type in data.equipment_by_crew_type.items()
            if candidate_crew == crew and units_for_type
        )
        raise KeyError(f"No crew {crew} equipment found for {equipment_type!r}. Available: {available}")
    return units[0]


if __name__ == "__main__":
    base = PACKAGE_ROOT
    results_dir = base / "results"
    results = run_q1(base)
    for result in results:
        print_q1_result(result)

    write_q1_schedule_csv(results[0], results_dir / "q1_schedule_no_initial_travel.csv")
    write_q1_schedule_csv(results[1], results_dir / "q1_schedule_with_initial_travel.csv")
    write_q1_summary(results, results_dir / "q1_summary.txt")
