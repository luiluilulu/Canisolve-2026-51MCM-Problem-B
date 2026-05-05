"""
强扰动鲁棒性测试 — 距离×2~3、工序链重构、组合扰动.
独立于原 stress_tests.py, 复用其 Variant/_clone 等工具函数.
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

# ---- 复用原脚本的工具函数 ----
from model_evaluation_stress_tests import (
    Variant, _clone, _add_equipment, _reduce_equipment,
    _scale_distances, _scale_requirement_rate,
    _write_csv, _write_markdown, _run_case,
)

M1 = "Automated Conveying Arm"
M2 = "Industrial Cleaning Machine"
M3 = "Precision Filling Machine"
M4 = "Automatic Sensing Multi-Function Machine"
M5 = "High-speed Polishing Machine"


# ======================================================================
# 新增扰动变换函数
# ======================================================================

def _scale_all_distances(data: ProblemBData, factor: float) -> ProblemBData:
    """所有跨车间距离统一 × factor."""
    return _scale_distances(data, lambda a, b: True, factor)


def _scale_to_workshop(data: ProblemBData, target: str, factor: float) -> ProblemBData:
    """涉及目标车间的所有距离 × factor (双向)."""
    return _scale_distances(data, lambda a, b: a == target or b == target, factor)


def _asym_distance(data: ProblemBData, source: str, factor: float) -> ProblemBData:
    """从 source 出发的距离 × factor, 到达 source 的不变."""
    return _scale_distances(data, lambda a, b: a == source, factor)


def _add_c_rounds(data: ProblemBData, rounds: int) -> ProblemBData:
    """修改 C3-C5 原始 Process, 让 expand 时重复指定轮数.

    注意: expand_processes() 固定展开 3 轮, 这里直接构造展开后的 Process 列表,
    手动扩展为 rounds 轮.
    """
    processes = list(data.processes)
    # 找到 C 工序的模板
    c3 = c4 = c5 = None
    for p in processes:
        if p.process_id == "C3": c3 = p
        elif p.process_id == "C4": c4 = p
        elif p.process_id == "C5": c5 = p
    if not all([c3, c4, c5]):
        raise ValueError("C3/C4/C5 not found")

    new_procs = []
    for p in processes:
        if p.workshop == "C" and p.process_id in ("C3", "C4", "C5"):
            continue  # 删除原始模板, 后面手动插入 rounds 轮
        new_procs.append(p)

    # 在 C2 之后插入 rounds 轮
    c1_idx = c2_idx = -1
    for i, p in enumerate(new_procs):
        if p.process_id == "C1": c1_idx = i
        elif p.process_id == "C2": c2_idx = i

    insert_pos = max(c1_idx, c2_idx) + 1
    for r in range(1, rounds + 1):
        for template, suffix in [(c3, f"C3_{r}"), (c4, f"C4_{r}"), (c5, f"C5_{r}")]:
            new_procs.insert(insert_pos, replace(
                template,
                process_id=suffix,
                process_name=f"{template.process_name} (round {r})",
            ))
            insert_pos += 1

    return _clone(data, processes=tuple(new_procs))


def _reverse_workshop_chain(data: ProblemBData, workshop: str) -> ProblemBData:
    """反转某个车间内工序的顺序 (工艺倒置)."""
    processes = []
    ws_procs = [p for p in data.processes if p.workshop == workshop]
    # 按原始 seq_index 反转
    ws_procs.sort(key=lambda p: p.process_id)  # 原始顺序
    reversed_ids = [p.process_id for p in reversed(ws_procs)]

    for p in data.processes:
        if p.workshop != workshop:
            processes.append(p)
        else:
            idx = ws_procs.index(p)
            processes.append(replace(
                p,
                process_id=f"{p.process_id}_rev",
                process_name=f"{p.process_name} (reversed, was pos {idx+1})",
            ))
    return _clone(data, processes=tuple(processes))


def _make_cooperative(data: ProblemBData, target_process_id: str,
                       add_type: str, rate: float) -> ProblemBData:
    """将指定工序变成双设备协同 (增加一类设备需求)."""
    processes = []
    for p in data.processes:
        if p.process_id == target_process_id:
            new_req = EquipmentRequirement(
                equipment_type=add_type,
                rate_per_hour=rate,
            )
            processes.append(replace(
                p,
                requirements=tuple(list(p.requirements) + [new_req]),
                note=f"{p.note}; added {add_type}",
            ))
        else:
            processes.append(p)
    return _clone(data, processes=tuple(processes))


# ======================================================================
# 强扰动测试集
# ======================================================================

def strong_variants() -> list[Variant]:
    return [
        # ---------- 距离强扰动 ----------
        Variant(
            "all_dist_2x",
            "距离强扰动",
            "所有跨车间距离×2 (全局转运时间翻倍)",
            lambda data: _scale_all_distances(data, 2.0),
            "转运时间全局翻倍。SGS贪心设备选择不考虑全局路径, 距离翻倍后可能偏离CP-SAT最优。",
        ),
        Variant(
            "all_dist_3x",
            "距离强扰动",
            "所有跨车间距离×3 (全局转运时间三倍)",
            lambda data: _scale_all_distances(data, 3.0),
            "极限转运场景, 观察模型退化程度。",
        ),
        Variant(
            "isolate_c_3x",
            "距离强扰动",
            "所有涉及C车间的距离×3 (C车间被'孤立')",
            lambda data: _scale_to_workshop(data, "C", 3.0),
            "C车间是核心瓶颈。把它孤立后, 模型必须重新权衡是优先C链还是减少转运。",
        ),
        Variant(
            "asym_d_3x",
            "距离强扰动",
            "从D出发的距离×3, 到达D的不变 (距离不对称)",
            lambda data: _asym_distance(data, "D", 3.0),
            "打破距离对称假设。测试设备从D转移到其他间的成本是否被低估。",
        ),

        # ---------- 流程强扰动 ----------
        Variant(
            "c5_rounds",
            "流程强扰动",
            "C车间C3-C5从3轮扩展为5轮",
            lambda data: _add_c_rounds(data, 5),
            "C车间链从11道→17道, 主瓶颈更强势。测试算法能否适应不同长度的工艺链。",
        ),
        Variant(
            "reverse_b_chain",
            "流程强扰动",
            "B车间工序链完全反转 (B4→B3→B2→B1)",
            lambda data: _reverse_workshop_chain(data, "B"),
            "B4是双瓶颈协同工序, 原在末端, 翻转到最前面。工序顺序完全打乱。",
        ),
        Variant(
            "make_a3_dual",
            "流程强扰动",
            "将A3变成双设备协同 (增加M2需求, 效率2500m³/h)",
            lambda data: _make_cooperative(data, "A3", M2, 2500.0),
            "新增一道双设备协同工序, 增加同步开工约束。测试模型对协同约束增加的适应性。",
        ),

        # ---------- 组合强扰动 ----------
        Variant(
            "dist2x_slow_m5",
            "组合强扰动",
            "全距离×2 + M5效率降为50% (转运暴涨+瓶颈劣化)",
            lambda data: _scale_all_distances(
                _scale_requirement_rate(data, M5, 0.50), 2.0),
            "最严苛测试: 转运时间翻倍 + 最强瓶颈被进一步削弱。两个不利因素叠加。",
        ),
        Variant(
            "isolate_c_d_swap",
            "组合强扰动",
            "C距离×3 + D4/D5工序交换",
            lambda data: _scale_to_workshop(
                _swap_d4_d5(data), "C", 3.0),
            "路径恶化(C被孤立) + 工序链变化(D车间重构)。来自原脚本的swap_d4_d5。",
        ),
        Variant(
            "all_dist_2x_c5_rounds",
            "组合强扰动",
            "全距离×2 + C3-C5扩展为5轮",
            lambda data: _add_c_rounds(
                _scale_all_distances(data, 2.0), 5),
            "转运×2 叠加 C链延长。两个维度同时施压。",
        ),
    ]


# ---- 复用原脚本的 _swap_d4_d5 (避免重写) ----
def _swap_d4_d5(data: ProblemBData) -> ProblemBData:
    processes = []
    for process in data.processes:
        if process.process_id == "D4":
            processes.append(replace(process, process_id="D5",
                process_name=f"{process.process_name} (swapped from D4)"))
        elif process.process_id == "D5":
            processes.append(replace(process, process_id="D4",
                process_name=f"{process.process_name} (swapped from D5)"))
        else:
            processes.append(process)
    return _clone(data, processes=tuple(processes))


# ======================================================================
# 主函数
# ======================================================================

def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--time-limit", type=float, default=25.0,
                        help="CP-SAT time limit per case, seconds.")
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--cases", nargs="*", help="Optional case ids to run.")
    args = parser.parse_args()

    base_data = load_problem_b_data(PACKAGE_ROOT)
    variants = strong_variants()
    if args.cases:
        wanted = set(args.cases)
        variants = [v for v in variants if v.case_id in wanted]

    rows = []
    for idx, variant in enumerate(variants, start=1):
        print(f"[{idx}/{len(variants)}] {variant.case_id}")
        data = variant.transform(base_data)
        rows.append(_run_case(data, variant, args.time_limit, args.workers))
        _write_csv(rows, ANALYSIS_DIR / "model_evaluation_stress_tests_strong.csv")
        _write_markdown(rows, ANALYSIS_DIR / "model_evaluation_stress_tests_strong.md")

    print(f"\nWrote to {ANALYSIS_DIR}")


if __name__ == "__main__":
    main()
