# ProblemB 审查报告

> 审查时间：2026-05-02 | 运行状态：通过（exit code 0）

---

## 一、运行结果

| 问题 | 方法 | $C_{\max}$ | 下界 | Gap | 状态 |
|---|---|---|---|---|---|
| Q1（不计初始转运） | ILP 精确解 | 41,400s (11:30:00) | — | — | ✓ |
| Q1（计入初始转运） | ILP 精确解 | 41,600s (11:33:20) | — | — | ✓ |
| Q2 自动候选 | RKGA + SA | 166,404s (46:13:24) | 146,084s | 13.91% | ✓ 可行 |
| Q2 手工参考序列 | 瓶颈理论反推 | **163,764s** (45:29:24) | 146,084s | 12.10% | ✓ CP-SAT OPTIMAL |
| Q3 | 双班组 SGS + RKGA | **123,844s** (34:24:04) | 123,844s | **0.00%** | ✓ 达到下界 |

---

## 二、与 ProblemB(1) 的对比

ProblemB 是 ProblemB(1) 的**后续优化版**，主要差异：

| 维度 | ProblemB(1) | ProblemB | 评价 |
|---|---|---|---|
| Q3 剪枝 fallback | **无** | **有**（L411-418） | ProblemB 显著更优 |
| Q3 剪枝失败时 | RuntimeError 崩溃 | 自动回退到全量候选 | 鲁棒性提升 |
| Q2 自动 GA 结果 | 166,404s | 166,404s | 一致 |
| Q2 手工参考序列 | 163,764s | 163,764s | 一致 |
| Q3 结果 | 123,844s | 123,844s | 一致 |
| 主输出为自动结果 | 是 | 是 | 均未修复 |
| q4_bi_level.py | 空 | 空 | 均待实现 |

### Q3 fallback 机制（ProblemB 的关键改进）

```python
# q3_scheduler.py L411-418 | ProblemB 新增
if not candidates and tasks:
    # 剪枝过严导致无候选 → 回退到不剪枝的全量枚举
    for crews in product((1, 2), repeat=len(tasks)):
        score = _assignment_score(tasks, crews, data)
        candidates.append(...)
```

当使用中文版 Excel 导致瓶颈任务识别为 0，或剪枝规则过严导致所有候选被过滤时，不再直接崩溃，而是自动回退到全量枚举。这解决了 ProblemB(1) 审查报告中的高优先级问题 #3。

---

## 三、正确性验证

### 3.1 Q1 正确

两组结果（不计/计入初始转运）与手算一致：
- 不计初始转运：41,400s
- 计入初始转运：41,600s（班组1→A车间 200s + 转运）

### 3.2 Q2 正确（手工序列为全局最优）

手工参考序列 163,764s 经 CP-SAT 验证返回 OPTIMAL（best objective = best bound = 163,764s）。

GA + SA 自动搜索找到 166,404s（+2,640s, +1.61%），说明通用启发式搜索在此问题上尚未超越基于瓶颈理论的手工反推。

### 3.3 Q3 正确（达到下界）

123,844s = C 车间串行下界，gap 0%。瓶颈负载均衡：

| 设备 | 班组1 | 班组2 |
|---|---|---|
| M₅ 高速抛光机 | 70,200s | 64,800s |
| M₄ 自动传感多功能机 | 56,160s | 61,200s |

---

## 四、发现的问题

### 🔴 问题1：主输出文件内容有误导性

`main.py:71-72` 将自动 GA 结果（166,404s）写入主输出文件，而非最佳结果（163,764s）：

```python
# 当前代码
write_q2_schedule_csv(q2_optimized, ...)  # 166,404s → q2_schedule.csv
write_q2_summary(q2_optimized, ...)       # 166,404s → q2_summary.txt

# 手工最优 163,764s 仅出现在
write_q2_schedule_csv(q2_control, ...)    # 163,764s → q2_schedule_certified.csv
```

读者查看 `q2_summary.txt` 会误以为 Q2 最优结果为 166,404s。手工最优 163,764s（CP-SAT OPTIMAL）仅在 `_certified` 文件中。

**建议修复**：

```python
# 取自动候选与手工对照中的最优者作为主输出
best_q2 = min([q2_optimized, q2_control], key=lambda r: r.makespan_seconds)
write_q2_schedule_csv(best_q2, results_dir / "q2_schedule.csv")
write_q2_summary(best_q2, results_dir / "q2_summary.txt")
```

