"""
Q3 随机键遗传算法 — 小规模 (60×80), 支持早停和按班组分配求解.

与 Q2 RKGA 的主要区别:
  - 规模更小 (60×80 vs 120×160): Q3 瓶颈转移, 精细排序不再关键
  - 带 target_makespan 早停: 候选达到 LB_3=123844s 立即停止
  - 染色体评估需传入 crew_assignment, 因为设备池由分配方案决定
"""
from __future__ import annotations

import csv
import random
from dataclasses import dataclass
from pathlib import Path

from models.schedule import Q3ScheduleRow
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
INVALID_SCORE = (10**9, 0, 0)


@dataclass(frozen=True)
class Q3RandomKeyGAConfig:
    population_size: int = 60
    generations: int = 80
    elite_fraction: float = 0.20
    random_fraction: float = 0.10
    elite_inheritance_probability: float = 0.70
    mutation_probability: float = 0.03
    mutation_sigma: float = 0.05
    seed: int = 20260502
    seed_random_orders: int = 12
    top_candidates: int = 8


@dataclass(frozen=True)
class Q3RandomKeyGACandidate:
    assignment_name: str
    rank: int
    generation: int
    process_order: tuple[str, ...]
    makespan_seconds: int
    bottleneck_idle_seconds: int
    bottleneck_travel_seconds: int

    @property
    def score(self) -> tuple[int, int, int]:
        return (
            self.makespan_seconds,
            self.bottleneck_idle_seconds,
            self.bottleneck_travel_seconds,
        )


@dataclass(frozen=True)
class _EvaluatedChromosome:
    chromosome: tuple[float, ...]
    process_order: tuple[str, ...]
    generation: int
    score: tuple[int, int, int]


def generate_q3_random_key_reference_orders(
    decoder,
    crew_assignment,
    config: Q3RandomKeyGAConfig | None = None,
    warm_start_orders: tuple[tuple[str, ...], ...] = (),
    target_makespan: int | None = None,
) -> tuple[Q3RandomKeyGACandidate, ...]:
    """Generate Q3 SGS reference orders with a biased random-key GA."""

    cfg = config or Q3RandomKeyGAConfig()
    rng = random.Random(cfg.seed + _assignment_seed_offset(crew_assignment.name))
    process_ids = tuple(process.process_id for process in decoder.processes)
    if not process_ids:
        return ()

    population = _initial_population(decoder, process_ids, cfg, rng, warm_start_orders)
    elite_count = max(1, int(cfg.population_size * cfg.elite_fraction))
    random_count = max(1, int(cfg.population_size * cfg.random_fraction))
    offspring_count = max(0, cfg.population_size - elite_count - random_count)

    cache: dict[tuple[str, ...], tuple[int, int, int]] = {}
    best_by_order: dict[tuple[str, ...], tuple[int, tuple[int, int, int]]] = {}

    for generation in range(cfg.generations + 1):
        evaluated = _evaluate_population(
            decoder,
            crew_assignment,
            process_ids,
            population,
            generation,
            cache,
        )
        evaluated.sort(key=lambda item: item.score)

        for item in evaluated:
            previous = best_by_order.get(item.process_order)
            if previous is None or item.score < previous[1]:
                best_by_order[item.process_order] = (item.generation, item.score)

        if generation > 0 and target_makespan is not None and evaluated[0].score[0] <= target_makespan:
            break
        if generation == cfg.generations:
            break

        elites = [item.chromosome for item in evaluated[:elite_count]]
        non_elites = [item.chromosome for item in evaluated[elite_count:]] or elites

        next_population: list[tuple[float, ...]] = list(elites)
        next_population.extend(random_chromosome(len(process_ids), rng) for _ in range(random_count))
        for _ in range(offspring_count):
            elite_parent = rng.choice(elites)
            other_parent = rng.choice(non_elites)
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

    ranked = sorted(
        best_by_order.items(),
        key=lambda item: (item[1][1], 0 if item[1][0] > 0 else 1),
    )[: cfg.top_candidates]
    return tuple(
        Q3RandomKeyGACandidate(
            assignment_name=crew_assignment.name,
            rank=index,
            generation=generation,
            process_order=order,
            makespan_seconds=score[0],
            bottleneck_idle_seconds=score[1],
            bottleneck_travel_seconds=score[2],
        )
        for index, (order, (generation, score)) in enumerate(ranked, start=1)
    )


