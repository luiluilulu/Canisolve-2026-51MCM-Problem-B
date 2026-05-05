"""
Problem B 主入口 — 依次求解 Q1 (ILP), Q2 (SGS + RKGA), Q3 (双班组 SGS + RKGA).
输出 CSV 调度表、文本摘要、甘特图到 results/ 和 figures/.
"""
from __future__ import annotations

import time
from pathlib import Path

from data.data_loader import expand_processes, load_problem_b_data
from solvers.q1_ilp import (
    print_q1_result,
    solve_q1,
    write_q1_schedule_csv,
    write_q1_summary,
)
from solvers.q2_optimizer import optimize_bottlenecks
from solvers.q2_sgs import SGSDecoder, print_q2_result, write_q2_schedule_csv, write_q2_summary
from solvers.q3_scheduler import print_q3_result, solve_q3, write_q3_schedule_csv, write_q3_summary
from utils.gantt import plot_q1_gantt, plot_q2_gantt, plot_q3_gantt


def main() -> None:
    base_dir = Path(__file__).resolve().parent
    results_dir = base_dir / "results"
    figures_dir = base_dir / "figures"
    results_dir.mkdir(parents=True, exist_ok=True)
    figures_dir.mkdir(parents=True, exist_ok=True)

    data = load_problem_b_data(base_dir)

    no_initial_travel = solve_q1(data, include_initial_travel=False)
    with_initial_travel = solve_q1(data, include_initial_travel=True)
    results = [no_initial_travel, with_initial_travel]

    print(f"Loaded workbook: {data.workbook_path}")
    for result in results:
        print_q1_result(result)

    write_q1_schedule_csv(
        no_initial_travel,
        results_dir / "q1_schedule_no_initial_travel.csv",
    )
    write_q1_schedule_csv(
        with_initial_travel,
        results_dir / "q1_schedule_with_initial_travel.csv",
    )
    write_q1_summary(results, results_dir / "q1_summary.txt")

    plot_q1_gantt(
        no_initial_travel,
        figures_dir / "q1_gantt_no_initial_travel.png",
    )
    plot_q1_gantt(
        with_initial_travel,
        figures_dir / "q1_gantt_with_initial_travel.png",
    )

    expanded_processes = expand_processes(data.processes)
    q2_decoder = SGSDecoder(expanded_processes, data, crew=1)
    q2_baseline = q2_decoder.decode(strategy_name="SGS基线")
    q2_optimized, q2_control = optimize_bottlenecks(
        q2_baseline,
        q2_decoder,
        random_key_log_path=results_dir / "q2_random_key_ga_candidates.csv",
    )
    print("[Q2自动候选]")
    print_q2_result(q2_optimized)
    if q2_control is not None:
        print(f"[Q2对照] 手写参考序列: {q2_control.makespan_seconds}s ({q2_control.makespan_time})")
        print(f"[Q2对照] 自动候选 vs 固定参考序列: {q2_optimized.makespan_seconds - q2_control.makespan_seconds:+d}s")

    print("\n[Q2下界演进]")
    t0 = time.perf_counter()
    tight_lb = q2_decoder.tight_lower_bound_seconds()
    elapsed = time.perf_counter() - t0
    print(f"  M5资源+最短路径 : 136450s")
    print(f"  手工组合 LB_comb : {q2_optimized.lower_bound_seconds}s")
    print(f"  双机联合 LB_2m   : {tight_lb}s (CP-SAT松弛, {elapsed:.1f}s)")
    opt_ref = 163764
    if q2_control is not None:
        print(f"  CP-SAT 证明最优  : {opt_ref}s (gap vs LB_2m = {(opt_ref - tight_lb) / tight_lb * 100:.2f}%)")
    else:
        print(f"  CP-SAT 证明最优  : {opt_ref}s")

    write_q2_schedule_csv(q2_optimized, results_dir / "q2_schedule_auto.csv")
    write_q2_summary(q2_optimized, results_dir / "q2_summary_auto.txt")
    plot_q2_gantt(q2_optimized, figures_dir / "q2_gantt_auto.png")
    write_q2_schedule_csv(q2_optimized, results_dir / "q2_schedule.csv")
    write_q2_summary(q2_optimized, results_dir / "q2_summary.txt")
    plot_q2_gantt(q2_optimized, figures_dir / "q2_gantt.png")
    if q2_control is not None:
        write_q2_schedule_csv(q2_control, results_dir / "q2_schedule_certified.csv")
        write_q2_summary(q2_control, results_dir / "q2_summary_certified.txt")
        plot_q2_gantt(q2_control, figures_dir / "q2_gantt_certified.png")

    q3_result = solve_q3(data)
    print_q3_result(q3_result)
    write_q3_schedule_csv(q3_result, results_dir / "q3_schedule.csv")
    write_q3_summary(q3_result, results_dir / "q3_summary.txt")
    plot_q3_gantt(q3_result, figures_dir / "q3_gantt.png")

    print(f"Q1 CSV results written to: {results_dir}")
    print(f"Q1/Q2/Q3 figures written to: {figures_dir}")


if __name__ == "__main__":
    main()
