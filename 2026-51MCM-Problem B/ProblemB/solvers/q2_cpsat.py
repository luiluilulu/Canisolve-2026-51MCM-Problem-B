"""
Q2 CP-SAT 完整模型验证 — 独立的 OR-Tools CP-SAT 求解器, 用于最优性证明.

不参与主流程 (main.py 不引用), 单独运行以验证 SGS 调度是否全局最优.
构建完整的 MILP: 设备指派 + 电路排序 + 协同同步 + 转运约束.
"""
from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass
from math import ceil
from pathlib import Path
import sys
from typing import Any


PACKAGE_ROOT = Path(__file__).resolve().parents[1]
if str(PACKAGE_ROOT) not in sys.path:
    sys.path.insert(0, str(PACKAGE_ROOT))

try:
    from ortools.sat.python import cp_model as _cp_model
except ImportError:  # pragma: no cover - exercised only when OR-Tools is absent.
    _cp_model = None

from data.data_loader import ProblemBData, expand_processes, load_problem_b_data
from models.constraints import check_q2_schedule
from models.equipment import EquipmentUnit
from models.process import EquipmentRequirement, Process
from models.schedule import Q2Result, Q2ScheduleRow, seconds_to_hms
from solvers.q2_sgs import SGSDecoder, solve_q2


def _require_cp_model() -> Any:
    if _cp_model is None:
        raise RuntimeError("OR-Tools is not installed. Run: pip install ortools")
    return _cp_model


@dataclass(frozen=True)
class RequirementTask:
    task_id: str
    process: Process
    requirement: EquipmentRequirement
    duration_seconds: int


@dataclass
class CpSatBuild:
    model: Any
    starts: dict[str, Any]
    process_ends: dict[str, Any]
    requirement_ends: dict[str, Any]
    presences: dict[tuple[str, str], Any]
    circuit_arcs: dict[str, dict[tuple[int, int], Any]]
    tasks: tuple[RequirementTask, ...]
    equipment_by_id: dict[str, EquipmentUnit]
    makespan: Any
    horizon: int


@dataclass(frozen=True)
class CpSatResult:
    status_name: str
    objective_seconds: int | None
    best_bound_seconds: int | None
    solver_gap_ratio: float | None
    manual_lower_bound_seconds: int
    sgs_makespan_seconds: int
    schedule_rows: tuple[Q2ScheduleRow, ...]
    validation_messages: tuple[str, ...]


