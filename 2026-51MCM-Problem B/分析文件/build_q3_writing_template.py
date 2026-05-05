from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt


BASE_DIR = Path(__file__).resolve().parent
OUT_PATH = BASE_DIR / "问题三_论文写作模板.docx"


def set_run_font(run, size=11, bold=False, font="宋体"):
    run.font.size = Pt(size)
    run.bold = bold
    run.font.name = font
    run._element.rPr.rFonts.set(qn("w:eastAsia"), font)


def add_paragraph(doc, text="", size=11, bold=False, align=None):
    p = doc.add_paragraph()
    if align is not None:
        p.alignment = align
    if text:
        run = p.add_run(text)
        set_run_font(run, size=size, bold=bold)
    return p


def add_heading(doc, text, level=1):
    p = doc.add_heading(level=level)
    run = p.add_run(text)
    set_run_font(run, size=16 if level == 1 else 13, bold=True, font="黑体")
    return p


def add_equation(doc, text):
    """Add a Word equation object in linear form.

    The equation is stored as OMML, so it is selectable/copyable as a Word
    equation. Formula text is kept on one line to avoid the rendering issue that
    appeared in the Q4 draft.
    """
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    math = OxmlElement("m:oMath")
    r = OxmlElement("m:r")
    t = OxmlElement("m:t")
    t.text = text
    r.append(t)
    math.append(r)
    run = p.add_run()
    run._element.append(math)
    return p


def add_table(doc, headers, rows, widths=None):
    table = doc.add_table(rows=1, cols=len(headers), style="Table Grid")
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    hdr = table.rows[0].cells
    for i, h in enumerate(headers):
        hdr[i].vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
        p = hdr[i].paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = p.add_run(h)
        set_run_font(run, size=10, bold=True, font="宋体")
        shd = hdr[i]._element.get_or_add_tcPr().makeelement(qn("w:shd"), {qn("w:fill"): "D9EAF7", qn("w:val"): "clear"})
        hdr[i]._element.get_or_add_tcPr().append(shd)
    for row in rows:
        cells = table.add_row().cells
        for i, val in enumerate(row):
            cells[i].vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            p = cells[i].paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER if i > 0 else WD_ALIGN_PARAGRAPH.LEFT
            run = p.add_run(str(val))
            set_run_font(run, size=9.5)
    if widths:
        for row in table.rows:
            for i, width in enumerate(widths):
                row.cells[i].width = Cm(width)
    doc.add_paragraph()
    return table


def set_doc_style(doc):
    section = doc.sections[0]
    section.top_margin = Cm(2.4)
    section.bottom_margin = Cm(2.2)
    section.left_margin = Cm(2.6)
    section.right_margin = Cm(2.4)
    style = doc.styles["Normal"]
    style.font.name = "宋体"
    style._element.rPr.rFonts.set(qn("w:eastAsia"), "宋体")
    style.font.size = Pt(11)
    pf = style.paragraph_format
    pf.line_spacing = 1.25
    pf.space_after = Pt(3)


