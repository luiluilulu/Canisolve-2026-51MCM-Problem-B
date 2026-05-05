"""
Q2 随机键遗传算法 (Random-Key Genetic Algorithm, RKGA)

=== 核心思路 ===

问题二的搜索空间是 27 道工序的排列 (27!)。但绝大多数排列在 SGS
解码后得到的 makespan 相近——真正决定工期的是 M4/M5 瓶颈设备任务
的先后顺序。

RKGA 不直接搜索排列，而是用 27 个 [0,1] 随机键 (random key)
间接编码优先级——键值越小的工序在 SGS 可开工集合中越优先。

这种编码的优势：
  1. 遗传操作（交叉、变异）在连续空间进行，天然保持解的有效性
  2. 键值→排列通过排序完成，不会产生重复或遗漏
  3. SGS 只在可开工集合内按序列选工序，车间内工序链自动满足

=== GA 流程 ===

1. 初始化种群:
   - 启发式种子 (长链优先/瓶颈优先/波次推进 + 随机拓扑序)
   - 其余用随机键填充
   - 手工参考序列不进入初始种群 (仅作为独立对照)

2. 评估: 染色体 → 排序 → canonicalize → SGS解码 → (Cmax, Idle, Travel)

3. 选择与繁殖:
   - 精英保留 (20%): 直接进入下一代
   - 随机移民 (10%): 全新随机个体, 维持多样性
   - 偏向精英的均匀交叉 (70%): 子代每基因以0.7概率从精英父本继承
   - 高斯变异: 每基因以3%概率加 N(0, 0.05) 扰动

4. 输出: 全局最优前8名, 按 (Cmax, Idle, Travel) 字典序排序
"""

from __future__ import annotations

import csv
import random
from dataclasses import dataclass
from pathlib import Path

from models.schedule import Q2ScheduleRow
from solvers.q2_sgs import SGSDecoder
from solvers.sequence_tools import (
    automatic_seed_orders,
    bottleneck_score,
    canonicalize_order,
    chromosome_to_order,
    dedupe_chromosomes,
    mutate_chromosome,
    order_to_chromosome,
    random_chromosome,
)


# 不可行个体的惩罚分数 — 远大于任何合法 makespan (~200000s)
INVALID_SCORE = (10**9, 0, 0)


@dataclass(frozen=True)
class RandomKeyGAConfig:
    """RKGA 超参数, 随机种子固定为 20260502 (比赛日期)."""

    population_size: int = 120       # 种群规模
    generations: int = 160           # 迭代代数
    elite_fraction: float = 0.20     # 精英保留比例
    random_fraction: float = 0.10    # 随机新个体比例 (维持多样性)
    elite_inheritance_probability: float = 0.70  # 子代从精英父本继承基因的概率
    mutation_probability: float = 0.03           # 每基因变异概率
    mutation_sigma: float = 0.05                 # 变异: 高斯扰动标准差
    seed: int = 20260502             # 固定随机种子, 保证可复现
    seed_random_orders: int = 12     # 启发式种子中随机拓扑序的数量
    top_candidates: int = 8          # 最终输出的候选数


@dataclass(frozen=True)
class RandomKeyGACandidate:
    """GA 最终输出的一个候选方案."""

    rank: int                                   # 排名 (1 = 最优)
    generation: int                             # 首次发现的代数
    process_order: tuple[str, ...]              # 工序参考序列 (27个工序ID)
    makespan_seconds: int                       # 总工期 (秒)
    bottleneck_idle_seconds: int                # 瓶颈设备真实空闲时间
    bottleneck_travel_seconds: int              # 瓶颈设备转运总时间

    @property
    def score(self) -> tuple[int, int, int]:
        """字典序评分: 先比 makespan, 再比瓶颈空闲, 最后比瓶颈转运."""
        return (
            self.makespan_seconds,
            self.bottleneck_idle_seconds,
            self.bottleneck_travel_seconds,
        )


@dataclass(frozen=True)
class _EvaluatedChromosome:
    """一代中的一个已评估个体 (内部类型)."""

    chromosome: tuple[float, ...]     # 27维随机键向量, 每维 ∈ [0,1]
    process_order: tuple[str, ...]    # 排序+规范化后的工序序列
    generation: int                   # 所属代数
    score: tuple[int, int, int]       # (makespan, idle, travel)


