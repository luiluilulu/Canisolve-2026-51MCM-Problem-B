"""
从 Q3/Q4 markdown 提取符号，生成两个 docx 符号表。
"""
from docx import Document
from docx.shared import Inches, Pt, Cm, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml.ns import qn
import os

OUT_DIR = os.path.dirname(os.path.abspath(__file__))

def set_cell_font(cell, text, bold=False, size=10, font_name="Times New Roman"):
    """Set cell text with formatting."""
    cell.text = ""
    p = cell.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.LEFT
    run = p.add_run(text)
    run.font.size = Pt(size)
    run.font.name = font_name
    run.bold = bold
    # Also set East-Asian font
    rPr = run._element.get_or_add_rPr()
    rFonts = rPr.makeelement(qn('w:rFonts'), {})
    rFonts.set(qn('w:eastAsia'), '宋体')
    rPr.insert(0, rFonts)

def add_symbol_table(doc, title, headers, rows, col_widths=None):
    """Add a section title and a symbol table."""
    # Section heading
    h = doc.add_heading(title, level=2)
    for run in h.runs:
        run.font.name = "Times New Roman"

    # Create table
    ncols = len(headers)
    nrows = len(rows) + 1
    table = doc.add_table(rows=nrows, cols=ncols, style='Table Grid')
    table.alignment = WD_TABLE_ALIGNMENT.CENTER

    # Header row
    for i, header in enumerate(headers):
        cell = table.rows[0].cells[i]
        set_cell_font(cell, header, bold=True, size=10)
        # Light gray background for header
        shading = cell._element.get_or_add_tcPr()
        shd = shading.makeelement(qn('w:shd'), {
            qn('w:fill'): 'D9E2F3',
            qn('w:val'): 'clear'
        })
        shading.append(shd)

    # Data rows
    for r, row in enumerate(rows):
        for c, val in enumerate(row):
            cell = table.rows[r + 1].cells[c]
            set_cell_font(cell, val, size=10)

    # Column widths
    if col_widths:
        for row in table.rows:
            for i, w in enumerate(col_widths):
                row.cells[i].width = Cm(w)

    doc.add_paragraph()  # spacer
    return table


# ============================================================
# Q3 符号表
# ============================================================
doc3 = Document()

# Page setup
section = doc3.sections[0]
section.page_width = Cm(21)
section.page_height = Cm(29.7)
section.left_margin = Cm(2.5)
section.right_margin = Cm(2.5)
section.top_margin = Cm(2.5)
section.bottom_margin = Cm(2.5)

# Title
title = doc3.add_heading('问题三：双班组协同调度 — 符号表', level=1)
for run in title.runs:
    run.font.name = "Times New Roman"

doc3.add_paragraph(
    "本表收录问题三纯数学模型涉及的全部符号，与术语符号表对齐。"
    "符号按\"集合与指标 → 参数 → 决策变量 → 派生量 → 下界\"组织。",
    style='Normal'
)

# -- 集合与指标 --
add_symbol_table(doc3, "一、集合与指标",
    ["符号", "含义", "备注"],
    [
        ["\\(W = \\{A,B,C,D,E\\}\\)", "车间集合", "5个车间"],
        ["\\(\\mathcal{J}\\)", "展开后工序集合", "\\(|\\mathcal{J}| = 27\\)"],
        ["\\(J_w \\subseteq \\mathcal{J}\\)", "车间 \\(w\\) 内工序链", ""],
        ["\\(R = \\{1,2,3,4,5\\}\\)", "设备类型集合", "M₁~M₅"],
        ["\\(R_j \\subseteq R\\)", "工序 \\(j\\) 所需设备类型", "单/双设备工序"],
        ["\\(M_{g,r}\\)", "班组 \\(g\\) 中类型 \\(r\\) 的设备实例集", "\\(g \\in \\{1,2\\}\\)"],
        ["\\(w(j)\\)", "工序 \\(j\\) 所属车间", "\\(w(j) \\in W\\)"],
        ["\\(\\mathrm{pred}(j)\\)", "工序 \\(j\\) 的直接前序", "同车间内"],
        ["\\(j^+\\)", "工序 \\(j\\) 的直接后继", "同车间内"],
    ],
    col_widths=[4.5, 6.5, 5]
)

