"""
Generate Q3/Q4 symbol table docx with proper Word OMML equations (Alt+=).
Replaces the previous script that used plain LaTeX text.
"""
from docx import Document
from docx.shared import Pt, Cm
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml.ns import qn
from lxml import etree
import os, re

OUT_DIR = os.path.dirname(os.path.abspath(__file__))

MATH_NS = "http://schemas.openxmlformats.org/officeDocument/2006/math"
MATH_NSMAP = {"m": MATH_NS}

def m_elem(tag):
    return etree.SubElement.__func__  # placeholder; use explicit creation
def make_m(tag):
    """Create an m: namespace element."""
    return etree.Element(qn("m:" + tag), nsmap=MATH_NSMAP)

def m_r(text, bold=False, script=False, italic=False):
    """Create <m:r> with optional formatting and text."""
    elem = etree.Element(qn("m:r"), nsmap=MATH_NSMAP)
    if bold or script or italic:
        rPr = etree.SubElement(elem, qn("m:rPr"))
        if bold:
            sty = etree.SubElement(rPr, qn("m:sty"))
            sty.set(qn("m:val"), "b")
        if script:
            scr = etree.SubElement(rPr, qn("m:scr"))
            scr.set(qn("m:val"), "script")
        if italic:
            sty2 = etree.SubElement(rPr, qn("m:sty"))
            sty2.set(qn("m:val"), "i")
    t = etree.SubElement(elem, qn("m:t"))
    t.text = text
    return elem

def m_sub(base_text, sub_text):
    """Create m:sSub element: base_text with subscript sub_text."""
    elem = etree.Element(qn("m:sSub"), nsmap=MATH_NSMAP)
    e = etree.SubElement(elem, qn("m:e"))
    e.append(m_r(base_text))
    sub = etree.SubElement(elem, qn("m:sub"))
    sub.append(m_r(sub_text))
    return elem

def m_sup(base_text, sup_text):
    """Create m:sSup element."""
    elem = etree.Element(qn("m:sSup"), nsmap=MATH_NSMAP)
    e = etree.SubElement(elem, qn("m:e"))
    e.append(m_r(base_text))
    sup = etree.SubElement(elem, qn("m:sup"))
    sup.append(m_r(sup_text))
    return elem

def m_subsup(base_text, sub_text, sup_text):
    """Create m:sSubSup element."""
    elem = etree.Element(qn("m:sSubSup"), nsmap=MATH_NSMAP)
    e = etree.SubElement(elem, qn("m:e"))
    e.append(m_r(base_text))
    sub_e = etree.SubElement(elem, qn("m:sub"))
    sub_e.append(m_r(sub_text))
    sup_e = etree.SubElement(elem, qn("m:sup"))
    sup_e.append(m_r(sup_text))
    return elem

def m_d(content_elem, open_str="(", close_str=")"):
    """Wrap an element in delimiters."""
    d = etree.Element(qn("m:d"), nsmap=MATH_NSMAP)
    dPr = etree.SubElement(d, qn("m:dPr"))
    begChr = etree.SubElement(dPr, qn("m:begChr"))
    begChr.set(qn("m:val"), open_str)
    endChr = etree.SubElement(dPr, qn("m:endChr"))
    endChr.set(qn("m:val"), close_str)
    e = etree.SubElement(d, qn("m:e"))
    e.append(content_elem)
    return d

def m_group(name, content_elem):
    """Create a function-like group e.g., max{...}, min{...}."""
    g = etree.Element(qn("m:groupChr"), nsmap=MATH_NSMAP)
    e = etree.SubElement(g, qn("m:e"))
    # Add function name
    func_r = etree.SubElement(e, qn("m:r"))
    func_t = etree.SubElement(func_r, qn("m:t"))
    func_t.text = name
    # Add the argument (already wrapped in delimiter or other)
    e.append(content_elem)
    return g

def m_hat(base_text):
    """Add hat accent."""
    acc = etree.Element(qn("m:acc"), nsmap=MATH_NSMAP)
    accPr = etree.SubElement(acc, qn("m:accPr"))
    chr_e = etree.SubElement(accPr, qn("m:chr"))
    chr_e.set(qn("m:val"), "̂")  # combining circumflex
    e = etree.SubElement(acc, qn("m:e"))
    e.append(m_r(base_text))
    return acc

