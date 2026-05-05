"""
数据加载模块 — 从 B-附件.xlsx 读取工序、设备、距离数据.

核心函数:
  load_problem_b_data()   — 加载全部数据, 返回 ProblemBData
  expand_processes()      — 将 C3-C5 展开为三轮, 标注 seq_index 和 chain_remaining
"""
from __future__ import annotations

from dataclasses import dataclass
from math import ceil
from pathlib import Path
import re

from openpyxl import load_workbook

from models.equipment import EquipmentUnit
from models.process import EquipmentRequirement, Process


EQUIPMENT_NAME_ALIASES = {
    "\u81ea\u52a8\u5316\u8f93\u9001\u81c2": "Automated Conveying Arm",
    "\u5de5\u4e1a\u6e05\u6d17\u673a": "Industrial Cleaning Machine",
    "\u7cbe\u5bc6\u704c\u88c5\u673a": "Precision Filling Machine",
    "\u81ea\u52a8\u4f20\u611f\u591a\u529f\u80fd\u673a": "Automatic Sensing Multi-Function Machine",
    "\u9ad8\u901f\u629b\u5149\u673a": "High-speed Polishing Machine",
}


@dataclass(frozen=True)
class ProblemBData:
    workbook_path: Path
    processes: tuple[Process, ...]
    equipment_by_crew_type: dict[tuple[int, str], tuple[EquipmentUnit, ...]]
    distances_m: dict[tuple[str, str], float]
    crew_origins: dict[int, str]

    def crew_equipment(self, crew: int, equipment_type: str) -> tuple[EquipmentUnit, ...]:
        equipment_type = _normalize_equipment_type(equipment_type)
        return self.equipment_by_crew_type.get((crew, equipment_type), ())

    def distance_m(self, origin: str, destination: str) -> float:
        origin = _normalize_location(origin)
        destination = _normalize_location(destination)
        if (origin, destination) in self.distances_m:
            return self.distances_m[(origin, destination)]
        if (destination, origin) in self.distances_m:
            return self.distances_m[(destination, origin)]
        raise KeyError(f"No distance found between {origin!r} and {destination!r}")

    def initial_travel_seconds(self, crew: int, workshop: str, speed_m_per_s: float) -> int:
        origin = self.crew_origins[crew]
        return int(ceil(self.distance_m(origin, workshop) / speed_m_per_s))


def load_problem_b_data(base_dir: str | Path) -> ProblemBData:
    """Load Problem B workbook data without modifying the input workbook."""

    base_dir = Path(base_dir).resolve()
    workbook_path = _find_workbook(base_dir)
    workbook = load_workbook(workbook_path, read_only=True, data_only=True)

    process_sheet = _find_sheet(workbook, ["Process Flow Table", "\u5de5\u5e8f\u6d41\u7a0b\u8868"])
    equipment_sheet = _find_sheet(workbook, ["Crew Configuration Table", "\u73ed\u7ec4\u914d\u7f6e\u8868"])
    distance_sheet = _find_sheet(workbook, ["Workshop Distance Table", "\u8f66\u95f4\u8ddd\u79bb\u8868"])

    processes = tuple(_read_processes(process_sheet))
    equipment = _read_equipment(equipment_sheet)
    distances = _read_distances(distance_sheet)
    crew_origins = _crew_origins_from_distances()

    return ProblemBData(
        workbook_path=workbook_path,
        processes=processes,
        equipment_by_crew_type=equipment,
        distances_m=distances,
        crew_origins=crew_origins,
    )