def build_q2_cpsat_model(
    data: ProblemBData,
    use_transit: bool = True,
    sgs_hint: Q2Result | None = None,
    max_makespan: int | None = None,
    use_incumbent_bound: bool = True,
) -> CpSatBuild:
    cp_model = _require_cp_model()

    processes = expand_processes(data.processes)
    decoder = SGSDecoder(processes, data, crew=1)
    incumbent = sgs_hint or (solve_q2(data, optimize=True) if use_incumbent_bound else None)
    horizon = max(250000, (incumbent.makespan_seconds + 20000) if incumbent else _conservative_horizon(data, processes))

    model = cp_model.CpModel()
    tasks = _build_requirement_tasks(processes)
    equipment_by_id = _crew1_equipment_by_id(data)

    starts: dict[str, Any] = {
        process.process_id: model.new_int_var(0, horizon, f"start_{process.process_id}")
        for process in processes
    }
    process_ends: dict[str, Any] = {
        process.process_id: model.new_int_var(0, horizon, f"end_{process.process_id}")
        for process in processes
    }
    requirement_ends: dict[str, Any] = {}
    presences: dict[tuple[str, str], Any] = {}
    intervals_by_equipment: dict[str, list[Any]] = {equipment_id: [] for equipment_id in equipment_by_id}
    tasks_by_equipment: dict[str, list[RequirementTask]] = {equipment_id: [] for equipment_id in equipment_by_id}

    for task in tasks:
        end_var = model.new_int_var(0, horizon, f"end_{_safe_id(task.task_id)}")
        requirement_ends[task.task_id] = end_var
        model.add(end_var == starts[task.process.process_id] + task.duration_seconds)
        model.add(process_ends[task.process.process_id] >= end_var)

        candidate_units = data.crew_equipment(1, task.requirement.equipment_type)
        if not candidate_units:
            raise KeyError(f"No crew 1 equipment for {task.requirement.equipment_type!r}")

        task_presences = []
        for unit in candidate_units:
            presence = model.new_bool_var(f"x_{_safe_id(task.task_id)}_{_safe_id(unit.equipment_id)}")
            interval = model.new_optional_interval_var(
                starts[task.process.process_id],
                task.duration_seconds,
                end_var,
                presence,
                f"iv_{_safe_id(task.task_id)}_{_safe_id(unit.equipment_id)}",
            )
            presences[(task.task_id, unit.equipment_id)] = presence
            intervals_by_equipment[unit.equipment_id].append(interval)
            tasks_by_equipment[unit.equipment_id].append(task)
            task_presences.append(presence)
        model.add_exactly_one(task_presences)

    for process in processes:
        process_task_ends = [
            requirement_ends[_task_id(process.process_id, requirement.equipment_type)]
            for requirement in process.requirements
        ]
        model.add_max_equality(process_ends[process.process_id], process_task_ends)
        model.add(starts[process.process_id] >= _minimum_initial_ready(data, process))

    _add_precedence_constraints(model, processes, starts, process_ends)

    circuit_arcs: dict[str, dict[tuple[int, int], Any]] = {}
    for equipment_id, intervals in intervals_by_equipment.items():
        if intervals:
            model.add_no_overlap(intervals)
        if use_transit and tasks_by_equipment[equipment_id]:
            circuit_arcs[equipment_id] = _add_equipment_circuit(
                model,
                data,
                equipment_by_id[equipment_id],
                tasks_by_equipment[equipment_id],
                starts,
                requirement_ends,
                presences,
            )

    makespan = model.new_int_var(0, horizon, "makespan")
    model.add_max_equality(makespan, list(process_ends.values()))
    if max_makespan is not None:
        model.add(makespan <= max_makespan)
    elif incumbent is not None:
        model.add(makespan <= incumbent.makespan_seconds)
    model.minimize(makespan)

    if sgs_hint is not None:
        _add_solution_hint(model, sgs_hint, starts, process_ends, requirement_ends, presences, circuit_arcs, tasks)

    return CpSatBuild(
        model=model,
        starts=starts,
        process_ends=process_ends,
        requirement_ends=requirement_ends,
        presences=presences,
        circuit_arcs=circuit_arcs,
        tasks=tasks,
        equipment_by_id=equipment_by_id,
        makespan=makespan,
        horizon=horizon,
    )


def solve_q2_cpsat(
    data: ProblemBData,
    time_limit_seconds: float = 60.0,
    workers: int = 8,
    use_transit: bool = True,
    use_hint: bool = True,
    max_makespan: int | None = None,
) -> CpSatResult:
    cp_model = _require_cp_model()

    sgs_result = solve_q2(data, optimize=True) if use_hint else None
    build = build_q2_cpsat_model(
        data,
        use_transit=use_transit,
        sgs_hint=sgs_result,
        max_makespan=max_makespan,
        use_incumbent_bound=use_hint,
    )

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = time_limit_seconds
    solver.parameters.num_search_workers = workers
    solver.parameters.log_search_progress = False
    solver.parameters.random_seed = 51

    status = solver.solve(build.model)
    status_name = solver.status_name(status)
    manual_lower_bound = SGSDecoder(expand_processes(data.processes), data, crew=1).lower_bound_seconds()

    objective: int | None = None
    best_bound: int | None = None
    solver_gap: float | None = None
    rows: tuple[Q2ScheduleRow, ...] = ()
    validation_messages: tuple[str, ...] = (f"CP-SAT status: {status_name}",)

    if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        objective = int(round(solver.objective_value))
        best_bound = int(ceil(solver.best_objective_bound))
        if objective:
            solver_gap = max(0.0, (objective - best_bound) / objective)
        rows = _extract_schedule_rows(data, build, solver)
        ok, messages = check_q2_schedule(rows, expand_processes(data.processes), data)
        validation_messages = tuple(messages if not ok else ["Q2 CP-SAT schedule passed all feasibility checks."])
    elif status == cp_model.UNKNOWN:
        bound = solver.best_objective_bound
        best_bound = int(ceil(bound)) if bound > 0 else None
    elif status in (cp_model.INFEASIBLE, cp_model.MODEL_INVALID):
        bound = solver.best_objective_bound
        best_bound = int(ceil(bound)) if bound > 0 else None

    return CpSatResult(
        status_name=status_name,
        objective_seconds=objective,
        best_bound_seconds=best_bound,
        solver_gap_ratio=solver_gap,
        manual_lower_bound_seconds=manual_lower_bound,
        sgs_makespan_seconds=sgs_result.makespan_seconds if sgs_result else 0,
        schedule_rows=rows,
        validation_messages=validation_messages,
    )


