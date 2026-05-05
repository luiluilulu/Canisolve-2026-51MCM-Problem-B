"""工序数据模型 — 工序需求 (EquipmentRequirement) 和工序本身 (Process)."""
from __future__ import annotations
from dataclasses import dataclass
from math import ceil

@dataclass(frozen=True)
class EquipmentRequirement:
    """工序对某一类设备的需求. 作业时间公式: p_jr = ⌈3600 × V_j / η_jr⌉ (基本假设 H11)."""
    equipment_type: str      # 设备类型 M1~M5
    rate_per_hour: float     # 作业效率 η_jr, 单位 m³/h

    def processing_seconds(self, workload: float) -> int:
        """返回该需求的实际作业时间 (秒, 向上取整)."""
        return int(ceil(3600 * workload / self.rate_per_hour))

@dataclass(frozen=True)
class Process:
    """一道工序. requirements 长度为 1 (单设备) 或 2 (双设备协同)."""
    workshop: str                              # 所属车间 A/B/C/D/E
    process_id: str                            # 工序编号, 如 "C3_1"
    process_name: str                          # 工序名称
    workload: float                            # 工程量 V_j (m³)
    requirements: tuple[EquipmentRequirement, ...]  # 所需设备类型列表
    note: str = ""                             # 备注
    seq_index: int = 0                         # 车间内序号
    chain_remaining: int = 0                   # 到车间结束的剩余链时长 (秒)
