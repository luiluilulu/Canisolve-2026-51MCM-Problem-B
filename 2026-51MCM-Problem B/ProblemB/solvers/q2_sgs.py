"""
Q2 SGS (Serial Schedule Generation Scheme) 解码器 — 核心求解引擎.

=== SGS 算法概述 ===

SGS 是一类构造式调度算法, 按时间推进, 每步从"可开工集合" Ω 中
选一道工序, 为其指派设备并确定开工时间, 直到所有工序完成。

输入:  工序集合 + 设备池 + (可选)工序参考序列/优先级权重
输出:  完整调度表 (41行设备-工序片段)

=== 每步操作 ===

Step 1: 确定可开工集合 Ω = {前序已全部完成的工序}
Step 2: 从 Ω 中选一道工序, 两种模式:
        - 有参考序列 → 选序列中排名最靠前的
        - 有优先级权重 → 选 _priority() 值最高的
Step 3: 为该工序选择设备:
        - 单设备需求 → 遍历所有同类设备, 选最早完成者
        - 双设备需求 → 枚举所有设备组合, 选使 C_j 最小者
          其中 S_j = max(前序完成时刻, 设备1就绪, 设备2就绪)
Step 4: 更新设备可用时刻和位置, 该工序的后继若前序满足则加入 Ω

=== 核心设计决策 ===

1. 同步开工, 分别释放:  双设备工序 (如A1需M1+M3) 中两类设备
   在同一 S_j 开工, 但快设备完成后可在 F_{jr} 释放, 不必等慢设备.

2. 前序约束严格:  工序整体完成后继才能开工 (用 C_j, 不是 F_{jr}).

3. 转运时间:  同车间连续作业转运=0; 跨车间 = ceil(距离/2).

4. 初始转运:  每台设备首次服务前, 从班组驻地出发计入转运时间.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from itertools import permutations, product
from math import ceil
from pathlib import Path
import sys


PACKAGE_ROOT = Path(__file__).resolve().parents[1]
if str(PACKAGE_ROOT) not in sys.path:
    sys.path.insert(0, str(PACKAGE_ROOT))

from data.data_loader import ProblemBData, expand_processes, load_problem_b_data
from models.constraints import check_q2_schedule
from models.equipment import EquipmentUnit
from models.process import EquipmentRequirement, Process
from models.schedule import Q2Result, Q2ScheduleRow, seconds_to_hms
from solvers.sequence_tools import BOTTLENECK_TYPES, HIGH_SPEED_POLISHER
from utils.gantt import _to_chinese_label


Q2_TIGHT_LB_SECONDS = 163534
Q2_OPT_SECONDS = 163764


@dataclass(frozen=True)
class PriorityWeights:
    """SGS 优先级函数的六维权重.

    所有指标已归一化, 权重需配合归一化后的指标使用.
    正号=优先 (越大越先选), 负号=抑制 (越小越先选).
    """
    chain: float = 1.15       # α: 车间剩余链长 (正→推进长链)
    bottleneck: float = 0.75  # β: 是否使用瓶颈设备M4/M5 (正→释放瓶颈)
    highspeed: float = 0.45   # δ: 是否使用高速抛光机M5 (正→释放最强瓶颈)
    duration: float = 0.30    # ρ: 工序自身持续时长 (正→长工序适度提前)
    earliest: float = 0.25    # γ: 最早可开工时间 (负→优先已就绪的)
    completion: float = 0.20  # κ: 最早可完工时间 (负→优先先完成的)


@dataclass(frozen=True)
class RequirementChoice:
    """一个设备需求的可选方案: 某台具体设备 + 转运信息."""
    requirement: EquipmentRequirement
    equipment: EquipmentUnit
    ready_seconds: int         # 设备就绪时刻 = 可用时刻 + 转运时间
    transit_seconds: int       # 跨车间转运耗时
    duration_seconds: int      # 作业耗时
    previous_location: str     # 设备当前位置 (用于记录)


@dataclass(frozen=True)
class Assignment:
    """一道工序的完整设备指派方案."""
    process: Process
    choices: tuple[RequirementChoice, ...]  # 每类设备选中的实例
    start_seconds: int        # 工序统一开工时刻 S_j
    completion_seconds: int   # 工序整体完成时刻 C_j = max(F_{jr})
    total_transit_seconds: int
    total_wait_seconds: int   # 设备等待时间 (所有设备等待总和)


class SGSDecoder:
    """Q2 串行调度生成方案解码器."""

    def __init__(
        self, processes: tuple[Process, ...], data: ProblemBData, crew: int = 1,
    ) -> None:
        # 工序按车间+序号排序 (便于调试和确定性)
        self.processes = tuple(sorted(
            processes, key=lambda item: (item.workshop, item.seq_index),
        ))
        self.data = data
        self.crew = crew

        # 工序ID → Process 对象映射
        self.process_by_id = {
            process.process_id: process for process in self.processes
        }
        # 工序ID → 前序工序ID, 首工序的前序为 None
        self.predecessor = self._build_predecessors()

        # ---- 归一化因子 (用于优先级函数) ----
        # 最大车间剩余链长: C车间展开后有11道工序, 剩余链最长
        self.max_chain_remaining = max(
            (process.chain_remaining for process in self.processes), default=1,
        )
        # 最大单工序持续时间: D4的M5部分 = 45000s
        self.max_duration = max(
            (
                max(r.processing_seconds(process.workload)
                    for r in process.requirements)
                for process in self.processes
            ),
            default=1,
        )
        # 总时间尺度: 所有工序持续时间之和, 约 12万秒
        self.horizon_scale = max(
            sum(self._process_duration(process) for process in self.processes), 1,
        )

        # 当前班组可用的设备池: 设备ID → EquipmentUnit
        self.equipment_by_id = {
            unit.equipment_id: unit
            for (crew_id, _), units in data.equipment_by_crew_type.items()
            if crew_id == crew
            for unit in units
        }

        # 下界缓存 (惰性计算, 一次算好不再变)
        self._lower_bound_cache: int | None = None
        self._tight_lb_cache: int | None = None

    # ================================================================
    # 公开方法
    # ================================================================

    def decode(
        self,
        priority_weights: PriorityWeights | None = None,
        strategy_name: str = "SGS",
        process_order: tuple[str, ...] | None = None,
    ) -> Q2Result:
        """执行 SGS 解码, 返回完整调度.

        Args:
            priority_weights: 优先级权重, None 则用默认均衡权重.
            strategy_name: 策略标签, 用于结果命名.
            process_order: 工序参考序列. 有则按序列排名选工序,
                           无则按优先级函数选.
        """
        weights = priority_weights or PriorityWeights()

        # 参考序列 → 排名映射: 工序ID → 排列位置 (0-based)
        order_rank = {
            process_id: rank
            for rank, process_id in enumerate(process_order or ())
        }

        # ---- SGS 状态初始化 ----
        # 每台设备的"可再次投入时刻" (开始均为0)
        equipment_available_at = {
            equipment_id: 0 for equipment_id in self.equipment_by_id
        }
        # 每台设备的"当前位置" (初始均在班组驻地)
        equipment_location = {
            equipment_id: self.data.crew_origins[self.crew]
            for equipment_id in self.equipment_by_id
        }
        # 已完工工序的完成时刻
        process_completion: dict[str, int] = {}
        # 已完工工序集合
        done: set[str] = set()
        # 调度行 (设备-工序片段)
        rows: list[Q2ScheduleRow] = []

        # ---- SGS 主循环: 每次选一道工序调度 ----
        while len(done) < len(self.processes):
            # Step 1: 确定可开工集合 Ω
            candidates = self._ready_processes(done)
            if not candidates:
                missing = sorted(set(self.process_by_id) - done)
                raise RuntimeError(
                    f"No ready process found; remaining: {missing}"
                )

            # Step 2: 为每个候选工序计算最佳设备指派
            assignments = [
                self._best_assignment(
                    process, equipment_available_at,
                    equipment_location, process_completion,
                )
                for process in candidates
            ]

            # Step 3: 从 Ω 中选择工序
            if order_rank:
                # 有参考序列: 选排名最靠前的 (rank 越小越优先)
                selected = min(
                    assignments,
                    key=lambda a: (
                        order_rank.get(a.process.process_id, len(order_rank) + 999),
                        a.completion_seconds,
                        a.total_transit_seconds,
                        a.process.process_id,
                    ),
                )
            else:
                # 有优先级权重: 选 _priority() 值最高的
                selected = max(
                    assignments,
                    key=lambda a: (
                        self._priority(a, weights),
                        -a.completion_seconds,
                        -a.total_transit_seconds,
                        a.process.process_id,
                    ),
                )

            # Step 4: 更新状态 — 记录调度行, 释放设备, 更新位置
            for choice in selected.choices:
                finish = selected.start_seconds + choice.duration_seconds
                rows.append(Q2ScheduleRow(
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
                ))
                equipment_available_at[choice.equipment.equipment_id] = finish
                equipment_location[choice.equipment.equipment_id] = (
                    selected.process.workshop
                )

            # 记录工序完成, 后继工序将变得可开工
            process_completion[selected.process.process_id] = (
                selected.completion_seconds
            )
            done.add(selected.process.process_id)

        # ---- 后处理 ----
        ordered_rows = self._renumber_rows(rows)
        lower_bound = self.lower_bound_seconds()

        # 四类可行性检查: 前序/独占/同步/转运
        ok, validation_messages = check_q2_schedule(
            ordered_rows, self.processes, self.data,
        )
        if ok:
            validation_messages = ["Q2 schedule passed all feasibility checks."]

        return Q2Result(
            makespan_seconds=max(row.end_seconds for row in ordered_rows),
            schedule_rows=ordered_rows,
            lower_bound_seconds=lower_bound,
            validation_messages=tuple(validation_messages),
            strategy_name=strategy_name,
        )

    # ================================================================
    # 下界计算 (三层递进)
    # ================================================================

    def lower_bound_seconds(self) -> int:
        """手工组合下界 LB_comb.

        = max(车间链下界, 资源负荷下界, M5释放-尾链, M4释放-尾链)
        """
        if self._lower_bound_cache is not None:
            return self._lower_bound_cache
        bounds = [
            self._workshop_chain_lower_bound(),
            self._resource_workload_lower_bound(),
        ]
        for equipment_type in BOTTLENECK_TYPES:
            bounds.append(
                self._single_bottleneck_release_tail_lower_bound(equipment_type)
            )
        self._lower_bound_cache = max(bounds)
        return self._lower_bound_cache

    def tight_lower_bound_seconds(self) -> int:
        """双机(M4+M5) CP-SAT 松弛联合下界 LB_2m.

        将 M1/M2/M3 容量放松为无限, 仅保留 M4/M5 的独占与转运约束,
        用 CP-SAT 电路模型求解松弛问题的最优值. 因约束更少,
        该值 ≤ 原问题最优值, 是有效下界.
        """
        if self._tight_lb_cache is not None:
            return self._tight_lb_cache
        from solvers.q2_tight_lower_bound import compute_two_machine_lower_bound

        result = compute_two_machine_lower_bound(
            self.data, self.processes, time_limit=30.0,
        )
        self._tight_lb_cache = result.get("bound", self.lower_bound_seconds())
        return self._tight_lb_cache

    def _workshop_chain_lower_bound(self) -> int:
        """车间链下界: 各车间工序链 + 最短初始转运.

        假设设备无限多, 每个车间内部按工序链推进, 取最长者.
        C车间 11道工序总计 123,614s + 初始转运 230s = 123,844s.
        """
        bound = 0
        for workshop_processes in self._processes_by_workshop().values():
            first_process = workshop_processes[0]
            initial_ready = self._minimum_initial_ready(first_process)
            chain_duration = sum(
                self._process_duration(process)
                for process in workshop_processes
            )
            bound = max(bound, initial_ready + chain_duration)
        return bound

    def _resource_workload_lower_bound(self) -> int:
        """设备负荷下界: 总工作量 / 台数 (向上取整).

        假设转运时间为0, 每类设备各工序总耗时均摊到所有台数.
        Q2中 M5 单台 135,000s 是紧的, M4 单台 117,360s 次之.
        """
        busy_by_type: dict[str, int] = {}
        for process in self.processes:
            for requirement in process.requirements:
                busy_by_type.setdefault(requirement.equipment_type, 0)
                busy_by_type[requirement.equipment_type] += (
                    requirement.processing_seconds(process.workload)
                )

        bound = 0
        for equipment_type, busy_time in busy_by_type.items():
            units = self.data.crew_equipment(self.crew, equipment_type)
            if units:
                bound = max(bound, int(ceil(busy_time / len(units))))
        return bound

    def _single_bottleneck_release_tail_lower_bound(
        self, equipment_type: str,
    ) -> int:
        """单瓶颈设备"释放时间-尾链"下界.

        对瓶颈设备的任务序列, 枚举所有排列 (7! = 5040 for M5,
        8! = 40320 for M4), 模拟带转运的单机调度, 取最优 makespan.

        每个任务有两个关键时间:
        - release_time: 车间链上说"此任务最早何时可开工" (忽略设备竞争)
        - tail_time:    此瓶颈任务完成后, 车间内还有多少工序要做

        这比纯负荷下界多了"工序不能提前于前序"和"做完还有尾链"两层约束.
        """
        chain_start, tail_after_completion = self._chain_relaxation_times()

        # 收集该设备类型的所有任务
        tasks: list[tuple[str, str, int, int, int]] = []
        for process in self.processes:
            for requirement in process.requirements:
                if requirement.equipment_type != equipment_type:
                    continue
                processing = requirement.processing_seconds(process.workload)
                # 释放时间 = 车间链累计到该工序的时间
                # 尾链 = (本工序其他设备还需多久) + 后继链剩余
                residual = self._process_duration(process) - processing
                tasks.append((
                    process.process_id,
                    process.workshop,
                    processing,
                    chain_start[process.process_id],
                    residual + tail_after_completion[process.process_id],
                ))

        units = self.data.crew_equipment(self.crew, equipment_type)
        if not tasks or not units:
            return 0
        # 超过9个任务时枚举排列 (9! = 362880) 仍可行但较慢,
        # 改用更松的 TSP 下界
        if len(tasks) > 9:
            return self._single_machine_route_lower_bound(equipment_type)

        speed = units[0].speed_m_per_s
        origin = self.data.crew_origins[self.crew]
        best_bound: int | None = None

        # 枚举所有任务排列
        for route in permutations(tasks):
            current_location = origin
            machine_time = 0
            route_bound = 0
            for _, workshop, processing, release_time, tail_time in route:
                # 转运时间
                travel = 0
                if current_location != workshop:
                    travel = int(ceil(
                        self.data.distance_m(current_location, workshop) / speed,
                    ))
                # 开工 = max(前序释放, 设备就绪+转运)
                start = max(release_time, machine_time + travel)
                finish = start + processing
                # 完工 + 尾链 = 此排列下该设备相关的最早可能完工
                route_bound = max(route_bound, finish + tail_time)
                machine_time = finish
                current_location = workshop
            if best_bound is None or route_bound < best_bound:
                best_bound = route_bound
        return best_bound or 0

    def _single_machine_route_lower_bound(self, equipment_type: str) -> int:
        """TSP 松驰下界: 总工作量 + 最短访问所有车间的路径.

        用于任务数 >9 时替代枚举 (当前 Q2 不会触发, M5=7, M4=8).
        """
        busy_time = 0
        workshops: set[str] = set()
        for process in self.processes:
            for requirement in process.requirements:
                if requirement.equipment_type == equipment_type:
                    busy_time += requirement.processing_seconds(process.workload)
                    workshops.add(process.workshop)

        units = self.data.crew_equipment(self.crew, equipment_type)
        if not units or not workshops:
            return busy_time
        speed = units[0].speed_m_per_s
        origin = self.data.crew_origins[self.crew]

        # 枚举所有车间访问顺序, 取最短总转运
        best_travel: int | None = None
        for route in permutations(sorted(workshops)):
            current_location = origin
            travel = 0
            for workshop in route:
                travel += int(ceil(
                    self.data.distance_m(current_location, workshop) / speed,
                ))
                current_location = workshop
            best_travel = travel if best_travel is None else min(best_travel, travel)

        return busy_time + (best_travel or 0)

    def _chain_relaxation_times(self) -> tuple[dict[str, int], dict[str, int]]:
        """计算每道工序的"链最早开工"和"链剩余尾链".

        假设设备无限多 (无竞争), 从每个车间的首工序开始,
        按工序顺序累加持续时间, 得到理想化的开工时刻.
        同时从尾工序反向累加, 得到每工序完成后的剩余链长.

        Returns:
            chain_start: 工序ID → 理想最早开工时刻
            tail_after_completion: 工序ID → 该工序完成后还需多少秒
        """
        chain_start: dict[str, int] = {}
        tail_after_completion: dict[str, int] = {}

        for workshop_processes in self._processes_by_workshop().values():
            # 正向: 累计开工时刻
            current_time = self._minimum_initial_ready(workshop_processes[0])
            for process in workshop_processes:
                chain_start[process.process_id] = current_time
                current_time += self._process_duration(process)

            # 反向: 累计尾链
            tail_time = 0
            for process in reversed(workshop_processes):
                tail_after_completion[process.process_id] = tail_time
                tail_time += self._process_duration(process)

        return chain_start, tail_after_completion

    # ================================================================
    # 辅助方法
    # ================================================================

    def _processes_by_workshop(self) -> dict[str, list[Process]]:
        """工序按车间分组, 每组内按序号排序."""
        by_workshop: dict[str, list[Process]] = {}
        for process in self.processes:
            by_workshop.setdefault(process.workshop, []).append(process)
        for workshop_processes in by_workshop.values():
            workshop_processes.sort(key=lambda item: item.seq_index)
        return by_workshop

    def _minimum_initial_ready(self, process: Process) -> int:
        """工序的"最早初始就绪时刻".

        从班组驻地出发, 取该工序所需各设备类型中最短初始转运时间.
        用于下界计算中的"最乐观初始转运".
        """
        origin = self.data.crew_origins[self.crew]
        ready_times = []
        for requirement in process.requirements:
            units = self.data.crew_equipment(self.crew, requirement.equipment_type)
            if not units:
                continue
            ready_times.append(
                min(
                    int(ceil(self.data.distance_m(origin, process.workshop)
                             / unit.speed_m_per_s))
                    for unit in units
                )
            )
        return max(ready_times, default=0)

    def _build_predecessors(self) -> dict[str, str | None]:
        """构建车间内工序前序关系.

        每个车间内工序链: seq_index 小的先完成 → 下一道才能开始.
        首工序的前序为 None.
        例: A1→A2→A3, B1→B2→B3→B4, C1→C2→C3₁→...
        """
        predecessor: dict[str, str | None] = {}
        for workshop_processes in self._processes_by_workshop().values():
            ordered = sorted(workshop_processes, key=lambda item: item.seq_index)
            for index, process in enumerate(ordered):
                predecessor[process.process_id] = (
                    ordered[index - 1].process_id if index else None
                )
        return predecessor

    def _ready_processes(self, done: set[str]) -> list[Process]:
        """返回当前可开工工序集合 Ω.

        一道工序"可开工"的条件: 该工序未完成, 且其前序已全部完成.
        """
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
    ) -> Assignment:
        """为一道工序选择最优设备组合.

        单设备需求: 遍历同类设备, 取 (最早可完工) 者
        双设备需求: 枚举所有组合, 取 (最早可完工, 最少等待, 最少转运) 者

        关键: 同步开工 S_j = max(前序完成, 各设备就绪时刻)."""
        # 前序工序完成时刻
        predecessor_id = self.predecessor[process.process_id]
        predecessor_completion = (
            process_completion.get(predecessor_id, 0) if predecessor_id else 0
        )

        # 为每一类设备需求生成可选方案列表
        options_by_requirement: list[list[RequirementChoice]] = []
        for requirement in process.requirements:
            units = self.data.crew_equipment(self.crew, requirement.equipment_type)
            if not units:
                raise KeyError(
                    f"No crew {self.crew} equipment for "
                    f"{requirement.equipment_type!r}"
                )
            duration = requirement.processing_seconds(process.workload)
            options: list[RequirementChoice] = []
            for unit in units:
                previous_location = equipment_location[unit.equipment_id]
                transit = self._transit_seconds(
                    previous_location, process.workshop, unit,
                )
                ready = equipment_available_at[unit.equipment_id] + transit
                options.append(RequirementChoice(
                    requirement=requirement,
                    equipment=unit,
                    ready_seconds=ready,            # 设备可达的最早就绪时刻
                    transit_seconds=transit,
                    duration_seconds=duration,
                    previous_location=previous_location,
                ))
            options_by_requirement.append(options)

        # 枚举所有设备组合, 选最优
        best: Assignment | None = None
        best_key: tuple[int, int, int, tuple[str, ...]] | None = None
        for choices in product(*options_by_requirement):
            # 同一工序不能重复选同一台设备 (双设备需求需来自不同设备)
            equipment_ids = tuple(
                choice.equipment.equipment_id for choice in choices
            )
            if len(set(equipment_ids)) != len(equipment_ids):
                continue

            # 同步开工: 所有设备都就绪 + 前序已完成
            start = max(
                predecessor_completion,
                *(choice.ready_seconds for choice in choices),
            )
            # 整体完成: 最晚完成的设备决定
            completion = max(
                start + choice.duration_seconds for choice in choices
            )
            total_transit = sum(choice.transit_seconds for choice in choices)
            total_wait = sum(
                start - choice.ready_seconds for choice in choices
            )

            # 字典序: (完成时刻, 总等待, 总转运, 设备ID)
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
            raise RuntimeError(
                f"Cannot assign equipment for {process.process_id}"
            )
        return best

    def _priority(self, assignment: Assignment, weights: PriorityWeights) -> float:
        """计算候选工序的优先级分数.

        六项归一化指标加权求和:
          + α * L̃  车间剩余链长 (推进C/D长链)
          + β * B   是否使用M4/M5瓶颈 (释放瓶颈设备)
          + δ * H   是否使用M5高速抛光机 (释放最强瓶颈)
          + ρ * P̃  工序自身持续时间强度 (长工序适度提前)
          - γ * Ẽ  最早可开工时刻 (优先已就绪的)
          - κ * Q̃  最早可完工时刻 (优先先完成的)

        所有指标归一化到 [0,1], 否则秒级时间会把0-1指标淹没.
        """
        process = assignment.process
        equipment_types = {
            requirement.equipment_type for requirement in process.requirements
        }

        # 归一化指标
        chain = process.chain_remaining / self.max_chain_remaining      # ∈ [0,1]
        bottleneck = 1.0 if equipment_types & BOTTLENECK_TYPES else 0.0  # 0或1
        highspeed = 1.0 if HIGH_SPEED_POLISHER in equipment_types else 0.0
        duration = self._process_duration(process) / self.max_duration  # ∈ [0,1]
        earliest = assignment.start_seconds / self.horizon_scale         # ∈ [0,~1.2]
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
        """工序持续时间 = 该工序中耗时最长的设备作业时间."""
        return max(
            requirement.processing_seconds(process.workload)
            for requirement in process.requirements
        )

    def _transit_seconds(
        self, origin: str, destination: str, unit: EquipmentUnit,
    ) -> int:
        """设备跨车间转运时间 = ceil(距离 / 速度), 原地转运=0."""
        if origin == destination:
            return 0
        return int(ceil(
            self.data.distance_m(origin, destination) / unit.speed_m_per_s,
        ))

    def _renumber_rows(
        self, rows: list[Q2ScheduleRow],
    ) -> tuple[Q2ScheduleRow, ...]:
        """调度行重新编号: 按 (开工时刻, 完工时刻, 设备ID) 排序."""
        ordered = sorted(
            rows, key=lambda row: (row.start_seconds, row.end_seconds, row.equipment_id),
        )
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


# ================================================================
# 顶层接口: 求解、输出
# ================================================================

def solve_q2(
    data: ProblemBData,
    strategy_name: str = "SGS基线",
    optimize: bool = True,
) -> Q2Result:
    """Q2 求解入口.

    1. 展开 C 车间 C3-C5 (×3轮)
    2. 创建 SGSDecoder (班组1)
    3. 基线 SGS 解码 → 若 optimize, 运行 optimize_bottlenecks()
    """
    processes = expand_processes(data.processes)
    decoder = SGSDecoder(processes, data, crew=1)
    baseline = decoder.decode(strategy_name=strategy_name)
    if not optimize:
        return baseline

    from solvers.q2_optimizer import optimize_bottlenecks
    best, _ = optimize_bottlenecks(baseline, decoder)
    return best


def write_q2_schedule_csv(result: Q2Result, path: str | Path) -> None:
    """Q2 调度表 → CSV (中文表头, 41行设备-工序片段)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8-sig") as file:
        writer = csv.DictWriter(file, fieldnames=[
            "序号", "设备编号", "开始时间", "结束时间", "持续时间(s)",
            "工序编号", "车间", "本次转运(s)",
        ])
        writer.writeheader()
        for row in result.schedule_rows:
            writer.writerow({
                "序号": row.sequence,
                "设备编号": _to_chinese_label(row.equipment_id),
                "开始时间": row.start_time,
                "结束时间": row.end_time,
                "持续时间(s)": row.duration_seconds,
                "工序编号": row.process_id,
                "车间": row.workshop,
                "本次转运(s)": row.transit_seconds,
            })


