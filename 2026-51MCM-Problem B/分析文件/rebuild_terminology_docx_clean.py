# -*- coding: utf-8 -*-
"""Rebuild 00_术语符号表.docx with the final unified notation."""

from __future__ import annotations

from pathlib import Path
from shutil import copy2

from docx import Document
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt


DOC_FONT = "宋体"
MATH_FONT = "Cambria Math"


def find_target() -> Path:
    root = Path(__file__).resolve().parents[1]
    for path in root.rglob("*.docx"):
        if path.name == "00_术语符号表.docx":
            return path
    raise FileNotFoundError("未找到 00_术语符号表.docx")


def set_cell_shading(cell, fill: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:fill"), fill)
    tc_pr.append(shd)


def set_cell_text(cell, text: str, math: bool = False, bold: bool = False) -> None:
    cell.text = ""
    paragraph = cell.paragraphs[0]
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER if math else WD_ALIGN_PARAGRAPH.LEFT
    run = paragraph.add_run(text)
    run.bold = bold
    run.font.name = MATH_FONT if math else DOC_FONT
    run._element.rPr.rFonts.set(qn("w:eastAsia"), MATH_FONT if math else DOC_FONT)
    run.font.size = Pt(10)


def add_table(
    doc: Document,
    title: str,
    headers: list[str],
    rows: list[list[str]],
    widths: list[float],
    math_cols: set[int] | None = None,
) -> None:
    math_cols = math_cols or set()
    doc.add_paragraph(title, style="Heading 2")
    table = doc.add_table(rows=1, cols=len(headers))
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.style = "Table Grid"

    for idx, header in enumerate(headers):
        cell = table.rows[0].cells[idx]
        set_cell_text(cell, header, bold=True)
        set_cell_shading(cell, "D9EAF7")
        cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
        cell.width = Cm(widths[idx])

    for row in rows:
        cells = table.add_row().cells
        for idx, value in enumerate(row):
            set_cell_text(cells[idx], value, math=(idx in math_cols))
            cells[idx].vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            cells[idx].width = Cm(widths[idx])
    doc.add_paragraph("")


def set_doc_style(doc: Document) -> None:
    styles = doc.styles
    styles["Normal"].font.name = DOC_FONT
    styles["Normal"]._element.rPr.rFonts.set(qn("w:eastAsia"), DOC_FONT)
    styles["Normal"].font.size = Pt(10.5)
    for name in ["Heading 1", "Heading 2"]:
        styles[name].font.name = DOC_FONT
        styles[name]._element.rPr.rFonts.set(qn("w:eastAsia"), DOC_FONT)


def build_doc() -> Document:
    doc = Document()
    set_doc_style(doc)

    section = doc.sections[0]
    section.top_margin = Cm(2.0)
    section.bottom_margin = Cm(2.0)
    section.left_margin = Cm(2.2)
    section.right_margin = Cm(2.2)

    title = doc.add_paragraph()
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = title.add_run("B题术语符号表与统一约定")
    run.bold = True
    run.font.name = DOC_FONT
    run._element.rPr.rFonts.set(qn("w:eastAsia"), DOC_FONT)
    run.font.size = Pt(16)

    doc.add_paragraph(
        "说明：本表按当前论文与代码最终口径整理。Big-M 常数统一记为 𝓑，"
        "预算统一记为 Budget；问题四购置变量统一使用 z_{gr}，"
        "扩展设备池统一记为 M_{g,r}^{new}。"
    )

    add_table(doc, "1. 集合、索引与基本对象", ["符号", "含义", "备注"], [
        ["W={A,B,C,D,E}", "车间集合", "五个车间"],
        ["G", "班组集合", "Q1/Q2: G={1}; Q3/Q4: G={1,2}"],
        ["R={M_1,M_2,M_3,M_4,M_5}", "设备类型集合", "依次为自动化输送臂、工业清洗机、精密灌装机、自动传感多功能机、高速抛光机"],
        ["J_w", "车间 w 的工序序列", "车间内严格串行"],
        ["𝓙=∪_{w∈W}J_w", "全部展开工序集合", "Q2及以后将 C3-C5 展开为三轮，共27道工序"],
        ["j, k", "工序索引", "j,k∈𝓙"],
        ["r", "设备类型索引", "r∈R"],
        ["R_j", "工序 j 所需设备类型集合", "|R_j|=1 或 2"],
        ["M_{g,r}", "班组 g 中设备类型 r 的具体设备实例集合", "Q3/Q4涉及两个班组"],
        ["m", "具体设备实例索引", "m∈M_{g,r}"],
        ["w(j)", "工序 j 所属车间", "w(j)∈W"],
        ["pred(j), succ(j)", "同一车间内工序 j 的直接前序/后继", "首工序无 pred，尾工序无 succ"],
        ["Ω", "SGS 当前可开工工序集合", "前序工序均已完成"],
        ["𝓙_dual", "双设备协同工序集合", "满足 |R_j|=2"],
    ], [4.5, 8.5, 4.5], {0})

    add_table(doc, "2. 参数与时间量", ["符号", "含义", "单位"], [
        ["V_j", "工序 j 的工程量", "m³"],
        ["η_{jr}", "设备类型 r 完成工序 j 时的作业效率", "m³/h"],
        ["p_{jr}=⌈3600V_j/η_{jr}⌉", "工序 j 中设备类型 r 的持续工作时间", "s"],
        ["p_j=max_{r∈R_j}p_{jr}", "工序 j 的瓶颈作业时间", "s"],
        ["D_{uv}", "地点 u 到地点 v 的距离", "m"],
        ["v_m", "设备实例 m 的移动速度", "m/s"],
        ["τ_{uvm}=⌈D_{uv}/v_m⌉", "设备 m 从地点 u 转运到地点 v 的时间；同车间内为0", "s"],
        ["τ_{uv}=⌈D_{uv}/2⌉", "所有设备同速2m/s时的简化转运时间", "s"],
        ["𝓑", "Big-M 常数，用于线性化设备先后关系", "s"],
        ["price_r", "购置一台设备类型 r 的费用", "元"],
        ["Budget", "问题四设备购置总预算", "元"],
    ], [5.3, 8.7, 3.0], {0})

    add_table(doc, "3. 决策变量与状态变量", ["符号", "类型", "含义"], [
        ["x_{jrm}", "0-1", "工序 j 对设备类型 r 的需求是否由设备实例 m 承担"],
        ["S_j", "连续", "工序 j 的开始时刻"],
        ["F_{jr}=S_j+p_{jr}", "连续", "工序 j 中设备类型 r 的需求完成时刻，也是该设备可释放时刻"],
        ["C_j=max_{r∈R_j}F_{jr}", "连续", "工序 j 的整体完成时刻"],
        ["y_{abm}", "0-1", "同一设备 m 上，任务需求 a 是否先于任务需求 b 执行；a,b均表示(j,r)形式的设备需求"],
        ["C_max", "连续", "全部任务的最大完工时间"],
        ["T_m", "连续", "SGS状态：设备 m 完成上一任务后可再次投入的时刻"],
        ["Loc_m", "离散", "SGS状态：设备 m 当前所在位置"],
        ["Ready_{jm}", "连续", "设备 m 转运到工序 j 所在车间后最早可投入的时刻"],
    ], [5.2, 3.2, 9.0], {0})

    add_table(doc, "4. SGS优先级与归一化函数", ["符号/公式", "含义", "备注"], [
        ["L_j", "工序 j 到所在车间结束的剩余链长度", "未归一化"],
        ["P_j", "工序 j 自身持续时间强度", "未归一化"],
        ["E_j", "按当前设备状态估计的工序 j 最早可开工时间", "未归一化"],
        ["Q_j", "按当前设备状态估计的工序 j 最早完工时间", "未归一化"],
        ["L̃_j=L_j/L_max", "剩余链长度归一化值", "L_max=max_j L_j"],
        ["P̃_j=P_j/P_max", "工序时长强度归一化值", "P_max=max_j P_j"],
        ["Ẽ_j=E_j/horizon_scale", "最早开工时间归一化值", "horizon_scale 为全局时间尺度"],
        ["Q̃_j=Q_j/horizon_scale", "最早完工时间归一化值", "horizon_scale 为全局时间尺度"],
        ["B_j", "工序 j 是否使用瓶颈设备 M_4 或 M_5", "0-1变量"],
        ["H_j", "工序 j 是否使用高速抛光机 M_5", "0-1变量"],
        ["Priority(j)=αL̃_j+βB_j+δH_j+ρP̃_j−γẼ_j−κQ̃_j", "SGS优先级函数", "前四项鼓励优先，后两项惩罚过晚就绪/完工"],
        ["α,β,δ,ρ,γ,κ", "SGS优先级函数权重", "分别对应链长、瓶颈、高速抛光、工序时长、最早就绪、最早完成"],
    ], [6.2, 7.2, 4.0], {0})

    add_table(doc, "5. RKGA与候选序列评价", ["符号/公式", "含义", "备注"], [
        ["k=(k_1,…,k_n)", "随机键遗传算法染色体", "k_i∈[0,1]"],
        ["Π=(j_1,…,j_n)", "按随机键排序得到的工序参考序列", "SGS只在可开工集合Ω中按参考序列选择工序"],
        ["Idle_b(Π)", "瓶颈设备 b 在任务序列中的真实空闲时间之和", "b∈{M_4,M_5}"],
        ["Travel_b(Π)", "瓶颈设备 b 在任务序列中的总跨车间转运时间", "用于同工期下区分候选"],
        ["Fitness(Π)=(C_max(Π),Idle_b(Π),Travel_b(Π))", "RKGA字典序适应度", "先比总工期，再比瓶颈空闲，最后比瓶颈转运"],
    ], [6.2, 7.2, 4.0], {0})

    add_table(doc, "6. 下界与关键结果符号", ["符号", "数值/表达式", "含义"], [
        ["LB_M5^{load}", "136450s", "M_5纯资源负荷+最短必要转运下界"],
        ["LB_comb", "146084s", "Q2手工组合理论下界"],
        ["LB_2m", "163534s", "Q2仅保留M_4/M_5联合约束的双机松弛下界"],
        ["C_max^{Q2}", "163764s", "Q2最优工期，CP-SAT完整模型证明"],
        ["LB_C", "123844s", "C车间11道工序物理串行链下界，含230s最短初始转运"],
        ["LB_D", "116209s", "D车间6道工序物理串行链下界"],
        ["LB_3=max{LB_C,LB_D,LB_M4^{load},LB_M5^{load},LB_joint}", "123844s", "Q3综合下界"],
        ["LB_CP", "—", "CP-SAT求解器返回的下界值"],
    ], [5.5, 4.2, 8.0], {0})

    add_table(doc, "7. 问题四购置变量", ["符号/公式", "类型", "含义"], [
        ["z_{gr}", "非负整数", "为班组 g 购置设备类型 r 的数量"],
        ["z_r=Σ_g z_{gr}", "非负整数", "设备类型 r 的总购买台数"],
        ["z=(z_{gr})_{g∈G,r∈R}", "向量", "购置方案向量"],
        ["0", "向量", "零购置方案"],
        ["M_{g,r}^{orig}", "集合", "班组 g 原有设备类型 r 实例集"],
        ["M_{g,r}^{buy}(z_{gr})", "集合", "按购置变量新增的设备实例集"],
        ["M_{g,r}^{new}=M_{g,r}^{orig}∪M_{g,r}^{buy}(z_{gr})", "集合", "购置后扩展的设备池"],
        ["Cost=Σ_{g∈G}Σ_{r∈R}price_r·z_{gr}", "连续", "总购置费用"],
        ["Cost≤Budget", "约束", "购置预算约束，本文 Budget=500000 元"],
        ["lex-min(C_max(z),Cost(z))", "目标", "先最小化工期，同工期下再最小化购置费用"],
    ], [6.2, 3.2, 8.0], {0})

    doc.add_paragraph(
        "使用说明：表中带“~”的变量均为归一化指标；未归一化量 L_j、P_j、E_j、Q_j "
        "不直接与0-1指标混加，必须先转化为 L̃_j、P̃_j、Ẽ_j、Q̃_j 后进入 Priority(j)。"
    )
    return doc


def main() -> None:
    target = find_target()
    backup = target.with_name("00_symbols_old_backup.docx")
    if not backup.exists():
        copy2(target, backup)
    doc = build_doc()
    doc.save(target)
    print(f"saved: {target}")
    print(f"backup: {backup}")


if __name__ == "__main__":
    main()