# -- 参数 --
add_symbol_table(doc3, "二、参数",
    ["符号", "含义", "取值/单位"],
    [
        ["\\(p_{jr}\\)", "工序 \\(j\\) 在设备类型 \\(r\\) 上的作业时间", "s, 向上取整"],
        ["\\(D_{uv}\\)", "位置 \\(u\\) 到 \\(v\\) 的距离", "m"],
        ["\\(v_m\\)", "设备 \\(m\\) 的移动速度", "2 m/s"],
        ["\\(\\tau_{uvm}\\)", "设备 \\(m\\) 从 \\(u\\) 到 \\(v\\) 的转运时间", "\\(\\lceil D_{uv}/v_m \\rceil\\)"],
        ["\\(o_g\\)", "班组 \\(g\\) 的驻地位置", "班组1/2坐标"],
        ["\\(\\mathcal{B}\\)", "Big-M 常数", "\\(6\\times 10^5\\)"],
        ["\\(\\eta_{jr}\\)", "设备类型 \\(r\\) 在工序 \\(j\\) 的作业效率", "题目给定"],
        ["\\(V_j\\)", "工序 \\(j\\) 的工程量", "题目给定"],
    ],
    col_widths=[4.5, 7, 4.5]
)

# -- 决策变量 --
add_symbol_table(doc3, "三、决策变量",
    ["符号", "类型", "含义"],
    [
        ["\\(x_{jrm}\\)", "\\(\\{0,1\\}\\)", "工序 \\(j\\) 对设备类型 \\(r\\) 的需求由设备 \\(m\\) 完成"],
        ["\\(y_{abm}\\)", "\\(\\{0,1\\}\\)", "设备 \\(m\\) 先执行任务需求 \\(a\\) 后执行任务需求 \\(b\\)，其中 \\(a,b\\) 为 \\((j,r)\\) 形式的设备需求"],
        ["\\(S_j\\)", "\\(\\mathbb{R}_0^+\\)", "工序 \\(j\\) 的开始时间"],
        ["\\(F_{jr}\\)", "\\(\\mathbb{R}_0^+\\)", "工序 \\(j\\) 在设备类型 \\(r\\) 上的完成时间"],
        ["\\(C_j\\)", "\\(\\mathbb{R}_0^+\\)", "工序 \\(j\\) 的整体完成时间"],
        ["\\(C_{\\max}\\)", "\\(\\mathbb{R}_0^+\\)", "总工期 (makespan)"],
    ],
    col_widths=[4, 3.5, 8.5]
)

# -- 派生量 --
add_symbol_table(doc3, "四、派生量与关系",
    ["符号/关系", "定义", "说明"],
    [
        ["\\(F_{jr} = S_j + p_{jr}\\)", "单设备完成时刻", "设备 \\(m\\) 完成自己那部分即可释放"],
        ["\\(C_j = \\max_{r \\in R_j} F_{jr}\\)", "工序整体完成时刻", "双设备工序取较晚者"],
        ["\\(S_{j^+} \\ge C_j\\)", "前序约束", "后继必须等前序整体完成"],
        ["\\(ready_{jrm}\\)", "\\(T_m + \\tau_{loc_m, w(j)}\\)", "设备 \\(m\\) 到达工序 \\(j\\) 的最早时刻"],
        ["\\(T_m\\)", "设备 \\(m\\) 可用时刻", "完成上一任务后可再投入的时间"],
        ["\\(loc_m\\)", "设备 \\(m\\) 当前位置", "班组驻地或某车间"],
    ],
    col_widths=[4.5, 6.5, 5]
)

# -- 下界 --
add_symbol_table(doc3, "五、下界记号",
    ["符号", "含义", "计算方式"],
    [
        ["\\(LB_C\\)", "C车间串行下界", "初始转运 230s + C车间11道工序瓶颈时间之和 = 123,844s"],
        ["\\(LB_D\\)", "D车间串行下界", "初始转运 340s + D车间6道工序瓶颈时间之和 = 116,209s"],
        ["\\(LB_{M4}^{\\mathrm{load}}\\)", "M₄ 负荷下界", "\\(\\lceil 117{,}360 / 2 \\rceil = 58{,}680\\)s"],
        ["\\(LB_{M5}^{\\mathrm{load}}\\)", "M₅ 负荷下界", "\\(\\lceil 135{,}000 / 2 \\rceil = 67{,}500\\)s"],
        ["\\(LB_{\\mathrm{joint}}\\)", "双机联合松弛下界", "M₄+M₅ 联合松弛"],
        ["\\(LB_3\\)", "综合下界", "\\(\\max\\{LB_C, LB_D, LB_{M4}^{\\mathrm{load}}, LB_{M5}^{\\mathrm{load}}, LB_{\\mathrm{joint}}\\}\\)"],
    ],
    col_widths=[4, 5, 7]
)

