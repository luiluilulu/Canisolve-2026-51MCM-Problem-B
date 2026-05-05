"""
Export the terminology table (00_术语符号表) as DOCX with proper Word OMML equations.
Reuses the OMML builder from build_symbol_docx_v3.
"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from docx import Document
from docx.shared import Pt, Cm
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml.ns import qn
from lxml import etree
import re

# ---- Import OMML builder from v3 ----
from build_symbol_docx_v3 import (
    _mr, _msub, _msup, _msubsup, _macc,
    build_math, E, eq, T, M,
    parse_simple, _build_text_elements,
    set_cell_eq, set_cell_txt, set_cell_mix,
    add_sym_table,
)
# Need MARK from parse_simple context - but we use E()/eq() wrappers so it's fine

OUT_DIR = os.path.dirname(os.path.abspath(__file__))

def build_terminology_docx():
    doc = Document()
    section = doc.sections[0]
    section.page_width = Cm(21)
    section.page_height = Cm(29.7)
    section.left_margin = Cm(2)
    section.right_margin = Cm(2)
    section.top_margin = Cm(2)
    section.bottom_margin = Cm(2)

    title = doc.add_heading('B题术语符号表', level=1)
    for run in title.runs:
        run.font.name = "Times New Roman"

    doc.add_paragraph(
        "全文统一记号。问题1到问题4只改变可用班组、设备集合和是否引入购置变量，"
        "基本调度约束保持一致。"
    )

    # ================================================================
    # 一、集合与索引
    # ================================================================
    add_sym_table(doc, "一、集合与索引",
        ["符号", "含义"],
        [
            [r"W = \{A,B,C,D,E\}",                     "车间集合"],
            [r"G",                                     [T("班组集合，Q1/Q2: "), M("G=\\{1\\}"), T("，Q3/Q4: "), M("G=\\{1,2\\}")]],
            [r"R = \{M_1,\dots,M_5\}",                 "设备类型集合：自动化输送臂、工业清洗机、精密灌装机、自动传感多功能机、高速抛光机"],
            [r"J_w",                                   [T("车间 "), M("w"), T(" 的工序序列")]],
            [[M("\\mathcal{J}"), T(" = "), M("\\bigcup_{w \\in W}"), T(" "), M("J_w")], "全部展开工序集合；Q2及以后将 C3-C5 展开为 3 轮"],
            [r"j",                                     "工序索引"],
            [r"r",                                     "设备类型索引"],
            [r"R_j \subseteq R",                       [T("工序 "), M("j"), T(" 所需设备类型集合")]],
            [r"M_{g,r}",                               [T("班组 "), M("g"), T(" 中设备类型 "), M("r"), T(" 的具体设备实例集合")]],
            [r"m",                                     [T("具体设备实例索引，满足 "), M("m \\in M_{g,r}")]],
            [r"M_{\cdot,r} = M_{1,r} \cup M_{2,r}",    [T("Q3/Q4中设备类型 "), M("r"), T(" 在两个班组的全部实例（跨班组候选池）")]],
            [r"\Omega",                                "可开工工序集合，前序工序已全部完成的工序候选集（SGS解码器核心状态）"],
            [r"w(j)",                                  [T("工序 "), M("j"), T(" 所属车间，"), M("w(j) \\in \\{A,B,C,D,E\\}")]],
            [r"\mathrm{pred}(j)",                      [T("工序 "), M("j"), T(" 在同一车间内的直接前序工序")]],
            [r"j^+",                                   [T("工序 "), M("j"), T(" 在同一车间内的直接后继工序，"), M("j^+ = \\mathrm{succ}(j)")]],
            [r"o_g",                                   [T("班组 "), M("g"), T(" 的驻地位置坐标")]],
            [r"\mathcal{J}_{\mathrm{dual}} \subseteq \mathcal{J}", [T("双设备协同工序集合，满足 "), M("|R_j| = 2")]],
            [r"\mathcal{R}_{\mathrm{active}}",         "可能值得购买的设备类型子集（Q4下界判据自动确定）"],
        ],
        col_widths=[5, 11]
    )

    # ================================================================
    # 二、参数
    # ================================================================
    add_sym_table(doc, "二、参数",
        ["符号", "含义", "单位"],
        [
            [r"V_j",                                    [T("工序 "), M("j"), T(" 的工程量")], "m³"],
            [r"\eta_{jr}",                              [T("设备类型 "), M("r"), T(" 完成工序 "), M("j"), T(" 时的作业效率")], "m³/h"],
            [[M("p_{jr}"), T(" = ⌈3600"), M("V_j"), T(" / "), M("\\eta_{jr}"), T("⌉")], [T("工序 "), M("j"), T(" 中设备类型 "), M("r"), T(" 的持续工作时间")], "s"],
            [[M("p_j"), T(" = "), M("\\max_{r \\in R_j}"), T(" "), M("p_{jr}")], [T("工序 "), M("j"), T(" 的瓶颈作业时间（取所需设备类型中耗时最长者）")], "s"],
            [r"D_{uv}",                                 [T("地点 "), M("u"), T(" 到地点 "), M("v"), T(" 的距离，可为班组驻地 "), M("o_g"), T(" 或车间")], "m"],
            [r"v_m",                                    [T("设备实例 "), M("m"), T(" 的移动速度，所有设备均为 2m/s")], "m/s"],
            [[M("\\tau_{uvm}"), T(" = ⌈ "), M("D_{uv}"), T(" / "), M("v_m"), T(" ⌉")], [T("设备 "), M("m"), T(" 从地点 "), M("u"), T(" 转运到地点 "), M("v"), T(" 的时间；同车间内转运时间为 0")], "s"],
            [[M("\\tau_{uv}"), T(" = ⌈ "), M("D_{uv}"), T(" / 2 ⌉")], [T("简化转运时间（所有设备同速 2m/s 时 "), M("\\tau_{uv} = \\tau_{uvm}"), T("）")], "s"],
            [r"\mathcal{B}",                            "Big-M 常数，用于线性化设备先后关系", "s"],
            [r"price_r",                                [T("购置一台设备类型 "), M("r"), T(" 的费用")], "元"],
            [r"\alpha,\beta,\delta,\rho,\gamma,\kappa", "SGS 优先级函数六项权重系数：链长、瓶颈、高速抛光、工序时长、最早就绪、最早完成", "—"],
            [r"\tilde{L}_j",                            [T("工序 "), M("j"), T(" 所在车间剩余链长度（归一化）")], "—"],
            [r"B_j",                                    [T("工序 "), M("j"), T(" 是否使用瓶颈设备 "), M("M_4"), T(" 或 "), M("M_5"), T("（0-1）")], "—"],
            [r"H_j",                                    [T("工序 "), M("j"), T(" 是否使用高速抛光机 "), M("M_5"), T("（0-1）")], "—"],
            [r"\tilde{P}_j",                            [T("工序 "), M("j"), T(" 自身持续时间强度（归一化）")], "—"],
            [r"\tilde{E}_j",                            [T("按当前设备状态估计的工序 "), M("j"), T(" 最早可开工时间（归一化）")], "—"],
            [r"\tilde{Q}_j",                            [T("按当前设备状态估计的工序 "), M("j"), T(" 最早完工时间（归一化）")], "—"],
            [r"L_j",                                    [T("工序 "), M("j"), T(" 到所在车间结束的剩余链长度（未归一化）")], "—"],
            [r"P_j",                                    [T("工序 "), M("j"), T(" 自身持续时间强度（未归一化）")], "—"],
            [r"E_j",                                    [T("按当前设备状态估计的工序 "), M("j"), T(" 最早可开工时间（未归一化）")], "—"],
            [r"Q_j",                                    [T("按当前设备状态估计的工序 "), M("j"), T(" 最早完工时间（未归一化）")], "—"],
            [r"horizon\_scale",                         "SGS 优先级函数全局时间归一化尺度", "s"],
            [r"chain\_start[j]",                        [T("忽略设备竞争时工序 "), M("j"), T(" 的最早释放时刻（车间链累加）")], "s"],
            [r"tail\_after\_completion[j]",             [T("工序 "), M("j"), T(" 完成后所在车间剩余的工序链时长")], "s"],
            [r"h_j",                                    [T("瓶颈设备任务 "), M("j"), T(" 的最早释放时间（忽略同类设备竞争）")], "s"],
            [r"q_{jr}",                                 [T("瓶颈设备类型 "), M("r"), T(" 完成任务 "), M("j"), T(" 后，所在车间剩余工序尾链时长")], "s"],
        ],
        col_widths=[5, 8.5, 2.5]
    )

    # ================================================================
    # 三、下界记号
    # ================================================================
    add_sym_table(doc, "三、下界记号",
        ["符号", "数值", "含义"],
        [
            [r"LB_{M5-route}",              "136,450s", [T("M₅ 纯资源负荷 + 最短必要转运下界（最松）")]],
            [r"LB_{comb}",                  "146,084s", [T("手工组合理论下界：M₄/M₅ 各自独立枚举单机排序的 max")]],
            [r"LB_{2m}",                    "163,534s", [T("M₄+M₅ 双机联合下界（放松 M₁~M₃ 为无限台，CP-SAT 电路排序证明）")]],
            [r"LB_{M5}^{tail}",             "146,084s", [T("M₅ 单瓶颈释放-尾链下界（Q2手工推导）")]],
            [r"LB_{M4}^{tail}",             "141,027s", [T("M₄ 单瓶颈释放-尾链下界（Q2手工推导）")]],
            [r"LB_{M4}^{\mathrm{load}}",    "58,680s",  [T("M₄ 平均负荷下界 "), M("\\lceil 117{,}360/2 \\rceil")]],
            [r"LB_{M5}^{\mathrm{load}}",    "67,500s",  [T("M₅ 平均负荷下界 "), M("\\lceil 135{,}000/2 \\rceil")]],
            [r"LB_C",                       "123,844s", [T("C 车间 11 道工序的物理串行链下界（含最短初始转运 230s）")]],
            [r"LB_D",                       "116,209s", [T("D 车间 6 道工序的物理串行链下界")]],
            [r"LB_{\mathrm{joint}}",        "—",        [T("M₄+M₅ 联合松弛下界")]],
            [r"LB_3",                       "123,844s", [T("问题三综合下界"), M("\\max\\{LB_C, LB_D, LB_{M4}^{\\mathrm{load}}, LB_{M5}^{\\mathrm{load}}, LB_{\\mathrm{joint}}\\}")]],
            [r"LB(\mathbf{z})",             "—",        [T("Q4泛用模型：购置方案 "), M("\\mathbf{z}"), T(" 的综合下界函数")]],
            [r"LB_r^{\mathrm{load}}(z_r)",  "—",        [T("类型 "), M("r"), T(" 在购买 "), M("z_r"), T(" 台后的负荷下界")]],
            [r"LB_r^{\mathrm{tail}}(z_r)",  "—",        [T("类型 "), M("r"), T(" 在购买 "), M("z_r"), T(" 台后的释放-尾链下界")]],
            [r"LB_{\mathrm{chain}}",        "—",        [T("Q4泛用模型：车间链综合下界"), M("\\max_w LB_w^{\\mathrm{chain}}")]],
            [r"LB_{CP}",                    "—",        [T("CP-SAT 求解器返回的下界值")]],
        ],
        col_widths=[5, 3, 8]
    )

    # ================================================================
    # 四、决策变量
    # ================================================================
    add_sym_table(doc, "四、决策变量",
        ["符号", "类型", "含义"],
        [
            [r"x_{jrm}",    [T("0-1")],     [T("工序 "), M("j"), T(" 对设备类型 "), M("r"), T(" 的需求是否由设备实例 "), M("m"), T(" 承担")]],
            [r"S_j",        [T("连续")],     [T("工序 "), M("j"), T(" 的开始时刻")]],
            [[M("F_{jr}"), T(" = "), M("S_j"), T(" + "), M("p_{jr}")], [T("连续")], [T("工序 "), M("j"), T(" 中设备类型 "), M("r"), T(" 需求完成时刻 = 设备可释放时刻")]],
            [[M("C_j"), T(" = "), M("\\max_{r \\in R_j}"), T(" "), M("F_{jr}")], [T("连续")], [T("工序 "), M("j"), T(" 的完成时刻；双设备工序由较慢设备决定")]],
            [r"y_{abm}",    [T("0-1")],     [T("同一设备实例 "), M("m"), T(" 上，任务需求 "), M("a"), T(" 是否先于 "), M("b"), T(" 执行，"), M("a,b"), T(" 为 "), M("(j,r)"), T(" 形式")]],
            [r"C_{\max}",   [T("连续")],     [T("全部任务的最大完工时间 (makespan)")]],
            [r"z_{gr}",     [T("非负整数")], [T("Q4：班组 "), M("g"), T(" 购置设备类型 "), M("r"), T(" 的数量")]],
            [[M("z_r"), T(" = "), M("\\sum_g"), T(" "), M("z_{gr}")], [T("非负整数")], [T("设备类型 "), M("r"), T(" 的总购买台数")]],
            [r"\mathbf{z}", [T("向量")],    [T("购置方案向量 "), M("(z_{gr})_{g \\in G, r \\in R}")]],
            [r"\mathbf{0}", [T("向量")],    [T("零购置方案 "), M("(0,\\dots,0)")]],
            [r"M_{g,r}^{\mathrm{orig}}", [T("集合")], [T("班组 "), M("g"), T(" 原有设备类型 "), M("r"), T(" 实例集")]],
            [r"M_{g,r}^{\mathrm{new}}", [T("集合")], [T("购置后扩展的设备池 "), M("M^{\\mathrm{orig}} \\cup M^{\\mathrm{buy}}(z_{gr})")]],
            [[M("Cost"), T(" = "), M("\\sum_{g,r}"), T(" "), M("price_r"), T(" · "), M("z_{gr}")], [T("连续")], [T("总购置费用")]],
            [r"\mathbf{k} = (k_1,\dots,k_n)", [T("连续向量")], [T("RKGA染色体，"), M("k_i \\in [0,1]"), T("；按值排序得工序参考序列")]],
            [r"\Pi = (j_1,\dots,j_n)", [T("序列")], [T("RKGA 经排序生成的工序参考序列，SGS 解码器据此在可开工集合中选择工序")]],
            [r"T_m",        [T("连续")],     [T("SGS 状态：设备 "), M("m"), T(" 完成上一任务后可再次投入的时刻")]],
            [r"loc_m",      [T("离散")],     [T("SGS 状态：设备 "), M("m"), T(" 当前所在位置（班组驻地或某车间）")]],
            [r"ready_{jrm}", [T("连续")],    [T("设备 "), M("m"), T(" 转运到工序 "), M("j"), T(" 所在车间后最早可投入的时刻")]],
        ],
        col_widths=[4.5, 2.5, 9]
    )

    # ================================================================
    # 五、瓶颈评价指标（RKGA 适应度与调度质量评估）
    # ================================================================
    add_sym_table(doc, "五、瓶颈评价指标（RKGA 适应度与调度质量评估）",
        ["符号", "含义"],
        [
            [r"Idle_b",                     [T("瓶颈设备 "), M("b \\in \\{M_4,M_5\\}"), T(" 在其任务序列中的真实空闲时间之和")]],
            [r"Travel_b",                   [T("瓶颈设备 "), M("b"), T(" 在其任务序列中的总跨车间转运时间")]],
            [r"Fitness = (C_{\max}, Idle, Travel)", [T("字典序适应度：先比总工期，再比瓶颈空闲，最后比瓶颈转运")]],
            [r"\pi_r",                      [T("瓶颈设备类型 "), M("r"), T(" 的任务执行序列（permutation）")]],
            [r"\pi_b",                      [T("瓶颈设备 "), M("b \\in \\{M_4,M_5\\}"), T(" 的任务执行序列")]],
            [r"Priority(j)",                [T("SGS 优先级函数："), M("\\alpha L_j + \\beta B_j + \\delta H_j + \\rho P_j - \\gamma E_j - \\kappa Q_j")]],
        ],
        col_widths=[5.5, 10.5]
    )

    path = os.path.join(OUT_DIR, "00_术语符号表.docx")
    doc.save(path)
    print(f"Saved {path}")


if __name__ == "__main__":
    build_terminology_docx()
    print("Done.")