def m_bar(base_text):
    """Add bar accent."""
    acc = etree.Element(qn("m:acc"), nsmap=MATH_NSMAP)
    accPr = etree.SubElement(acc, qn("m:accPr"))
    chr_e = etree.SubElement(accPr, qn("m:chr"))
    chr_e.set(qn("m:val"), "̅")  # combining overline
    e = etree.SubElement(acc, qn("m:e"))
    e.append(m_r(base_text))
    return acc

def m_math(*children):
    """Create <m:oMath> containing child elements."""
    math = etree.Element(qn("m:oMath"), nsmap=MATH_NSMAP)
    for child in children:
        if isinstance(child, str):
            math.append(m_r(child))
        else:
            math.append(child)
    return math

def omml_to_string(math_elem):
    """Convert OMML element to XML string."""
    return etree.tostring(math_elem, encoding="unicode", xml_declaration=False)

def insert_equation(cell, math_elem, font_size=10):
    """Insert an OMML equation into a table cell, replacing all content."""
    # Clear cell
    for p in cell.paragraphs:
        for r in p.runs:
            r._element.getparent().remove(r._element)
    p = cell.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.LEFT
    # Create a run with the OMML equation
    run_elem = etree.SubElement(p._element, qn("w:r"))
    run_elem.append(math_elem)


# ==============================================================
# LaTeX → OMML converter for symbol table patterns
# ==============================================================

def latex_to_omml(latex):
    """Convert a LaTeX math expression to OMML element.
    Handles common patterns in our symbol tables.
    """
    s = latex.strip()
    # Remove outer \(...\) if present
    if s.startswith("\\(") and s.endswith("\\)"):
        s = s[2:-2].strip()
    # Remove outer $$ if present
    if s.startswith("$$") and s.endswith("$$"):
        s = s[2:-2].strip()

    # --- Subscript patterns ---
    # Pattern: base_{sub} ... with possible nested braces
    sub_match = re.match(r'^([A-Za-z0-9\\]+)_\{([^}]+)\}(.*)$', s)
    if sub_match:
        base = sub_match.group(1)
        sub = sub_match.group(2)
        rest = sub_match.group(3)
        # Handle special base formatting
        base_style = {}
        if base == "\\mathcal{J}" or base == "\\mathcal J":
            return m_math(m_r("J", script=True), m_sub("", sub))
        if base == "\\mathbf{z}" or base == "\\mathbf z":
            return m_math(m_r("z", bold=True), m_sub("", sub))
        # Check for superscript after subscript
        if rest.startswith("^"):
            sup_match = re.match(r'^\{([^}]+)\}', rest[1:])
            if sup_match:
                sup = sup_match.group(1)
                return m_math(m_r(base), m_subsup("", sub, sup))
        return m_math(m_r(base), m_sub("", sub))

    # Pattern: base^{sup}
    sup_match = re.match(r'^([A-Za-z0-9]+)\^\{([^}]+)\}$', s)
    if sup_match:
        return m_math(m_r(sup_match.group(1)), m_sup("", sup_match.group(2)))

    # Pattern: \max_{sub} ... (limit below)
    lim_match = re.match(r'^\\max_\{([^}]+)\}\s*(.*)$', s)
    if lim_match:
        sub = lim_match.group(1)
        rest = lim_match.group(2).strip()
        return m_math(m_r("max"), m_sub("", sub))

    # Pattern: \min_{sub} ...
    lim_match = re.match(r'^\\min_\{([^}]+)\}\s*(.*)$', s)
    if lim_match:
        sub = lim_match.group(1)
        return m_math(m_r("min"), m_sub("", sub))

    # --- Calligraphic ---
    if s == "\\mathcal{J}" or s == "\\mathcal J":
        return m_math(m_r("J", script=True))
    if s == "\\mathcal{B}" or s == "\\mathcal B":
        return m_math(m_r("B", script=True))

    # --- Bold ---
    if s == "\\mathbf{z}" or s == "\\mathbf z":
        return m_math(m_r("z", bold=True))
    if s == "\\mathbf{k}" or s == "\\mathbf k":
        return m_math(m_r("k", bold=True))
    if s == "\\mathbf{0}":
        return m_math(m_r("0", bold=True))

    # --- Operators ---
    op_match = re.match(r'^\\operatorname\*\{([^}]+)\}$', s)
    if op_match:
        return m_math(m_r(op_match.group(1)))

    # --- Greek letters ---
    greek_map = {
        "\\alpha": "α", "\\beta": "β", "\\gamma": "γ",
        "\\delta": "δ", "\\rho": "ρ", "\\kappa": "κ",
        "\\kappa": "κ", "\\eta": "η", "\\tau": "τ",
        "\\Pi": "Π", "\\Omega": "Ω", "\\pi": "π",
    }
    if s in greek_map:
        return m_math(m_r(greek_map[s]))

    # --- Mathbb (like N_0) ---
    if s == "\\mathbb{N}_0":
        return m_math(m_r("ℕ₀"))  # ℕ₀
    if s == "\\mathbb{R}_0^+":
        # ℝ with sub 0 and sup +
        return m_math(m_r("ℝ"), m_subsup("", "0", "+"))
    if s == "\\mathbb{N}":
        return m_math(m_r("ℕ"))

    # --- \lceil ... \rceil ---
    ceil_match = re.match(r'^\\lceil\s*(.+?)\s*\\rceil$', s)
    if ceil_match:
        inner = ceil_match.group(1)
        return m_d(parse_plain(inner), open_str="⌈", close_str="⌉")

    # --- \lfloor ... \rfloor ---
    floor_match = re.match(r'^\\lfloor\s*(.+?)\s*\\rfloor$', s)
    if floor_match:
        inner = floor_match.group(1)
        return m_d(parse_plain(inner), open_str="⌊", close_str="⌋")

    # --- Empty set ---
    if s == "\\varnothing":
        return m_math(m_r("∅"))

    # --- Fallback: treat as plain text with possible inline sub/superscripts ---
    return parse_plain(s)

