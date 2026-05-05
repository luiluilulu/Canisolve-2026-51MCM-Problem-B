"""
Q3 双班组调度求解器 — 瓶颈班组分配 + 小规模 RKGA + SGS 解码.

核心要素:
  CrewAssignment:  枚举 M4/M5 任务到两个班组的分配方案 (经负载均衡剪枝)
  Q3SGSDecoder:    双班组 SGS 解码器, 支持跨班组协同同步开工
  solve_q3:        组合局部搜索 + RKGA 参考序列, 外层枚举分配, 内层求解

Q3 瓶颈结构:  M4/M5 各2台 → 设备竞争缓解, 主瓶颈转为 C车间串行链 (123844s).
因此 Q3 使用 60×80 小规模 RKGA, 候选达到下界即早停.
"""
from __future__ import annotations

import csv
from dataclasses import dataclass
from itertools import product
from math import ceil
from pathlib import Path
import sys
import time


PACKAGE_ROOT = Path(__file__).resolve().parents[1]
if str(PACKAGE_ROOT) not in sys.path:
    sys.path.insert(0, str(PACKAGE_ROOT))

from data.data_loader import ProblemBData, expand_processes, load_problem_b_data
from models.constraints import check_q3_schedule
from models.equipment import EquipmentUnit
from models.process import EquipmentRequirement, Process
from models.schedule import Q3Result, Q3ScheduleRow
from solvers.q3_random_key_ga import (
    generate_q3_random_key_reference_orders,
    write_q3_random_key_ga_candidates,
)
from solvers.sequence_tools import BOTTLENECK_TYPES, HIGH_SPEED_POLISHER, bottleneck_score
from utils.gantt import _to_chinese_label


@dataclass(frozen=True)
class PriorityWeights:
    chain: float = 1.15
    bottleneck: float = 0.75
    highspeed: float = 0.45
    duration: float = 0.30
    earliest: float = 0.25
    completion: float = 0.15


@dataclass(frozen=True)
class BottleneckTask:
    process_id: str
    equipment_type: str
    workshop: str
    duration_seconds: int


@dataclass(frozen=True)
class CrewAssignment:
    name: str
    bottleneck_crews: tuple[tuple[str, str, int], ...]
    score: float = 0.0

    def as_dict(self) -> dict[tuple[str, str], int]:
        return {
            (process_id, equipment_type): crew
            for process_id, equipment_type, crew in self.bottleneck_crews
        }


@dataclass(frozen=True)
class RequirementChoice:
    requirement: EquipmentRequirement
    equipment: EquipmentUnit
    ready_seconds: int
    transit_seconds: int
    duration_seconds: int
    previous_location: str


@dataclass(frozen=True)
class Assignment:
    process: Process
    choices: tuple[RequirementChoice, ...]
    start_seconds: int
    completion_seconds: int
    total_transit_seconds: int
    total_wait_seconds: int


@dataclass(frozen=True)
class CandidateScore:
    result: Q3Result
    elapsed_seconds: float