def expand_processes(processes: tuple[Process, ...] | list[Process]) -> tuple[Process, ...]:
    """Expand C3-C5 into three rounds and annotate workshop sequence metadata."""

    by_workshop: dict[str, list[Process]] = {}
    for process in processes:
        by_workshop.setdefault(process.workshop, []).append(process)

    expanded: list[Process] = []
    for workshop in sorted(by_workshop):
        ordered = sorted(by_workshop[workshop], key=lambda item: _process_index(item.process_id))
        workshop_processes: list[Process] = []
        if workshop == "C":
            base_by_id = {process.process_id: process for process in ordered}
            for process_id in ("C1", "C2"):
                if process_id in base_by_id:
                    workshop_processes.append(base_by_id[process_id])
            for repeat in range(1, 4):
                for process_id in ("C3", "C4", "C5"):
                    process = base_by_id.get(process_id)
                    if process is None:
                        continue
                    workshop_processes.append(
                        Process(
                            workshop=process.workshop,
                            process_id=f"{process.process_id}_{repeat}",
                            process_name=f"{process.process_name} (round {repeat})",
                            workload=process.workload,
                            requirements=process.requirements,
                            note=process.note,
                        )
                    )
        else:
            workshop_processes = ordered

        chain_remaining_by_index = _chain_remaining(workshop_processes)
        for seq_index, process in enumerate(workshop_processes):
            expanded.append(
                Process(
                    workshop=process.workshop,
                    process_id=process.process_id,
                    process_name=process.process_name,
                    workload=process.workload,
                    requirements=process.requirements,
                    note=process.note,
                    seq_index=seq_index,
                    chain_remaining=chain_remaining_by_index[seq_index],
                )
            )

    return tuple(expanded)


def _find_workbook(base_dir: Path) -> Path:
    candidates = [
        base_dir.parent / "B-attachment.xlsx",
        base_dir.parent / "B-\u9644\u4ef6.xlsx",
        base_dir / "B-attachment.xlsx",
        base_dir / "B-\u9644\u4ef6.xlsx",
    ]
    for path in candidates:
        if path.exists():
            return path
    candidate_text = "\n".join(str(path) for path in candidates)
    raise FileNotFoundError(f"Could not find Problem B workbook. Checked:\n{candidate_text}")


def _find_sheet(workbook, names: list[str]):
    normalized_names = {_normalize_sheet_name(name) for name in names}
    for name in names:
        if name in workbook.sheetnames:
            return workbook[name]
    for sheet_name in workbook.sheetnames:
        if _normalize_sheet_name(sheet_name) in normalized_names:
            return workbook[sheet_name]
    raise KeyError(f"Missing worksheet. Expected one of: {names}")


def _read_processes(sheet) -> list[Process]:
    processes: list[Process] = []
    current_workshop = ""
    for row in sheet.iter_rows(min_row=2, values_only=True):
        workshop, process_raw, efficiency_raw, workload_raw, *rest = row
        if workshop:
            current_workshop = _normalize_location(str(workshop))
        if not process_raw:
            continue

        process_id, process_name = _split_process_id(str(process_raw))
        workload = _first_number(str(workload_raw))
        requirements = tuple(_parse_requirements(str(efficiency_raw)))
        note = _clean_text(rest[0]) if rest else ""

        processes.append(
            Process(
                workshop=current_workshop,
                process_id=process_id,
                process_name=process_name,
                workload=workload,
                requirements=requirements,
                note=note,
            )
        )
    return processes


def _read_equipment(sheet) -> dict[tuple[int, str], tuple[EquipmentUnit, ...]]:
    equipment: dict[tuple[int, str], tuple[EquipmentUnit, ...]] = {}

    for row in sheet.iter_rows(min_row=2, values_only=True):
        equipment_type = _normalize_equipment_type(_clean_text(row[0]))
        if not equipment_type:
            continue
        crew1_ids = _parse_equipment_ids(row[1])
        crew2_ids = _parse_equipment_ids(row[2])
        crew1_count = int(row[3] or len(crew1_ids))
        crew2_count = int(row[4] or len(crew2_ids))
        speed = float(row[5])
        price = float(row[6]) if row[6] is not None else None

        crew1_ids = _ensure_ids(equipment_type, 1, crew1_ids, crew1_count)
        crew2_ids = _ensure_ids(equipment_type, 2, crew2_ids, crew2_count)

        equipment[(1, equipment_type)] = tuple(
            EquipmentUnit(equipment_id=eid, equipment_type=equipment_type, crew=1, speed_m_per_s=speed, unit_price=price)
            for eid in crew1_ids
        )
        equipment[(2, equipment_type)] = tuple(
            EquipmentUnit(equipment_id=eid, equipment_type=equipment_type, crew=2, speed_m_per_s=speed, unit_price=price)
            for eid in crew2_ids
        )

    return equipment