def parse_plain(s):
    """Parse a plain text math string that may have _ for subscripts."""
    # Handle _ directly (LaTeX style in plain text)
    # e.g., "C_{pred(j)}" -> C with "pred(j)" subscript
    parts = re.split(r'(_|\^)', s)
    if len(parts) == 1:
        # Check for Unicode subscripts (like ₀)
        return m_math(m_r(s))
    # Simple case: single subscript
    if len(parts) == 3 and parts[1] == "_":
        base = parts[0]
        sub = parts[2].strip("{}")
        return m_math(m_r(base), m_sub("", sub))
    if len(parts) == 3 and parts[1] == "^":
        base = parts[0]
        sup = parts[2].strip("{}")
        return m_math(m_r(base), m_sup("", sup))
    # More complex: multiple _ and ^
    elems = []
    i = 0
    while i < len(parts):
        if parts[i] in ("_", "^"):
            if i + 1 < len(parts):
                sub_text = parts[i + 1].strip("{}")
                if parts[i] == "_":
                    elems.append(m_sub("", sub_text))
                else:
                    elems.append(m_sup("", sub_text))
            i += 2
        else:
            if parts[i]:
                elems.append(m_r(parts[i]))
            i += 1
    return m_math(*elems)


def eq(latex):
    """Shorthand: convert LaTeX to OMML element."""
    return latex_to_omml(latex)


# ==============================================================
# Cell helpers
# ==============================================================

def set_cell_equation(cell, latex_str):
    """Set a cell to contain a Word equation."""
    # Clear cell content
    for p in cell.paragraphs:
        p._element.clear()
    p = cell.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.LEFT
    # Create run and insert OMML
    run = p.add_run()
    run_elem = run._element
    omml = latex_to_omml(latex_str)
    run_elem.append(omml)

def set_cell_text(cell, text, bold=False, size=10):
    """Set cell to plain text."""
    cell.text = ""
    p = cell.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.LEFT
    run = p.add_run(text)
    run.font.size = Pt(size)
    run.font.name = "Times New Roman"
    run.bold = bold
    rPr = run._element.get_or_add_rPr()
    rFonts = rPr.makeelement(qn('w:rFonts'), {})
    rFonts.set(qn('w:eastAsia'), '宋体')
    rPr.insert(0, rFonts)