def build():
    doc = Document()
    set_doc_style(doc)

    title = doc.add_paragraph()
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = title.add_run("问题三论文写作模板：双班组协同调度")
    set_run_font(run, size=18, bold=True, font="黑体")
    add_paragraph(doc, "说明：本文档按论文正文口径组织，公式均放入 Word 公式对象中，可直接选中复制。写作时只需把编号与前后文统一即可。", size=10)

    add_heading(doc, "3.1 问题分析与建模思路", 1)
    add_paragraph(doc, "问题三要求同时调用班组1和班组2的设备完成五个车间的全部整修任务。与问题二相比，工序集合、工程量、设备效率和转运速度保持不变，变化主要体现在设备实例数量增加、设备初始位置不同，以及双设备协同工序允许跨班组组合。")
    add_paragraph(doc, "因此，本问不能简单理解为“把车间分给最近班组”，而应以每个“工序-设备类型需求”为基本决策对象。对任意工序 j 及其设备类型需求 r，设备可从班组1和班组2的同类设备池中选择；若工序需要两类设备协同，则两类设备可以来自不同班组，但必须在同一开始时刻同步投入。")
    add_equation(doc, "问题三 = 双班组资源受限项目调度 + 柔性作业车间调度 + 转运时间约束")
    add_paragraph(doc, "相对于问题二，问题三新增的约束集中在以下几个方面。")
    add_table(
        doc,
        ["比较维度", "问题二", "问题三新增变化"],
        [
            ["设备集合", "仅班组1设备", "班组1、2全部同类设备共同参与选择"],
            ["初始位置", "所有设备从班组1驻地出发", "设备从所属班组驻地出发"],
            ["协同工序", "协同设备均来自班组1", "协同设备可跨班组，但必须同步开工"],
            ["瓶颈设备", "M4、M5各1台", "M4、M5各2台，需要分配瓶颈任务"],
            ["设备路径", "单班组路径追踪", "每台设备独立维护当前位置和跨车间转运"],
        ],
        widths=[3.4, 5.2, 7.2],
    )

    add_heading(doc, "3.2 符号与决策变量", 1)
    add_paragraph(doc, "设车间集合为 W={A,B,C,D,E}，班组集合为 G={1,2}，展开后的工序集合为 𝒥，设备类型集合为 R={M1,M2,M3,M4,M5}。记 J_w 为车间 w 内的工序链，R_j 为工序 j 所需设备类型集合，M_{g,r} 为班组 g 中设备类型 r 的设备实例集合。两个班组同类设备的候选池记为：")
    add_equation(doc, "M_{·,r}=M_{1,r}∪M_{2,r}.")
    add_paragraph(doc, "设备指派变量定义为：")
    add_equation(doc, "x_{jrm}∈{0,1},  ∀j∈𝒥, r∈R_j, m∈M_{·,r}.")
    add_paragraph(doc, "当 x_{jrm}=1 时，表示工序 j 对设备类型 r 的需求由具体设备 m 完成。工序开始时刻、设备需求完成时刻和工序整体完成时刻分别记为 S_j、F_{jr} 和 C_j，其中")
    add_equation(doc, "F_{jr}=S_j+p_{jr},  C_j=max_{r∈R_j} F_{jr}.")
    add_paragraph(doc, "这里 F_{jr} 是设备完成自身需求并可释放的时刻，而 C_j 是工序整体完成时刻。该区分对 D4、B4 等双设备协同工序尤为重要。")
    add_paragraph(doc, "同一设备上的任务排序变量记为 y_{abm}，其中 a=(i,r)、b=(j,r) 为设备需求复合下标。若 y_{abm}=1，则表示设备 m 先执行需求 a，再执行需求 b。")

    add_heading(doc, "3.3 双班组协同调度数学模型", 1)
    add_paragraph(doc, "模型目标为最小化全部车间整修完成时间：")
    add_equation(doc, "min C_max.")
    add_paragraph(doc, "每个工序的每类设备需求必须且只能由一台同类设备承担：")
    add_equation(doc, "∑_{m∈M_{·,r}} x_{jrm}=1,  ∀j∈𝒥, r∈R_j.")
    add_paragraph(doc, "工序完成时间由各设备需求完成时间共同决定：")
    add_equation(doc, "F_{jr}=S_j+p_{jr},  C_j≥F_{jr},  ∀j∈𝒥, r∈R_j.")
    add_paragraph(doc, "同一车间内工序必须按附件给定顺序执行。若 j^+ 是工序 j 在同一车间内的后继，则：")
    add_equation(doc, "S_{j^+}≥C_j.")
    add_paragraph(doc, "问题三相对问题二最重要的新增约束是初始转运约束。若设备 m 属于班组 g，则其首次服务工序 j 前需从班组驻地 o_g 出发：")
    add_equation(doc, "S_j≥τ_{o_g,w(j),m}-𝓑(1-x_{jrm}),  ∀m∈M_{g,r}.")
    add_paragraph(doc, "同一台设备连续服务不同车间时，后一任务的开始时间必须晚于前一任务完成时刻与跨车间转运时间之和。若设备 m 先执行 a=(i,r)，再执行 b=(j,r)，则：")
    add_equation(doc, "S_j≥F_{ir}+τ_{w(i),w(j),m}-𝓑(1-y_{abm}).")
    add_paragraph(doc, "排序变量与设备指派变量之间满足线性耦合：")
    add_equation(doc, "y_{abm}+y_{bam}≤x_{irm},  y_{abm}+y_{bam}≤x_{jrm},  y_{abm}+y_{bam}≥x_{irm}+x_{jrm}-1.")
    add_paragraph(doc, "对需要两类设备协同的工序，两台设备可以来自不同班组，但必须等待双方均到达目标车间后同步开工。因此，在最早开工调度中有：")
    add_equation(doc, "S_j=max{C_{pred(j)}, ready_{jr1m1}, ready_{jr2m2}}.")
    add_paragraph(doc, "最后，总完成时间满足：")
    add_equation(doc, "C_max≥C_j,  ∀j∈𝒥.")

    add_heading(doc, "3.4 求解策略：瓶颈分配 + RKGA + SGS", 1)
    add_paragraph(doc, "完整混合整数规划能够准确描述问题三，但直接精确求解的变量规模较大。本文采用“瓶颈班组分配候选生成 + 随机键遗传算法生成参考序列 + 调度生成器 SGS 解码”的求解路线。")
    add_paragraph(doc, "首先，对 M4 自动传感多功能机和 M5 高速抛光机的任务进行班组分配候选生成。M4 有 8 个任务、M5 有 7 个任务，理论组合数为：")
    add_equation(doc, "2^8×2^7=32768.")
    add_paragraph(doc, "为避免退化为单班组模式，候选生成时加入负载均衡、长任务均衡和就近偏好等剪枝规则。剪枝只用于减少候选数量，最终优劣仍由 SGS 解码后的 C_max 和可行性检查决定。")
    add_paragraph(doc, "其次，采用随机键遗传算法自动生成工序参考序列。对 27 道展开工序，构造染色体：")
    add_equation(doc, "k=(k_1,k_2,…,k_27),  k_j∈[0,1].")
    add_paragraph(doc, "按随机键从小到大排序，并规范化为满足车间内前序约束的拓扑序，作为 SGS 的参考序列。SGS 在每一步只从当前可开工集合 Ω 中选择工序，因此不会破坏工序优先关系。")
    add_paragraph(doc, "候选调度采用字典序评分：")
    add_equation(doc, "Score=(C_max, Idle_bottleneck, Travel_bottleneck).")
    add_paragraph(doc, "即首先比较总完成时间，若完成时间相同，再比较瓶颈设备真实空闲时间和瓶颈设备转运时间。问题三 RKGA 参数设置如下。")
    add_table(
        doc,
        ["参数", "取值", "说明"],
        [
            ["种群规模", "60", "每代个体数"],
            ["迭代代数", "80", "达到下界则提前停止"],
            ["精英比例", "20%", "每代最优个体直接保留"],
            ["随机新个体比例", "10%", "维持种群多样性"],
            ["精英继承概率", "0.70", "子代更偏向优秀父本"],
            ["变异概率", "0.03", "每个随机键独立扰动"],
            ["变异强度", "0.05", "高斯扰动标准差"],
            ["随机种子", "20260502", "保证结果可复现"],
            ["早停目标", "123844s", "达到 C 车间下界即停止"],
        ],
        widths=[4.3, 3.4, 8.0],
    )
    add_paragraph(doc, "问题三没有沿用问题二的较大 RKGA 参数，是因为两问瓶颈结构不同。问题二的主瓶颈是单台 M5 的精细排序，搜索难度较高；问题三增加第二班组后，M4、M5 的资源竞争显著缓解，主导瓶颈转为 C 车间串行链。一旦可行调度达到该下界，继续扩大种群或迭代次数不能进一步缩短工期。")

    add_heading(doc, "3.5 下界分析与最优性判定", 1)
    add_paragraph(doc, "C 车间展开后共有 11 道工序，且必须按固定顺序串行完成。其最短物理时间为：")
    add_equation(doc, "LB_C=230+10368+7406+3×6480+3×14400+3×14400=123844 s=34:24:04.")
    add_paragraph(doc, "其中 230s 为班组1到 C 车间的最短初始转运时间。D 车间链下界为：")
    add_equation(doc, "LB_D=340+8640+14400+4629+45000+18000+25200=116209 s.")
    add_paragraph(doc, "双班组下，M4 和 M5 各有两台，其负荷下界分别为：")
    add_equation(doc, "LB_{M4}^{load}=ceil(117360/2)=58680 s,  LB_{M5}^{load}=ceil(135000/2)=67500 s.")
    add_paragraph(doc, "因此，问题三的综合显式下界可写为：")
    add_equation(doc, "LB_3=max{LB_C, LB_D, LB_{M4}^{load}, LB_{M5}^{load}, LB_{joint}}=123844 s.")
    add_paragraph(doc, "由 RKGA+SGS 得到的最优可行调度满足：")
    add_equation(doc, "C_max=123844 s=LB_3.")
    add_paragraph(doc, "因此，在当前模型下问题三的最优性间隙为：")
    add_equation(doc, "gap=(C_max-LB_3)/LB_3=0.00%.")

    add_heading(doc, "3.6 结果与可行性验证", 1)
    add_paragraph(doc, "计算结果显示，问题三最优调度总完成时间为 123844s，即 34:24:04，相比问题二最优结果 163764s 缩短 39920s。该结果与 C 车间串行下界完全一致，说明双班组协同调度已经消除了 M4、M5 的主要资源等待，使 C 车间工艺链成为最终主导瓶颈。")
    add_table(
        doc,
        ["设备", "作业时间(s)", "转运时间(s)", "说明"],
        [
            ["自动传感多功能机1-1", "56160", "2345", "M4瓶颈设备"],
            ["自动传感多功能机2-1", "61200", "1360", "M4瓶颈设备"],
            ["高速抛光机1-1", "70200", "355", "M5瓶颈设备"],
            ["高速抛光机2-1", "64800", "2460", "M5瓶颈设备"],
        ],
        widths=[5.0, 3.2, 3.2, 4.2],
    )
    add_paragraph(doc, "从瓶颈负载可以看出，两台 M4 的作业时间分别为 56160s 和 61200s，两台 M5 的作业时间分别为 70200s 和 64800s，负载较为均衡。最终调度表通过了车间内前序、设备独占、跨车间转运、协同同步和初始转运五类可行性检查。")

    add_heading(doc, "3.7 可直接使用的论文表述", 1)
    add_paragraph(doc, "对问题三，本文在问题二单班组模型基础上扩展设备实例集合，将每个设备需求的候选设备池由 M_{1,r} 扩展为 M_{1,r}∪M_{2,r}，并引入设备所属班组决定的初始转运约束。对于双设备协同工序，允许两类设备来自不同班组，但二者必须在同一开始时刻同步投入。由此建立双班组协同调度模型。")
    add_paragraph(doc, "求解时，先对 M4、M5 两类瓶颈设备的班组分配方案进行候选生成和剪枝，再采用随机键遗传算法自动生成工序参考序列，并由 SGS 调度生成器完成设备指派、转运计算和同步开工处理。随机键遗传算法不直接改变数学约束，只用于搜索更优的工序选择顺序。")
    add_paragraph(doc, "结果表明，问题三得到的最优调度总完成时间为 123844s，与 C 车间串行链下界一致，最优性间隙为 0.00%。这说明在双班组协同条件下，M4、M5 的资源竞争已不再构成主导瓶颈，系统总工期由 C 车间固定工序链决定。")

    doc.save(OUT_PATH)
    print(OUT_PATH)


if __name__ == "__main__":
    build()