### 🟡 问题2：Q2 自动 GA 劣于手工参考序列

RKGA（60×80=4,800 次评估）+ SA 全部收敛到 166,404s 平台，未能发现手工序列的 163,764s。

**根因**：手工序列的核心洞察——"D5 的 18,000s 强制窗口为 M₅ 提供免费时间，C4₂/A2 应排在 D5 之后而非之前"——RKGA 在有限搜索预算下无法自动发现。GA 与 SA 均陷入 166,404s 的局部最优盆地。

**建议**：在论文中将此作为"通用搜索 vs 领域知识"的诚实对比——自动方法做到 166,404s（展示通用性），手工结构做到 163,764s（展示结构理解），CP-SAT 给出最优性证明。

### 🟡 问题3：Excel 文件版本依赖（与 ProblemB(1) 相同）

代码要求英文版 `B-attachment.xlsx`（设备名称为 "High-speed Polishing Machine" 等），使用中文版 `B-附件.xlsx` 导致 Q3 瓶颈任务识别为 0。ProblemB 虽有 fallback 机制，但走 fallback 路径时 2^15=32,768 个候选全部进入评分，运行时间大幅增加。

**建议**：在 `data_loader.py` 中增加设备名称中英文映射，或在 `_bottleneck_tasks()` 中 Detection 瓶颈任务数为 0 时打印警告。

### 🟡 问题4：RKGA 变异与文档描述不一致

文档描述为"随机移民替代传统变异"，但代码同时使用了：
- 随机移民（10%/代）
- 高斯逐位变异（mutation_probability=0.03, sigma=0.05）

双变异机制可能导致精英键值被意外扰动。建议在文档中如实描述，或将高斯变异概率降至 0.01 以下。

### 🔵 问题5：Q4 模块空实现

`q4_bi_level.py` 仅 1 行。考虑到 Q4 的理论分析（三个定理已证明最优方案为不购买），代码实现优先级较低但仍建议补齐，至少输出 Q3 调度作为 Q4 的结果。

---

## 五、代码质量

| 维度 | 评分 | 说明 |
|---|---|---|
| 架构设计 | ★★★★☆ | data/models/solvers/utils 四层清晰，RKGA/SA 独立模块，`sequence_tools` 良好复用 |
| 可运行性 | ★★★★☆ | Excel 文件用对即正常运行（Q1/Q2/Q3 全通过） |
| 正确性 | ★★★★★ | 三问结果均与预期一致，Q2 CP-SAT OPTIMAL，Q3 达到下界 |
| 鲁棒性 | ★★★★☆ | Q3 有 fallback 机制，较 ProblemB(1) 显著改进 |
| 代码风格 | ★★★★☆ | 类型注解、frozen dataclass、函数式风格 |
| 文档一致性 | ★★★☆☆ | RKGA 变异细节与代码有出入 |

---

## 六、修改建议

### 高优先级

| # | 问题 | 文件 | 修改 |
|---|---|---|---|
| 1 | 主输出应为最优结果 | `main.py:71-72` | `best_q2 = min(q2_optimized, q2_control, key=...)` 作为主输出 |

### 中优先级

| # | 问题 | 文件 | 修改 |
|---|---|---|---|
| 2 | 自动 GA 劣于手工 → 论文叙事 | 论文 | 诚实展示对比，手工为主结果，GA 为对照 |
| 3 | Excel 版本兼容 | `data_loader.py` | 增加中英文设备名映射 |
| 4 | 变异机制文档对齐 | 相关文档 | 如实描述双变异机制 |

### 低优先级

| # | 问题 | 文件 |
|---|---|---|
| 5 | Q4 模块补齐 | `q4_bi_level.py` |

---

## 七、总体结论

ProblemB 是 ProblemB(1) 的改进版本，核心改进是 **Q3 剪枝 fallback**——当剪枝规则过滤掉所有候选时自动回退到全量枚举，避免了因 Excel 版本不匹配导致的静默崩溃。

仍存在一个关键问题：`main.py` 将自动 GA 的次优结果（166,404s）而非手工最优结果（163,764s）写入主输出文件，需修复。

整体代码质量良好，三问结果正确，架构清晰。论文中建议以手工参考序列（163,764s，CP-SAT OPTIMAL）为主结果，RKGA + SA 为自动搜索对照。
