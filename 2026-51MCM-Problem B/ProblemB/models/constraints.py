"""调度可行性检查 — 验证调度表是否满足全部物理约束."""
from __future__ import annotations
from math import ceil
from data.data_loader import ProblemBData
from models.process import Process
from models.schedule import Q2ScheduleRow, Q3ScheduleRow

ScheduleCheckRow = Q2ScheduleRow | Q3ScheduleRow

# ---------------------------------------------------------------------------
# 四类约束检查
# ---------------------------------------------------------------------------

def check_precedence(rows, processes):
    """车间内工序优先级: 后序开始 ≥ 前序完成 (取所有设备需求的最晚者)."""
    messages: list[str] = []
    rows_by_process = _rows_by_process(rows)
    by_workshop: dict[str, list[Process]] = {}
    for p in processes:
        by_workshop.setdefault(p.workshop, []).append(p)
    for ws, procs in by_workshop.items():
        ordered = sorted(procs, key=lambda x: x.seq_index)
        for prev, cur in zip(ordered, ordered[1:]):
            pr = rows_by_process.get(prev.process_id, [])
            cr = rows_by_process.get(cur.process_id, [])
            if not pr or not cr: continue
            if max(r.end_seconds for r in pr) > min(r.start_seconds for r in cr):
                messages.append(f"{ws}: {cur.process_id} starts before {prev.process_id} completes")
    return not messages, messages

def check_equipment_exclusivity(rows):
    """设备独占性: 同一设备任意两段作业不重叠."""
    messages: list[str] = []
    by_eq: dict = {}
    for r in rows:
        by_eq.setdefault(r.equipment_id, []).append(r)
    for eid, eq_rows in by_eq.items():
        ordered = sorted(eq_rows, key=lambda x: (x.start_seconds, x.end_seconds))
        for a, b in zip(ordered, ordered[1:]):
            if b.start_seconds < a.end_seconds:
                messages.append(f"{eid}: overlap {a.process_id} / {b.process_id}")
    return not messages, messages

def check_cooperative_sync(rows, processes):
    """双设备协同同步: 同一工序的各设备需求共享同一开始时刻 S_j."""
    messages: list[str] = []
    rpm = _rows_by_process(rows)
    pmap = {p.process_id: p for p in processes}
    for pid, p in pmap.items():
        pr = rpm.get(pid, [])
        if len(pr) != len(p.requirements):
            messages.append(f"{pid}: need {len(p.requirements)} rows, got {len(pr)}")
            continue
        starts = {r.start_seconds for r in pr}
        if len(starts) > 1:
            messages.append(f"{pid}: cooperative rows have different starts: {sorted(starts)}")
    return not messages, messages

def check_transit(rows, data):
    """跨车间转运: 设备连续作业间留有足够的移动时间 (⌈距离/速度⌉)."""
    messages: list[str] = []
    eq_map = {u.equipment_id: u for units in data.equipment_by_crew_type.values() for u in units}
    by_eq: dict = {}
    for r in rows:
        by_eq.setdefault(r.equipment_id, []).append(r)
    for eid, eq_rows in by_eq.items():
        u = eq_map.get(eid)
        if not u: continue
        ordered = sorted(eq_rows, key=lambda x: (x.start_seconds, x.end_seconds))
        prev_loc = data.crew_origins[u.crew]
        prev_end = 0
        for r in ordered:
            need = 0 if prev_loc == r.workshop else int(ceil(
                data.distance_m(prev_loc, r.workshop) / u.speed_m_per_s))
            if r.start_seconds - prev_end < need:
                messages.append(f"{eid}: {prev_loc}->{r.workshop} need {need}s, has {r.start_seconds - prev_end}s")
            prev_loc = r.workshop
            prev_end = r.end_seconds
    return not messages, messages

# ---------------------------------------------------------------------------
# 合并检查入口
# ---------------------------------------------------------------------------

def check_q2_schedule(rows, processes, data):
    """Q2 全套可行性检查."""
    msgs: list[str] = []
    for ok, m in (check_precedence(rows, processes), check_equipment_exclusivity(rows),
                   check_cooperative_sync(rows, processes), check_transit(rows, data)):
        if not ok: msgs.extend(m)
    return not msgs, msgs

def check_q3_schedule(rows, processes, data):
    """Q3 全套可行性检查 (与 Q2 相同逻辑, 仅行类型不同)."""
    msgs: list[str] = []
    for ok, m in (check_precedence(rows, processes), check_equipment_exclusivity(rows),
                   check_cooperative_sync(rows, processes), check_transit(rows, data)):
        if not ok: msgs.extend(m)
    return not msgs, msgs

def _rows_by_process(rows):
    """将调度行按工序编号分组."""
    g: dict = {}
    for r in rows:
        g.setdefault(r.process_id, []).append(r)
    return g
