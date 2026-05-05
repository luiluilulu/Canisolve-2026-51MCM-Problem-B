"""
Q2 tight lower bound via CP-SAT two-machine (M4+M5) relaxation.

Relaxes M1/M2/M3 capacity (unlimited), keeps only M4 and M5 constraints
with transit times. The optimal value is a valid lower bound for Q2.

Key coupling captured that the hand bound misses:
  - C-chain alternating: C4_i (M5) -> C5_i (M4) -> C3_{i+1} -> C4_{i+1} (M5) ...
  - Cooperative sync at D4, B4: both M4 and M5 must be present
  - M4/M5 transit between workshops
"""

from __future__ import annotations

from math import ceil
from pathlib import Path
import sys
import time

from ortools.sat.python import cp_model

PACKAGE_ROOT = Path(__file__).resolve().parents[1]
if str(PACKAGE_ROOT) not in sys.path:
    sys.path.insert(0, str(PACKAGE_ROOT))

from data.data_loader import ProblemBData, expand_processes, load_problem_b_data


def compute_two_machine_lower_bound(
    data: ProblemBData,
    processes: tuple,
    time_limit: float = 300.0,
) -> dict:
    """Two-machine (M4+M5) CP-SAT relaxation lower bound.

    Uses circuit-based sequencing with transition costs for each bottleneck
    equipment.  M1/M2/M3 have unlimited capacity.
    """
    model = cp_model.CpModel()
    horizon = 300000

    # ---- helpers ----
    def transit(origin: str, dest: str, speed: float = 2.0) -> int:
        if origin == dest:
            return 0
        return int(ceil(data.distance_m(origin, dest) / speed))

    origin = data.crew_origins[1]
    speed = 2.0  # all equipment moves at 2 m/s

    # ---- identify bottleneck tasks ----
    m4_tasks: list[tuple[str, str, int]] = []  # (process_id, workshop, duration)
    m5_tasks: list[tuple[str, str, int]] = []
    for p in processes:
        for req in p.requirements:
            dur = req.processing_seconds(p.workload)
            if req.equipment_type == "Automatic Sensing Multi-Function Machine":
                m4_tasks.append((p.process_id, p.workshop, dur))
            elif req.equipment_type == "High-speed Polishing Machine":
                m5_tasks.append((p.process_id, p.workshop, dur))

    # ---- process start & completion ----
    S: dict[str, cp_model.IntVar] = {}
    C: dict[str, cp_model.IntVar] = {}
    proc_dur: dict[str, int] = {}
    for p in processes:
        d = max(r.processing_seconds(p.workload) for r in p.requirements)
        proc_dur[p.process_id] = d
        S[p.process_id] = model.NewIntVar(0, horizon, f"S_{p.process_id}")
        C[p.process_id] = model.NewIntVar(0, horizon, f"C_{p.process_id}")
        model.Add(C[p.process_id] == S[p.process_id] + d)

    makespan = model.NewIntVar(0, horizon, "makespan")

    # ---- workshop chain precedence ----
    by_workshop: dict[str, list] = {}
    for p in processes:
        by_workshop.setdefault(p.workshop, []).append(p)
    for ws_procs in by_workshop.values():
        ordered = sorted(ws_procs, key=lambda x: x.seq_index)
        for a, b in zip(ordered, ordered[1:]):
            model.Add(C[a.process_id] <= S[b.process_id])

    # ---- makespan >= all completions ----
    for p in processes:
        model.Add(makespan >= C[p.process_id])

    # ---- circuit-based sequencing for one equipment type ----
    big_m = 500000

    def add_equipment_sequencing(
        tasks: list[tuple[str, str, int]],
        eq_label: str,
    ) -> None:
        """Add circuit-based sequence + transit constraints for one equipment."""
        n = len(tasks)
        if n <= 1:
            return

        # Node 0 = dummy start/end (origin)
        # Nodes 1..n = tasks
        num_nodes = n + 1

        # arc[i][j] = BoolVar, true if equipment goes directly from i to j
        # i=0 is the start node
        arcs: list[tuple[int, int, cp_model.IntVar]] = []

        # transit matrix
        t_matrix: dict[tuple[int, int], int] = {}
        for i in range(n):
            pid_i, ws_i, _ = tasks[i]
            # origin -> task i
            t_matrix[(0, i + 1)] = transit(origin, ws_i)
            # task i -> origin (end)
            t_matrix[(i + 1, 0)] = 0  # no transit needed after last task
            for j in range(n):
                if i != j:
                    _, ws_j, _ = tasks[j]
                    t_matrix[(i + 1, j + 1)] = transit(ws_i, ws_j)

        for i in range(num_nodes):
            for j in range(num_nodes):
                if i == j:
                    continue
                if i == 0 and j == 0:
                    continue
                arc_var = model.NewBoolVar(f"{eq_label}_arc_{i}_{j}")
                arcs.append((i, j, arc_var))

                if i == 0:
                    # start -> first task: S_task >= transit(origin, workshop)
                    pid_j, _, dur_j = tasks[j - 1]
                    t = t_matrix[(0, j)]
                    model.Add(S[pid_j] >= t).OnlyEnforceIf(arc_var)
                elif j == 0:
                    # last task -> end: makespan >= S_task + dur_task (already via C)
                    pass
                else:
                    # task i-1 -> task j-1
                    pid_i, _, dur_i = tasks[i - 1]
                    pid_j, _, _ = tasks[j - 1]
                    t = t_matrix[(i, j)]
                    model.Add(
                        S[pid_j] >= S[pid_i] + dur_i + t
                    ).OnlyEnforceIf(arc_var)

        model.AddCircuit(arcs)

    add_equipment_sequencing(m4_tasks, "M4")
    add_equipment_sequencing(m5_tasks, "M5")

    # ---- objective ----
    model.Minimize(makespan)

    # ---- solve ----
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = time_limit
    solver.parameters.num_search_workers = 8
    solver.parameters.log_search_progress = True

    t0 = time.perf_counter()
    status = solver.Solve(model)
    elapsed = time.perf_counter() - t0

    result: dict = {
        "status": solver.StatusName(status),
        "wall_time": elapsed,
    }

    if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        result["bound"] = int(solver.ObjectiveValue())
    elif status == cp_model.INFEASIBLE:
        result["bound"] = None
        result["error"] = "Model infeasible — check constraints."
    else:
        best_bound = solver.BestBound()
        result["bound"] = int(best_bound) if best_bound > 0 else None

    if result.get("bound"):
        result["bound_hms"] = _seconds_to_hms(result["bound"])

    return result