def write_cpsat_outputs(result: CpSatResult, results_dir: Path, prefix: str = "q2_cpsat") -> None:
    results_dir.mkdir(parents=True, exist_ok=True)
    summary_lines = [
        "B题问题二 CP-SAT 交叉验证",
        "",
        f"状态：{result.status_name}",
        f"SGS当前上界：{result.sgs_makespan_seconds} s ({seconds_to_hms(result.sgs_makespan_seconds)})",
        f"组合理论下界：{result.manual_lower_bound_seconds} s ({seconds_to_hms(result.manual_lower_bound_seconds)})",
    ]
    if result.objective_seconds is not None:
        summary_lines.append(f"CP-SAT最好上界：{result.objective_seconds} s ({seconds_to_hms(result.objective_seconds)})")
    if result.best_bound_seconds is not None:
        summary_lines.append(f"CP-SAT最好下界：{result.best_bound_seconds} s ({seconds_to_hms(result.best_bound_seconds)})")
    if result.solver_gap_ratio is not None:
        summary_lines.append(f"CP-SAT内部gap：{result.solver_gap_ratio:.2%}")
    if result.objective_seconds is not None:
        summary_lines.append(
            f"相对组合理论下界gap：{(result.objective_seconds - result.manual_lower_bound_seconds) / result.manual_lower_bound_seconds:.2%}"
        )
    summary_lines.extend(["", "可行性检查："])
    summary_lines.extend(f"- {message}" for message in result.validation_messages)
    (results_dir / f"{prefix}_summary.txt").write_text("\n".join(summary_lines), encoding="utf-8")

    if result.schedule_rows:
        with (results_dir / f"{prefix}_schedule.csv").open("w", newline="", encoding="utf-8-sig") as file:
            writer = csv.DictWriter(
                file,
                fieldnames=[
                    "序号",
                    "设备编号",
                    "开始时间",
                    "结束时间",
                    "持续时间(s)",
                    "工序编号",
                    "车间",
                    "本次转运(s)",
                ],
            )
            writer.writeheader()
            for row in result.schedule_rows:
                writer.writerow(
                    {
                        "序号": row.sequence,
                        "设备编号": row.equipment_id,
                        "开始时间": row.start_time,
                        "结束时间": row.end_time,
                        "持续时间(s)": row.duration_seconds,
                        "工序编号": row.process_id,
                        "车间": row.workshop,
                        "本次转运(s)": row.transit_seconds,
                    }
                )


def print_cpsat_result(result: CpSatResult) -> None:
    print(f"[Q2-CP-SAT] status = {result.status_name}")
    print(f"  SGS incumbent: {result.sgs_makespan_seconds} s ({seconds_to_hms(result.sgs_makespan_seconds)})")
    print(f"  manual LB:     {result.manual_lower_bound_seconds} s ({seconds_to_hms(result.manual_lower_bound_seconds)})")
    if result.objective_seconds is not None:
        print(f"  best UB:       {result.objective_seconds} s ({seconds_to_hms(result.objective_seconds)})")
    if result.best_bound_seconds is not None:
        print(f"  best bound:    {result.best_bound_seconds} s ({seconds_to_hms(result.best_bound_seconds)})")
    if result.solver_gap_ratio is not None:
        print(f"  solver gap:    {result.solver_gap_ratio:.2%}")
    if result.objective_seconds is not None:
        gap = (result.objective_seconds - result.manual_lower_bound_seconds) / result.manual_lower_bound_seconds
        print(f"  vs manual LB:  {gap:.2%}")
    for message in result.validation_messages[:5]:
        print(f"  - {message}")


