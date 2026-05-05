"""Model evaluation stress tests for Problem B.

The script generates several in-memory Q2 variants and compares:
1) Google OR-Tools CP-SAT (run first, without SGS hint)
2) the project solver (RKGA + SGS)

No workbook or official result file is modified. Outputs are written next to
this script for the paper's "模型评价" section.
"""
from __future__ import annotations

import argparse
import csv
from dataclasses import replace
from pathlib import Path
import sys
from time import perf_counter
from typing import Callable


ANALYSIS_DIR = Path(__file__).resolve().parent
PROJECT_DIR = ANALYSIS_DIR.parent
PACKAGE_ROOT = PROJECT_DIR / "ProblemB"
if str(PACKAGE_ROOT) not in sys.path:
    sys.path.insert(0, str(PACKAGE_ROOT))

from data.data_loader import ProblemBData, load_problem_b_data
from models.equipment import EquipmentUnit
from models.process import EquipmentRequirement, Process
from models.schedule import seconds_to_hms
from solvers.q2_cpsat import solve_q2_cpsat
from solvers.q2_sgs import solve_q2


M1 = "Automated Conveying Arm"
M2 = "Industrial Cleaning Machine"
M3 = "Precision Filling Machine"
M4 = "Automatic Sensing Multi-Function Machine"
M5 = "High-speed Polishing Machine"


class Variant:
    def __init__(
        self,
        case_id: str,
        category: str,
        description: str,
        transform: Callable[[ProblemBData], ProblemBData],
        notes: str = "",
    ) -> None:
        self.case_id = case_id
        self.category = category
        self.description = description
        self.transform = transform
        self.notes = notes


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--time-limit", type=float, default=25.0, help="CP-SAT time limit per case, seconds.")
    parser.add_argument("--workers", type=int, default=8, help="CP-SAT worker count.")
    parser.add_argument("--cases", nargs="*", help="Optional case ids to run.")
    args = parser.parse_args()

    base_data = load_problem_b_data(PACKAGE_ROOT)
    variants = _variants()
    if args.cases:
        wanted = set(args.cases)
        variants = [variant for variant in variants if variant.case_id in wanted]

    rows = []
    for index, variant in enumerate(variants, start=1):
        print(f"[{index}/{len(variants)}] {variant.case_id}: {variant.description}")
        data = variant.transform(base_data)
        rows.append(_run_case(data, variant, args.time_limit, args.workers))
        _write_csv(rows, ANALYSIS_DIR / "model_evaluation_stress_tests.csv")
        _write_markdown(rows, ANALYSIS_DIR / "model_evaluation_stress_tests.md")

    print("\nWrote:")
    print(f"  {ANALYSIS_DIR / 'model_evaluation_stress_tests.csv'}")
    print(f"  {ANALYSIS_DIR / 'model_evaluation_stress_tests.md'}")


def _run_case(
    data: ProblemBData,
    variant: Variant,
    cp_time_limit: float,
    workers: int,
) -> dict[str, object]:
    row: dict[str, object] = {
        "case_id": variant.case_id,
        "category": variant.category,
        "description": variant.description,
        "notes": variant.notes,
    }

    cp_start = perf_counter()
    try:
        cp_result = solve_q2_cpsat(
            data,
            time_limit_seconds=cp_time_limit,
            workers=workers,
            use_transit=True,
            use_hint=False,
        )
        row.update({
            "cp_status": cp_result.status_name,
            "cp_objective_seconds": cp_result.objective_seconds or "",
            "cp_objective_hms": seconds_to_hms(cp_result.objective_seconds) if cp_result.objective_seconds else "",
            "cp_best_bound_seconds": cp_result.best_bound_seconds or "",
            "cp_best_bound_hms": seconds_to_hms(cp_result.best_bound_seconds) if cp_result.best_bound_seconds else "",
            "cp_gap_ratio": f"{cp_result.solver_gap_ratio:.4%}" if cp_result.solver_gap_ratio is not None else "",
            "cp_runtime_seconds": f"{perf_counter() - cp_start:.2f}",
            "cp_validation": "；".join(cp_result.validation_messages[:2]),
        })
    except Exception as exc:  # Keep the experiment table complete.
        row.update({
            "cp_status": "ERROR",
            "cp_objective_seconds": "",
            "cp_objective_hms": "",
            "cp_best_bound_seconds": "",
            "cp_best_bound_hms": "",
            "cp_gap_ratio": "",
            "cp_runtime_seconds": f"{perf_counter() - cp_start:.2f}",
            "cp_validation": repr(exc),
        })

    model_start = perf_counter()
    try:
        model_result = solve_q2(data, optimize=True)
        row.update({
            "model_strategy": model_result.strategy_name,
            "model_makespan_seconds": model_result.makespan_seconds,
            "model_makespan_hms": model_result.makespan_time,
            "model_lower_bound_seconds": model_result.lower_bound_seconds,
            "model_lower_bound_hms": model_result.lower_bound_time,
            "model_runtime_seconds": f"{perf_counter() - model_start:.2f}",
            "model_validation": "；".join(model_result.validation_messages[:2]),
        })
    except Exception as exc:
        row.update({
            "model_strategy": "ERROR",
            "model_makespan_seconds": "",
            "model_makespan_hms": "",
            "model_lower_bound_seconds": "",
            "model_lower_bound_hms": "",
            "model_runtime_seconds": f"{perf_counter() - model_start:.2f}",
            "model_validation": repr(exc),
        })

    _add_gap_columns(row)
    return row


