"""
Generate Q3/Q4 symbol table docx with proper Word OMML equations (Alt+=).
Uses structured equation builder - NOT LaTeX parsing.
Each equation is built directly in OMML for correctness.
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

# ==============================================================
# OMML Builder - structured equation construction
# ==============================================================

def _m(tag, parent=None, **attrs):
    """Create m: namespace element."""
    elem = etree.SubElement(parent, qn("m:" + tag)) if parent is not None else etree.Element(qn("m:" + tag))
    for k, v in attrs.items():
        elem.set(qn("m:" + k), v)
    return elem

def _mr(text, parent=None, script=False, bold=False, italic=False, normal=False):
    """Create m:r with optional formatting."""
    r = _m("r", parent)
    if script or bold or italic or normal:
        rPr = _m("rPr", r)
        if script:
            _m("scr", rPr, val="script")
        if bold:
            _m("sty", rPr, val="b")
        if italic:
            _m("sty", rPr, val="i")
        if normal:
            _m("nor", rPr)
    t = _m("t", r)
    t.text = text
    return r

def _strip_markers(text):
    """Remove ... markers from text, keeping plain content."""
    MARK = ''
    result = []
    i = 0
    while i < len(text):
        if text[i:i+1] == MARK:
            pos2 = text.find(MARK, i + 1)
            pos3 = text.find(MARK, pos2 + 1)
            if pos2 > i and pos3 > pos2:
                content = text[pos2+1:pos3]
                result.append(content)
                i = pos3 + 1
                continue
        result.append(text[i])
        i += 1
    return ''.join(result)

def _msub(base_text, sub_text, parent=None):
    """Create m:sSub element. sub_text markers are stripped for clean subscripts."""
    sSub = _m("sSub", parent)
    e = _m("e", sSub)
    _mr(base_text, e)
    sub = _m("sub", sSub)
    _mr(_strip_markers(sub_text), sub)
    return sSub

def _msup(base_text, sup_text, parent=None):
    """Create m:sSup element. sup_text markers are stripped."""
    sSup = _m("sSup", parent)
    e = _m("e", sSup)
    _mr(base_text, e)
    sup = _m("sup", sSup)
    _mr(_strip_markers(sup_text), sup)
    return sSup

def _msubsup(base_text, sub_text, sup_text, parent=None):
    """Create m:sSubSup element. sub/sup markers are stripped."""
    s = _m("sSubSup", parent)
    e = _m("e", s)
    _mr(base_text, e)
    sup_e = _m("sup", s)
    _mr(_strip_markers(sup_text), sup_e)
    sub_e = _m("sub", s)
    _mr(_strip_markers(sub_text), sub_e)
    return s

def _md(inner_elem, open_chr="(", close_chr=")", parent=None):
    """Wrap in delimiters."""
    d = _m("d", parent)
    dPr = _m("dPr", d)
    _m("begChr", dPr, val=open_chr)
    _m("endChr", dPr, val=close_chr)
    e = _m("e", d)
    e.append(inner_elem)
    return d

def _macc(text, accent_char, parent=None):
    """Accent (hat, bar) over text."""
    a = _m("acc", parent)
    aPr = _m("accPr", a)
    _m("chr", aPr, val=accent_char)
    e = _m("e", a)
    _mr(text, e)
    return a

def _mfunc(name, arg_elem, parent=None):
    """Function like max{...} or min{...}."""
    func = _m("func", parent)
    fName = _m("fName", func)
    _mr(name, fName)
    lim = _m("lim", func)
    lim.append(arg_elem)
    return func

def _mrow(*children, parent=None):
    """Row of math elements."""
    row = _m("r" if not parent else "row", parent)  # actually just use oMath as container
    # Better: return children as list for oMath
    return children

def build_math(*children):
    """Build an m:oMath element from children.
    Each child can be: an m:* element, or a string (creates m:r).
    """
    math = etree.Element(qn("m:oMath"))
    for child in children:
        if child is None:
            continue
        elif isinstance(child, str):
            _mr(child, math)
        elif isinstance(child, etree._Element):
            math.append(child)
        elif isinstance(child, (list, tuple)):
            for c in child:
                if isinstance(c, str):
                    _mr(c, math)
                else:
                    math.append(c)
    return math

# Convenience functions for common patterns
def E(latex_str):
    """Build OMML from a simplified LaTeX-like string.

    The string uses:
      - Plain text rendered as-is
      - LaTeX commands: \\{ → {,  \\} → },  \\max → max,  \\min → min
      - _ for subscript, ^ for superscript (only one each)

    Special prefixes:
      - s: for script (calligraphic)
      - b: for bold
    """
    return build_math(*parse_simple(latex_str))

def parse_simple(s):
    """Parse a simple math expression into OMML elements.

    Handles: subscripts (_), superscripts (^), and common LaTeX commands.
    Returns list of OMML elements.
    """
    s = s.strip()
    if s.startswith("\\(") and s.endswith("\\)"):
        s = s[2:-2].strip()
    if s.startswith("$$") and s.endswith("$$"):
        s = s[2:-2].strip()

    # --- Pre-process LaTeX commands ---
    cmd_map = {
        "\\{": "{",       "\\}": "}",
        "\\max": "max",   "\\min": "min",
        "\\subseteq": "⊆", "\\supseteq": "⊇",
        "\\ge": "≥",      "\\le": "≤",
        "\\in": "∈",      "\\notin": "∉",
        "\\times": "×",   "\\cdot": "·",
        "\\forall": "∀",  "\\exists": "∃",
        "\\to": "→",      "\\sum": "∑",
        "\\infty": "∞",   "\\ell": "ℓ",
        "\\emptyset": "∅", "\\varnothing": "∅",
        "\\lceil": "⌈",   "\\rceil": "⌉",
        "\\lfloor": "⌊",  "\\rfloor": "⌋",
        "\\circ": "∘",    "\\pm": "±",
        "\\dots": "…",   "\\bigcup": "⋃",
        "\\bigcap": "⋂",
        # Greek (lowercase)
        "\\alpha": "α",  "\\beta": "β",  "\\gamma": "γ",
        "\\delta": "δ",  "\\epsilon": "ε", "\\varepsilon": "ε",
        "\\zeta": "ζ",   "\\eta": "η",   "\\theta": "θ",
        "\\iota": "ι",   "\\kappa": "κ", "\\lambda": "λ",
        "\\mu": "μ",     "\\nu": "ν",    "\\xi": "ξ",
        "\\pi": "π",     "\\rho": "ρ",   "\\sigma": "σ",
        "\\tau": "τ",    "\\upsilon": "υ", "\\phi": "ϕ",
        "\\chi": "χ",    "\\psi": "ψ",   "\\omega": "ω",
        # Greek (uppercase)
        "\\Gamma": "Γ",  "\\Delta": "Δ", "\\Theta": "Θ",
        "\\Lambda": "Λ", "\\Xi": "Ξ",    "\\Pi": "Π",
        "\\Sigma": "Σ",  "\\Upsilon": "Υ", "\\Phi": "Φ",
        "\\Psi": "Ψ",    "\\Omega": "Ω",
    }
    for cmd, repl in cmd_map.items():
        s = s.replace(cmd, repl)

    s = re.sub(r'\\operatorname\*\{([^}]*)\}', r'\1', s)
    s = re.sub(r'\\operatorname\{([^}]*)\}', r'\1', s)
    s = re.sub(r'\\mathrm\{([^}]*)\}', r'\1', s)
    s = s.replace('\\left', '').replace('\\right', '')
    s = re.sub(r'\\text\{([^}]*)\}', r'\1', s)
    bbm = {'N': 'ℕ', 'R': 'ℝ', 'Z': 'ℤ', 'Q': 'ℚ', 'C': 'ℂ', '0': '0'}
    s = re.sub(r'\\mathbb\{([^}]*)\}', lambda m: bbm.get(m.group(1), m.group(1)), s)

    # \mathcal{X} → script marker (use  as safe sentinel)
    MARK = ''
    s = re.sub(r'\\mathcal\{([^}]*)\}', lambda m: f'{MARK}scr{MARK}{m.group(1)}{MARK}', s)
    s = re.sub(r'\\mathbf\{([^}]*)\}',  lambda m: f'{MARK}bld{MARK}{m.group(1)}{MARK}', s)
    s = re.sub(r'\\bar\{([^}]*)\}',     lambda m: f'{MARK}bar{MARK}{m.group(1)}{MARK}', s)
    s = re.sub(r'\\hat\{([^}]*)\}',     lambda m: f'{MARK}hat{MARK}{m.group(1)}{MARK}', s)
    s = re.sub(r'\\tilde\{([^}]*)\}',   lambda m: f'{MARK}tld{MARK}{m.group(1)}{MARK}', s)

    # --- Find subscript and superscript ---
    # Support both _{...} and _X (single char without braces)
    # Strategy: find the LAST subscript and superscript in the string,
    # understanding that they should attach to the preceding word/base.

    sub_text = None
    sup_text = None
    base = s

    # First pass: find ALL subscript/superscript positions
    sub_positions = []  # list of (start, end_exclusive, text)
    sup_positions = []

    # Find _{...} patterns
    for m in re.finditer(r'(?<!\\)_\{(?P<content>[^}]*)\}', base):
        sub_positions.append((m.start(), m.end(), m.group('content')))
    # Find _X (single char, no braces, not preceded by \)
    for m in re.finditer(r'(?<!\\)_(\w)', base):
        pos = m.start()
        # Don't add if this position is already covered by _{...}
        if not any(p[0] <= pos < p[1] for p in sub_positions):
            sub_positions.append((pos, pos + 2, m.group(1)))

    # Find ^{...} patterns
    for m in re.finditer(r'(?<!\\)\^\{(?P<content>[^}]*)\}', base):
        sup_positions.append((m.start(), m.end(), m.group('content')))
    # Find ^X (single char, no braces)
    for m in re.finditer(r'(?<!\\)\^(\w|[+\-])', base):
        pos = m.start()
        if not any(p[0] <= pos < p[1] for p in sup_positions):
            sup_positions.append((pos, pos + 2, m.group(1)))

    # Take the LAST subscript and LAST superscript
    # Remove them from base
    if sub_positions:
        last_sub = sub_positions[-1]
        sub_text = last_sub[2]
    if sup_positions:
        last_sup = sup_positions[-1]
        sup_text = last_sup[2]

    # Remove all sub/sup patterns from base (from right to left to preserve positions)
    all_positions = sorted(sub_positions + sup_positions, key=lambda x: x[0], reverse=True)
    for start, end, _ in all_positions:
        base = base[:start] + base[end:]

    base = base.strip()

    # Build OMML elements for base text
    elements = _build_text_elements(base)

    # Merge consecutive m:r elements into one before attaching sub/superscript
    if (sub_text or sup_text) and elements:
        merged_text = ""
        new_elements = []
        for elem in elements:
            if elem.tag == qn("m:r") and elem.find(qn("m:t")) is not None and not (elem.find(qn("m:rPr")) is not None):
                merged_text += (elem.find(qn("m:t")).text or "")
            else:
                if merged_text:
                    new_elements.append(_mr(merged_text))
                    merged_text = ""
                new_elements.append(elem)
        if merged_text:
            new_elements.append(_mr(merged_text))
        elements = new_elements

    # Attach subscript/superscript to last text element
    if (sub_text or sup_text) and elements:
        last = elements[-1]
        if last.tag == qn("m:r") and last.find(qn("m:t")) is not None:
            base_t = last.find(qn("m:t")).text or ""
            if sub_text and sup_text:
                elements[-1] = _msubsup(base_t, sub_text, sup_text)
            elif sub_text:
                elements[-1] = _msub(base_t, sub_text)
            elif sup_text:
                elements[-1] = _msup(base_t, sup_text)
        else:
            if sub_text and sup_text:
                elements.append(_msubsup("", sub_text, sup_text))
            elif sub_text:
                elements.append(_msub("", sub_text))
            elif sup_text:
                elements.append(_msup("", sup_text))

    return elements

def _build_text_elements(text):
    """Build OMML elements from plain text, handling typecontent markers."""
    MARK = ''
    elements = []
    i = 0
    while i < len(text):
        if text[i:i+1] == MARK:
            # Parse marker: typecontent
            pos2 = text.find(MARK, i + 1)
            pos3 = text.find(MARK, pos2 + 1)
            if pos2 > i and pos3 > pos2:
                typ = text[i+1:pos2]
                content = text[pos2+1:pos3]
                if typ == 'scr':
                    elements.append(_mr(content, script=True))
                elif typ == 'bld':
                    elements.append(_mr(content, bold=True))
                elif typ == 'bar':
                    elements.append(_macc(content, '̅'))
                elif typ == 'hat':
                    elements.append(_macc(content, '̂'))
                elif typ == 'tld':
                    elements.append(_macc(content, '̃'))
                i = pos3 + 1
                continue
        elements.append(_mr(text[i]))
        i += 1
    return elements


# ==============================================================
# Table builder
# ==============================================================

def set_cell_eq(cell, math_elem):
    """Set cell content to a Word equation (OMML element)."""
    for p in cell.paragraphs:
        p._element.clear()
    p = cell.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.LEFT
    run = p.add_run()
    run._element.append(math_elem)

def set_cell_txt(cell, text, bold=False, size=10):
    """Set cell to plain text."""
    cell.text = ""
    p = cell.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.LEFT
    run = p.add_run(text)
    run.font.size = Pt(size)
    run.font.name = "Times New Roman"
    run.bold = bold

def set_cell_mix(cell, parts, size=10):
    """Set cell with mixed text + equations.
    parts = [("t", "plain text"), ("e", E("math")), ...]
    """
    for p in cell.paragraphs:
        p._element.clear()
    p = cell.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.LEFT
    for typ, val in parts:
        if typ == "t":
            run = p.add_run(val)
            run.font.size = Pt(size)
            run.font.name = "Times New Roman"
        elif typ == "e":
            run = p.add_run()
            run._element.append(val)

def eq(latex):
    """Shorthand for E()"""
    return E(latex)

def add_sym_table(doc, title, headers, rows, col_widths=None):
    """Add a section heading + symbol table.
    rows: list of lists, each inner list is:
      Column 0: string for equation
      Column 1+: list of ("t", text) or ("e", math) tuples, or just string
    """
    h = doc.add_heading(title, level=2)
    for run in h.runs:
        run.font.name = "Times New Roman"

    ncols = len(headers)
    nrows = len(rows) + 1
    table = doc.add_table(rows=nrows, cols=ncols, style='Table Grid')
    table.alignment = WD_TABLE_ALIGNMENT.CENTER

    # Header
    for i, hdr in enumerate(headers):
        cell = table.rows[0].cells[i]
        set_cell_txt(cell, hdr, bold=True, size=10)
        shading = cell._element.get_or_add_tcPr()
        shd = shading.makeelement(qn('w:shd'), {qn('w:fill'): 'D9E2F3', qn('w:val'): 'clear'})
        shading.append(shd)

    # Data rows
    for r, row_data in enumerate(rows):
        for c, val in enumerate(row_data):
            cell = table.rows[r + 1].cells[c]
            if c == 0:
                if isinstance(val, str):
                    set_cell_eq(cell, eq(val))
                elif isinstance(val, list):
                    # Mixed content equation: [("e", latex), ("t", text), ...]
                    set_cell_mix(cell, val, size=10)
                else:
                    set_cell_txt(cell, str(val), size=10)
            elif isinstance(val, list):
                set_cell_mix(cell, val, size=10)
            elif isinstance(val, str):
                parts = parse_inline_latex(val)
                if len(parts) == 1 and parts[0][0] == "t":
                    set_cell_txt(cell, val, size=10)
                else:
                    set_cell_mix(cell, parts, size=10)
            else:
                set_cell_txt(cell, str(val), size=10)

    if col_widths:
        for row in table.rows:
            for i, w in enumerate(col_widths):
                row.cells[i].width = Cm(w)

    doc.add_paragraph()
    return table

def parse_inline_latex(text):
    """
    Split text with inline LaTeX math into (type, content) parts.
    Matches patterns of the form \\(...\\).
    """
    parts = []
    # Split on LaTeX inline math delimiters: literal \( followed by \)
    segments = re.split(r'(\\\([^)]*\\\))', text)
    for seg in segments:
        if seg.startswith("\\(") and seg.endswith("\\)"):
            parts.append(("e", eq(seg)))
        elif seg:
            parts.append(("t", seg))
    return parts

# Shorthand for mixed cell content
def T(text):
    return ("t", text)
def M(latex):
    return ("e", eq(latex))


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
        "符号按“集合与索引 → 参数 → 决策变量 → 派生量 → 下界”组织。"
    )

    # -- 一、集合与索引 --
    add_sym_table(doc, "一、集合与索引",
        ["符号", "含义", "备注"],
        [
            ["W = \\{A,B,C,D,E\\}",          "车间集合", "5个车间"],
            ["\\mathcal{J}",                  "展开后工序集合", [M("|\\mathcal{J}| = 27")]],
            ["J_w \\subseteq \\mathcal{J}",   [T("车间 "), M("w"), T(" 内工序链")], ""],
            ["R = \\{1,2,3,4,5\\}",          "设备类型集合", "M₁~M₅"],
            ["R_j \\subseteq R",              [T("工序 "), M("j"), T(" 所需设备类型")], "单/双设备工序"],
            ["M_{g,r}",                       [T("班组 "), M("g"), T(" 中类型 "), M("r"), T(" 的设备实例集")], [M("g \\in \\{1,2\\}")]],
            ["M_{\\cdot,r} = M_{1,r} \\cup M_{2,r}", "跨班组候选设备池", "Q3/Q4扩充"],
            ["w(j)",                          [T("工序 "), M("j"), T(" 所属车间")], [M("w(j) \\in W")]],
            ["\\mathrm{pred}(j)",             [T("工序 "), M("j"), T(" 的直接前序")], "同车间内"],
            ["j^+",                           [T("工序 "), M("j"), T(" 的直接后继")], "同车间内"],
        ],
        col_widths=[4.5, 6.5, 5]
    )

    # -- 二、参数 --
    add_sym_table(doc, "二、参数",
        ["符号", "含义", "取值/单位"],
        [
            ["V_j",             [T("工序 "), M("j"), T(" 的工程量")], "m³"],
            ["\\eta_{jr}",      [T("设备类型 "), M("r"), T(" 在工序 "), M("j"), T(" 上的作业效率")], "m³/h"],
            ["p_{jr}",          [T("工序 "), M("j"), T(" 对设备类型 "), M("r"), T(" 的作业时间")], "s, 向上取整"],
            ["D_{uv}",          [T("位置 "), M("u"), T(" 到 "), M("v"), T(" 的距离")], "m"],
            ["v_m",             [T("设备 "), M("m"), T(" 的移动速度")], "2 m/s"],
            ["\\tau_{uvm}",     [T("设备 "), M("m"), T(" 从 "), M("u"), T(" 到 "), M("v"), T(" 的转运时间")], [M("\\lceil D_{uv}/v_m \\rceil")]],
            ["o_g",             [T("班组 "), M("g"), T(" 的驻地位置")], "班组1/2坐标"],
            ["\\mathcal{B}",    "Big-M 常数", [M("6 \\times 10^5")]],
        ],
        col_widths=[4.5, 7, 4.5]
    )

    # -- 三、决策变量 --
    add_sym_table(doc, "三、决策变量",
        ["符号", "类型", "含义"],
        [
            ["x_{jrm}",     "0-1",      [T("工序 "), M("j"), T(" 对设备类型 "), M("r"), T(" 的需求由设备 "), M("m"), T(" 完成")]],
            ["y_{abm}",     "0-1",      [T("设备 "), M("m"), T(" 先执行任务需求 "), M("a"), T(" 后执行任务需求 "), M("b"), T("，其中 "), M("a,b"), T(" 为 "), M("(j,r)"), T(" 形式的设备需求")]],
            ["S_j",         [M("\\mathbb{R}_0^+")], [T("工序 "), M("j"), T(" 的开始时间")]],
            ["F_{jr}",      [M("\\mathbb{R}_0^+")], [T("工序 "), M("j"), T(" 在设备类型 "), M("r"), T(" 上的完成时间")]],
            ["C_j",         [M("\\mathbb{R}_0^+")], [T("工序 "), M("j"), T(" 的整体完成时间")]],
            ["C_{\\max}",   [M("\\mathbb{R}_0^+")], "总工期 (makespan)"],
            ["T_m",         [M("\\mathbb{R}_0^+")], [T("设备 "), M("m"), T(" 完成上一任务后可再次投入的时刻")]],
            ["loc_m",       "离散",                [T("设备 "), M("m"), T(" 当前所在位置")]],
            ["ready_{jrm}", [M("\\mathbb{R}_0^+")], [T("设备 "), M("m"), T(" 到达工序 "), M("j"), T(" 车间后最早可投入时刻")]],
        ],
        col_widths=[4, 3.5, 8.5]
    )

    # -- 四、派生量与关系 --
    add_sym_table(doc, "四、派生量与关系",
        ["符号/关系", "定义", "说明"],
        [
            [[M("F_{jr}"), T(" = "), M("S_j"), T(" + "), M("p_{jr}")],    "单设备完成时刻",         "设备完成自身工程量即可释放"],
            [[M("C_j"), T(" = "), M("\\max_{r \\in R_j}"), T(" "), M("F_{jr}")], "工序整体完成时刻",  "双设备工序取较晚者"],
            [[M("S_{j^+}"), T(" ≥ "), M("C_j")],           "前序约束",              "后继必须等前序整体完成"],
            [[M("C_{\\max}"), T(" ≥ "), M("C_j")],          "makespan定义",          [T("总工期不早于任一工序完成, "), M("\\forall j")]],
            [[M("∑"), T("_m "), M("x_{jrm}"), T(" = 1")],   "设备唯一指派",          "每道工序每类设备需求指派一台"],
        ],
        col_widths=[4.5, 6.5, 5]
    )

    # -- 五、下界 --
    add_sym_table(doc, "五、下界记号",
        ["符号", "含义", "计算方式"],
        [
            ["LB_C",                   "C车间串行下界",            "初始转运230s + C车间11道工序瓶颈时间之和 = 123,844s"],
            ["LB_D",                   "D车间串行下界",            "初始转运340s + D车间6道工序瓶颈时间之和 = 116,209s"],
            ["LB_{M4}^{\\mathrm{load}}", "M₄ 负荷下界",        [M("\\lceil 117{,}360 / 2 \\rceil = 58{,}680"), T("s")]],
            ["LB_{M5}^{\\mathrm{load}}", "M₅ 负荷下界",        [M("\\lceil 135{,}000 / 2 \\rceil = 67{,}500"), T("s")]],
            ["LB_{\\mathrm{joint}}",    "双机联合松弛下界",        "M₄+M₅ 联合松弛"],
            ["LB_3",                   "综合下界",                 [M("\\max\\{LB_C, LB_D, LB_{M4}^{\\mathrm{load}}, LB_{M5}^{\\mathrm{load}}, LB_{\\mathrm{joint}}\\}")]],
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

    # -- 一、集合新增 --
    add_sym_table(doc, "一、集合与索引（新增）",
        ["符号", "含义", "备注"],
        [
            ["\\mathcal{J}_{\\mathrm{dual}}",    "双设备协同工序集合", [M("|R_j| = 2")]],
            ["\\mathcal{R}_{\\mathrm{active}}",  "可能值得购买的设备类型子集", "由下界判据自动确定"],
            ["M_{g,r}^{\\mathrm{orig}}",         [T("班组 "), M("g"), T(" 原有设备类型 "), M("r"), T(" 实例集")], "Q3固定配置"],
            ["M_{g,r}^{\\mathrm{new}}",          "购置后扩展的设备实例集", [M("M^{\\mathrm{orig}} \\cup M^{\\mathrm{buy}}")]],
        ],
        col_widths=[4.5, 7, 4.5]
    )

    # -- 二、参数新增 --
    add_sym_table(doc, "二、参数（新增）",
        ["符号", "含义", "取值/单位"],
        [
            ["price_r",                   [T("设备类型 "), M("r"), T(" 的单价")],  "M₄=80,000, M₅=75,000 元"],
            ["B_{\\mathrm{bud}}",         "购置预算上限",                            "500,000 元"],
            ["m_{gr}^{\\mathrm{orig}}",   [T("班组 "), M("g"), T(" 原有类型 "), M("r"), T(" 台数")], [M("|M_{g,r}|")]],
            ["m_r^{\\mathrm{orig}}",      [T("类型 "), M("r"), T(" 原有总台数")],   [M("\\sum_g m_{gr}^{\\mathrm{orig}}")]],
            ["W_r",                       [T("类型 "), M("r"), T(" 的总作业量")],   [M("\\sum_j \\sum_{r' \\in R_j: r'=r} p_{jr'}")]],
            ["K_r",                       [T("类型 "), M("r"), T(" 的任务个数")],   "释放-尾链下界用"],
            ["p_j",                       [T("工序 "), M("j"), T(" 的瓶颈作业时间")], [M("\\max_{r \\in R_j} p_{jr}")]],
        ],
        col_widths=[4.5, 7, 4.5]
    )

    # -- 三、决策变量新增 --
    add_sym_table(doc, "三、决策变量（新增）",
        ["符号", "类型", "含义"],
        [
            ["z_{gr}",      [M("\\mathbb{N}_0")],  [T("班组 "), M("g"), T(" 新购设备类型 "), M("r"), T(" 的台数")]],
            ["z_r",         [M("\\mathbb{N}_0")],  [T("类型 "), M("r"), T(" 总购买台数"), M("z_r = \\sum_g z_{gr}")]],
            ["\\mathbf{z}", "向量",                [T("购置方案向量 "), M("(z_{gr})_{g\\in G,r\\in R}")]],
            ["\\mathbf{0}", "向量",                "零购置方案"],
            ["m_{gr}",      [M("\\mathbb{N}")],    [T("班组 "), M("g"), T(" 设备类型 "), M("r"), T(" 最终台数")]],
            ["Cost",        [M("\\mathbb{R}_0^+")], [M("\\sum_{g,r} price_r \\cdot z_{gr}"), T(" 总购置费用")]],
        ],
        col_widths=[3.5, 3.5, 9]
    )

    # -- 四、下界函数 --
    add_sym_table(doc, "四、下界函数与派生量",
        ["符号", "定义", "说明"],
        [
            ["LB_{\\mathrm{chain}}",          [M("\\max_w LB_w^{\\mathrm{chain}}")],       [T("车间链综合下界，与 "), M("\\mathbf{z}"), T(" 无关")]],
            ["LB_w^{\\mathrm{chain}}",        [M("\\min_g \\lceil D(g,w)/2 \\rceil + \\sum_{j \\in J_w} p_j")], [T("车间 "), M("w"), T(" 串行链下界")]],
            ["LB_r^{\\mathrm{load}}(z_r)",    [M("\\lceil W_r / (m_r^{\\mathrm{orig}} + z_r) \\rceil")], [T("负荷下界，随 "), M("z_r"), T(" 单调递减")]],
            ["LB_r^{\\mathrm{tail}}(z_r)",    "含释放时间+尾链的单/多机排序下界",          "比负荷下界更紧"],
            ["LB(\\mathbf{z})",               [M("\\max\\{LB_{\\mathrm{chain}}, LB_{\\mathrm{load}}, \\max_r LB_r^{\\mathrm{tail}}\\}")], "综合下界函数"],
            ["\\Delta LB(\\mathbf{0})",       [M("LB(\\mathbf{0}) - LB_{\\mathrm{chain}}")], "零购下界缺口; =0则购买无益"],
            ["z_r^{\\max}",                   [M("\\max(0, \\lceil W_r/LB_{\\mathrm{chain}} \\rceil - m_r^{\\mathrm{orig}})")], "有效购买上限（负荷饱和点）"],
            ["\\bar{z}_r",                    [M("\\min(z_r^{\\max}, \\lfloor B/price_r \\rfloor)")], "预算+负荷双重约束搜索上限"],
        ],
        col_widths=[4.5, 7, 4.5]
    )

    # -- 五、目标函数 --
    add_sym_table(doc, "五、目标函数记号",
        ["符号", "含义", "说明"],
        [
            ["\\operatorname{lex-min}",    "字典序最小化",          [T("先最小化 "), M("C_{\\max}"), T("，同工期下再最小化费用")]],
            ["\\min (C_{\\max}, Cost)",     "字典序目标简记",        [M("Cost = \\sum price_r \\cdot z_{gr}")]],
        ],
        col_widths=[5, 5, 6]
    )

    # -- 六、定理 --
    add_sym_table(doc, "六、定理与分析记号",
        ["符号", "含义", "所处定理"],
        [
            ["z_4^*, z_5^*",            "M₄, M₅ 最优总购买台数，其中 z_r=Σ_g z_gr",      "零购置最优结论"],
            ["C_{\\max}(\\mathbf z)",   "购置方案 z 下的最优工期", "Q4购置模型"],
            ["C_{\\max}(\\mathbf{z})",  [T("方案 "), M("\\mathbf{z}"), T(" 对应的内层调度最优 "), M("C_{\\max}")], "双层模型"],
            ["Idle_b",                  [T("瓶颈设备 "), M("b"), T(" 的真实空闲时间")], "RKGA适应度"],
            ["Travel_b",                [T("瓶颈设备 "), M("b"), T(" 的跨车间转运时间")], "RKGA适应度"],
        ],
        col_widths=[5, 6.5, 4.5]
    )

    path4 = os.path.join(OUT_DIR, "Q4_符号表.docx")
    doc.save(path4)
    print(f"Saved {path4}")


if __name__ == "__main__":
    build_q3()
    build_q4()
    print("Done.")
