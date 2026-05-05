"""
64用例鲁棒性测试 — 25%严重扰动 + 75%一般扰动.
复用原脚本 Variant / _clone / _run_case / _write_csv 等工具.
"""
from __future__ import annotations

import argparse, csv, sys
from dataclasses import replace
from pathlib import Path
from typing import Callable

ANALYSIS_DIR = Path(__file__).resolve().parent
PROJECT_DIR = ANALYSIS_DIR.parent
PACKAGE_ROOT = PROJECT_DIR / "ProblemB"
if str(PACKAGE_ROOT) not in sys.path:
    sys.path.insert(0, str(PACKAGE_ROOT))

from data.data_loader import ProblemBData, load_problem_b_data
from models.equipment import EquipmentUnit
from models.process import EquipmentRequirement, Process
from solvers.q2_cpsat import solve_q2_cpsat
from solvers.q2_sgs import solve_q2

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
# 工具函数
# ======================================================================
def _scale_all(data, factor):
    return _scale_distances(data, lambda a, b: True, factor)

def _scale_to_ws(data, ws, factor):
    return _scale_distances(data, lambda a, b: a == ws or b == ws, factor)

def _scale_from_ws(data, ws, factor):
    return _scale_distances(data, lambda a, b: a == ws, factor)

def _scale_pair(data, w1, w2, factor):
    return _scale_distances(data, lambda a, b: {a,b}=={w1,w2}, factor)

def _scale_crew_to_all(data, crew_loc, factor):
    return _scale_distances(data, lambda a, b: a == crew_loc, factor)

def _change_speed(data, speed):
    eq = {k: tuple(replace(u, speed_m_per_s=speed) for u in v)
          for k, v in data.equipment_by_crew_type.items()}
    return _clone(data, equipment_by_crew_type=eq)

def _scale_workload(data, workshop, factor):
    procs = []
    for p in data.processes:
        if p.workshop == workshop:
            procs.append(replace(p, workload=p.workload * factor))
        else:
            procs.append(p)
    return _clone(data, processes=tuple(procs))

def _scale_all_workload(data, factor):
    procs = [replace(p, workload=p.workload * factor) for p in data.processes]
    return _clone(data, processes=tuple(procs))

def _swap_processes(data, pid_a, pid_b):
    procs = []
    for p in data.processes:
        if p.process_id == pid_a:
            procs.append(replace(p, process_id=pid_b, process_name=p.process_name + f" (was {pid_a})"))
        elif p.process_id == pid_b:
            procs.append(replace(p, process_id=pid_a, process_name=p.process_name + f" (was {pid_b})"))
        else:
            procs.append(p)
    return _clone(data, processes=tuple(procs))

def _add_rounds(data, rounds):
    """C3-C5扩展为指定轮数"""
    procs = list(data.processes)
    c3 = c4 = c5 = None
    for p in procs:
        if p.process_id == "C3": c3 = p
        elif p.process_id == "C4": c4 = p
        elif p.process_id == "C5": c5 = p
    if not all([c3, c4, c5]): raise ValueError("C3/C4/C5 not found")
    new = [p for p in procs if p.process_id not in ("C3","C4","C5")]
    ins = max(i for i,p in enumerate(new) if p.process_id in ("C1","C2")) + 1
    for r in range(1, rounds+1):
        for t in (c3, c4, c5):
            new.insert(ins, replace(t, process_id=f"{t.process_id}_{r}",
                process_name=f"{t.process_name} (round {r})"))
            ins += 1
    return _clone(data, processes=tuple(new))

def _add_cooperative(data, pid, add_type, rate):
    procs = []
    for p in data.processes:
        if p.process_id == pid:
            procs.append(replace(p, requirements=tuple(
                list(p.requirements) + [EquipmentRequirement(add_type, rate)]
            ), note=f"{p.note}; +{add_type}"))
        else:
            procs.append(p)
    return _clone(data, processes=tuple(procs))

def _compose(*funcs):
    def composed(data):
        for f in funcs:
            data = f(data)
        return data
    return composed