def _add_gap_columns(row: dict[str, object]) -> None:
    model = _as_int(row.get("model_makespan_seconds"))
    cp_obj = _as_int(row.get("cp_objective_seconds"))
    cp_bound = _as_int(row.get("cp_best_bound_seconds"))
    if model and cp_obj:
        row["model_vs_cp_objective_seconds"] = model - cp_obj
        row["model_vs_cp_objective_ratio"] = f"{(model - cp_obj) / cp_obj:.2%}"
    else:
        row["model_vs_cp_objective_seconds"] = ""
        row["model_vs_cp_objective_ratio"] = ""
    if model and cp_bound:
        row["model_vs_cp_bound_seconds"] = model - cp_bound
        row["model_vs_cp_bound_ratio"] = f"{(model - cp_bound) / cp_bound:.2%}"
    else:
        row["model_vs_cp_bound_seconds"] = ""
        row["model_vs_cp_bound_ratio"] = ""


def _as_int(value: object) -> int | None:
    if value in ("", None):
        return None
    return int(value)


def _variants() -> list[Variant]:
    return [
        Variant(
            "baseline",
            "原始数据",
            "原始 Q2 单班组五车间调度",
            lambda data: data,
            "检验正式模型在原始数据上的表现。",
        ),
        Variant(
            "add_m5",
            "设备增加",
            "班组1新增1台高速抛光机 M5",
            lambda data: _add_equipment(data, crew=1, equipment_type=M5, count=1),
            "观察主瓶颈设备扩容时，模型是否自动压缩 M5 等待。",
        ),
        Variant(
            "reduce_m2_m3",
            "设备减少",
            "班组1的M2/M3各只保留2台",
            lambda data: _reduce_equipment(_reduce_equipment(data, 1, M2, 2), 1, M3, 2),
            "观察非瓶颈设备减少后，是否出现新的局部拥堵。",
        ),
        Variant(
            "longer_d_distance",
            "距离变化",
            "所有涉及D车间的距离扩大1.8倍",
            lambda data: _scale_distances(data, lambda a, b: a == "D" or b == "D", 1.8),
            "测试转运时间显著上升时，SGS贪婪选择是否仍接近CP-SAT。",
        ),
        Variant(
            "slow_m4",
            "瓶颈变化",
            "M4自动传感多功能机效率降为60%",
            lambda data: _scale_requirement_rate(data, M4, 0.60),
            "人为将M4推向瓶颈，检查算法是否适应瓶颈类型迁移。",
        ),
        Variant(
            "swap_d4_d5",
            "流程改变",
            "交换D4与D5在D车间工序链中的先后顺序",
            _swap_d4_d5,
            "改变关键车间链结构，测试参考序列搜索的泛化性。",
        ),
    ]


def _clone(
    data: ProblemBData,
    processes: tuple[Process, ...] | None = None,
    equipment_by_crew_type: dict[tuple[int, str], tuple[EquipmentUnit, ...]] | None = None,
    distances_m: dict[tuple[str, str], float] | None = None,
) -> ProblemBData:
    return ProblemBData(
        workbook_path=data.workbook_path,
        processes=processes if processes is not None else data.processes,
        equipment_by_crew_type=equipment_by_crew_type if equipment_by_crew_type is not None else data.equipment_by_crew_type,
        distances_m=distances_m if distances_m is not None else data.distances_m,
        crew_origins=data.crew_origins,
    )


def _add_equipment(data: ProblemBData, crew: int, equipment_type: str, count: int) -> ProblemBData:
    equipment = {key: tuple(units) for key, units in data.equipment_by_crew_type.items()}
    key = (crew, equipment_type)
    units = list(equipment.get(key, ()))
    if not units:
        raise KeyError(f"No equipment to copy for {key}")
    template = units[0]
    for idx in range(1, count + 1):
        units.append(replace(
            template,
            equipment_id=f"{equipment_type}-crew{crew}-extra{idx}",
        ))
    equipment[key] = tuple(units)
    return _clone(data, equipment_by_crew_type=equipment)