# ============================================================
# 公开接口 — 主函数和 CSV 输出
# ============================================================

def generate_random_key_reference_orders(
    decoder: SGSDecoder,
    config: RandomKeyGAConfig | None = None,
    warm_start_orders: tuple[tuple[str, ...], ...] = (),
) -> tuple[RandomKeyGACandidate, ...]:
    """运行随机键GA, 返回 top-8 候选工序序列.

    Args:
        decoder: SGS 解码器, 包含27道工序和前序关系
        config: GA 超参数, None 则用默认值
        warm_start_orders: 热启动序列. Q2 中传空元组 —
            手工参考序列不进入GA初始种群, 仅作为独立对照.

    Returns:
        按评分排序的前8个候选方案
    """
    cfg = config or RandomKeyGAConfig()
    rng = random.Random(cfg.seed)

    # 27道工序的ID列表: ('A1','A2','A3','B1',...)
    process_ids = tuple(process.process_id for process in decoder.processes)
    if not process_ids:
        return ()

    # ---- 初始化种群 (启发式种子 + 随机填充) ----
    population = _initial_population(decoder, process_ids, cfg, rng, warm_start_orders)

    # 每代成员构成: 精英 + 随机移民 + 交叉子代 = 种群总数
    elite_count = max(1, int(cfg.population_size * cfg.elite_fraction))
    random_count = max(1, int(cfg.population_size * cfg.random_fraction))
    offspring_count = max(0, cfg.population_size - elite_count - random_count)

    # 解码缓存: 相同工序序列不重复调用 SGS (SGS 评估很贵, ~0.01s/次)
    cache: dict[tuple[str, ...], tuple[int, int, int]] = {}
    # 全局最优记录: 工序序列 → (发现代数, 评分)
    best_by_order: dict[tuple[str, ...], tuple[int, tuple[int, int, int]]] = {}

    for generation in range(cfg.generations + 1):
        # 1) 评估当前种群中所有个体
        evaluated = _evaluate_population(decoder, process_ids, population, generation, cache)
        evaluated.sort(key=lambda item: item.score)

        # 2) 更新全局最优记录 (跨代追踪)
        for item in evaluated:
            previous = best_by_order.get(item.process_order)
            if previous is None or item.score < previous[1]:
                best_by_order[item.process_order] = (item.generation, item.score)

        # 最后一轮只评估不繁殖
        if generation == cfg.generations:
            break

        # 3) 精英选择: 按评分取前 elite_count 个
        elites = [item.chromosome for item in evaluated[:elite_count]]
        non_elites = [item.chromosome for item in evaluated[elite_count:]] or elites

        # 4) 构建下一代: 精英保留 + 随机移民 + 偏向精英交叉 + 变异
        next_population: list[tuple[float, ...]] = list(elites)
        next_population.extend(
            random_chromosome(len(process_ids), rng) for _ in range(random_count)
        )
        for _ in range(offspring_count):
            elite_parent = rng.choice(elites)
            other_parent = rng.choice(non_elites)
            # 偏向精英的均匀交叉: 每基因70%概率从精英父本取, 30%从另一父本取
            child = tuple(
                elite_parent[index]
                if rng.random() < cfg.elite_inheritance_probability
                else other_parent[index]
                for index in range(len(process_ids))
            )
            next_population.append(
                mutate_chromosome(child, cfg.mutation_probability, cfg.mutation_sigma, rng)
            )
        population = tuple(next_population[: cfg.population_size])

    # 5) 全局最优 top-8
    ranked = sorted(best_by_order.items(), key=lambda item: item[1][1])[: cfg.top_candidates]
    return tuple(
        RandomKeyGACandidate(
            rank=index,
            generation=generation,
            process_order=order,
            makespan_seconds=score[0],
            bottleneck_idle_seconds=score[1],
            bottleneck_travel_seconds=score[2],
        )
        for index, (order, (generation, score)) in enumerate(ranked, start=1)
    )


