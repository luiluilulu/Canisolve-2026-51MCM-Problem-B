# -*- coding: utf-8 -*-
"""Build complete symbol tables in two formats:

1. 00_术语符号表.docx  - Word table with real OMML math objects.
2. 00_术语符号表.md    - Markdown table with LaTeX math.

The DOCX intentionally uses real Word equation XML (`m:oMath`) in the symbol
column, instead of plain text that only looks like equations.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from shutil import copy2
from typing import Callable
from zipfile import ZipFile

from docx import Document
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt


OUT_DIR = Path(__file__).resolve().parent
DOCX_PATH = OUT_DIR / "00_术语符号表.docx"
MD_PATH = OUT_DIR / "00_术语符号表.md"
BACKUP_PATH = OUT_DIR / "00_symbols_old_backup.docx"

DOC_FONT = "宋体"
MATH_FONT = "Cambria Math"


def m_el(tag: str) -> OxmlElement:
    return OxmlElement(f"m:{tag}")


def r(text: str, normal: bool = False) -> OxmlElement:
    run = m_el("r")
    rpr = m_el("rPr")
    if normal:
        rpr.append(m_el("nor"))
    run.append(rpr)
    t = m_el("t")
    t.text = text
    run.append(t)
    return run


def seq(*children) -> list[OxmlElement]:
    out: list[OxmlElement] = []
    for child in children:
        if child is None:
            continue
        if isinstance(child, str):
            out.append(r(child))
        elif isinstance(child, list):
            out.extend(child)
        else:
            out.append(child)
    return out


def _append_all(parent: OxmlElement, children) -> None:
    for child in seq(*children):
        parent.append(child)


def math(*children) -> OxmlElement:
    omath = m_el("oMath")
    _append_all(omath, children)
    return omath


def sub(base, subscript) -> OxmlElement:
    elem = m_el("sSub")
    e = m_el("e")
    _append_all(e, [base])
    s = m_el("sub")
    _append_all(s, [subscript])
    elem.append(e)
    elem.append(s)
    return elem


def sup(base, superscript) -> OxmlElement:
    elem = m_el("sSup")
    e = m_el("e")
    _append_all(e, [base])
    s = m_el("sup")
    _append_all(s, [superscript])
    elem.append(e)
    elem.append(s)
    return elem


def subsup(base, subscript, superscript) -> OxmlElement:
    elem = m_el("sSubSup")
    e = m_el("e")
    _append_all(e, [base])
    s = m_el("sub")
    _append_all(s, [subscript])
    sp = m_el("sup")
    _append_all(sp, [superscript])
    elem.append(e)
    elem.append(s)
    elem.append(sp)
    return elem


def frac(num, den) -> OxmlElement:
    elem = m_el("f")
    n = m_el("num")
    d = m_el("den")
    _append_all(n, [num])
    _append_all(d, [den])
    elem.append(n)
    elem.append(d)
    return elem


def acc(base, char: str) -> OxmlElement:
    elem = m_el("acc")
    pr = m_el("accPr")
    chr_el = m_el("chr")
    chr_el.set(qn("m:val"), char)
    pr.append(chr_el)
    e = m_el("e")
    _append_all(e, [base])
    elem.append(pr)
    elem.append(e)
    return elem


def fn(name: str) -> OxmlElement:
    return r(name, normal=True)


def var(name: str) -> OxmlElement:
    return r(name)


def text_math(name: str) -> OxmlElement:
    return r(name, normal=True)


def tilde_symbol(base: str, script: str = "j") -> OxmlElement:
    return sub(acc(base, "\u0303"), script)


def brace(*children) -> list[OxmlElement]:
    return seq("{", *children, "}")


def paren(*children) -> list[OxmlElement]:
    return seq("(", *children, ")")


def bracket(*children) -> list[OxmlElement]:
    return seq("[", *children, "]")


def comma_seq(items: list) -> list[OxmlElement]:
    out: list[OxmlElement] = []
    for idx, item in enumerate(items):
        if idx:
            out.extend(seq(","))
        out.extend(seq(item))
    return out


def sum_gr() -> list[OxmlElement]:
    return seq(
        subsup("Σ", "g∈G", ""),
        subsup("Σ", "r∈R", ""),
    )


def sum_g() -> OxmlElement:
    return subsup("Σ", "g", "")


def max_over_r(expr) -> list[OxmlElement]:
    return seq(fn("max"), sub("", "r∈R_j"), expr)


def m_simple(latex_visible: str) -> Callable[[], OxmlElement]:
    """Fallback: put a short expression into a real Word equation object."""

    return lambda: math(text_math(latex_visible))


@dataclass(frozen=True)
class Row:
    latex: str
    builder: Callable[[], OxmlElement]
    meaning: str
    note: str


def rows() -> list[Row]:
    return [
        Row(r"W=\{A,B,C,D,E\}", lambda: math("W=", brace("A,B,C,D,E")), "车间集合", "五个车间"),
        Row(r"G", lambda: math("G"), "班组集合", r"Q1/Q2: \(G=\{1\}\)；Q3/Q4: \(G=\{1,2\}\)"),
        Row(r"R=\{M_1,M_2,M_3,M_4,M_5\}", lambda: math("R=", brace(comma_seq([sub("M", "1"), sub("M", "2"), sub("M", "3"), sub("M", "4"), sub("M", "5")]))), "设备类型集合", "依次为自动化输送臂、工业清洗机、精密灌装机、自动传感多功能机、高速抛光机"),
        Row(r"J_w", lambda: math(sub("J", "w")), "车间 \(w\) 的工序序列", "车间内严格串行"),
        Row(r"\mathcal{J}=\bigcup_{w\in W}J_w", lambda: math("𝓙=", subsup("∪", "w∈W", ""), sub("J", "w")), "全部展开工序集合", "Q2及以后将 C3-C5 展开为三轮，共27道工序"),
        Row(r"j,k", lambda: math("j,k"), "工序索引", r"\(j,k\in\mathcal{J}\)"),
        Row(r"r", lambda: math("r"), "设备类型索引", r"\(r\in R\)"),
        Row(r"R_j", lambda: math(sub("R", "j")), "工序 \(j\) 所需设备类型集合", r"\(|R_j|=1\) 或 \(2\)"),
        Row(r"M_{g,r}", lambda: math(sub("M", "g,r")), "班组 \(g\) 中设备类型 \(r\) 的设备实例集合", "Q3/Q4涉及两个班组"),
        Row(r"m", lambda: math("m"), "具体设备实例索引", r"\(m\in M_{g,r}\)"),
        Row(r"w(j)", lambda: math("w", paren("j")), "工序 \(j\) 所属车间", r"\(w(j)\in W\)"),
        Row(r"\mathrm{pred}(j),\mathrm{succ}(j)", lambda: math(fn("pred"), paren("j"), ",", fn("succ"), paren("j")), "同一车间内工序 \(j\) 的直接前序/后继", "首工序无前序，尾工序无后继"),
        Row(r"\Omega", lambda: math("Ω"), "SGS 当前可开工工序集合", "前序工序均已完成"),
        Row(r"\mathcal{J}_{\mathrm{dual}}", lambda: math(sub("𝓙", text_math("dual"))), "双设备协同工序集合", r"满足 \(|R_j|=2\)"),
        Row(r"V_j", lambda: math(sub("V", "j")), "工序 \(j\) 的工程量", "m³"),
        Row(r"\eta_{jr}", lambda: math(sub("η", "jr")), "设备类型 \(r\) 完成工序 \(j\) 时的作业效率", "m³/h"),
        Row(r"p_{jr}=\left\lceil 3600V_j/\eta_{jr}\right\rceil", lambda: math(sub("p", "jr"), "=", "⌈", frac(seq("3600", sub("V", "j")), sub("η", "jr")), "⌉"), "工序 \(j\) 中设备类型 \(r\) 的持续工作时间", "s"),
        Row(r"p_j=\max_{r\in R_j}p_{jr}", lambda: math(sub("p", "j"), "=", fn("max"), sub("", "r∈R_j"), sub("p", "jr")), "工序 \(j\) 的瓶颈作业时间", "s"),
        Row(r"D_{uv}", lambda: math(sub("D", "uv")), "地点 \(u\) 到地点 \(v\) 的距离", "m"),
        Row(r"v_m", lambda: math(sub("v", "m")), "设备实例 \(m\) 的移动速度", "m/s"),
        Row(r"\tau_{uvm}=\left\lceil D_{uv}/v_m\right\rceil", lambda: math(sub("τ", "uvm"), "=", "⌈", frac(sub("D", "uv"), sub("v", "m")), "⌉"), "设备 \(m\) 从地点 \(u\) 转运到地点 \(v\) 的时间", "同车间内为0"),
        Row(r"\tau_{uv}=\left\lceil D_{uv}/2\right\rceil", lambda: math(sub("τ", "uv"), "=", "⌈", frac(sub("D", "uv"), "2"), "⌉"), "所有设备同速2m/s时的简化转运时间", "s"),
        Row(r"\mathcal{B}", lambda: math("𝓑"), "Big-M 常数", "用于线性化设备先后关系"),
        Row(r"price_r", lambda: math(sub(fn("price"), "r")), "购置一台设备类型 \(r\) 的费用", "元"),
        Row(r"Budget", lambda: math(fn("Budget")), "问题四设备购置总预算", "元"),
        Row(r"x_{jrm}", lambda: math(sub("x", "jrm")), "工序 \(j\) 对设备类型 \(r\) 的需求是否由设备实例 \(m\) 承担", "0-1变量"),
        Row(r"S_j", lambda: math(sub("S", "j")), "工序 \(j\) 的开始时刻", "s"),
        Row(r"F_{jr}=S_j+p_{jr}", lambda: math(sub("F", "jr"), "=", sub("S", "j"), "+", sub("p", "jr")), "设备需求完成时刻，也是设备释放时刻", "s"),
        Row(r"C_j=\max_{r\in R_j}F_{jr}", lambda: math(sub("C", "j"), "=", fn("max"), sub("", "r∈R_j"), sub("F", "jr")), "工序 \(j\) 的整体完成时刻", "s"),
        Row(r"y_{abm}", lambda: math(sub("y", "abm")), "同一设备 \(m\) 上任务需求 \(a\) 是否先于 \(b\) 执行", r"\(a,b\) 表示 \((j,r)\) 形式的设备需求"),
        Row(r"C_{\max}", lambda: math(sub("C", "max")), "全部任务的最大完工时间", "s"),
        Row(r"T_m", lambda: math(sub("T", "m")), "SGS状态：设备 \(m\) 完成上一任务后可再次投入的时刻", "s"),
        Row(r"\mathrm{Loc}_m", lambda: math(sub(fn("Loc"), "m")), "SGS状态：设备 \(m\) 当前所在位置", "班组驻地或车间"),
        Row(r"\mathrm{Ready}_{jm}", lambda: math(sub(fn("Ready"), "jm")), "设备 \(m\) 转运到工序 \(j\) 所在车间后最早可投入的时刻", "s"),
        Row(r"L_j", lambda: math(sub("L", "j")), "工序 \(j\) 到所在车间结束的剩余链长度", "未归一化"),
        Row(r"P_j", lambda: math(sub("P", "j")), "工序 \(j\) 自身持续时间强度", "未归一化"),
        Row(r"E_j", lambda: math(sub("E", "j")), "按当前设备状态估计的工序 \(j\) 最早可开工时间", "未归一化"),
        Row(r"Q_j", lambda: math(sub("Q", "j")), "按当前设备状态估计的工序 \(j\) 最早完工时间", "未归一化"),
        Row(r"\tilde L_j=L_j/L_{\max}", lambda: math(tilde_symbol("L"), "=", frac(sub("L", "j"), sub("L", "max"))), "剩余链长度归一化值", r"\(L_{\max}=\max_j L_j\)"),
        Row(r"\tilde P_j=P_j/P_{\max}", lambda: math(tilde_symbol("P"), "=", frac(sub("P", "j"), sub("P", "max"))), "工序时长强度归一化值", r"\(P_{\max}=\max_j P_j\)"),
        Row(r"\tilde E_j=E_j/horizon\_scale", lambda: math(tilde_symbol("E"), "=", frac(sub("E", "j"), fn("horizon_scale"))), "最早开工时间归一化值", "以全局时间尺度归一化"),
        Row(r"\tilde Q_j=Q_j/horizon\_scale", lambda: math(tilde_symbol("Q"), "=", frac(sub("Q", "j"), fn("horizon_scale"))), "最早完工时间归一化值", "以全局时间尺度归一化"),
        Row(r"B_j", lambda: math(sub("B", "j")), "工序 \(j\) 是否使用瓶颈设备 \(M_4\) 或 \(M_5\)", "0-1指标"),
        Row(r"H_j", lambda: math(sub("H", "j")), "工序 \(j\) 是否使用高速抛光机 \(M_5\)", "0-1指标"),
        Row(r"Priority(j)=\alpha\tilde L_j+\beta B_j+\delta H_j+\rho\tilde P_j-\gamma\tilde E_j-\kappa\tilde Q_j", lambda: math(fn("Priority"), paren("j"), "=", "α", tilde_symbol("L"), "+", "β", sub("B", "j"), "+", "δ", sub("H", "j"), "+", "ρ", tilde_symbol("P"), "−", "γ", tilde_symbol("E"), "−", "κ", tilde_symbol("Q")), "SGS优先级函数", "前四项鼓励优先，后两项惩罚过晚就绪/完工"),
        Row(r"\alpha,\beta,\delta,\rho,\gamma,\kappa", lambda: math("α,β,δ,ρ,γ,κ"), "SGS优先级函数权重", "链长、瓶颈、高速抛光、工序时长、最早就绪、最早完成"),
        Row(r"\mathrm{chain\_start}[j]", lambda: math(fn("chain_start"), bracket("j")), "忽略设备竞争时工序 \(j\) 的最早释放时刻", "车间链累加"),
        Row(r"\mathrm{tail\_after\_completion}[j]", lambda: math(fn("tail_after_completion"), bracket("j")), "工序 \(j\) 完成后所在车间剩余工序链时长", "用于下界与优先级分析"),
        Row(r"h_j", lambda: math(sub("h", "j")), "瓶颈设备任务 \(j\) 的最早释放时间", "忽略同类设备竞争"),
        Row(r"q_j", lambda: math(sub("q", "j")), "瓶颈任务 \(j\) 完成后所在车间尾链时长", "用于释放-尾链下界"),
        Row(r"\mathbf{k}=(k_1,\ldots,k_n)", lambda: math("𝐤=", paren(comma_seq([sub("k", "1"), "…", sub("k", "n")]))), "随机键遗传算法染色体", r"\(k_i\in[0,1]\)"),
        Row(r"\Pi=(j_1,\ldots,j_n)", lambda: math("Π=", paren(comma_seq([sub("j", "1"), "…", sub("j", "n")]))), "按随机键排序得到的工序参考序列", "SGS在可开工集合中按该序列选工序"),
        Row(r"Idle_b(\Pi)", lambda: math(sub(fn("Idle"), "b"), paren("Π")), "瓶颈设备 \(b\) 在任务序列中的真实空闲时间之和", r"\(b\in\{M_4,M_5\}\)"),
        Row(r"Travel_b(\Pi)", lambda: math(sub(fn("Travel"), "b"), paren("Π")), "瓶颈设备 \(b\) 在任务序列中的总跨车间转运时间", "同工期下区分候选"),
        Row(r"Fitness(\Pi)=(C_{\max}(\Pi),Idle_b(\Pi),Travel_b(\Pi))", lambda: math(fn("Fitness"), paren("Π"), "=", paren(sub("C", "max"), paren("Π"), ",", sub(fn("Idle"), "b"), paren("Π"), ",", sub(fn("Travel"), "b"), paren("Π"))), "RKGA字典序适应度", "先比总工期，再比瓶颈空闲，最后比瓶颈转运"),
        Row(r"LB_{M5}^{load}", lambda: math(sup(sub("LB", "M5"), text_math("load"))), "M_5纯资源负荷+最短必要转运下界", "Q2松下界，136450s"),
        Row(r"LB_{comb}", lambda: math(sub("LB", text_math("comb"))), "Q2手工组合理论下界", "146084s"),
        Row(r"LB_{2m}", lambda: math(sub("LB", "2m")), "Q2仅保留 \(M_4/M_5\) 联合约束的双机松弛下界", "163534s"),
        Row(r"C_{\max}^{Q2}", lambda: math(sup(sub("C", "max"), "Q2")), "Q2最优工期", "163764s，CP-SAT完整模型证明"),
        Row(r"LB_C", lambda: math(sub("LB", "C")), "C车间11道工序物理串行链下界", "123844s，含230s最短初始转运"),
        Row(r"LB_D", lambda: math(sub("LB", "D")), "D车间6道工序物理串行链下界", "116209s"),
        Row(r"LB_3=\max\{LB_C,LB_D,LB_{M4}^{load},LB_{M5}^{load},LB_{joint}\}", lambda: math(sub("LB", "3"), "=", fn("max"), brace(sub("LB", "C"), ",", sub("LB", "D"), ",", sup(sub("LB", "M4"), text_math("load")), ",", sup(sub("LB", "M5"), text_math("load")), ",", sub("LB", text_math("joint")))), "Q3综合下界", "123844s"),
        Row(r"LB_{CP}", lambda: math(sub("LB", text_math("CP"))), "CP-SAT求解器返回的下界值", "用于交叉验证"),
        Row(r"z_{gr}", lambda: math(sub("z", "gr")), "为班组 \(g\) 购置设备类型 \(r\) 的数量", "非负整数"),
        Row(r"z_r=\sum_g z_{gr}", lambda: math(sub("z", "r"), "=", sum_g(), sub("z", "gr")), "设备类型 \(r\) 的总购买台数", "非负整数"),
        Row(r"\mathbf{z}=(z_{gr})_{g\in G,r\in R}", lambda: math("𝐳=", paren(sub("z", "gr")), sub("", "g∈G,r∈R")), "购置方案向量", "Q4外层变量"),
        Row(r"\mathbf{0}", lambda: math("𝟎"), "零购置方案", "所有 \(z_{gr}=0\)"),
        Row(r"M_{g,r}^{orig}", lambda: math(sup(sub("M", "g,r"), text_math("orig"))), "班组 \(g\) 原有设备类型 \(r\) 实例集", "Q3固定配置"),
        Row(r"M_{g,r}^{buy}(z_{gr})", lambda: math(sup(sub("M", "g,r"), text_math("buy")), paren(sub("z", "gr"))), "按购置变量新增的设备实例集", "Q4新增设备池"),
        Row(r"M_{g,r}^{new}=M_{g,r}^{orig}\cup M_{g,r}^{buy}(z_{gr})", lambda: math(sup(sub("M", "g,r"), text_math("new")), "=", sup(sub("M", "g,r"), text_math("orig")), "∪", sup(sub("M", "g,r"), text_math("buy")), paren(sub("z", "gr"))), "购置后扩展的设备池", "统一使用 \(M_{g,r}^{new}\)"),
        Row(r"Cost=\sum_{g\in G}\sum_{r\in R}price_r z_{gr}", lambda: math(fn("Cost"), "=", sum_gr(), sub(fn("price"), "r"), sub("z", "gr")), "总购置费用", "元"),
        Row(r"Cost\le Budget", lambda: math(fn("Cost"), "≤", fn("Budget")), "购置预算约束", "本文 \(Budget=500000\) 元"),
        Row(r"C_{\max}(\mathbf z)", lambda: math(sub("C", "max"), paren("𝐳")), "购置方案 \(\mathbf z\) 下的内层调度最优工期", "Q4双层模型"),
        Row(r"\operatorname{lex-min}(C_{\max}(\mathbf z),Cost(\mathbf z))", lambda: math(fn("lex-min"), paren(sub("C", "max"), paren("𝐳"), ",", fn("Cost"), paren("𝐳"))), "字典序目标", "先最小化工期，同工期下再最小化购置费用"),
    ]


def write_markdown(data: list[Row]) -> None:
    lines = [
        "# 术语符号表",
        "",
        "| 符号 | 含义 | 单位/说明 |",
        "|---|---|---|",
    ]
    for row in data:
        lines.append(f"| ${row.latex}$ | {row.meaning} | {row.note} |")
    MD_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")


def set_text(cell, text: str, bold: bool = False, align=WD_ALIGN_PARAGRAPH.LEFT) -> None:
    cell.text = ""
    paragraph = cell.paragraphs[0]
    paragraph.alignment = align
    run = paragraph.add_run(text)
    run.bold = bold
    run.font.name = DOC_FONT
    run._element.rPr.rFonts.set(qn("w:eastAsia"), DOC_FONT)
    run.font.size = Pt(10)


def set_shading(cell, fill: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:fill"), fill)
    tc_pr.append(shd)


def set_math(cell, omath: OxmlElement) -> None:
    cell.text = ""
    paragraph = cell.paragraphs[0]
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    paragraph._p.append(omath)


def build_docx(data: list[Row]) -> None:
    if DOCX_PATH.exists() and not BACKUP_PATH.exists():
        copy2(DOCX_PATH, BACKUP_PATH)

    doc = Document()
    styles = doc.styles
    styles["Normal"].font.name = DOC_FONT
    styles["Normal"]._element.rPr.rFonts.set(qn("w:eastAsia"), DOC_FONT)
    styles["Normal"].font.size = Pt(10.5)

    section = doc.sections[0]
    section.top_margin = Cm(1.8)
    section.bottom_margin = Cm(1.8)
    section.left_margin = Cm(1.8)
    section.right_margin = Cm(1.8)

    title = doc.add_paragraph()
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = title.add_run("术语符号表")
    run.bold = True
    run.font.name = DOC_FONT
    run._element.rPr.rFonts.set(qn("w:eastAsia"), DOC_FONT)
    run.font.size = Pt(16)

    intro = doc.add_paragraph()
    intro.add_run(
        "说明：本表按最终论文口径统一符号。Big-M 常数记为 𝓑，预算记为 Budget；"
        "购置变量使用 z_{gr}，扩展设备池使用 M_{g,r}^{new}；带“~”的量均为归一化指标。"
    )

    table = doc.add_table(rows=1, cols=3)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.style = "Table Grid"
    headers = ["符号", "含义", "单位/说明"]
    widths = [Cm(6.0), Cm(8.2), Cm(4.2)]
    for i, header in enumerate(headers):
        cell = table.rows[0].cells[i]
        set_text(cell, header, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER)
        set_shading(cell, "D9EAF7")
        cell.width = widths[i]

    for row in data:
        cells = table.add_row().cells
        set_math(cells[0], row.builder())
        set_text(cells[1], row.meaning)
        set_text(cells[2], row.note)
        for i, cell in enumerate(cells):
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            cell.width = widths[i]

    note = doc.add_paragraph()
    note.add_run(
        "注：未归一化的 L_j、P_j、E_j、Q_j 不直接与0-1指标混加，必须先转化为 "
        "L̃_j、P̃_j、Ẽ_j、Q̃_j 后进入 Priority(j)。"
    )

    doc.save(DOCX_PATH)


def verify_docx() -> int:
    with ZipFile(DOCX_PATH) as zf:
        xml = zf.read("word/document.xml").decode("utf-8")
    return xml.count("<m:oMath")


def main() -> None:
    data = rows()
    write_markdown(data)
    build_docx(data)
    count = verify_docx()
    print(f"rows: {len(data)}")
    print(f"omath objects: {count}")
    print(f"docx: {DOCX_PATH}")
    print(f"md: {MD_PATH}")
    if count < len(data):
        raise SystemExit("Word公式对象数量少于符号行数，生成失败")


if __name__ == "__main__":
    main()