def _reduce_equipment(data: ProblemBData, crew: int, equipment_type: str, keep: int) -> ProblemBData:
    equipment = {key: tuple(units) for key, units in data.equipment_by_crew_type.items()}
    key = (crew, equipment_type)
    units = equipment.get(key, ())
    if len(units) < keep:
        raise ValueError(f"Cannot keep {keep} units for {key}; only {len(units)} available")
    equipment[key] = tuple(units[:keep])
    return _clone(data, equipment_by_crew_type=equipment)


def _scale_distances(
    data: ProblemBData,
    predicate: Callable[[str, str], bool],
    factor: float,
) -> ProblemBData:
    distances = {
        pair: (distance * factor if predicate(pair[0], pair[1]) else distance)
        for pair, distance in data.distances_m.items()
    }
    return _clone(data, distances_m=distances)


def _scale_requirement_rate(data: ProblemBData, equipment_type: str, factor: float) -> ProblemBData:
    processes = []
    for process in data.processes:
        requirements = []
        for requirement in process.requirements:
            if requirement.equipment_type == equipment_type:
                requirements.append(EquipmentRequirement(
                    equipment_type=requirement.equipment_type,
                    rate_per_hour=requirement.rate_per_hour * factor,
                ))
            else:
                requirements.append(requirement)
        processes.append(replace(process, requirements=tuple(requirements)))
    return _clone(data, processes=tuple(processes))


def _swap_d4_d5(data: ProblemBData) -> ProblemBData:
    processes = []
    for process in data.processes:
        if process.process_id == "D4":
            processes.append(replace(
                process,
                process_id="D5",
                process_name=f"{process.process_name} (swapped from D4)",
            ))
        elif process.process_id == "D5":
            processes.append(replace(
                process,
                process_id="D4",
                process_name=f"{process.process_name} (swapped from D5)",
            ))
        else:
            processes.append(process)
    return _clone(data, processes=tuple(processes))


def _write_csv(rows: list[dict[str, object]], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "case_id",
        "category",
        "description",
        "cp_status",
        "cp_objective_seconds",
        "cp_objective_hms",
        "cp_best_bound_seconds",
        "cp_best_bound_hms",
        "cp_gap_ratio",
        "cp_runtime_seconds",
        "model_strategy",
        "model_makespan_seconds",
        "model_makespan_hms",
        "model_lower_bound_seconds",
        "model_lower_bound_hms",
        "model_runtime_seconds",
        "model_vs_cp_objective_seconds",
        "model_vs_cp_objective_ratio",
        "model_vs_cp_bound_seconds",
        "model_vs_cp_bound_ratio",
        "cp_validation",
        "model_validation",
        "notes",
    ]
    with path.open("w", newline="", encoding="utf-8-sig") as file:
        writer = csv.DictWriter(file, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key, "") for key in fieldnames})


def _write_markdown(rows: list[dict[str, object]], path: Path) -> None:
    lines = [
        "# 模型评价扰动测试结果",
        "",
        "说明：每个测试集均先运行 OR-Tools CP-SAT，不使用 SGS 提示；随后运行本文 RKGA+SGS 模型。所有扰动仅在内存中生成，不修改原始附件。",
        "",
        "| 测试集 | 类型 | CP-SAT状态 | CP-SAT上界 | CP-SAT下界 | 本文模型 | 与CP上界差距 | 与CP下界差距 |",
        "|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for row in rows:
        lines.append(
            "| {case} | {cat} | {status} | {cp_obj} | {cp_lb} | {model} | {gap_obj} | {gap_lb} |".format(
                case=row.get("case_id", ""),
                cat=row.get("category", ""),
                status=row.get("cp_status", ""),
                cp_obj=_fmt_time(row.get("cp_objective_seconds"), row.get("cp_objective_hms")),
                cp_lb=_fmt_time(row.get("cp_best_bound_seconds"), row.get("cp_best_bound_hms")),
                model=_fmt_time(row.get("model_makespan_seconds"), row.get("model_makespan_hms")),
                gap_obj=row.get("model_vs_cp_objective_ratio", ""),
                gap_lb=row.get("model_vs_cp_bound_ratio", ""),
            )
        )
    lines.extend([
        "",
        "## 测试集设计",
        "",
    ])
    for row in rows:
        lines.extend([
            f"- **{row.get('case_id')}**（{row.get('category')}）：{row.get('description')}",
            f"  备注：{row.get('notes')}",
        ])
    path.write_text("\n".join(lines), encoding="utf-8")


def _fmt_time(seconds: object, hms: object) -> str:
    if seconds in ("", None):
        return ""
    return f"{seconds}s ({hms})"


if __name__ == "__main__":
    main()
