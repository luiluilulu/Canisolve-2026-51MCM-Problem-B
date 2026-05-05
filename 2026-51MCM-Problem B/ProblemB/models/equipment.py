"""设备实例数据模型."""
from __future__ import annotations
from dataclasses import dataclass

@dataclass(frozen=True)
class EquipmentUnit:
    """一台具体的设备实例, 属于某个班组.
    假设: 同类设备除初始位置外完全等效, 所有设备移动速度均为 2 m/s (基本假设 H6, H7).
    """
    equipment_id: str       # 设备编号, 如 "自动化输送臂1-3"
    equipment_type: str     # 设备类型 M1~M5
    crew: int               # 所属班组 (1 或 2)
    speed_m_per_s: float    # 移动速度 (统一 2 m/s)
    unit_price: float | None = None  # 单价, 仅 Q4 使用