# ======================================================================
# 64用例定义
# ======================================================================
def all_variants() -> list[Variant]:
    variants = []

    def add(case_id, category, desc, transform, notes="", severe=False):
        variants.append(Variant(case_id, category, desc, transform, notes))
        # Track severity in notes for reporting (category already distinguishes)

    # ===== 基准 (1) =====
    add("baseline", "基准", "原始数据", lambda d: d, "基准对照")

    # ===== 设备扰动 - 轻度 (9) =====
    add("add_1_m5", "设备-轻度", "班组1 +1 M5", lambda d: _add_equipment(d,1,M5,1))
    add("add_1_m4", "设备-轻度", "班组1 +1 M4", lambda d: _add_equipment(d,1,M4,1))
    add("add_2_m1", "设备-轻度", "班组1 +2 M1", lambda d: _add_equipment(d,1,M1,2))
    add("add_3_m3", "设备-轻度", "班组1 +3 M3", lambda d: _add_equipment(d,1,M3,3))
    add("reduce_m1_2", "设备-轻度", "M1只保留2台", lambda d: _reduce_equipment(d,1,M1,2))
    add("reduce_m2_2", "设备-轻度", "M2只保留2台", lambda d: _reduce_equipment(d,1,M2,2))
    add("reduce_m3_2", "设备-轻度", "M3只保留2台", lambda d: _reduce_equipment(d,1,M3,2))
    add("reduce_m123_3", "设备-轻度", "M1/M2/M3各保留3台",
        _compose(lambda d: _reduce_equipment(d,1,M1,3),
                 lambda d: _reduce_equipment(d,1,M2,3),
                 lambda d: _reduce_equipment(d,1,M3,3)))
    add("add_m4_and_m5", "设备-轻度", "同时+1 M4和+1 M5",
        _compose(lambda d: _add_equipment(d,1,M4,1),
                 lambda d: _add_equipment(d,1,M5,1)))
    add("reduce_m1_1", "设备-轻度", "M1只保留1台 (极限稀缺)", lambda d: _reduce_equipment(d,1,M1,1))
    add("add_5_m2", "设备-轻度", "班组1 +5 M2", lambda d: _add_equipment(d,1,M2,5))
    add("remove_m3", "设备-轻度", "M3只保留1台", lambda d: _reduce_equipment(d,1,M3,1))

    # ===== 距离扰动 - 轻度 (8) =====
    add("dist_a_x1.5", "距离-轻度", "A车间距离×1.5", lambda d: _scale_to_ws(d,"A",1.5))
    add("dist_b_x1.5", "距离-轻度", "B车间距离×1.5", lambda d: _scale_to_ws(d,"B",1.5))
    add("dist_e_x2.0", "距离-轻度", "E车间距离×2", lambda d: _scale_to_ws(d,"E",2.0))
    add("dist_c_d_x2", "距离-轻度", "C↔D距离×2 (核心路径)", lambda d: _scale_pair(d,"C","D",2.0))
    add("dist_crew1_x1.5", "距离-轻度", "班组1到各车间×1.5", lambda d: _scale_from_ws(d,"Crew 1",1.5))
    add("dist_crew2_x1.5", "距离-轻度", "班组2到各车间×1.5", lambda d: _scale_from_ws(d,"Crew 2",1.5))
    add("dist_c_a_x2", "距离-轻度", "C↔A距离×2", lambda d: _scale_pair(d,"A","C",2.0))
    add("dist_d_x1.8", "距离-轻度", "D车间距离×1.8", lambda d: _scale_to_ws(d,"D",1.8))
    add("dist_a_d_x2", "距离-轻度", "A↔D距离×2", lambda d: _scale_pair(d,"A","D",2.0))
    add("dist_b_e_x3", "距离-轻度", "B↔E距离×3", lambda d: _scale_pair(d,"B","E",3.0))

    # ===== 效率扰动 - 轻度 (8) =====
    add("eff_m1_p20", "效率-轻度", "M1效率+20%", lambda d: _scale_requirement_rate(d,M1,1.20))
    add("eff_m2_m20", "效率-轻度", "M2效率-20%", lambda d: _scale_requirement_rate(d,M2,0.80))
    add("eff_m3_p50", "效率-轻度", "M3效率+50%", lambda d: _scale_requirement_rate(d,M3,1.50))
    add("eff_m4_m20", "效率-轻度", "M4效率-20%", lambda d: _scale_requirement_rate(d,M4,0.80))
    add("eff_m5_m10", "效率-轻度", "M5效率-10%", lambda d: _scale_requirement_rate(d,M5,0.90))
    add("eff_m1_m30", "效率-轻度", "M1效率-30%", lambda d: _scale_requirement_rate(d,M1,0.70))
    add("eff_m3_m30", "效率-轻度", "M3效率-30%", lambda d: _scale_requirement_rate(d,M3,0.70))
    add("eff_m2_p30", "效率-轻度", "M2效率+30%", lambda d: _scale_requirement_rate(d,M2,1.30))
    add("eff_m5_p20", "效率-轻度", "M5效率+20%", lambda d: _scale_requirement_rate(d,M5,1.20))

    # ===== 工作量扰动 - 轻度 (5) =====
    add("work_a_x2", "工作量-轻度", "A车间工作量×2", lambda d: _scale_workload(d,"A",2.0))
    add("work_d_p30", "工作量-轻度", "D车间工作量+30%", lambda d: _scale_workload(d,"D",1.30))
    add("work_all_p10", "工作量-轻度", "全部工作量+10%", lambda d: _scale_all_workload(d,1.10))
    add("work_c_m30", "工作量-轻度", "C车间工作量-30%", lambda d: _scale_workload(d,"C",0.70))
    add("work_e_x2", "工作量-轻度", "E车间工作量×2", lambda d: _scale_workload(d,"E",2.0))
    add("work_b_x2", "工作量-轻度", "B车间工作量×2", lambda d: _scale_workload(d,"B",2.0))

    # ===== 速度扰动 - 轻度 (4) =====
    add("speed_1_5", "速度-轻度", "设备速度1.5 m/s", lambda d: _change_speed(d,1.5))
    add("speed_3_0", "速度-轻度", "设备速度3.0 m/s", lambda d: _change_speed(d,3.0))
    add("speed_1_0", "速度-轻度", "设备速度1.0 m/s", lambda d: _change_speed(d,1.0))
    add("speed_4_0", "速度-轻度", "设备速度4.0 m/s", lambda d: _change_speed(d,4.0))
    add("speed_0_8", "速度-轻度", "设备速度0.8 m/s", lambda d: _change_speed(d,0.8))

    # ===== 流程扰动 - 轻度 (5) =====
    add("swap_a2_a3", "流程-轻度", "交换A2/A3", lambda d: _swap_processes(d,"A2","A3"))
    add("swap_c1_c2", "流程-轻度", "交换C1/C2", lambda d: _swap_processes(d,"C1","C2"))
    add("swap_e1_e2", "流程-轻度", "交换E1/E2", lambda d: _swap_processes(d,"E1","E2"))
    add("add_coop_b2", "流程-轻度", "B2变成双设备协同(+M1,效率3000)",
        lambda d: _add_cooperative(d,"B2",M1,3000.0))
    add("add_coop_d2", "流程-轻度", "D2变成双设备协同(+M3,效率2500)",
        lambda d: _add_cooperative(d,"D2",M3,2500.0))

    # ===== 严重扰动 (16, 占25%) =====
    add("sev_dist_3x", "严重", "全距离×3",
        lambda d: _scale_all(d,3.0), severe=True)
    add("sev_dist_4x", "严重", "全距离×4",
        lambda d: _scale_all(d,4.0), severe=True)
    add("sev_m5_50_dist2x", "严重", "M5效率50% + 全距离×2",
        _compose(lambda d: _scale_requirement_rate(d,M5,0.50),
                 lambda d: _scale_all(d,2.0)), severe=True)
    add("sev_m4_40_m5_40", "严重", "M4效率40% + M5效率40% (双瓶颈崩坏)",
        _compose(lambda d: _scale_requirement_rate(d,M4,0.40),
                 lambda d: _scale_requirement_rate(d,M5,0.40)), severe=True)
    add("sev_isolate_c_5x", "严重", "C车间距离×5",
        lambda d: _scale_to_ws(d,"C",5.0), severe=True)
    add("sev_isolate_d_5x", "严重", "D车间距离×5",
        lambda d: _scale_to_ws(d,"D",5.0), severe=True)
    add("sev_asym_d_5x", "严重", "D出发×5, 到达不变 (极端不对称)",
        lambda d: _scale_from_ws(d,"D",5.0), severe=True)
    add("sev_speed_0_5", "严重", "设备速度降至0.5 m/s",
        lambda d: _change_speed(d,0.5), severe=True)
    add("sev_half_all_eq", "严重", "所有设备台数减半",
        _compose(lambda d: _reduce_equipment(d,1,M1,2),
                 lambda d: _reduce_equipment(d,1,M2,2),
                 lambda d: _reduce_equipment(d,1,M3,2),
                 lambda d: _reduce_equipment(d,1,M4,1),
                 lambda d: _reduce_equipment(d,1,M5,1)), severe=True)
    add("sev_work_all_x3", "严重", "全部工作量×3",
        lambda d: _scale_all_workload(d,3.0), severe=True)
    add("sev_dist3x_m5_30", "严重", "全距离×3 + M5效率30%",
        _compose(lambda d: _scale_all(d,3.0),
                 lambda d: _scale_requirement_rate(d,M5,0.30)), severe=True)
    add("sev_c5_d_dist5x", "严重", "C5轮 + D距离×5",
        _compose(lambda d: _add_rounds(d,5),
                 lambda d: _scale_to_ws(d,"D",5.0)), severe=True)
    add("sev_dist4x_slow_m45", "严重", "距离×4 + M4效率30% + M5效率30%",
        _compose(lambda d: _scale_all(d,4.0),
                 lambda d: _scale_requirement_rate(d,M4,0.30),
                 lambda d: _scale_requirement_rate(d,M5,0.30)), severe=True)
    add("sev_reverse_all", "严重", "A/B/D车间全部反转",
        _compose(lambda d: _swap_processes(d,"A1","A3"),
                 lambda d: _swap_processes(d,"B1","B3"),
                 lambda d: _swap_processes(d,"D3","D6")), severe=True)
    add("sev_asym_5x_slow_all", "严重", "D出发×5 + M4效率50% + M5效率50%",
        _compose(lambda d: _scale_from_ws(d,"D",5.0),
                 lambda d: _scale_requirement_rate(d,M4,0.50),
                 lambda d: _scale_requirement_rate(d,M5,0.50)), severe=True)
    add("sev_c10_rounds", "严重", "C3-C5扩展为10轮",
        lambda d: _add_rounds(d,10), severe=True)

    return variants