def _build_requirement_tasks(processes: tuple[Process, ...]) -> tuple[RequirementTask, ...]:
    tasks: list[RequirementTask] = []
    for process in processes:
        for requirement in process.requirements:
            tasks.append(
                RequirementTask(
                    task_id=_task_id(process.process_id, requirement.equipment_type),
                    process=process,
                    requirement=requirement,
                    duration_seconds=requirement.processing_seconds(process.workload),
                )
            )
    return tuple(tasks)


def _task_id(process_id: str, equipment_type: str) -> str:
    return f"{process_id}::{equipment_type}"


def _safe_id(value: str) -> str:
    return "".join(char if char.isalnum() else "_" for char in value)


def _crew1_equipment_by_id(data: ProblemBData) -> dict[str, EquipmentUnit]:
    return {
        unit.equipment_id: unit
        for (crew, _), units in data.equipment_by_crew_type.items()
        if crew == 1
        for unit in units
    }


def _add_precedence_constraints(
    model: Any,
    processes: tuple[Process, ...],
    starts: dict[str, Any],
    process_ends: dict[str, Any],
) -> None:
    by_workshop: dict[str, list[Process]] = {}
    for process in processes:
        by_workshop.setdefault(process.workshop, []).append(process)
    for workshop_processes in by_workshop.values():
        ordered = sorted(workshop_processes, key=lambda item: item.seq_index)
        for previous, current in zip(ordered, ordered[1:]):
            model.add(starts[current.process_id] >= process_ends[previous.process_id])


def _add_equipment_circuit(
    model: Any,
    data: ProblemBData,
    equipment: EquipmentUnit,
    tasks: list[RequirementTask],
    starts: dict[str, Any],
    requirement_ends: dict[str, Any],
    presences: dict[tuple[str, str], Any],
) -> dict[tuple[int, int], Any]:
    arcs = []
    arc_lits: dict[tuple[int, int], Any] = {}
    origin = data.crew_origins[equipment.crew]

    used_literals = [presences[(task.task_id, equipment.equipment_id)] for task in tasks]
    unused = model.new_bool_var(f"unused_{_safe_id(equipment.equipment_id)}")
    model.add(sum(used_literals) == 0).OnlyEnforceIf(unused)
    model.add(sum(used_literals) >= 1).OnlyEnforceIf(unused.Not())
    arcs.append((0, 0, unused))
    arc_lits[(0, 0)] = unused

    for i, task_i in enumerate(tasks, start=1):
        presence_i = presences[(task_i.task_id, equipment.equipment_id)]
        self_loop = presence_i.Not()
        arcs.append((i, i, self_loop))

        start_lit = model.new_bool_var(f"arc_0_{i}_{_safe_id(equipment.equipment_id)}")
        end_lit = model.new_bool_var(f"arc_{i}_0_{_safe_id(equipment.equipment_id)}")
        arcs.append((0, i, start_lit))
        arcs.append((i, 0, end_lit))
        arc_lits[(0, i)] = start_lit
        arc_lits[(i, 0)] = end_lit
        model.add_implication(start_lit, presence_i)
        model.add_implication(end_lit, presence_i)

        initial_travel = int(ceil(data.distance_m(origin, task_i.process.workshop) / equipment.speed_m_per_s))
        model.add(starts[task_i.process.process_id] >= initial_travel).OnlyEnforceIf(start_lit)

    for i, task_i in enumerate(tasks, start=1):
        presence_i = presences[(task_i.task_id, equipment.equipment_id)]
        for j, task_j in enumerate(tasks, start=1):
            if i == j:
                continue
            presence_j = presences[(task_j.task_id, equipment.equipment_id)]
            lit = model.new_bool_var(f"arc_{i}_{j}_{_safe_id(equipment.equipment_id)}")
            arcs.append((i, j, lit))
            arc_lits[(i, j)] = lit
            model.add_implication(lit, presence_i)
            model.add_implication(lit, presence_j)
            transit = _transit_seconds(data, task_i.process.workshop, task_j.process.workshop, equipment)
            model.add(
                starts[task_j.process.process_id] >= requirement_ends[task_i.task_id] + transit
            ).OnlyEnforceIf(lit)

    model.add_circuit(arcs)
    return arc_lits


