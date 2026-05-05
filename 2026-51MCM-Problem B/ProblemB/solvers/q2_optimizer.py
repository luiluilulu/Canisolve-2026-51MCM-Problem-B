"""
Q2 优化编排器 — 组合多策略候选并选出最优方案.

=== 候选来源 (三类, 严格分离) ===

1. 自动候选 (主算法):
   a) SGS 基线: 无参考序列, 默认均衡权重
   b) 6组固定权重 SGS: 关键链/瓶颈/高速抛光/长工序/最早完成/均衡
   c) 随机键GA (RKGA): 种群120×160代, 自动生成参考序列
   → 取可行解中评分最优者作为 **自动最优**

2. 对照候选 (独立验证):
   d) 2条手工构造的固定参考序列:
      - 长链瓶颈序列: E1,A1,C1,B1,D1 → ... (瓶颈结构分析得出)
      - CD长链序列: C1,D1,A1,B1,E1 → ... (C/D车间优先)
   → 取最优者作为 **对照最优**, 不与自动候选竞争

=== 关键设计原则 ===

- 手工参考序列不进 RKGA 初始种群 (warm_start_orders=())
- 自动最优 与 对照最优 分别返回, 不作为同一个池子比较
- 评分采用字典序: (Cmax, 瓶颈空闲, 瓶颈转运)
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from models.schedule import Q2Result, Q2ScheduleRow
from solvers.q2_random_key_ga import (
    generate_random_key_reference_orders,
    write_random_key_ga_candidates,
)
from solvers.q2_sgs import PriorityWeights, SGSDecoder
from solvers.sequence_tools import bottleneck_score


# RKGA 候选结果默认输出路径
DEFAULT_RANDOM_KEY_LOG = (
    Path(__file__).resolve().parents[1] / "results" / "q2_random_key_ga_candidates.csv"
)


@dataclass(frozen=True)
class CandidateScore:
    """瓶颈设备评分三元组 (用于字典序比较)."""
    makespan_seconds: int
    bottleneck_idle_seconds: int
    bottleneck_travel_seconds: int


def optimize_bottlenecks(
    baseline: Q2Result,
    decoder: SGSDecoder,
    random_key_log_path: str | Path | None = DEFAULT_RANDOM_KEY_LOG,
) -> tuple[Q2Result, Q2Result | None]:
    """运行 Q2 完整候选搜索, 返回 (自动最优, 对照最优).

    对照最优可能为 None (无可行控制方案时).
    """
    # ---- 1) 自动候选池 ----
    candidates = [baseline]

    # 1a) 6组固定优先级权重 SGS (无参考序列)
    profiles = [
        ("SGS-关键链优先", PriorityWeights(
            chain=1.55, bottleneck=0.55, highspeed=0.35,
            duration=0.25, earliest=0.20, completion=0.10,
        )),
        ("SGS-瓶颈优先", PriorityWeights(
            chain=0.95, bottleneck=1.30, highspeed=0.80,
            duration=0.25, earliest=0.20, completion=0.10,
        )),
        ("SGS-高速抛光机优先", PriorityWeights(
            chain=0.85, bottleneck=0.85, highspeed=1.45,
            duration=0.35, earliest=0.20, completion=0.10,
        )),
        ("SGS-长工序优先", PriorityWeights(
            chain=0.90, bottleneck=0.65, highspeed=0.65,
            duration=1.05, earliest=0.20, completion=0.10,
        )),
        ("SGS-最早完成修正", PriorityWeights(
            chain=0.90, bottleneck=0.70, highspeed=0.45,
            duration=0.25, earliest=0.55, completion=0.35,
        )),
        ("SGS-均衡策略", PriorityWeights(
            chain=1.20, bottleneck=0.95, highspeed=0.75,
            duration=0.45, earliest=0.35, completion=0.20,
        )),
    ]
    for name, weights in profiles:
        candidates.append(decoder.decode(
            priority_weights=weights, strategy_name=name,
        ))

    # 1b) 随机键GA自动搜索
    fixed_reference_orders = _reference_orders()
    random_key_candidates = generate_random_key_reference_orders(decoder)
    if random_key_log_path is not None:
        write_random_key_ga_candidates(random_key_candidates, random_key_log_path)
    for candidate in random_key_candidates:
        candidates.append(decoder.decode(
            strategy_name=f"SGS-random-key-GA-{candidate.rank}",
            process_order=candidate.process_order,
        ))

    # ---- 2) 对照候选池 (独立, 不与自动池混合) ----
    control_candidates = []
    for name, process_order in fixed_reference_orders:
        control_candidates.append(decoder.decode(
            strategy_name=f"对照-{name}",
            process_order=process_order,
        ))
    best_control = (
        min(control_candidates, key=lambda r: _score(r))
        if control_candidates else None
    )

    # ---- 3) 自动候选择优 (优先可行, 再按评分) ----
    feasible_auto = [
        candidate for candidate in candidates if _is_feasible(candidate)
    ]
    auto_pool = feasible_auto or candidates
    best_auto = min(auto_pool, key=lambda result: _score(result))
    return best_auto, best_control


def _reference_orders() -> list[tuple[str, tuple[str, ...]]]:
    """两条手工构造的固定参考序列 (独立对照, 不进GA).

    序列1 "长链瓶颈参考序列":
      从各车间首工序同时展开 → 优先推进 C/D 长链 → M5瓶颈工序提前 →
      D4/D5/D6 串行消化 → C5尾工序收尾.
      该序列经 CP-SAT 验证达到全局最优 163,764s.

    序列2 "CD长链参考序列":
      C→D→A→B→E 按车间链长度排序, C和D车间工序全部前移.
      该序列作为对照, 未必优于序列1.
    """
    # 瓶颈结构分析得到的最优排列
    long_chain_bottleneck = (
        "E1", "A1", "C1", "B1", "D1",
        "B2", "D2", "C2", "E2", "C3_1", "D3",
        "C4_1", "B3", "D4", "C5_1", "C3_2", "E3",
        "D5", "C4_2", "A2", "C5_2", "C3_3",
        "B4", "C4_3", "A3", "D6", "C5_3",
    )
    # C/D车间优先排列
    c_d_first = (
        "C1", "D1", "A1", "B1", "E1",
        "C2", "D2", "C3_1", "D3", "C4_1",
        "D4", "C5_1", "C3_2", "D5", "C4_2",
        "A2", "B2", "E2", "C5_2", "C3_3",
        "B3", "B4", "C4_3", "A3", "D6", "E3", "C5_3",
    )
    return [
        ("SGS-长链瓶颈参考序列", long_chain_bottleneck),
        ("SGS-CD长链参考序列", c_d_first),
    ]


def _is_feasible(result: Q2Result) -> bool:
    """SGS 结果是否通过全部四类可行性检查."""
    return (
        bool(result.validation_messages)
        and result.validation_messages[0].startswith("Q2 schedule passed")
    )


def _score(result: Q2Result) -> tuple[int, int, int]:
    """字典序评分: (makespan, 瓶颈空闲, 瓶颈转运)."""
    score = _candidate_score(result.schedule_rows)
    return (
        score.makespan_seconds,
        score.bottleneck_idle_seconds,
        score.bottleneck_travel_seconds,
    )


def _candidate_score(rows: tuple[Q2ScheduleRow, ...]) -> CandidateScore:
    """从调度行提取瓶颈评分."""
    score = bottleneck_score(rows)
    return CandidateScore(
        score.makespan_seconds,
        score.bottleneck_idle_seconds,
        score.bottleneck_travel_seconds,
    )