def write_q3_random_key_ga_candidates(
    candidates: tuple[Q3RandomKeyGACandidate, ...],
    path: str | Path,
) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8-sig") as file:
        writer = csv.DictWriter(
            file,
            fieldnames=[
                "assignment_name",
                "rank",
                "generation",
                "makespan_seconds",
                "bottleneck_idle_seconds",
                "bottleneck_travel_seconds",
                "process_order",
            ],
        )
        writer.writeheader()
        for candidate in sorted(candidates, key=lambda item: item.score):
            writer.writerow(
                {
                    "assignment_name": candidate.assignment_name,
                    "rank": candidate.rank,
                    "generation": candidate.generation,
                    "makespan_seconds": candidate.makespan_seconds,
                    "bottleneck_idle_seconds": candidate.bottleneck_idle_seconds,
                    "bottleneck_travel_seconds": candidate.bottleneck_travel_seconds,
                    "process_order": " ".join(candidate.process_order),
                }
            )


def _initial_population(
    decoder,
    process_ids: tuple[str, ...],
    config: Q3RandomKeyGAConfig,
    rng: random.Random,
    warm_start_orders: tuple[tuple[str, ...], ...],
) -> tuple[tuple[float, ...], ...]:
    seed_orders = tuple(order for order in warm_start_orders if set(order) == set(process_ids))
    seed_orders += automatic_seed_orders(
        decoder,
        seed=config.seed,
        random_count=config.seed_random_orders,
    )
    seeds = dedupe_chromosomes(tuple(order_to_chromosome(order, process_ids) for order in seed_orders))
    population: list[tuple[float, ...]] = list(seeds[: config.population_size])
    while len(population) < config.population_size:
        population.append(random_chromosome(len(process_ids), rng))
    return tuple(population)


def _evaluate_population(
    decoder,
    crew_assignment,
    process_ids: tuple[str, ...],
    population: tuple[tuple[float, ...], ...],
    generation: int,
    cache: dict[tuple[str, ...], tuple[int, int, int]],
) -> list[_EvaluatedChromosome]:
    evaluated: list[_EvaluatedChromosome] = []
    for chromosome in population:
        order = canonicalize_order(chromosome_to_order(chromosome, process_ids), decoder.predecessor)
        score = cache.get(order)
        if score is None:
            try:
                result = decoder.decode(
                    crew_assignment,
                    strategy_name="Q3-random-key-GA-search",
                    process_order=order,
                )
                if _is_feasible(result.validation_messages):
                    score = _candidate_score(result.schedule_rows, result.makespan_seconds)
                else:
                    score = INVALID_SCORE
            except Exception:
                score = INVALID_SCORE
            cache[order] = score
        evaluated.append(
            _EvaluatedChromosome(
                chromosome=chromosome,
                process_order=order,
                generation=generation,
                score=score,
            )
        )
    return evaluated


def _candidate_score(
    rows: tuple[Q3ScheduleRow, ...],
    makespan_seconds: int,
) -> tuple[int, int, int]:
    return bottleneck_score(rows, makespan_seconds).as_tuple


def _is_feasible(validation_messages: tuple[str, ...]) -> bool:
    return bool(validation_messages) and validation_messages[0].startswith("Q3 schedule passed")


def _assignment_seed_offset(name: str) -> int:
    return sum((index + 1) * ord(char) for index, char in enumerate(name)) % 100000