def _minimum_initial_ready(data: ProblemBData, process: Process) -> int:
    origin = data.crew_origins[1]
    ready_times = []
    for requirement in process.requirements:
        units = data.crew_equipment(1, requirement.equipment_type)
        ready_times.append(
            min(int(ceil(data.distance_m(origin, process.workshop) / unit.speed_m_per_s)) for unit in units)
        )
    return max(ready_times, default=0)


def _conservative_horizon(data: ProblemBData, processes: tuple[Process, ...]) -> int:
    """Safe CP-SAT horizon used when no SGS incumbent is provided."""

    total_requirement_work = sum(
        requirement.processing_seconds(process.workload)
        for process in processes
        for requirement in process.requirements
    )
    max_distance = max(data.distances_m.values(), default=0.0)
    requirement_count = sum(len(process.requirements) for process in processes)
    min_speed = min(
        (unit.speed_m_per_s for units in data.equipment_by_crew_type.values() for unit in units),
        default=2.0,
    )
    slowest_trip = int(ceil(max_distance / min_speed)) if min_speed else 0
    travel_allowance = slowest_trip * (requirement_count + len(processes) + 5)
    return max(300000, total_requirement_work + travel_allowance + 10000)


def _transit_seconds(data: ProblemBData, origin: str, destination: str, equipment: EquipmentUnit) -> int:
    if origin == destination:
        return 0
    return int(ceil(data.distance_m(origin, destination) / equipment.speed_m_per_s))


def _add_solution_hint(
    model: Any,
    result: Q2Result,
    starts: dict[str, Any],
    process_ends: dict[str, Any],
    requirement_ends: dict[str, Any],
    presences: dict[tuple[str, str], Any],
    circuit_arcs: dict[str, dict[tuple[int, int], Any]],
    tasks: tuple[RequirementTask, ...],
) -> None:
    rows_by_process: dict[str, list[Q2ScheduleRow]] = {}
    for row in result.schedule_rows:
        rows_by_process.setdefault(row.process_id, []).append(row)

    for process_id, rows in rows_by_process.items():
        start = min(row.start_seconds for row in rows)
        end = max(row.end_seconds for row in rows)
        model.add_hint(starts[process_id], start)
        model.add_hint(process_ends[process_id], end)

    row_by_task: dict[str, Q2ScheduleRow] = {}
    for row in result.schedule_rows:
        task_id = _task_id(row.process_id, row.equipment_type)
        row_by_task[task_id] = row
        if task_id in requirement_ends:
            model.add_hint(requirement_ends[task_id], row.end_seconds)

    for (task_id, equipment_id), presence in presences.items():
        assigned = row_by_task.get(task_id)
        model.add_hint(presence, int(assigned is not None and assigned.equipment_id == equipment_id))

    for equipment_id, arcs in circuit_arcs.items():
        equipment_tasks = [
            task for task in tasks
            if (task.task_id, equipment_id) in presences
            and task.task_id in row_by_task
            and row_by_task[task.task_id].equipment_id == equipment_id
        ]
        ordered = sorted(equipment_tasks, key=lambda task: (row_by_task[task.task_id].start_seconds, task.task_id))
        selected_arcs = set()
        if not ordered:
            selected_arcs.add((0, 0))
        else:
            index_by_task = {task.task_id: index for index, task in enumerate(
                [task for task in tasks if (task.task_id, equipment_id) in presences],
                start=1,
            )}
            selected_arcs.add((0, index_by_task[ordered[0].task_id]))
            for previous, current in zip(ordered, ordered[1:]):
                selected_arcs.add((index_by_task[previous.task_id], index_by_task[current.task_id]))
            selected_arcs.add((index_by_task[ordered[-1].task_id], 0))

        for arc, literal in arcs.items():
            model.add_hint(literal, int(arc in selected_arcs))