def set_cell_mixed(cell, parts, size=10):
    """Set cell with mixed text and equations.
    parts is a list of ("text", text) or ("eq", latex) tuples.
    """
    for p in cell.paragraphs:
        p._element.clear()
    p = cell.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.LEFT
    for typ, val in parts:
        if typ == "text":
            run = p.add_run(val)
            run.font.size = Pt(size)
            run.font.name = "Times New Roman"
        elif typ == "eq":
            run = p.add_run()
            run_elem = run._element
            run_elem.append(latex_to_omml(val))

def add_table_with_equations(doc, title, headers, rows, col_widths=None):
    """Add section heading + table where first column is equations, others text."""
    h = doc.add_heading(title, level=2)
    for run in h.runs:
        run.font.name = "Times New Roman"

    ncols = len(headers)
    nrows = len(rows) + 1
    table = doc.add_table(rows=nrows, cols=ncols, style='Table Grid')
    table.alignment = WD_TABLE_ALIGNMENT.CENTER

    # Header row
    for i, header in enumerate(headers):
        cell = table.rows[0].cells[i]
        set_cell_text(cell, header, bold=True, size=10)
        shading = cell._element.get_or_add_tcPr()
        shd = shading.makeelement(qn('w:shd'), {
            qn('w:fill'): 'D9E2F3', qn('w:val'): 'clear'
        })
        shading.append(shd)

    # Data rows
    for r, row_data in enumerate(rows):
        for c, val in enumerate(row_data):
            cell = table.rows[r + 1].cells[c]
            if c == 0:  # First column = symbol → equation
                set_cell_equation(cell, val)
            else:
                # Other columns: might contain inline LaTeX like \(...\)
                # Convert to mixed text+equations
                parts = []
                text_val = val
                # Split by LaTeX patterns
                segments = re.split(r'(\\\(.*?\\\)|\$\$.*?\$\$)', text_val)
                for seg in segments:
                    if seg.startswith("\\(") and seg.endswith("\\)"):
                        parts.append(("eq", seg))
                    elif seg.startswith("$$") and seg.endswith("$$"):
                        parts.append(("eq", seg))
                    elif seg.strip():
                        parts.append(("text", seg))
                if parts:
                    set_cell_mixed(cell, parts, size=10)
                else:
                    set_cell_text(cell, val, size=10)

    if col_widths:
        for row in table.rows:
            for i, w in enumerate(col_widths):
                row.cells[i].width = Cm(w)

    doc.add_paragraph()
    return table