class Q3SGSDecoder:
    """Serial schedule generator for the two-crew Problem B Q3 scenario."""

    def __init__(self, processes: tuple[Process, ...], data: ProblemBData) -> None:
        self.processes = tuple(sorted(processes, key=lambda item: (item.workshop, item.seq_index)))
        self.data = data
        self.process_by_id = {process.process_id: process for process in self.processes}
        self.predecessor = self._build_predecessors()
        self.max_chain_remaining = max((process.chain_remaining for process in self.processes), default=1)
        self.max_duration = max(
            (
                max(requirement.processing_seconds(process.workload) for requirement in process.requirements)
                for process in self.processes
            ),
            default=1,
        )
        self.horizon_scale = max(sum(self._process_duration(process) for process in self.processes), 1)
        self.equipment_by_id = {
            unit.equipment_id: unit
            for units in data.equipment_by_crew_type.values()
            for unit in units
        }

    def decode(
        self,
        crew_assignment: CrewAssignment,
        priority_weights: PriorityWeights | None = None,
        strategy_name: str = "Q3-SGS",
        process_order: tuple[str, ...] | None = None,
    ) -> Q3Result:
        weights = priority_weights or PriorityWeights()
        order_rank = {process_id: rank for rank, process_id in enumerate(process_order or ())}
        assignment_map = crew_assignment.as_dict()
        equipment_available_at = {equipment_id: 0 for equipment_id in self.equipment_by_id}
        equipment_location = {
            equipment_id: self.data.crew_origins[unit.crew]
            for equipment_id, unit in self.equipment_by_id.items()
        }
        process_completion: dict[str, int] = {}
        done: set[str] = set()
        rows: list[Q3ScheduleRow] = []

        while len(done) < len(self.processes):
            candidates = self._ready_processes(done)
            if not candidates:
                missing = sorted(set(self.process_by_id) - done)
                raise RuntimeError(f"No ready process found; remaining: {missing}")

            assignments = [
                self._best_assignment(
                    process,
                    equipment_available_at,
                    equipment_location,
                    process_completion,
                    assignment_map,
                )
                for process in candidates
            ]
            if order_rank:
                selected = min(
                    assignments,
                    key=lambda assignment: (
                        order_rank.get(assignment.process.process_id, len(order_rank) + 999),
                        assignment.completion_seconds,
                        assignment.total_wait_seconds,
                        assignment.total_transit_seconds,
                        assignment.process.process_id,
                    ),
                )
            else:
                selected = max(
                    assignments,
                    key=lambda assignment: (
                        self._priority(assignment, weights),
                        -assignment.completion_seconds,
                        -assignment.total_wait_seconds,
                        -assignment.total_transit_seconds,
                        assignment.process.process_id,
                    ),
                )

            for choice in selected.choices:
                finish = selected.start_seconds + choice.duration_seconds
                rows.append(
                    Q3ScheduleRow(
                        sequence=len(rows) + 1,
                        equipment_id=choice.equipment.equipment_id,
                        equipment_type=choice.equipment.equipment_type,
                        crew=choice.equipment.crew,
                        workshop=selected.process.workshop,
                        process_id=selected.process.process_id,
                        process_name=selected.process.process_name,
                        start_seconds=selected.start_seconds,
                        end_seconds=finish,
                        duration_seconds=choice.duration_seconds,
                        transit_seconds=choice.transit_seconds,
                        previous_location=choice.previous_location,
                    )
                )
                equipment_available_at[choice.equipment.equipment_id] = finish
                equipment_location[choice.equipment.equipment_id] = selected.process.workshop

            process_completion[selected.process.process_id] = selected.completion_seconds
            done.add(selected.process.process_id)

        ordered_rows = self._renumber_rows(rows)
        lower_bound = self.lower_bound_seconds()
        ok, validation_messages = check_q3_schedule(ordered_rows, self.processes, self.data)
        if ok:
            validation_messages = ["Q3 schedule passed all feasibility checks."]

        return Q3Result(
            makespan_seconds=max(row.end_seconds for row in ordered_rows),
            schedule_rows=ordered_rows,
            lower_bound_seconds=lower_bound,
            validation_messages=tuple(validation_messages),
            strategy_name=strategy_name,
            assignment_name=crew_assignment.name,
        )

    def lower_bound_seconds(self) -> int:
        return max(self._workshop_chain_lower_bound(), self._resource_workload_lower_bound())

    def _workshop_chain_lower_bound(self) -> int:
        bound = 0
        for workshop_processes in self._processes_by_workshop().values():
            first_process = workshop_processes[0]
            initial_ready = self._minimum_initial_ready(first_process)
            chain_duration = sum(self._process_duration(process) for process in workshop_processes)
            bound = max(bound, initial_ready + chain_duration)
        return bound

    def _resource_workload_lower_bound(self) -> int:
        busy_by_type: dict[str, int] = {}
        for process in self.processes:
            for requirement in process.requirements:
                busy_by_type.setdefault(requirement.equipment_type, 0)
                busy_by_type[requirement.equipment_type] += requirement.processing_seconds(process.workload)

        bound = 0
        for equipment_type, busy_time in busy_by_type.items():
            units = self._equipment_units(equipment_type, crews=(1, 2))
            if units:
                bound = max(bound, int(ceil(busy_time / len(units))))
        return bound

    def _build_predecessors(self) -> dict[str, str | None]:
        predecessor: dict[str, str | None] = {}
        for workshop_processes in self._processes_by_workshop().values():
            ordered = sorted(workshop_processes, key=lambda item: item.seq_index)
            for index, process in enumerate(ordered):
                predecessor[process.process_id] = ordered[index - 1].process_id if index else None
        return predecessor

    def _ready_processes(self, done: set[str]) -> list[Process]:
        ready = []
        for process in self.processes:
            if process.process_id in done:
                continue
            previous = self.predecessor[process.process_id]
            if previous is None or previous in done:
                ready.append(process)
        return ready

    def _best_assignment(
        self,
        process: Process,
        equipment_available_at: dict[str, int],
        equipment_location: dict[str, str],
        process_completion: dict[str, int],
        assignment_map: dict[tuple[str, str], int],
    ) -> Assignment:
        predecessor_id = self.predecessor[process.process_id]
        predecessor_completion = process_completion.get(predecessor_id, 0) if predecessor_id else 0
        options_by_requirement: list[list[RequirementChoice]] = []

        for requirement in process.requirements:
            assigned_crew = assignment_map.get((process.process_id, requirement.equipment_type))
            crews = (assigned_crew,) if assigned_crew else (1, 2)
            units = self._equipment_units(requirement.equipment_type, crews=crews)
            if not units:
                raise KeyError(f"No equipment for {requirement.equipment_type!r}, crews={crews}")
            duration = requirement.processing_seconds(process.workload)
            options: list[RequirementChoice] = []
            for unit in units:
                previous_location = equipment_location[unit.equipment_id]
                transit = self._transit_seconds(previous_location, process.workshop, unit)
                ready = equipment_available_at[unit.equipment_id] + transit
                options.append(
                    RequirementChoice(
                        requirement=requirement,
                        equipment=unit,
                        ready_seconds=ready,
                        transit_seconds=transit,
                        duration_seconds=duration,
                        previous_location=previous_location,
                    )
                )
            options_by_requirement.append(options)

        best: Assignment | None = None
        best_key: tuple[int, int, int, tuple[str, ...]] | None = None
        for choices in product(*options_by_requirement):
            equipment_ids = tuple(choice.equipment.equipment_id for choice in choices)
            if len(set(equipment_ids)) != len(equipment_ids):
                continue
            start = max(predecessor_completion, *(choice.ready_seconds for choice in choices))
            completion = max(start + choice.duration_seconds for choice in choices)
            total_transit = sum(choice.transit_seconds for choice in choices)
            total_wait = sum(start - choice.ready_seconds for choice in choices)
            key = (completion, total_wait, total_transit, equipment_ids)
            if best_key is None or key < best_key:
                best_key = key
                best = Assignment(
                    process=process,
                    choices=tuple(choices),
                    start_seconds=start,
                    completion_seconds=completion,
                    total_transit_seconds=total_transit,
                    total_wait_seconds=total_wait,
                )

        if best is None:
            raise RuntimeError(f"Cannot assign equipment for {process.process_id}")
        return best

    def _priority(self, assignment: Assignment, weights: PriorityWeights) -> float:
        process = assignment.process
        equipment_types = {requirement.equipment_type for requirement in process.requirements}
        chain = process.chain_remaining / self.max_chain_remaining
        bottleneck = 1.0 if equipment_types & BOTTLENECK_TYPES else 0.0
        highspeed = 1.0 if HIGH_SPEED_POLISHER in equipment_types else 0.0
        duration = self._process_duration(process) / self.max_duration
        earliest = assignment.start_seconds / self.horizon_scale
        completion = assignment.completion_seconds / self.horizon_scale
        return (
            weights.chain * chain
            + weights.bottleneck * bottleneck
            + weights.highspeed * highspeed
            + weights.duration * duration
            - weights.earliest * earliest
            - weights.completion * completion
        )

    def _process_duration(self, process: Process) -> int:
        return max(requirement.processing_seconds(process.workload) for requirement in process.requirements)

    def _minimum_initial_ready(self, process: Process) -> int:
        ready_times = []
        for requirement in process.requirements:
            units = self._equipment_units(requirement.equipment_type, crews=(1, 2))
            if not units:
                continue
            ready_times.append(
                min(
                    self._transit_seconds(self.data.crew_origins[unit.crew], process.workshop, unit)
                    for unit in units
                )
            )
        return max(ready_times, default=0)

    def _equipment_units(self, equipment_type: str, crews: tuple[int, ...]) -> tuple[EquipmentUnit, ...]:
        units: list[EquipmentUnit] = []
        for crew in crews:
            units.extend(self.data.crew_equipment(crew, equipment_type))
        return tuple(units)

    def _transit_seconds(self, origin: str, destination: str, unit: EquipmentUnit) -> int:
        if origin == destination:
            return 0
        return int(ceil(self.data.distance_m(origin, destination) / unit.speed_m_per_s))

    def _processes_by_workshop(self) -> dict[str, list[Process]]:
        by_workshop: dict[str, list[Process]] = {}
        for process in self.processes:
            by_workshop.setdefault(process.workshop, []).append(process)
        for workshop_processes in by_workshop.values():
            workshop_processes.sort(key=lambda item: item.seq_index)
        return by_workshop

    def _renumber_rows(self, rows: list[Q3ScheduleRow]) -> tuple[Q3ScheduleRow, ...]:
        ordered = sorted(rows, key=lambda row: (row.start_seconds, row.end_seconds, row.equipment_id))
        return tuple(
            Q3ScheduleRow(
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


def generate_crew_assignments(
    processes: tuple[Process, ...],
    data: ProblemBData,
    limit: int = 500,
) -> tuple[CrewAssignment, ...]:
    tasks = _bottleneck_tasks(processes)
    candidates: list[CrewAssignment] = []
    for crews in product((1, 2), repeat=len(tasks)):
        if not _passes_load_balance(tasks, crews):
            continue
        if not _passes_long_task_balance(tasks, crews):
            continue
        score = _assignment_score(tasks, crews, data)
        assignment_items = tuple(
            (task.process_id, task.equipment_type, crew)
            for task, crew in zip(tasks, crews)
        )
        candidates.append(CrewAssignment(name="", bottleneck_crews=assignment_items, score=score))
    if not candidates and tasks:
        for crews in product((1, 2), repeat=len(tasks)):
            score = _assignment_score(tasks, crews, data)
            assignment_items = tuple(
                (task.process_id, task.equipment_type, crew)
                for task, crew in zip(tasks, crews)
            )
            candidates.append(CrewAssignment(name="", bottleneck_crews=assignment_items, score=score))

    candidates.sort(key=lambda item: (item.score, item.bottleneck_crews))
    limited = candidates[:limit]
    return tuple(
        CrewAssignment(
            name=f"瓶颈分配候选{index:03d}",
            bottleneck_crews=assignment.bottleneck_crews,
            score=assignment.score,
        )
        for index, assignment in enumerate(limited, start=1)
    )


def solve_q3(
    data: ProblemBData,
    max_assignments: int = 500,
    local_search_top: int = 40,
    random_key_top_assignments: int = 5,
    random_key_log_path: str | Path | None = PACKAGE_ROOT / "results" / "q3_random_key_ga_candidates.csv",
) -> Q3Result:
    processes = expand_processes(data.processes)
    decoder = Q3SGSDecoder(processes, data)
    assignments = generate_crew_assignments(processes, data, limit=max_assignments)
    if not assignments:
        bottleneck_task_count = len(_bottleneck_tasks(processes))
        raise RuntimeError(
            "No Q3 crew assignment candidate generated. "
            f"Detected {bottleneck_task_count} bottleneck equipment requirements. "
            "If this is 0, check whether equipment names were normalized from the workbook."
        )

    baseline_scores: list[CandidateScore] = []
    for assignment in assignments:
        started = time.perf_counter()
        result = decoder.decode(assignment, strategy_name="Q3-SGS基线")
        baseline_scores.append(CandidateScore(result=result, elapsed_seconds=time.perf_counter() - started))

    feasible_baselines = [score for score in baseline_scores if _is_feasible(score.result)]
    pool = feasible_baselines or baseline_scores
    pool.sort(key=lambda item: _score(item.result))

    candidates = [score.result for score in pool[:local_search_top]]
    assignment_by_name = {assignment.name: assignment for assignment in assignments}
    for score in pool[:local_search_top]:
        assignment = assignment_by_name[score.result.assignment_name]
        candidates.extend(q3_local_search(decoder, assignment))

    random_key_candidates = []
    for assignment in _random_key_seed_assignments(candidates, assignment_by_name, random_key_top_assignments):
        generated = generate_q3_random_key_reference_orders(
            decoder,
            assignment,
            warm_start_orders=(),
            target_makespan=decoder.lower_bound_seconds(),
        )
        random_key_candidates.extend(generated)
        for candidate in generated:
            candidates.append(
                decoder.decode(
                    assignment,
                    priority_weights=PriorityWeights(),
                    strategy_name=f"Q3-random-key-GA-{candidate.rank}",
                    process_order=candidate.process_order,
                )
            )
    if random_key_log_path is not None:
        write_q3_random_key_ga_candidates(tuple(random_key_candidates), random_key_log_path)

    feasible = [candidate for candidate in candidates if _is_feasible(candidate)]
    result_pool = feasible or candidates
    return min(result_pool, key=_score)


def q3_local_search(decoder: Q3SGSDecoder, assignment: CrewAssignment) -> list[Q3Result]:
    results: list[Q3Result] = []
    for name, weights in priority_profiles():
        results.append(decoder.decode(assignment, priority_weights=weights, strategy_name=name))
    return results


def priority_profiles() -> tuple[tuple[str, PriorityWeights], ...]:
    return (
        ("Q3-SGS四项核心", PriorityWeights(chain=1.20, bottleneck=0.95, highspeed=0.75, duration=0.0, earliest=0.35, completion=0.0)),
        ("Q3-SGS均衡策略", PriorityWeights(chain=1.15, bottleneck=0.75, highspeed=0.45, duration=0.30, earliest=0.25, completion=0.15)),
        ("Q3-SGS关键链优先", PriorityWeights(chain=1.55, bottleneck=0.55, highspeed=0.35, duration=0.25, earliest=0.20, completion=0.10)),
        ("Q3-SGS瓶颈优先", PriorityWeights(chain=0.95, bottleneck=1.30, highspeed=0.80, duration=0.25, earliest=0.20, completion=0.10)),
        ("Q3-SGS高速抛光机优先", PriorityWeights(chain=0.85, bottleneck=0.85, highspeed=1.45, duration=0.35, earliest=0.20, completion=0.10)),
        ("Q3-SGS长工序保守", PriorityWeights(chain=1.15, bottleneck=0.85, highspeed=0.65, duration=0.05, earliest=0.25, completion=0.15)),
        ("Q3-SGS长工序激进", PriorityWeights(chain=0.90, bottleneck=0.65, highspeed=0.65, duration=1.05, earliest=0.20, completion=0.10)),
        ("Q3-SGS最早完成修正", PriorityWeights(chain=0.90, bottleneck=0.70, highspeed=0.45, duration=0.25, earliest=0.55, completion=0.35)),
    )


def write_q3_schedule_csv(result: Q3Result, path: str | Path) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8-sig") as file:
        writer = csv.DictWriter(
            file,
            fieldnames=[
                "序号",
                "设备编号",
                "班组",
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
                    "设备编号": _to_chinese_label(row.equipment_id),
                    "班组": row.crew,
                    "开始时间": row.start_time,
                    "结束时间": row.end_time,
                    "持续时间(s)": row.duration_seconds,
                    "工序编号": row.process_id,
                    "车间": row.workshop,
                    "本次转运(s)": row.transit_seconds,
                }
            )


def write_q3_summary(result: Q3Result, path: str | Path) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    q2_reference = 163764
    lines = [
        "B题问题三计算结果",
        "",
        f"策略：{result.strategy_name}",
        f"班组分配：{result.assignment_name}",
        f"总完成时间：{result.makespan_seconds} s ({result.makespan_time})",
        f"综合下界：{result.lower_bound_seconds} s ({result.lower_bound_time})",
        f"相对下界差距：{result.gap_seconds} s ({result.gap_ratio:.2%})",
        f"相对Q2已验证最优解：{result.makespan_seconds - q2_reference} s",
        f"设备需求行数：{len(result.schedule_rows)}",
        "随机键GA候选序列记录见 q3_random_key_ga_candidates.csv。",
        "",
        "瓶颈负载：",
    ]
    lines.extend(f"- {line}" for line in bottleneck_diagnostics(result))
    lines.extend(["", "可行性检查："])
    lines.extend(f"- {message}" for message in result.validation_messages)
    path.write_text("\n".join(lines), encoding="utf-8")


def print_q3_result(result: Q3Result) -> None:
    print(
        f"[Q3] {result.strategy_name} / {result.assignment_name}: "
        f"makespan = {result.makespan_seconds} s ({result.makespan_time}), "
        f"LB = {result.lower_bound_seconds} s, gap = {result.gap_ratio:.2%}"
    )
    for message in result.validation_messages[:5]:
        print(f"  - {message}")
    for message in bottleneck_diagnostics(result)[:4]:
        print(f"  - {message}")
    if result.makespan_seconds > 163764:
        print("  - Warning: Q3 result is worse than the Q2 reference 163764s; inspect bottleneck assignment.")


def bottleneck_diagnostics(result: Q3Result) -> list[str]:
    by_equipment: dict[str, int] = {}
    travel_by_equipment: dict[str, int] = {}
    for row in result.schedule_rows:
        if row.equipment_type not in BOTTLENECK_TYPES:
            continue
        by_equipment.setdefault(row.equipment_id, 0)
        by_equipment[row.equipment_id] += row.duration_seconds
        travel_by_equipment.setdefault(row.equipment_id, 0)
        travel_by_equipment[row.equipment_id] += row.transit_seconds
    messages = []
    for equipment_id in sorted(by_equipment):
        messages.append(
            f"{_to_chinese_label(equipment_id)}: 作业 {by_equipment[equipment_id]}s, "
            f"转运 {travel_by_equipment.get(equipment_id, 0)}s"
        )
    return messages


def _bottleneck_tasks(processes: tuple[Process, ...]) -> tuple[BottleneckTask, ...]:
    tasks: list[BottleneckTask] = []
    for process in processes:
        for requirement in process.requirements:
            if requirement.equipment_type not in BOTTLENECK_TYPES:
                continue
            tasks.append(
                BottleneckTask(
                    process_id=process.process_id,
                    equipment_type=requirement.equipment_type,
                    workshop=process.workshop,
                    duration_seconds=requirement.processing_seconds(process.workload),
                )
            )
    return tuple(sorted(tasks, key=lambda item: (item.equipment_type, item.process_id)))


def _passes_load_balance(tasks: tuple[BottleneckTask, ...], crews: tuple[int, ...]) -> bool:
    counts: dict[tuple[str, int], int] = {}
    for task, crew in zip(tasks, crews):
        counts[(task.equipment_type, crew)] = counts.get((task.equipment_type, crew), 0) + 1
    for equipment_type in BOTTLENECK_TYPES:
        total = sum(1 for task in tasks if task.equipment_type == equipment_type)
        lower = 2 if total >= 4 else 1
        upper = total - lower
        crew1 = counts.get((equipment_type, 1), 0)
        crew2 = counts.get((equipment_type, 2), 0)
        if not (lower <= crew1 <= upper and lower <= crew2 <= upper):
            return False
    return True


def _passes_long_task_balance(tasks: tuple[BottleneckTask, ...], crews: tuple[int, ...]) -> bool:
    high_speed = [
        (task, crew)
        for task, crew in zip(tasks, crews)
        if task.equipment_type == HIGH_SPEED_POLISHER
    ]
    longest = sorted(high_speed, key=lambda item: item[0].duration_seconds, reverse=True)[:3]
    return len({crew for _, crew in longest}) > 1


def _assignment_score(tasks: tuple[BottleneckTask, ...], crews: tuple[int, ...], data: ProblemBData) -> float:
    busy: dict[tuple[str, int], int] = {}
    travel_penalty = 0.0
    for task, crew in zip(tasks, crews):
        busy[(task.equipment_type, crew)] = busy.get((task.equipment_type, crew), 0) + task.duration_seconds
        units = data.crew_equipment(crew, task.equipment_type)
        if units:
            travel_penalty += data.initial_travel_seconds(crew, task.workshop, units[0].speed_m_per_s)

    imbalance = 0.0
    for equipment_type in BOTTLENECK_TYPES:
        crew1 = busy.get((equipment_type, 1), 0)
        crew2 = busy.get((equipment_type, 2), 0)
        total = max(crew1 + crew2, 1)
        imbalance += abs(crew1 - crew2) / total
    return imbalance * 100000.0 + travel_penalty


def _is_feasible(result: Q3Result) -> bool:
    return all("passed" in message.lower() or "通过" in message for message in result.validation_messages)


def _score(result: Q3Result) -> tuple[int, int, int, int, str]:
    score = bottleneck_score(result.schedule_rows, result.makespan_seconds)
    return (
        result.makespan_seconds,
        score.bottleneck_idle_seconds,
        score.bottleneck_travel_seconds,
        _strategy_priority(result.strategy_name),
        result.strategy_name,
    )


def _strategy_priority(strategy_name: str) -> int:
    return 0 if "random-key-GA" in strategy_name else 1


def _random_key_seed_assignments(
    candidates: list[Q3Result],
    assignment_by_name: dict[str, CrewAssignment],
    limit: int,
) -> tuple[CrewAssignment, ...]:
    if limit <= 0:
        return ()

    selected: list[CrewAssignment] = []
    seen: set[str] = set()
    feasible = [candidate for candidate in candidates if _is_feasible(candidate)]
    pool = feasible or candidates
    for result in sorted(pool, key=_score):
        if result.assignment_name in seen:
            continue
        assignment = assignment_by_name.get(result.assignment_name)
        if assignment is None:
            continue
        selected.append(assignment)
        seen.add(result.assignment_name)
        if len(selected) >= limit:
            break
    return tuple(selected)


if __name__ == "__main__":
    data = load_problem_b_data(PACKAGE_ROOT)
    result = solve_q3(data)
    print_q3_result(result)
    write_q3_schedule_csv(result, PACKAGE_ROOT / "results" / "q3_schedule.csv")
    write_q3_summary(result, PACKAGE_ROOT / "results" / "q3_summary.txt")