def _extract_schedule_rows(data: ProblemBData, build: CpSatBuild, solver: Any) -> tuple[Q2ScheduleRow, ...]:
    rows: list[Q2ScheduleRow] = []
    for task in build.tasks:
        assigned_unit = None
        for unit in data.crew_equipment(1, task.requirement.equipment_type):
            if solver.boolean_value(build.presences[(task.task_id, unit.equipment_id)]):
                assigned_unit = unit
                break
        if assigned_unit is None:
            raise RuntimeError(f"No assigned equipment found for {task.task_id}")
        start = solver.value(build.starts[task.process.process_id])
        finish = solver.value(build.requirement_ends[task.task_id])
        rows.append(
            Q2ScheduleRow(
                sequence=0,
                equipment_id=assigned_unit.equipment_id,
                equipment_type=assigned_unit.equipment_type,
                crew=assigned_unit.crew,
                workshop=task.process.workshop,
                process_id=task.process.process_id,
                process_name=task.process.process_name,
                start_seconds=start,
                end_seconds=finish,
                duration_seconds=task.duration_seconds,
                transit_seconds=0,
                previous_location="",
            )
        )

    by_equipment: dict[str, list[Q2ScheduleRow]] = {}
    for row in rows:
        by_equipment.setdefault(row.equipment_id, []).append(row)

    completed_rows: list[Q2ScheduleRow] = []
    for equipment_id, equipment_rows in by_equipment.items():
        unit = build.equipment_by_id[equipment_id]
        previous_location = data.crew_origins[unit.crew]
        for row in sorted(equipment_rows, key=lambda item: (item.start_seconds, item.end_seconds, item.process_id)):
            transit = _transit_seconds(data, previous_location, row.workshop, unit)
            completed_rows.append(
                Q2ScheduleRow(
                    sequence=0,
                    equipment_id=row.equipment_id,
                    equipment_type=row.equipment_type,
                    crew=row.crew,
                    workshop=row.workshop,
                    process_id=row.process_id,
                    process_name=row.process_name,
                    start_seconds=row.start_seconds,
                    end_seconds=row.end_seconds,
                    duration_seconds=row.duration_seconds,
                    transit_seconds=transit,
                    previous_location=previous_location,
                )
            )
            previous_location = row.workshop

    ordered = sorted(completed_rows, key=lambda row: (row.start_seconds, row.end_seconds, row.equipment_id))
    return tuple(
        Q2ScheduleRow(
            sequence=index,
            equipment_id=row.equipment_id,
            equipment_type=row.equipment_type,
            crew=row.crew,
            workshop=row.workshop,
            process_id=row.process_id,
            process_name=row.process_name,
            start_seconds=row.start_seconds,
            end_seconds=row.end_seconds,
            duration_seconds=row.duration_seconds,
            transit_seconds=row.transit_seconds,
            previous_location=row.previous_location,
        )
        for index, row in enumerate(ordered, start=1)
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run CP-SAT cross validation for Problem B Q2.")
    parser.add_argument("--time-limit", type=float, default=60.0, help="CP-SAT time limit in seconds.")
    parser.add_argument("--workers", type=int, default=8, help="Number of CP-SAT workers.")
    parser.add_argument("--no-transit", action="store_true", help="Disable Circuit transition constraints.")
    parser.add_argument("--no-hint", action="store_true", help="Disable SGS warm-start hints.")
    parser.add_argument("--max-makespan", type=int, default=None, help="Optional feasibility cap on makespan.")
    parser.add_argument("--no-write", action="store_true", help="Do not write result files.")
    return parser.parse_args()


def main() -> int:
    if _cp_model is None:
        print("OR-Tools is not installed. Install it with: pip install ortools", file=sys.stderr)
        return 2

    args = parse_args()
    data = load_problem_b_data(PACKAGE_ROOT)
    result = solve_q2_cpsat(
        data,
        time_limit_seconds=args.time_limit,
        workers=args.workers,
        use_transit=not args.no_transit,
        use_hint=not args.no_hint,
        max_makespan=args.max_makespan,
    )
    print_cpsat_result(result)
    if not args.no_write:
        suffix = "no_transit" if args.no_transit else "full"
        write_cpsat_outputs(result, PACKAGE_ROOT / "results", prefix=f"q2_cpsat_{suffix}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