def _read_distances(sheet) -> dict[tuple[str, str], float]:
    distances: dict[tuple[str, str], float] = {}
    for row in sheet.iter_rows(min_row=2, values_only=True):
        origin, destination, distance_raw = row[:3]
        if not origin or not destination or distance_raw is None:
            continue
        distances[(_normalize_location(str(origin)), _normalize_location(str(destination)))] = _first_number(str(distance_raw))
    return distances


def _crew_origins_from_distances() -> dict[int, str]:
    """Crew origin labels are normalized to 'Crew N' by _normalize_location during _read_distances."""

    return {1: "Crew 1", 2: "Crew 2"}


def _parse_requirements(text: str) -> list[EquipmentRequirement]:
    text = _clean_text(text)
    text = (
        text.replace("\uff0c", ",")
        .replace("\uff1b", ",")
        .replace("\u3001", ",")
        .replace("\u548c", " and ")
    )
    parts = re.split(r"\s+and\s+|[,;]", text, flags=re.IGNORECASE)
    requirements: list[EquipmentRequirement] = []
    for part in parts:
        match = re.search(r"(.+?)(\d+(?:\.\d+)?)\s*m", part, flags=re.IGNORECASE)
        if not match:
            continue
        equipment_type = match.group(1).strip().strip(" ,;")
        rate = float(match.group(2))
        requirements.append(EquipmentRequirement(equipment_type=_normalize_equipment_type(equipment_type), rate_per_hour=rate))
    return requirements


def _parse_equipment_ids(value) -> list[str]:
    if value is None:
        return []
    text = str(value).replace("\r", "\n")
    parts = re.split(r"[\n,;\uff1b\u3001\u3002]+", text)
    return [item.strip() for item in parts if item.strip()]


def _ensure_ids(equipment_type: str, crew: int, ids: list[str], expected_count: int) -> list[str]:
    if len(ids) >= expected_count:
        return ids[:expected_count]
    completed = ids[:]
    start = len(completed) + 1
    for idx in range(start, expected_count + 1):
        completed.append(f"{equipment_type}{crew}-{idx}")
    return completed


def _split_process_id(text: str) -> tuple[str, str]:
    if "." in text:
        process_id, process_name = text.split(".", 1)
        return process_id.strip(), process_name.strip()
    return text.strip(), text.strip()


def _process_index(process_id: str) -> int:
    match = re.search(r"\d+", process_id)
    if not match:
        raise ValueError(f"Cannot determine process order from {process_id!r}")
    return int(match.group(0))


def _chain_remaining(processes: list[Process]) -> list[int]:
    durations = [
        max(requirement.processing_seconds(process.workload) for requirement in process.requirements)
        for process in processes
    ]
    remaining = [0] * len(processes)
    total = 0
    for index in range(len(processes) - 1, -1, -1):
        total += durations[index]
        remaining[index] = total
    return remaining


def _normalize_location(value: str) -> str:
    value = _clean_text(value)
    value = re.sub(r"\s+", " ", value)
    crew_match = re.fullmatch(r"(?:Crew|\u73ed\u7ec4)\s*(\d+)", value, flags=re.IGNORECASE)
    if crew_match:
        return f"Crew {int(crew_match.group(1))}"
    return value.replace("\u8f66\u95f4", "").strip()


def _normalize_sheet_name(value: str) -> str:
    aliases = {
        "\u5de5\u5e8f\u6d41\u7a0b\u8868": "Process Flow Table",
        "\u73ed\u7ec4\u914d\u7f6e\u8868": "Crew Configuration Table",
        "\u8f66\u95f4\u8ddd\u79bb\u8868": "Workshop Distance Table",
    }
    value = _clean_text(value)
    return aliases.get(value, value)


def _normalize_equipment_type(value: str) -> str:
    value = _clean_text(value)
    value = re.sub(r"\s+", " ", value).strip(" ,;")
    return EQUIPMENT_NAME_ALIASES.get(value, value)


def _clean_text(value) -> str:
    if value is None:
        return ""
    return str(value).strip()


def _first_number(text: str) -> float:
    match = re.search(r"\d+(?:\.\d+)?", text)
    if not match:
        raise ValueError(f"No numeric value found in {text!r}")
    return float(match.group(0))