# ==============================================================
# Q3 符号表
# ==============================================================
def build_q3():
    doc = Document()
    section = doc.sections[0]
    section.page_width = Cm(21)
    section.page_height = Cm(29.7)
    section.left_margin = Cm(2.5)
    section.right_margin = Cm(2.5)
    section.top_margin = Cm(2.5)
    section.bottom_margin = Cm(2.5)

    title = doc.add_heading('问题三：双班组协同调度 — 符号表', level=1)
    for run in title.runs:
        run.font.name = "Times New Roman"

    doc.add_paragraph(
        "本表收录问题三纯数学模型涉及的全部符号，与术语符号表对齐。"
    )

    # -- 一、集合与索引 --
    add_table_with_equations(doc, "一、集合与索引",
        ["符号", "含义", "备注"],
        [
            [r"\(W = \{A,B,C,D,E\}\)", "车间集合", "5个车间"],
            [r"\(\mathcal{J}\)", "展开后工序集合", r"\(|\mathcal{J}| = 27\)"],
            [r"\(J_w \subseteq \mathcal{J}\)", "车间 \(w\) 内工序链", ""],
            [r"\(R = \{M_1,M_2,M_3,M_4,M_5\}\)", "设备类型集合", "分别对应五类设备"],
            [r"\(R_j \subseteq R\)", "工序 \(j\) 所需设备类型", "单/双设备工序"],
            [r"\(M_{g,r}\)", "班组 \(g\) 中类型 \(r\) 的设备实例集", "\(g \in \{1,2\}\)"],
            [r"\(M_{\cdot,r} = M_{1,r} \cup M_{2,r}\)", "跨班组候选设备池", "Q3/Q4扩充"],
            [r"\(w(j)\)", "工序 \(j\) 所属车间", "\(w(j) \in W\)"],
            [r"\(\mathrm{pred}(j)\)", "工序 \(j\) 的直接前序", "同车间内"],
            [r"\(j^+\)", "工序 \(j\) 的直接后继", "同车间内"],
        ],
        col_widths=[4.5, 6.5, 5]
    )

    # -- 二、参数 --
    add_table_with_equations(doc, "二、参数",
        ["符号", "含义", "取值/单位"],
        [
            [r"\(V_j\)", "工序 \(j\) 的工程量", "m³"],
            [r"\(\eta_{jr}\)", "工序 \(j\) 在设备类型 \(r\) 上的作业效率", "m³/h"],
            [r"\(p_{jr}\)", "工序 \(j\) 对设备类型 \(r\) 的作业时间", "s, 向上取整"],
            [r"\(D_{uv}\)", "位置 \(u\) 到 \(v\) 的距离", "m"],
            [r"\(v_m\)", "设备 \(m\) 的移动速度", "2 m/s"],
            [r"\(\tau_{uvm}\)", "设备 \(m\) 从 \(u\) 到 \(v\) 的转运时间", r"\(\lceil D_{uv}/v_m \rceil\)"],
            [r"\(o_g\)", "班组 \(g\) 的驻地位置", "班组1/2坐标"],
            [r"\(\mathcal{B}\)", "Big-M 常数", "\(6\times 10^5\)"],
        ],
        col_widths=[4.5, 7, 4.5]
    )

    # -- 三、决策变量 --
    add_table_with_equations(doc, "三、决策变量",
        ["符号", "类型", "含义"],
        [
            [r"\(x_{jrm}\)", "0-1", "工序 \(j\) 对设备类型 \(r\) 的需求由设备 \(m\) 完成"],
            [r"\(y_{abm}\)", "0-1", "设备 \(m\) 先执行任务需求 \(a\) 后执行任务需求 \(b\)，其中 \(a,b\) 为 \((j,r)\) 形式的设备需求"],
            [r"\(S_j\)", r"\(\mathbb{R}_0^+\)", "工序 \(j\) 的开始时间"],
            [r"\(F_{jr}\)", r"\(\mathbb{R}_0^+\)", "工序 \(j\) 在设备类型 \(r\) 上的完成时间"],
            [r"\(C_j\)", r"\(\mathbb{R}_0^+\)", "工序 \(j\) 的整体完成时间"],
            [r"\(C_{\max}\)", r"\(\mathbb{R}_0^+\)", "总工期 (makespan)"],
            [r"\(T_m\)", r"\(\mathbb{R}_0^+\)", "设备 \(m\) 完成上一任务后可再次投入的时刻"],
            [r"\(loc_m\)", "离散", "设备 \(m\) 当前所在位置"],
            [r"\(ready_{jrm}\)", r"\(\mathbb{R}_0^+\)", "设备 \(m\) 到达工序 \(j\) 车间后最早可投入时刻"],
        ],
        col_widths=[4, 3.5, 8.5]
    )

    # -- 四、派生量与关系 --
    add_table_with_equations(doc, "四、派生量与关系",
        ["符号/关系", "定义", "说明"],
        [
            [r"\(F_{jr} = S_j + p_{jr}\)", "单设备完成时刻", "设备完成自身工程量即可释放"],
            [r"\(C_j = \max_{r \in R_j} F_{jr}\)", "工序整体完成时刻", "双设备工序取较晚者"],
            [r"\(S_{j^+} \ge C_j\)", "前序约束", "后继必须等前序整体完成"],
            [r"\(C_{\max} \ge C_j\)", "makespan定义", "总工期不早于任一工序完成"],
            [r"\(\sum_{m} x_{jrm} = 1\)", "设备唯一指派", "每道工序每类设备需求指派一台"],
        ],
        col_widths=[4.5, 6.5, 5]
    )

    # -- 五、下界 --
    add_table_with_equations(doc, "五、下界记号",
        ["符号", "含义", "计算方式"],
        [
            [r"\(LB_C\)", "C车间串行下界", "初始转运 230s + C车间11道工序瓶颈时间之和 = 123,844s"],
            [r"\(LB_D\)", "D车间串行下界", "初始转运 340s + D车间6道工序瓶颈时间之和 = 116,209s"],
            [r"\(LB_{M4}^{\mathrm{load}}\)", "M₄ 负荷下界", r"\(\lceil 117{,}360 / 2 \rceil = 58{,}680\)s"],
            [r"\(LB_{M5}^{\mathrm{load}}\)", "M₅ 负荷下界", r"\(\lceil 135{,}000 / 2 \rceil = 67{,}500\)s"],
            [r"\(LB_{\mathrm{joint}}\)", "双机联合松弛下界", "M₄+M₅ 联合松弛"],
            [r"\(LB_3\)", "综合下界", "max{LB_C, LB_D, LB_M4^load, LB_M5^load, LB_joint}"],
        ],
        col_widths=[4.5, 5, 6.5]
    )

    path3 = os.path.join(OUT_DIR, "Q3_符号表.docx")
    doc.save(path3)
    print(f"Saved {path3}")


