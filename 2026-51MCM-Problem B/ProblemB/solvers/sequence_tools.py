"""
Q2/Q3 共享工具 — 瓶颈评分、拓扑排序、随机键编码、启发式种子生成.

本模块被 q2_random_key_ga 和 q3_random_key_ga 共同引用,
提供以下通用功能:
  1. BottleneckScore: 瓶颈设备时间轴评价指标
  2. canonicalize_order / topological_order: 前序约束规范化
  3. chromosome ↔ order: 随机键编码/解码
  4. automatic_seed_orders: 数据驱动的启发式种子生成 (不依赖手工序列)
"""

from __future__ import annotations

import random
from dataclasses import dataclass


# 瓶颈设备类型 — Q2和Q3复用
BOTTLENECK_TYPES = {
    "Automatic Sensing Multi-Function Machine",   # M4
    "High-speed Polishing Machine",               # M5
}
HIGH_SPEED_POLISHER = "High-speed Polishing Machine"


@dataclass(frozen=True)
class BottleneckScore:
    """瓶颈设备时间轴三元评分.

    用于字典序比较: 先比 makespan, 再比瓶颈空闲, 最后比瓶颈转运.
    idle 是"真实空闲": S_j - (前序结束 + 转运), 即设备等待工序就绪的时间.
    travel 是瓶颈设备的总跨车间转运时间.
    """
    makespan_seconds: int
    bottleneck_idle_seconds: int
    bottleneck_travel_seconds: int

    @property
    def as_tuple(self) -> tuple[int, int, int]:
        return (
            self.makespan_seconds,
            self.bottleneck_idle_seconds,
            self.bottleneck_travel_seconds,
        )


# ================================================================
# 工序属性
# ================================================================

def process_duration(process) -> int:
    """工序持续时间 = 需求设备中耗时最长的作业时间."""
    return max(
        requirement.processing_seconds(process.workload)
        for requirement in process.requirements
    )


def bottleneck_rank(process) -> int:
    """瓶颈设备优先级: 0 = M5 (最强瓶颈), 1 = M4, 2 = 非瓶颈."""
    equipment_types = {
        requirement.equipment_type for requirement in process.requirements
    }
    if HIGH_SPEED_POLISHER in equipment_types:
        return 0
    if equipment_types & BOTTLENECK_TYPES:
        return 1
    return 2


# ================================================================
# 前序约束处理 — 将任意排列转为拓扑可行序列
# ================================================================

def canonicalize_order(
    order: tuple[str, ...],
    predecessor: dict[str, str | None],
) -> tuple[str, ...]:
    """将任意工序排列转化为满足前序约束的稳定序列.

    使用 Kahn 拓扑排序: 每步从"前序已全部完成"的候选工序中,
    选原始排列里排名最靠前的。这样保留了原始排列的偏好,
    同时确保序列在车间链上是合法的。
    """
    rank = {process_id: index for index, process_id in enumerate(order)}
    remaining = set(order)
    done: set[str] = set()
    canonical: list[str] = []
    while remaining:
        ready = [
            pid for pid in remaining
            if predecessor.get(pid) is None or predecessor[pid] in done
        ]
        if not ready:
            raise RuntimeError(
                "Process order contains a precedence cycle or missing predecessor."
            )
        process_id = min(ready, key=lambda item: (rank.get(item, 10**9), item))
        remaining.remove(process_id)
        done.add(process_id)
        canonical.append(process_id)
    return tuple(canonical)


def topological_order(
    processes: tuple,
    predecessor: dict[str, str | None],
    key,
) -> tuple[str, ...]:
    """按自定义排序键生成拓扑合法序列.

    每步从可开工工序中选 key 值最小的。用于自动种子生成:
    不同的 key 函数产生不同的启发式策略 (长链优先/瓶颈优先等).
    """
    remaining = {process.process_id for process in processes}
    by_id = {process.process_id: process for process in processes}
    done: set[str] = set()
    order: list[str] = []
    while remaining:
        ready = [
            by_id[pid] for pid in remaining
            if predecessor.get(pid) is None or predecessor[pid] in done
        ]
        if not ready:
            raise RuntimeError(
                "Cannot build topological order from process data."
            )
        process = min(ready, key=key)
        remaining.remove(process.process_id)
        done.add(process.process_id)
        order.append(process.process_id)
    return tuple(order)


