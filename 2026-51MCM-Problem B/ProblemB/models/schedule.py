"""调度结果数据模型 — Q1/Q2/Q3 的调度行和结果."""
from __future__ import annotations
from dataclasses import dataclass

def seconds_to_hms(seconds: int) -> str:
    """秒数 → HH:MM:SS 格式."""
    h, r = divmod(seconds, 3600)
    m, s = divmod(r, 60)
    return f"{h:02d}:{m:02d}:{s:02d}"

@dataclass(frozen=True)
class ScheduleRow:
    """Q1 调度行 (单车间, 无转运)."""
    sequence: int
    equipment_id: str; equipment_type: str; crew: int
    process_id: str; process_name: str
    start_seconds: int; end_seconds: int; duration_seconds: int
    start_time = property(lambda self: seconds_to_hms(self.start_seconds))
    end_time   = property(lambda self: seconds_to_hms(self.end_seconds))

@dataclass(frozen=True)
class Q1Result:
    """Q1 结果. include_initial_travel 区分两种口径 (不计/计入初始转运)."""
    include_initial_travel: bool
    initial_travel_seconds: int
    makespan_seconds: int
    schedule_rows: tuple[ScheduleRow, ...]
    makespan_time = property(lambda self: seconds_to_hms(self.makespan_seconds))

@dataclass(frozen=True)
class Q2ScheduleRow:
    """Q2 调度行 (多车间, 含转运)."""
    sequence: int
    equipment_id: str; equipment_type: str; crew: int; workshop: str
    process_id: str; process_name: str
    start_seconds: int; end_seconds: int; duration_seconds: int
    transit_seconds: int; previous_location: str
    start_time = property(lambda self: seconds_to_hms(self.start_seconds))
    end_time   = property(lambda self: seconds_to_hms(self.end_seconds))

@dataclass(frozen=True)
class Q2Result:
    """Q2 结果. gap = makespan - lower_bound; 为 0 表示达到下界."""
    makespan_seconds: int
    schedule_rows: tuple[Q2ScheduleRow, ...]
    lower_bound_seconds: int = 0
    validation_messages: tuple[str, ...] = ()
    strategy_name: str = "SGS"
    makespan_time   = property(lambda self: seconds_to_hms(self.makespan_seconds))
    lower_bound_time = property(lambda self: seconds_to_hms(self.lower_bound_seconds))
    @property
    def gap_seconds(self): return self.makespan_seconds - self.lower_bound_seconds
    @property
    def gap_ratio(self): return self.gap_seconds / self.lower_bound_seconds if self.lower_bound_seconds else 0.0

@dataclass(frozen=True)
class Q3ScheduleRow:
    """Q3 调度行 (双班组). 同 Q2, 额外记录班组."""
    sequence: int
    equipment_id: str; equipment_type: str; crew: int; workshop: str
    process_id: str; process_name: str
    start_seconds: int; end_seconds: int; duration_seconds: int
    transit_seconds: int; previous_location: str
    start_time = property(lambda self: seconds_to_hms(self.start_seconds))
    end_time   = property(lambda self: seconds_to_hms(self.end_seconds))

@dataclass(frozen=True)
class Q3Result:
    """Q3 结果. assignment_name 记录瓶颈任务到班组的分配方案名."""
    makespan_seconds: int
    schedule_rows: tuple[Q3ScheduleRow, ...]
    lower_bound_seconds: int = 0
    validation_messages: tuple[str, ...] = ()
    strategy_name: str = "Q3-SGS"
    assignment_name: str = ""
    makespan_time   = property(lambda self: seconds_to_hms(self.makespan_seconds))
    lower_bound_time = property(lambda self: seconds_to_hms(self.lower_bound_seconds))
    @property
    def gap_seconds(self): return self.makespan_seconds - self.lower_bound_seconds
    @property
    def gap_ratio(self): return self.gap_seconds / self.lower_bound_seconds if self.lower_bound_seconds else 0.0