def write_random_key_ga_candidates(
    candidates: tuple[RandomKeyGACandidate, ...],
    path: str | Path,
) -> None:
    """将 GA 候选结果写入 CSV."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8-sig") as file:
        writer = csv.DictWriter(
            file,
            fieldnames=[
                "rank", "generation",
                "makespan_seconds", "bottleneck_idle_seconds",
                "bottleneck_travel_seconds", "process_order",
            ],
        )
        writer.writeheader()
        for candidate in candidates:
            writer.writerow({
                "rank": candidate.rank,
                "generation": candidate.generation,
                "makespan_seconds": candidate.makespan_seconds,
                "bottleneck_idle_seconds": candidate.bottleneck_idle_seconds,
                "bottleneck_travel_seconds": candidate.bottleneck_travel_seconds,
                "process_order": " ".join(candidate.process_order),
            })


# ============================================================
# 种群初始化 — 启发式种子 + 随机个体
# ============================================================

def _initial_population(
    decoder: SGSDecoder,
    process_ids: tuple[str, ...],
    config: RandomKeyGAConfig,
    rng: random.Random,
    warm_start_orders: tuple[tuple[str, ...], ...],
) -> tuple[tuple[float, ...], ...]:
    """生成初始种群.

    种子来源:
      1. warm_start_orders — Q2 中传空元组, 手工序列不进GA
      2. automatic_seed_orders — 来自 sequence_tools, 包含:
         a) 长链优先 (chain_remaining 降序)
         b) 瓶颈优先 (M5 > M4 > 其他)
         c) 高速抛光优先 (M5 > 其他)
         d) 最早就绪优先 (按估计可开工时间)
         e) 同序号波次推进 (所有车间第1步 → 第2步 → ...)
         f) 12个随机拓扑序 (满足前序约束的随机排列)

    去重后截断到 population_size, 不足用纯随机个体填补.
    """
    seed_orders = tuple(
        order for order in warm_start_orders if set(order) == set(process_ids)
    )
    seed_orders += automatic_seed_orders(
        decoder, seed=config.seed, random_count=config.seed_random_orders,
    )
    # 工序排列 → 随机键染色体
    seeds = dedupe_chromosomes(
        tuple(order_to_chromosome(order, process_ids) for order in seed_orders)
    )
    population: list[tuple[float, ...]] = list(seeds[: config.population_size])
    while len(population) < config.population_size:
        population.append(random_chromosome(len(process_ids), rng))
    return tuple(population)


# ============================================================
# 评估 — SGS 解码 + 评分
# ============================================================

def _evaluate_population(
    decoder: SGSDecoder,
    process_ids: tuple[str, ...],
    population: tuple[tuple[float, ...], ...],
    generation: int,
    cache: dict[tuple[str, ...], tuple[int, int, int]],
) -> list[_EvaluatedChromosome]:
    """评估种群: 染色体 → 排序 → SGS解码 → 评分.

    cache 避免重复解码相同工序序列 (不同染色体可能映射到同一序列).
    """
    evaluated: list[_EvaluatedChromosome] = []
    for chromosome in population:
        # 键值 → 排序 → 前序规范化 → SGS 解码
        order = canonicalize_order(
            chromosome_to_order(chromosome, process_ids),
            decoder.predecessor,
        )
        score = cache.get(order)  # 查缓存, 避免重复SGS调用
        if score is None:
            try:
                result = decoder.decode(
                    strategy_name="RandomKeyGA-search",
                    process_order=order,
                )
                if _is_feasible(result.validation_messages):
                    score = _candidate_score(result.schedule_rows)
                else:
                    score = INVALID_SCORE  # 未通过四类可行性检查
            except Exception:
                score = INVALID_SCORE
            cache[order] = score
        evaluated.append(_EvaluatedChromosome(
            chromosome=chromosome, process_order=order,
            generation=generation, score=score,
        ))
    return evaluated


def _is_feasible(validation_messages: tuple[str, ...]) -> bool:
    """SGS 解码结果是否通过了全部四类约束检查."""
    return (
        bool(validation_messages)
        and validation_messages[0].startswith("Q2 schedule passed")
    )


def _candidate_score(rows: tuple[Q2ScheduleRow, ...]) -> tuple[int, int, int]:
    """从调度表提取适应度: (Cmax, 瓶颈空闲, 瓶颈转运)."""
    return bottleneck_score(rows).as_tuple