def random_topological_order(
    processes: tuple,
    predecessor: dict[str, str | None],
    rng: random.Random,
) -> tuple[str, ...]:
    """生成随机拓扑合法序列 (用于增加种群多样性)."""
    remaining = {process.process_id for process in processes}
    by_id = {process.process_id: process for process in processes}
    done: set[str] = set()
    order: list[str] = []
    while remaining:
        ready = [
            by_id[pid] for pid in remaining
            if predecessor.get(pid) is None or predecessor[pid] in done
        ]
        if not ready:
            raise RuntimeError(
                "Cannot build random topological order from process data."
            )
        process = rng.choice(
            sorted(ready, key=lambda item: item.process_id)
        )
        remaining.remove(process.process_id)
        done.add(process.process_id)
        order.append(process.process_id)
    return tuple(order)


# ================================================================
# 自动种子生成 — 数据驱动的启发式序列
# ================================================================

def automatic_seed_orders(
    decoder,
    seed: int = 20260502,
    random_count: int = 12,
) -> tuple[tuple[str, ...], ...]:
    """基于工序数据自动生成启发式种子序列, 不使用手工硬编码排列.

    生成 7 种规则驱动的拓扑序列:
      1. 长链优先: 车间剩余工序多 → 先推进 C/D 等长工艺链
      2. 瓶颈优先: M5 > M4 > 其他, 同类内按长链优先
      3. 高速抛光优先: M5 工序无条件最先, 其次 M4, 再次其他
      4. 最早就绪优先: 估计最早可开工时刻最早的先做
      5. 车间负荷优先: 车间总工作量大的优先, 同序号推进
      6. 波次推进 (变体): 所有车间第1步 → 第2步 → ...
      7. 长工序优先: 工序本身持续时间最长的先做

    外加 random_count 个随机拓扑序列, 增加种群多样性.
    所有序列均通过 topological_order() 保证满足前序约束.
    """
    processes = tuple(
        decoder.process_by_id[process.process_id]
        for process in decoder.processes
    )
    predecessor = decoder.predecessor
    rng = random.Random(seed)

    # 获取 _minimum_initial_ready (可能是私有方法, 用 getattr 安全访问)
    minimum_initial_ready = getattr(decoder, "_minimum_initial_ready", None)

    # 计算各车间总负荷 (用于负荷优先策略)
    workshop_load: dict[str, int] = {}
    for process in processes:
        workshop_load[process.workshop] = (
            workshop_load.get(process.workshop, 0) + process_duration(process)
        )

    def duration(process) -> int:
        return process_duration(process)

    def ready(process) -> int:
        """估计最早初始就绪: 从班组驻地到该车间的转运时间."""
        if minimum_initial_ready is None:
            return 0
        return int(minimum_initial_ready(process))

    def completion_estimate(process) -> int:
        """估计最早就绪+加工完成时刻."""
        return ready(process) + duration(process)

    # 7 条规则驱动序列
    orders = [
        # 1. 长链优先: 车间剩余链越长越优先 (C>D>A>B>E)
        topological_order(
            processes, predecessor,
            lambda item: (
                -item.chain_remaining, -duration(item),
                item.workshop, item.seq_index, item.process_id,
            ),
        ),
        # 2. 瓶颈优先: M5 (0) > M4 (1) > 其他 (2)
        topological_order(
            processes, predecessor,
            lambda item: (
                bottleneck_rank(item), -item.chain_remaining,
                -duration(item), item.workshop, item.seq_index,
                item.process_id,
            ),
        ),
        # 3. 高速抛光优先: M5 最优先, 其次按瓶颈等级
        topological_order(
            processes, predecessor,
            lambda item: (
                0 if any(
                    req.equipment_type == HIGH_SPEED_POLISHER
                    for req in item.requirements
                ) else 1,
                bottleneck_rank(item), -item.chain_remaining,
                item.workshop, item.seq_index, item.process_id,
            ),
        ),
        # 4. 最早就绪优先: 估计初始转运后最早可开工的优先
        topological_order(
            processes, predecessor,
            lambda item: (
                ready(item), completion_estimate(item),
                -item.chain_remaining, item.workshop, item.seq_index,
                item.process_id,
            ),
        ),
        # 5. 车间负荷优先: 总工时大的车间优先 (变体1)
        topological_order(
            processes, predecessor,
            lambda item: (
                -workshop_load[item.workshop], item.seq_index,
                bottleneck_rank(item), item.workshop, item.process_id,
            ),
        ),
        # 6. 波次推进: 所有车间第1步→第2步 (变体2)
        topological_order(
            processes, predecessor,
            lambda item: (
                item.seq_index, -workshop_load[item.workshop],
                bottleneck_rank(item), item.workshop, item.process_id,
            ),
        ),
        # 7. 长工序优先: 持续时间最长的工序提前
        topological_order(
            processes, predecessor,
            lambda item: (
                -duration(item), bottleneck_rank(item),
                -item.chain_remaining, item.workshop, item.seq_index,
                item.process_id,
            ),
        ),
    ]

    # 补充随机拓扑序列, 增加初始种群多样性
    for _ in range(max(0, random_count)):
        orders.append(random_topological_order(processes, predecessor, rng))

    return dedupe_orders(tuple(orders))