path3 = os.path.join(OUT_DIR, "Q3_符号表.docx")
doc3.save(path3)
print(f"Saved {path3}")


# ============================================================
# Q4 符号表
# ============================================================
doc4 = Document()

section = doc4.sections[0]
section.page_width = Cm(21)
section.page_height = Cm(29.7)
section.left_margin = Cm(2.5)
section.right_margin = Cm(2.5)
section.top_margin = Cm(2.5)
section.bottom_margin = Cm(2.5)

title = doc4.add_heading('问题四：购置-调度联合优化 — 符号表', level=1)
for run in title.runs:
    run.font.name = "Times New Roman"

doc4.add_paragraph(
    "本表收录问题四购置-调度联合优化模型涉及的全部符号。"
    "基础调度符号（\\(\\mathcal{J}, S_j, x_{jrm}\\) 等）沿用问题三，此处仅列问题四新增或变化的符号。",
    style='Normal'
)

# -- 集合与指标 (新增) --
add_symbol_table(doc4, "一、集合与指标（新增）",
    ["符号", "含义", "备注"],
    [
        ["\\(\\mathcal{J}_{\\mathrm{dual}}\\)", "双设备协同工序集合", "\\(|R_j| = 2\\)"],
        ["\\(\\mathcal{R}_{\\mathrm{active}}\\)", "可能值得购买的设备类型子集", "由下界判据自动确定"],
        ["\\(M_{g,r}^{\\mathrm{orig}}\\)", "班组 \\(g\\) 原有设备类型 \\(r\\) 实例集", "问题3固定配置"],
        ["\\(M_{g,r}^{\\mathrm{new}}\\)", "购置后扩展的设备实例集", "\\(M^{\\mathrm{orig}} \\cup M^{\\mathrm{buy}}\\)"],
        ["\\(G = \\{1,2\\}\\)", "班组集合", "同问题三"],
    ],
    col_widths=[4.5, 7, 4.5]
)

# -- 参数 (新增) --
add_symbol_table(doc4, "二、参数（新增）",
    ["符号", "含义", "取值/单位"],
    [
        ["\\(\\mathrm{price}_r\\) 或 \\(P_r\\)", "设备类型 \\(r\\) 的单价", "M₄=80,000, M₅=75,000 元"],
        ["\\(B_{\\mathrm{bud}}\\)", "购置预算上限", "500,000 元"],
        ["\\(m_{gr}^{\\mathrm{orig}}\\)", "班组 \\(g\\) 原有类型 \\(r\\) 台数", "\\(m_{gr}^{\\mathrm{orig}} = |M_{g,r}|\\)"],
        ["\\(m_r^{\\mathrm{orig}}\\)", "类型 \\(r\\) 原有总台数", "\\(\\sum_g m_{gr}^{\\mathrm{orig}}\\)"],
        ["\\(W_r\\)", "类型 \\(r\\) 的总作业量", "\\(\\sum_j \\sum_{r'\\in R_j: r'=r} p_{jr'}\\)"],
        ["\\(K_r\\)", "类型 \\(r\\) 的任务个数", "释放-尾链下界用"],
        ["\\(p_j\\)", "工序 \\(j\\) 的瓶颈作业时间", "\\(\\max_{r\\in R_j} p_{jr}\\)"],
    ],
    col_widths=[4.5, 7, 4.5]
)

# -- 购置决策变量 --
add_symbol_table(doc4, "三、决策变量（新增）",
    ["符号", "类型", "含义"],
    [
        ["\\(z_{gr}\\)", "\\(\\mathbb{N}_0\\)", "班组 \\(g\\) 新购设备类型 \\(r\\) 的台数"],
        ["\\(z_r\\)", "\\(\\mathbb{N}_0\\)", "类型 \\(r\\) 总购买台数，\\(z_r = \\sum_g z_{gr}\\)"],
        ["\\(m_{gr}\\)", "\\(\\mathbb{N}\\)", "班组 \\(g\\) 设备类型 \\(r\\) 最终台数"],
        ["\\(m_r\\)", "\\(\\mathbb{N}\\)", "类型 \\(r\\) 最终总台数"],
        ["\\(\\mathbf{z}\\)", "向量", "购置方案向量 \\((z_{gr})_{g\\in G,r\\in R}\\)"],
    ],
    col_widths=[3.5, 3.5, 9]
)