def write_q2_summary(result: Q2Result, path: str | Path) -> None:
    """Q2 计算结果摘要 (含四层下界演进)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    opt_gap = (result.makespan_seconds - Q2_OPT_SECONDS) / Q2_OPT_SECONDS * 100
    tight_gap = (result.makespan_seconds - Q2_TIGHT_LB_SECONDS) / Q2_TIGHT_LB_SECONDS * 100
    lines = [
        "B题问题二计算结果",
        "",
        f"策略：{result.strategy_name}",
        f"总完成时间：{result.makespan_seconds} s ({result.makespan_time})",
        f"手工组合理论下界 LB_comb：{result.lower_bound_seconds} s ({result.lower_bound_time})",
        f"主对比下界 LB_2m（放松M1/M2/M3，仅保留M4/M5联合约束）：{Q2_TIGHT_LB_SECONDS} s (45:25:34)",
        f"相对 LB_2m 差距：{result.makespan_seconds - Q2_TIGHT_LB_SECONDS} s ({tight_gap:.2f}%)",
        f"CP-SAT 完整模型证明最优值：{Q2_OPT_SECONDS} s",
        f"最终最优性 gap：{opt_gap:.2f}%",
        "",
        "下界演进：",
        f"  M5资源+最短路径: 136450s",
        f"  +释放时间+尾链:  {result.lower_bound_seconds}s (手工组合 LB_comb)",
        f"  +M4/M5联合松弛: {Q2_TIGHT_LB_SECONDS}s (主对比下界 LB_2m, gap vs 最优 0.14%)",
        f"  +全设备约束:     {Q2_OPT_SECONDS}s (CP-SAT OPTIMAL, gap 0.00%)",
        "",
        "随机键GA候选序列记录见 q2_random_key_ga_candidates.csv。",
        "",
        "可行性检查：",
    ]
    lines.extend(f"- {message}" for message in result.validation_messages)
    path.write_text("\n".join(lines), encoding="utf-8")


def print_q2_result(result: Q2Result) -> None:
    """控制台输出 Q2 结果摘要."""
    tight_gap = (result.makespan_seconds - Q2_TIGHT_LB_SECONDS) / Q2_TIGHT_LB_SECONDS
    opt_gap = (result.makespan_seconds - Q2_OPT_SECONDS) / Q2_OPT_SECONDS
    print(
        f"[Q2] {result.strategy_name}: makespan = {result.makespan_seconds} s "
        f"({result.makespan_time}), LB_2m = {Q2_TIGHT_LB_SECONDS} s, "
        f"gap vs LB_2m = {tight_gap:.2%}, CP-SAT gap = {opt_gap:.2%}"
    )
    for message in result.validation_messages[:5]:
        print(f"  - {message}")


if __name__ == "__main__":
    base = PACKAGE_ROOT
    data = load_problem_b_data(base)
    result = solve_q2(data)
    print_q2_result(result)
    write_q2_schedule_csv(result, base / "results" / "q2_schedule.csv")
    write_q2_summary(result, base / "results" / "q2_summary.txt")