# ================================================================
# 随机键编码 — 排列 ↔ 染色体
# ================================================================

def order_to_chromosome(
    process_order: tuple[str, ...],
    process_ids: tuple[str, ...],
) -> tuple[float, ...]:
    """工序排列 → 随机键向量: rank 归一化到 [0,1].

    首工序=0.0, 末工序=1.0, 其余均匀分布.
    """
    rank_by_id = {
        process_id: rank for rank, process_id in enumerate(process_order)
    }
    denominator = max(len(process_ids) - 1, 1)
    return tuple(
        rank_by_id[process_id] / denominator for process_id in process_ids
    )


def chromosome_to_order(
    chromosome: tuple[float, ...],
    process_ids: tuple[str, ...],
) -> tuple[str, ...]:
    """随机键向量 → 工序排列: 按键值升序排列."""
    return tuple(
        process_id
        for _, process_id in sorted(
            zip(chromosome, process_ids),
            key=lambda item: (item[0], item[1]),
        )
    )


def random_chromosome(
    length: int, rng: random.Random,
) -> tuple[float, ...]:
    """生成长度为 length 的随机键向量, 每维独立 U(0,1)."""
    return tuple(rng.random() for _ in range(length))


def mutate_chromosome(
    chromosome: tuple[float, ...],
    mutation_probability: float,
    mutation_sigma: float,
    rng: random.Random,
) -> tuple[float, ...]:
    """高斯变异: 每基因以 mutation_prob 概率加噪声, 裁剪到 [0,1]."""
    mutated: list[float] = []
    for value in chromosome:
        if rng.random() < mutation_probability:
            value += rng.gauss(0.0, mutation_sigma)
            value = min(1.0, max(0.0, value))
        mutated.append(value)
    return tuple(mutated)


# ================================================================
# 去重
# ================================================================

def dedupe_orders(
    orders: tuple[tuple[str, ...], ...],
) -> tuple[tuple[str, ...], ...]:
    """工序排列去重, 保持首次出现顺序."""
    unique: list[tuple[str, ...]] = []
    seen: set[tuple[str, ...]] = set()
    for order in orders:
        if order in seen:
            continue
        seen.add(order)
        unique.append(order)
    return tuple(unique)


def dedupe_chromosomes(
    chromosomes: tuple[tuple[float, ...], ...],
) -> tuple[tuple[float, ...], ...]:
    """染色体去重, 保持首次出现顺序."""
    unique: list[tuple[float, ...]] = []
    seen: set[tuple[float, ...]] = set()
    for chromosome in chromosomes:
        if chromosome in seen:
            continue
        seen.add(chromosome)
        unique.append(chromosome)
    return tuple(unique)


# ================================================================
# 瓶颈评分 — 从调度表计算 (Cmax, Idle, Travel)
# ================================================================

def bottleneck_score(
    rows: tuple,
    makespan_seconds: int | None = None,
) -> BottleneckScore:
    """从调度行计算瓶颈设备评分.

    idle: 瓶颈设备真实空闲时间 = S_j - (上一任务结束 + 转运).
          不是 Cmax × 设备数 - 总作业, 而是逐段时间轴检查.
    travel: 瓶颈设备跨车间转运总时间.

    只有 M4 和 M5 参与计算, M1/M2/M3 不参与.
    """
    makespan = (
        makespan_seconds
        if makespan_seconds is not None
        else max(row.end_seconds for row in rows)
    )

    idle = 0
    travel = 0

    # 设备ID → 该设备的所有调度行 (按时间排序)
    by_equipment: dict[str, list] = {}
    for row in rows:
        if row.equipment_type in BOTTLENECK_TYPES:
            by_equipment.setdefault(row.equipment_id, []).append(row)

    for equipment_rows in by_equipment.values():
        ordered = sorted(
            equipment_rows,
            key=lambda row: (row.start_seconds, row.end_seconds),
        )
        previous_end = 0  # 设备上一任务的结束时刻
        for row in ordered:
            # 空闲 = 开工 - 上任务结束 - 转运 (≥0)
            idle += max(0, row.start_seconds - previous_end - row.transit_seconds)
            travel += row.transit_seconds
            previous_end = row.end_seconds

    return BottleneckScore(makespan, idle, travel)