# -- 派生量与下界函数 --
add_symbol_table(doc4, "四、下界函数与派生量",
    ["符号", "定义", "说明"],
    [
        ["\\(LB_{\\mathrm{chain}}\\)", "\\(\\max_{w \\in W} LB_w^{\\mathrm{chain}}\\)", "车间链综合下界，与 \\(\\mathbf{z}\\) 无关"],
        ["\\(LB_w^{\\mathrm{chain}}\\)", "\\(\\min_g \\lceil D(g,w)/2 \\rceil + \\sum_{j \\in J_w} p_j\\)", "车间 \\(w\\) 串行链下界"],
        ["\\(LB_r^{\\mathrm{load}}(z_r)\\)", "\\(\\lceil W_r / (m_r^{\\mathrm{orig}} + z_r) \\rceil\\)", "设备负荷下界，随 \\(z_r\\) 单调递减"],
        ["\\(LB_r^{\\mathrm{tail}}(z_r)\\)", "含释放时间+尾链的单/多机排序下界", "比负荷下界更紧，考虑工序前后依赖"],
        ["\\(LB(\\mathbf{z})\\)", "\\(\\max\\{LB_{\\mathrm{chain}}, LB_{\\mathrm{load}}(\\mathbf{z}), \\max_r LB_r^{\\mathrm{tail}}(z_r)\\}\\)", "购置方案 \\(\\mathbf{z}\\) 的综合下界"],
        ["\\(\\Delta LB(\\mathbf{0})\\)", "\\(LB(\\mathbf{0}) - LB_{\\mathrm{chain}}\\)", "零购配置下界缺口；=0 则购买无益"],
        ["\\(z_r^{\\max}\\)", "\\(\\max(0, \\lceil W_r/LB_{\\mathrm{chain}} \\rceil - m_r^{\\mathrm{orig}})\\)", "有效购买上限（负荷饱和点）"],
        ["\\(\\bar{z}_r\\)", "\\(\\min(z_r^{\\max}, \\lfloor B/\\mathrm{price}_r \\rfloor)\\)", "预算+负荷双重约束下的搜索上限"],
        ["\\(\\mathbf{0}\\)", "\\((0, \\dots, 0)\\)", "零购置方案"],
    ],
    col_widths=[4.5, 7, 4.5]
)

# -- 目标函数 --
add_symbol_table(doc4, "五、目标函数记号",
    ["符号", "含义", "说明"],
    [
        ["\\(\\operatorname*{lex\\,min}\\)", "字典序最小化", "先最小化 \\(C_{\\max}\\)，同工期下再最小化费用"],
        ["\\(\\min (C_{\\max}, \\mathrm{Cost})\\)", "字典序目标的简记", "\\(\\mathrm{Cost} = \\sum_{g,r} P_r \\cdot z_{gr}\\)"],
        ["\\(\\mathrm{Cost}\\)", "总购置费用", "\\(\\sum_{g,r} \\mathrm{price}_r \\cdot z_{gr}\\)"],
    ],
    col_widths=[5, 5, 6]
)

# -- 定理记号 --
add_symbol_table(doc4, "六、定理与分析记号",
    ["符号", "含义", "所处定理"],
    [
        ["\\(z_4^*, z_5^*\\)", "M₄, M₅ 最优总购买台数，其中 \\(z_r=\\sum_g z_{gr}\\)", "零购置最优结论"],
        ["\\(C_{\\max}(\\mathbf z)\\)", "购置方案 \\(\\mathbf z\\) 下的最优工期", "Q4购置模型"],
        ["\\(C_{\\max}(\\mathbf{z})\\)", "购置方案 \\(\\mathbf{z}\\) 对应的内层调度最优 \\(C_{\\max}\\)", "双层模型"],
        ["\\(\\mathrm{Idle}_b\\)", "瓶颈设备 \\(b\\) 的真实空闲时间", "RKGA适应度（问题二沿用）"],
        ["\\(\\mathrm{Travel}_b\\)", "瓶颈设备 \\(b\\) 的跨车间转运时间", "RKGA适应度"],
    ],
    col_widths=[5, 6.5, 4.5]
)

path4 = os.path.join(OUT_DIR, "Q4_符号表.docx")
doc4.save(path4)
print(f"Saved {path4}")
print("Done.")