# ==============================================================
# Q4 符号表
# ==============================================================
def build_q4():
    doc = Document()
    section = doc.sections[0]
    section.page_width = Cm(21)
    section.page_height = Cm(29.7)
    section.left_margin = Cm(2.5)
    section.right_margin = Cm(2.5)
    section.top_margin = Cm(2.5)
    section.bottom_margin = Cm(2.5)

    title = doc.add_heading('问题四：购置-调度联合优化 — 符号表', level=1)
    for run in title.runs:
        run.font.name = "Times New Roman"

    doc.add_paragraph(
        "本表收录问题四购置-调度联合优化模型涉及的全部符号。"
        "基础调度符号（J, S_j, x_{jrm} 等）沿用问题三，此处仅列问题四新增或变化的符号。"
    )

    # -- 一、集合（新增）--
    add_table_with_equations(doc, "一、集合与索引（新增）",
        ["符号", "含义", "备注"],
        [
            [r"\(\mathcal{J}_{\mathrm{dual}}\)", "双设备协同工序集合", "|R_j| = 2"],
            [r"\(\mathcal{R}_{\mathrm{active}}\)", "可能值得购买的设备类型子集", "由下界判据自动确定"],
            [r"\(M_{g,r}^{\mathrm{orig}}\)", "班组 \(g\) 原有设备类型 \(r\) 实例集", "Q3固定配置"],
            [r"\(M_{g,r}^{\mathrm{new}}\)", "购置后扩展的设备实例集", "M^orig ∪ M^buy"],
        ],
        col_widths=[4.5, 7, 4.5]
    )

    # -- 二、参数（新增）--
    add_table_with_equations(doc, "二、参数（新增）",
        ["符号", "含义", "取值/单位"],
        [
            [r"\(price_r\)", "设备类型 \(r\) 的单价", "M₄=80,000, M₅=75,000 元"],
            [r"\(B_{\mathrm{bud}}\)", "购置预算上限", "500,000 元"],
            [r"\(m_{gr}^{\mathrm{orig}}\)", "班组 \(g\) 原有类型 \(r\) 台数", "|M_{g,r}|"],
            [r"\(m_r^{\mathrm{orig}}\)", "类型 \(r\) 原有总台数", r"\(\sum_g m_{gr}^{\mathrm{orig}}\)"],
            [r"\(W_r\)", "类型 \(r\) 的总作业量", r"\(\sum_j \sum_{r' \in R_j: r'=r} p_{jr'}\)"],
            [r"\(K_r\)", "类型 \(r\) 的任务个数", "释放-尾链下界用"],
            [r"\(p_j\)", "工序 \(j\) 的瓶颈作业时间", r"\(\max_{r \in R_j} p_{jr}\)"],
        ],
        col_widths=[4.5, 7, 4.5]
    )

    # -- 三、决策变量（新增）--
    add_table_with_equations(doc, "三、决策变量（新增）",
        ["符号", "类型", "含义"],
        [
            [r"\(z_{gr}\)", r"\(\mathbb{N}_0\)", "班组 \(g\) 新购设备类型 \(r\) 的台数"],
            [r"\(z_r\)", r"\(\mathbb{N}_0\)", "类型 \(r\) 总购买台数"],
            [r"\(\mathbf{z}\)", "向量", r"购置方案向量 \((z_{gr})_{g\in G,r\in R}\)"],
            [r"\(\mathbf{0}\)", "向量", "零购置方案"],
            [r"\(m_{gr}\)", r"\(\mathbb{N}\)", "班组 \(g\) 设备类型 \(r\) 最终台数"],
            [r"\(Cost\)", r"\(\mathbb{R}_0^+\)", "总购置费用 Σ price_r · z_{gr}"],
        ],
        col_widths=[3.5, 3.5, 9]
    )

    # -- 四、下界函数 --
    add_table_with_equations(doc, "四、下界函数与派生量",
        ["符号", "定义", "说明"],
        [
            [r"\(LB_{\mathrm{chain}}\)", r"\(\max_w LB_w^{\mathrm{chain}}\)", "车间链综合下界，与 z 无关"],
            [r"\(LB_w^{\mathrm{chain}}\)", "min_g ⌈D(g,w)/2⌉ + Σ p_j", "车间 w 串行链下界"],
            [r"\(LB_r^{\mathrm{load}}(z_r)\)", r"\(\lceil W_r / (m_r^{\mathrm{orig}} + z_r) \rceil\)", "负荷下界，随 z_r 单调递减"],
            [r"\(LB_r^{\mathrm{tail}}(z_r)\)", "含释放时间+尾链的单/多机排序下界", "比负荷下界更紧"],
            [r"\(LB(\mathbf{z})\)", "max{LB_chain, LB_load, max LB_r^tail}", "综合下界函数"],
            [r"\(\Delta LB(\mathbf{0})\)", r"\(LB(\mathbf{0}) - LB_{\mathrm{chain}}\)", "零购下界缺口；=0则购买无益"],
            [r"\(z_r^{\max}\)", "max(0, ⌈W_r/LB_chain⌉ - m_r^orig)", "有效购买上限（负荷饱和点）"],
            [r"\(\bar{z}_r\)", r"\(\min(z_r^{\max}, \lfloor B/price_r \rfloor)\)", "预算+负荷双重约束搜索上限"],
        ],
        col_widths=[4.5, 7, 4.5]
    )

    # -- 五、目标函数 --
    add_table_with_equations(doc, "五、目标函数记号",
        ["符号", "含义", "说明"],
        [
            [r"\(\operatorname{lex-min}\)", "字典序最小化", "先最小化 C_max，同工期下再最小化费用"],
            [r"\(\min (C_{\max}, Cost)\)", "字典序目标简记", "Cost = Σ price_r · z_{gr}"],
        ],
        col_widths=[5, 5, 6]
    )

    # -- 六、定理记号 --
    add_table_with_equations(doc, "六、定理与分析记号",
        ["符号", "含义", "所处定理"],
        [
            [r"\(z_4^*, z_5^*\)", "M₄, M₅ 最优总购买台数，其中 \(z_r=\sum_g z_{gr}\)", "零购置最优结论"],
            [r"\(C_{\max}(\mathbf z)\)", "购置方案 \(\mathbf z\) 下的最优工期", "Q4购置模型"],
            [r"\(C_{\max}(\mathbf{z})\)", "方案 z 对应的内层调度最优 C_max", "双层模型"],
            [r"\(Idle_b\)", "瓶颈设备 b 的真实空闲时间", "RKGA适应度"],
            [r"\(Travel_b\)", "瓶颈设备 b 的跨车间转运时间", "RKGA适应度"],
        ],
        col_widths=[5, 6.5, 4.5]
    )

    path4 = os.path.join(OUT_DIR, "Q4_符号表.docx")
    doc.save(path4)
    print(f"Saved {path4}")


# ==============================================================
if __name__ == "__main__":
    build_q3()
    build_q4()
    print("Done.")