# ======================================================================
def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--time-limit", type=float, default=25.0)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--cases", nargs="*")
    parser.add_argument("--start", type=int, default=0, help="Start index (0-based)")
    args = parser.parse_args()

    base_data = load_problem_b_data(PACKAGE_ROOT)
    variants = all_variants()
    if args.cases:
        wanted = set(args.cases)
        variants = [v for v in variants if v.case_id in wanted]
    if args.start > 0:
        variants = variants[args.start:]

    print(f"Total variants: {len(variants)}")

    rows = []
    csv_path = ANALYSIS_DIR / "model_evaluation_stress_tests_full64.csv"
    md_path = ANALYSIS_DIR / "model_evaluation_stress_tests_full64.md"

    for idx, variant in enumerate(variants, start=1 + args.start):
        case_id = variant.case_id
        print(f"[{idx}/{len(variants)+args.start}] {case_id} ...", end=" ", flush=True)
        data = variant.transform(base_data)
        row = _run_case(data, variant, args.time_limit, args.workers)
        rows.append(row)
        # Print quick result
        m = row.get("model_makespan_seconds","?")
        c = row.get("cp_objective_seconds","?")
        g = row.get("model_vs_cp_objective_ratio","?")
        print(f"Model={m}s CP={c}s gap={g}")

    _write_csv(rows, csv_path)
    _write_markdown(rows, md_path)
    print(f"\nDone. CSV: {csv_path}")

if __name__ == "__main__":
    main()
