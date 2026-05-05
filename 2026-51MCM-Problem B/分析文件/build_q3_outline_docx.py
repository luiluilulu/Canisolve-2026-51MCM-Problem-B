"""
Generate Q3 Writing Outline + Mathematical Model DOCX.
Based on aligned 03A_问题三_纯数学模型与写作提纲.md, all symbols aligned with terminology table.
"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from docx import Document
from docx.shared import Pt, Cm, Inches, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from build_symbol_docx_v3 import (
    eq, T, M, add_sym_table, set_cell_eq, set_cell_txt, set_cell_mix,
    build_math, _mr, _msub, _msup, _msubsup,
)

OUT_DIR = os.path.dirname(os.path.abspath(__file__))

def add_display_equation(doc, math_strs):
    """Add a display equation as centered paragraph with OMML.
    math_strs: list of ("e", latex) or ("t", text) tuples.
    """
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    for typ, val in math_strs:
        if typ == "e":
            run = p.add_run()
            run._element.append(eq(val))
        elif typ == "t":
            run = p.add_run(val)
            run.font.size = Pt(11)
            run.font.name = "Times New Roman"
    # Add small spacing after equation
    p.paragraph_format.space_after = Pt(4)
    return p

def add_numbered_equation(doc, math_strs, tag=""):
    """Add a display equation with optional right-aligned tag number.
    Uses a borderless table for equation + number layout.
    """
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    for typ, val in math_strs:
        if typ == "e":
            run = p.add_run()
            run._element.append(eq(val))
        elif typ == "t":
            run = p.add_run(val)
            run.font.size = Pt(11)
            run.font.name = "Times New Roman"
    if tag:
        # Add tag in same paragraph (right-aligned tab)
        run = p.add_run(f"    ({tag})")
        run.font.size = Pt(10)
        run.font.name = "Times New Roman"
    p.paragraph_format.space_after = Pt(4)
    return p

def add_body(doc, text, bold=False):
    """Add body text paragraph. text can be str or list of ('t'/'e', val) tuples."""
    p = doc.add_paragraph()
    if isinstance(text, str):
        run = p.add_run(text)
        run.font.size = Pt(11)
        run.font.name = "Times New Roman"
        run.bold = bold
    elif isinstance(text, list):
        for typ, val in text:
            if typ == "t":
                run = p.add_run(val)
                run.font.size = Pt(11)
                run.font.name = "Times New Roman"
                run.bold = bold
            elif typ == "e":
                run = p.add_run()
                omml = val if not isinstance(val, str) else eq(val)
                run._element.append(omml)
    p.paragraph_format.space_after = Pt(6)
    return p

def add_bullet(doc, items):
    """Add bullet points with mixed text/equations.
    items is list of bullet items, each being a list of ('t'/'e', val) tuples."""
    for item in items:
        p = doc.add_paragraph(style='List Bullet')
        for typ, val in item:
            if typ == "t":
                run = p.add_run(val)
                run.font.size = Pt(11)
                run.font.name = "Times New Roman"
            elif typ == "e":
                run = p.add_run()
                omml = val if not isinstance(val, str) else eq(val)
                run._element.append(omml)

def build_q3_docx():
    doc = Document()
    section = doc.sections[0]
    section.page_width = Cm(21)
    section.page_height = Cm(29.7)
    section.left_margin = Cm(2.5)
    section.right_margin = Cm(2.5)
    section.top_margin = Cm(2.5)
    section.bottom_margin = Cm(2.5)

    # ====== Style setup ======
    style = doc.styles['Normal']
    style.font.name = 'Times New Roman'
    style.font.size = Pt(11)

    # ================================================================
    # TITLE
    # ================================================================
    title = doc.add_heading('问题三：双班组协同调度', level=0)
    for run in title.runs:
        run.font.name = "Times New Roman"

    subtitle = doc.add_heading('数学模型与写作提纲', level=1)
    for run in subtitle.runs:
        run.font.name = "Times New Roman"

    add_body(doc, "本文件为问题三论文写作的核心参考：前半部分给出完整的双班组 MILP 数学模型，符号与术语表严格对齐；后半部分给出论文写作提纲和求解策略。")

    # ================================================================
    # PART I: MATHEMATICAL MODEL
    # ================================================================
    doc.add_heading('第一部分：数学模型', level=1)

    # --- 1.1 问题特征 ---
    doc.add_heading('1.1 问题特征分析', level=2)

    add_body(doc, "问题三在问题二基础上增加第二个班组，可用设备实例翻倍（M4/M5 各由 1 台变为 2 台，M1~M3 各由 4/5/5 台变为 8/10/10 台）。与问题二相比，以下三个维度同时变化：")

    tbl_compare = doc.add_table(rows=7, cols=3, style='Table Grid')
    for i, hdr in enumerate(["维度", "问题二", "问题三"]):
        set_cell_txt(tbl_compare.rows[0].cells[i], hdr, bold=True, size=10)
    data = [
        ["设备实例池", [M("M_{1,r}")], [M("M_{\\cdot,r} = M_{1,r} \\cup M_{2,r}")]],
        ["初始位置", [T("全部设备从班组 1 驻地出发")], [T("设备 "), M("m \\in M_{g,r}"), T(" 从班组 "), M("g"), T(" 驻地出发")]],
        ["跨班组协同", [T("双设备工序两类设备均来自班组 1")], [T("两类设备可跨班组，但必须同步开工")]],
        ["瓶颈设备", [M("M_4, M_5"), T(" 各 1 台")], [M("M_4, M_5"), T(" 各 2 台")]],
        ["主瓶颈", [T("M5 工序精确排序")], [T("C 车间串行链")]],
        ["转运路径", [T("单班组设备路径")], [T("每台设备独立维护位置与跨车间转运")]],
    ]
    for r, row_data in enumerate(data):
        for c, val in enumerate(row_data):
            cell = tbl_compare.rows[r+1].cells[c]
            if isinstance(val, list):
                set_cell_mix(cell, val, size=10)
            else:
                set_cell_txt(cell, val, size=10)
    doc.add_paragraph()

    # --- 1.2 集合与参数 ---
    doc.add_heading('1.2 集合与索引', level=2)

    add_sym_table(doc, "",  # no sub-heading, table is self-contained
        ["符号", "含义"],
        [
            [r"W = \{A,B,C,D,E\}",                     "车间集合"],
            [r"G = \{1,2\}",                           "班组集合"],
            [r"\mathcal{J}",                           [T("展开后全部工序集合，"), M("|\\mathcal{J}| = 27")]],
            [r"J_w \subseteq \mathcal{J}",              [T("车间 "), M("w"), T(" 的工序序列，"), M("\\mathcal{J} = \\bigcup_w J_w")]],
            [r"j",                                     "工序索引"],
            [r"R = \{M_1,\dots,M_5\}",                "设备类型集合"],
            [r"r",                                     "设备类型索引"],
            [r"R_j \subseteq R",                       [T("工序 "), M("j"), T(" 所需设备类型集合")]],
            [r"M_{g,r}",                               [T("班组 "), M("g"), T(" 中类型 "), M("r"), T(" 的设备实例集合")]],
            [r"m",                                     [T("设备实例索引，"), M("m \\in M_{g,r}")]],
            [r"M_{\cdot,r} = M_{1,r} \cup M_{2,r}",    [T("类型 "), M("r"), T(" 的跨班组候选设备池")]],
            [r"w(j)",                                  [T("工序 "), M("j"), T(" 所属车间，"), M("w(j) \\in W")]],
            [r"\mathrm{pred}(j)",                      [T("工序 "), M("j"), T(" 的直接前序（同车间内）")]],
            [r"j^+",                                   [T("工序 "), M("j"), T(" 的直接后继（同车间内）")]],
            [r"o_g",                                   [T("班组 "), M("g"), T(" 的驻地位置坐标")]],
            [r"\mathcal{J}_{\mathrm{dual}}",           [T("双设备协同工序集合，"), M("|R_j| = 2")]],
        ],
        col_widths=[5, 11]
    )

    # --- 1.3 参数 ---
    doc.add_heading('1.3 参数', level=2)

    add_sym_table(doc, "",
        ["符号", "定义", "单位"],
        [
            [r"V_j",                                    [T("工序 "), M("j"), T(" 的工程量")], "m³"],
            [r"\eta_{jr}",                              [T("设备 "), M("r"), T(" 在工序 "), M("j"), T(" 的作业效率")], "m³/h"],
            [[M("p_{jr}"), T(" = ⌈3600"), M("V_j"), T(" / "), M("\\eta_{jr}"), T("⌉")], [T("工序 "), M("j"), T(" 设备 "), M("r"), T(" 的作业时间")], "s"],
            [[M("p_j"), T(" = "), M("\\max_{r \\in R_j}"), T(" "), M("p_{jr}")], [T("工序 "), M("j"), T(" 的瓶颈作业时间")], "s"],
            [r"D_{uv}",                                 [T("地点 "), M("u"), T(" 到 "), M("v"), T(" 的距离（驻地或车间）")], "m"],
            [r"v_m = 2\ \mathrm{m/s}",                  [T("设备 "), M("m"), T(" 的移动速度")], "m/s"],
            [[M("\\tau_{uvm}"), T(" = ⌈ "), M("D_{uv}"), T(" / "), M("v_m"), T(" ⌉")], [T("设备 "), M("m"), T(" 从 "), M("u"), T(" 到 "), M("v"), T(" 的转运时间，同车间为 0")], "s"],
            [r"\mathcal{B} = 6 \times 10^5",            "Big-M 常数", "s"],
        ],
        col_widths=[5, 8.5, 2.5]
    )

    # --- 1.4 Decision Variables ---
    doc.add_heading('1.4 决策变量', level=2)

    add_body(doc, "（1）设备指派变量", bold=True)
    add_display_equation(doc, [
        ("e", r"x_{jrm} \in \{0,1\},\quad \forall j\in\mathcal{J},\ r\in R_j,\ m\in M_{\cdot,r}."),
    ])
    add_body(doc, [T("若 "), M("x_{jrm} = 1"), T("，表示工序 j 对设备类型 r 的需求由设备实例 m 承担。")])

    add_body(doc, "（2）排序变量", bold=True)
    add_display_equation(doc, [
        ("e", r"y_{abm} \in \{0,1\},"),
    ])
    add_body(doc, [T("其中 "), M("a = (i,r)"), T("、"), M("b = (j,r)"), T(" 为同一设备类型的两个需求复合下标。"), M("y_{abm} = 1"), T(" 表示设备 m 先执行需求 a，再执行需求 b。")])

    add_body(doc, "（3）时间变量", bold=True)
    add_display_equation(doc, [
        ("e", r"S_j \ge 0,\quad F_{jr} = S_j + p_{jr},\quad C_j = \max_{r\in R_j} F_{jr},\quad C_{\max} \ge 0."),
    ])
    add_body(doc, [T("SGS 解码器状态变量："), M("T_m"), T("（设备 m 可用时刻）、"), M("loc_m"), T("（设备 m 当前位置）、"), M("ready_{jrm} = T_m + \\tau_{loc_m, w(j)}"), T("（设备 m 到达工序 j 的最早就绪时刻）。")])

    # --- 1.5 Objective ---
    doc.add_heading('1.5 目标函数', level=2)

    add_display_equation(doc, [
        ("e", r"\min\ C_{\max},"),
        ("t", "  "),
        ("e", r"C_{\max} \ge C_j,\ \forall j\in\mathcal{J}."),
    ])

    # --- 1.6 Constraints ---
    doc.add_heading('1.6 约束条件', level=2)

    doc.add_heading('6.1 设备唯一指派', level=3)
    add_display_equation(doc, [
        ("e", r"\sum_{m\in M_{\cdot,r}} x_{jrm} = 1,\quad \forall j\in\mathcal{J},\ r\in R_j."),
    ])

    doc.add_heading('6.2 工序完成时间定义', level=3)
    add_display_equation(doc, [
        ("e", r"F_{jr} = S_j + p_{jr},\quad \forall j\in\mathcal{J},\ r\in R_j."),
    ])
    add_display_equation(doc, [
        ("e", r"C_j \ge F_{jr},\quad \forall j\in\mathcal{J},\ r\in R_j."),
    ])

    doc.add_heading('6.3 车间内工序前序约束', level=3)
    add_display_equation(doc, [
        ("e", r"S_{j^+} \ge C_j,\quad \forall w\in W,\ j,j^+\in J_w."),
    ])
    add_body(doc, "后继工序必须等待前序工序整体完成（即所有设备需求均结束），而非仅等某一台设备释放。")

    doc.add_heading('6.4 初始转运约束（Q3 新增）', level=3)
    add_display_equation(doc, [
        ("e", r"S_j \ge \tau_{o_g,w(j),m} - \mathcal{B}(1 - x_{jrm}),\quad \forall j\in\mathcal{J},\ r\in R_j,\ g\in G,\ m\in M_{g,r}."),
    ])
    add_body(doc, "设备的首段转运距离取决于其所属班组驻地位置 o_g，设备必须先从其班组驻地移动到目标车间后才能开始作业。")

    doc.add_heading('6.5 设备独占与连续转运', level=3)
    add_display_equation(doc, [
        ("e", r"S_j \ge F_{ir} + \tau_{w(i),w(j),m} - \mathcal{B}(1 - y_{abm}),"),
    ])
    add_body(doc, [T("其中 "), M("a = (i,r)"), T(", "), M("b = (j,r)"), T("；若 "), M("w(i) = w(j)"), T(" 则 "), M("\\tau = 0"), T("。")])
    add_body(doc, [M("y_{abm}"), T(" 仅在 a,b 均分配给设备 m 时生效，通过以下线性耦合保证：")])
    add_display_equation(doc, [
        ("e", r"\begin{aligned} y_{abm} + y_{bam} &\le x_{irm},\\ y_{abm} + y_{bam} &\le x_{jrm},\\ y_{abm} + y_{bam} &\ge x_{irm} + x_{jrm} - 1. \end{aligned}"),
    ])

    doc.add_heading('6.6 双设备协同工序同步开工（Q3 新增）', level=3)
    add_body(doc, [T("对 "), M("j \\in \\mathcal{J}_{\\mathrm{dual}}"), T("（"), M("|R_j| = 2"), T("），设两类设备为 "), M("r_1, r_2"), T("，选中设备实例 "), M("m_1, m_2"), T("。开工时刻必须满足：")])
    add_display_equation(doc, [
        ("e", r"S_j \ge \max\bigl\{ C_{\mathrm{pred}(j)},\ ready_{jr_1m_1},\ ready_{jr_2m_2} \bigr\}."),
    ])
    add_body(doc, [T("其中 "), M("ready_{jrm} = T_m + \\tau_{loc_m, w(j)}"), T("。设备完成自身工作量后即可按 "), M("F_{jr} = S_j + p_{jr}"), T(" 释放，不必等待另一台设备。跨班组协同的核心是：两类设备可能来自不同班组，但必须同时开工。")])

    doc.add_heading('6.7 总工期定义', level=3)
    add_display_equation(doc, [
        ("e", r"C_{\max} \ge C_j,\quad \forall j\in\mathcal{J}."),
    ])

    # --- 1.7 Lower Bounds ---
    doc.add_heading('1.7 下界分析与最优性', level=2)

    add_body(doc, "C 车间展开后 11 道工序必须严格串行完成，给出不可突破的物理下界（含班组 1 到 C 车间最短初始转运 230s）：")

    add_display_equation(doc, [
        ("e", r"LB_C = 230 + 10368 + 7406 + 3\times 6480 + 3\times 14400 + 3\times 14400 = 123{,}844\ \text{s}."),
    ])

    add_body(doc, "同理，D 车间链下界及设备负荷下界为：")

    add_display_equation(doc, [
        ("e", r"LB_D = 116{,}209\ \text{s},\quad LB_{M4}^{\mathrm{load}} = 58{,}680\ \text{s},\quad LB_{M5}^{\mathrm{load}} = 67{,}500\ \text{s}."),
    ])

    add_body(doc, "综合下界为各分量取最大值：")

    add_display_equation(doc, [
        ("e", r"LB_3 = \max\bigl\{LB_C,\ LB_D,\ LB_{M4}^{\mathrm{load}},\ LB_{M5}^{\mathrm{load}},\ LB_{\mathrm{joint}}\bigr\} = 123{,}844\ \text{s}."),
    ])

    add_body(doc, "由小规模 RKGA+SGS 得到可行调度，其完工时间恰好达到下界：")

    add_display_equation(doc, [
        ("e", r"C_{\max} = 123{,}844\ \text{s} = LB_3,\quad \mathrm{gap} = 0\%."),
    ])

    add_body(doc, [T("因此，在本文所建双班组 MILP 模型下，该调度为全局最优。最优性不由 RKGA 参数保证，而由 "), M("C_{\\max} = LB_3"), T(" 的下界-上界重合证明。")])

    # ================================================================
    # PART II: WRITING OUTLINE
    # ================================================================
    doc.add_page_break()
    doc.add_heading('第二部分：写作提纲', level=1)

    doc.add_heading('2.1 章节结构（建议 3–4 页）', level=2)

    doc.add_heading('§X.1 问题特征分析（300–500 字）', level=3)
    add_body(doc, '说明问题三相对问题二的变化本质——不是简单增加一个班组，而是设备实例池、初始位置、跨班组协同三个维度同时扩展。核心瓶颈从“单台 M5 序列精细排序”转移为“C 车间串行链 + 双班组瓶颈设备分配”。M4/M5 各由 1 台变为 2 台后，瓶颈设备负荷已显著低于 C 车间串行下界。')

    doc.add_heading('§X.2 数学模型（核心，约 1.5 页）', level=3)
    add_body(doc, "按照 §1.2–§1.6 的结构给出双班组 MILP 模型。着重写三组关键约束：")
    add_body(doc, [T("(i) "), M("初始转运"), T("（§6.4）：首段转运距离取决于设备所属班组的驻地位置 "), M("o_g"), T("，这是 Q3 相对于 Q2 最重要的新增约束；")])
    add_body(doc, [T("(ii) "), M("设备独占与连续转运"), T("（§6.5）：同一设备任务序列通过 "), M("y_{abm}"), T(" 变量和 Big-M 线性化解耦；")])
    add_body(doc, [T("(iii) "), M("跨班组协同同步开工"), T("（§6.6）：双设备工序中两类设备可来自不同班组，但必须同时等待双方均就位才能开工。")])
    add_body(doc, "建议将约束写成带编号的公式（约 10 行），不展开 MILP 中所有平凡约束。符号严格沿用术语表。")

    doc.add_heading('§X.3 求解策略（约 500 字）', level=3)
    add_body(doc, [T("说明精确求解完整 MILP 因变量规模（O(|J|·|R|·"), M("M_{\\cdot,r}"), T("|)）过大，改用三层启发式框架：")])
    add_body(doc, [T("(1) "), M("外层：瓶颈班组分配"), T("——枚举 M4/M5 各 8/7 个任务到两个班组的分配方案，经裁剪后约几十种可行候选；")])
    add_body(doc, [T("(2) "), M("中层：小规模 RKGA"), T("——60 代 × 80 个体自动生成工序参考序列，不依赖人工固定种子；")])
    add_body(doc, [T("(3) "), M("内层：SGS 解码器"), T("——在可开工集合 Ω 内按参考序列选择工序，贪心选择最早完成设备，对双设备工序枚举设备组合。")])
    add_body(doc, [T("强调 Q3 不需要 Q2 的大规模参数（120 × 160）。因为瓶颈结构已经改变——M4/M5 由单台变为双台后设备竞争大幅缓解，"), M("60 \\times 80"), T(" 小规模 RKGA 多次运行均达到 123,844s。一旦命中下界 LB₃，继续扩大参数不会改善工期，此时早停。")])

    doc.add_heading('§X.4 结果与验证（约 300 字）', level=3)
    add_body(doc, "报告最终结果：")
    add_bullet(doc, [
        [("t", "总完工时间："), ("e", r"C_{\max} = 123{,}844\ \text{s} = 34:24:04")],
        [("t", "C 车间串行下界："), ("e", r"LB_3 = 123{,}844\ \text{s}")],
        [("t", "最优性间隙："), ("e", r"\mathrm{gap} = 0\%")],
        [("t", "设备需求行数：41")],
    ])
    add_body(doc, "列出双班组 M4/M5 任务分配的负荷表，说明两台 M4 和两台 M5 的任务分配均衡（单台最大负荷均低于 LB₃）。检查四类可行性约束：")
    add_body(doc, [T("(a) 车间内工序优先级；"), T("(b) 同台设备作业无重叠；"), T("(c) 跨车间作业含转运间隔；"), T("(d) 双设备工序两类设备同步开工。"), T("所有约束均已通过。")])

    doc.add_heading('§X.5 小结（100 字）', level=3)
    add_body(doc, [
        T("问题三的核心结论：利用双班组增加设备后，M4/M5 的排队瓶颈已经完全消除，全局 "), M("C_{\\max}"), T(" 受 C 车间串行链主导。当前 (0,0) 配置（未购置任何设备）已能达到 "), M("LB_3 = 123{,}844\\text{s}"), T("。"),
    ])

    # ================================================================
    # PART III: KEY REMINDERS
    # ================================================================
    doc.add_page_break()
    doc.add_heading('第三部分：写作注意事项', level=1)

    add_bullet(doc, [
        [("t", "符号统一：所有符号以《00_术语符号表》为准，特别注意 "), ("e", r"y_{abm}"), ("t", "（非 "), ("e", r"y_{ijrm}"), ("t", "）、"), ("e", r"M_{\cdot,r}"), ("t", "（非 "), ("e", r"M_{1,r}\cup M_{2,r}"), ("t", " 行内展开）、"), ("e", r"\mathrm{pred}(j)"), ("t", "（前序函数）。")],
        [("t", "约束编号：6.1–6.7 共七组约束，其中 6.4（初始转运）和 6.6（跨班组协同）是 Q3 新增核心约束。")],
        [("t", "RKGA 参数：明确写成 60×80（小规模），不写成 120×160（那是 Q2 的参数）。")],
        [("t", "最优性证明：通过 "), ("e", r"C_{\max} = LB_3"), ("t", " 的下界-上界重合证明，而非通过 RKGA 参数充分大。")],
        [("t", '跨班组协同：不是"跨班组设备可以互相替代"，而是"双设备工序的两类设备可来自不同班组但必须同步开工"。')],
        [("t", "设备释放：快设备完成自身工作量后即可释放，不必等慢设备。")],
        [("t", "不要引用 Q4 的 z_{gr} 等购置变量——Q3 设备池是固定的。")],
    ])

    # ================================================================
    # SAVE
    # ================================================================
    path = os.path.join(OUT_DIR, "Q3_写作提纲与数学模型.docx")
    doc.save(path)
    print(f"Saved {path}")

if __name__ == "__main__":
    build_q3_docx()
    print("Done.")