def _seconds_to_hms(sec: int) -> str:
    h, m = divmod(sec, 3600)
    m, s = divmod(m, 60)
    return f"{h:02d}:{m:02d}:{s:02d}"


def print_analysis(data, processes) -> None:
    """Print all lower bound components and the two-machine bound."""
    from solvers.q2_sgs import SGSDecoder

    decoder = SGSDecoder(processes, data, crew=1)
    lb_chain = decoder._workshop_chain_lower_bound()
    lb_resource = decoder._resource_workload_lower_bound()
    lb_m5 = decoder._single_bottleneck_release_tail_lower_bound(
        "High-speed Polishing Machine"
    )
    lb_m4 = decoder._single_bottleneck_release_tail_lower_bound(
        "Automatic Sensing Multi-Function Machine"
    )
    lb_comb = max(lb_chain, lb_resource, lb_m5, lb_m4)
    optimal = 163764

    print("=" * 72)
    print("Q2 下界分析 — 双机(M4+M5) CP-SAT 松弛")
    print("=" * 72)
    print(f"{'下界分量':<30} {'数值(s)':>10} {'时间':>15}")
    print(f"{'─' * 55}")
    print(f"{'车间链下界':<30} {lb_chain:>10} {_seconds_to_hms(lb_chain):>15}")
    print(f"{'资源负荷下界':<30} {lb_resource:>10} {_seconds_to_hms(lb_resource):>15}")
    print(f"{'M5 单机释放-尾链下界':<30} {lb_m5:>10} {_seconds_to_hms(lb_m5):>15}")
    print(f"{'M4 单机释放-尾链下界':<30} {lb_m4:>10} {_seconds_to_hms(lb_m4):>15}")
    print(f"{'─' * 55}")
    print(f"{'手工组合下界 LB_comb':<30} {lb_comb:>10} {_seconds_to_hms(lb_comb):>15}")
    print(f"{'CP-SAT 证明最优值':<30} {optimal:>10} {_seconds_to_hms(optimal):>15}")
    print(
        f"{'手工下界→最优 gap':<30} {optimal - lb_comb:>10}s "
        f"({(optimal - lb_comb) / lb_comb * 100:.2f}%)"
    )
    print()
    print("运行 CP-SAT 双机松弛 (M1/M2/M3 无限容量, 仅 M4+M5 电路排序+转运)...")

    result = compute_two_machine_lower_bound(data, processes, time_limit=300.0)

    print(f"\n  CP-SAT 状态    : {result['status']}")
    print(f"  耗时           : {result['wall_time']:.1f}s")
    if result.get("bound"):
        tight = result["bound"]
        print(f"  双机松弛下界   : {tight}s ({_seconds_to_hms(tight)})")
        if tight > lb_comb:
            improv = tight - lb_comb
            remaining = optimal - tight
            print(f"  相对手工下界提升: +{improv}s")
            print(f"  距最优剩余gap  : {remaining}s ({remaining / tight * 100:.2f}%)")
            print(f"  已消除手工gap  : {improv / (optimal - lb_comb) * 100:.1f}%")
        else:
            print(f"  (未超越手工下界 {lb_comb}s, 差距 {lb_comb - tight}s)")
            print(f"  说明: 双机松弛的某些约束可能比单机更松, 需检查公式")
    else:
        print(f"  未获得可行解, 错误: {result.get('error', 'unknown')}")


if __name__ == "__main__":
    data = load_problem_b_data(PACKAGE_ROOT)
    processes = expand_processes(data.processes)
    print_analysis(data, processes)
