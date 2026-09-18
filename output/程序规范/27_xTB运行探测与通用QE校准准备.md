# 27　xTB 运行探测与通用 QE 校准准备

## 1. 为什么增加这一阶段

聚乙烯示例只包含 C、H，现有程序已经用 AIREBO 完成快速筛选，并用固定的 C/H 赝势完成 QE 计算。换成含 N、O、S、卤素的聚合物后，不能继续沿用聚乙烯的赝势、70/560 Ry 截断能和 2×3×6 k 点网格。

因此，MASTERS 在正式计算之前增加“计算准备”记录。它先回答四个问题：

1. xTB 是否实际安装、是什么版本；
2. QE 与 MPI 是否实际可用；
3. JSON 中每种元素在本机是否有 UPF 候选文件；
4. 当前晶胞应该从哪些初始 k 点网格开始做收敛测试。

这一步只检查和制订计划，不启动能量计算。

## 2. xTB 的处理规则

xTB 的 GFN-FF 支持周期边界；`--mcgfnff` 是面向分子晶体重新参数化的版本，`--nocellopt` 可在优化原子时固定晶胞。官方文档同时指出，周期 GFN-FF 势能面可能较粗糙，可能出现收敛困难。因此第一轮只允许固定晶胞试算，并要求用 DFT 代表子集交叉验证：<https://xtb-docs.readthedocs.io/en/latest/gfnff.html>

程序状态分为：

- `unavailable`：WSL 中没有找到可运行的 xTB；
- `blocked_topology_review`：软件存在，但周期连接尚未核对；
- `ready_for_fixed_cell_trial`：运行环境和结构路线允许建立固定晶胞试算。

“可试算”不表示 xTB 能量可以直接淘汰候选。只有在结构保持和相对能量排序与 PBE-D3 代表子集相符后，它才可承担快速筛选。

## 3. 赝势扫描能得到什么

程序只读扫描 WSL 的 `/usr/share/espresso/pseudo`，为每个 UPF 文件记录：

- 文件名；
- 安装路径；
- SHA-256。

随后按元素建立三种状态：`missing`、`single_candidate`、`multiple_candidates`。这些状态只反映文件覆盖，不证明科学适用性。

正式选择还必须核对：

- 交换相关泛函是否为 PBE；
- 赝势来自哪个库和哪个版本；
- 类型是 NC、USPP 还是 PAW；
- UPF 或库元数据给出的建议 `ecutwfc`/`ecutrho`；
- 文件许可证和应引用的原作者；
- 本聚合物体系的实际收敛结果。

QE 官方说明 UPF 可以保存赝势类型、泛函和建议截断能等信息：<https://pseudopotentials.quantum-espresso.org/home/unified-pseudopotential-format>。QE 官方赝势页面将 SSSP 描述为按统一精度和效率标准验证的整理库：<https://pseudopotentials.quantum-espresso.org/>。

## 4. 为什么优先登记 SSSP PBE

第一版计划把 SSSP PBE efficiency 作为日常校准的优先来源，并保留 precision 子集复核入口。SSSP 同时提供赝势文件、元素建议截断能和验证数据，适合建立可追溯流程。它仍不能替代目标聚合物自己的收敛测试。[SSSP 数据与方法说明](https://archive.materialscloud.org/record/2018.0001/v2)

程序不会仅凭文件名自动选定某个 UPF。扫描后仍需要用户在界面中逐元素确认；后续阶段才会读取选定文件的 UPF/SSSP 元数据并生成截断能测试输入。

## 5. k 点初始网格如何生成

程序从晶胞的六个参数建立三个倒易晶格矢量。倒易方向越长，说明该方向在倒易空间需要更多采样点。程序以三种目标间距生成粗、中、细三组网格：

- 粗：约 0.50 Å⁻¹；
- 中：约 0.35 Å⁻¹；
- 细：约 0.25 Å⁻¹。

这三组网格只是收敛测试的起点。选择最终网格时需要比较总能、最大原子力、应力/压力和 SCF 迭代情况。程序不会把最密网格自动视为最终答案，也不会把聚乙烯的 2×3×6 自动复制到其他晶胞。

## 6. 截断能为什么暂时为空

截断能首先依赖实际选定的赝势。不同元素和不同赝势类型的建议值可能不同。在用户确认所有元素的 UPF 以前，程序把：

- `candidate_ecutwfc_Ry`；
- `candidate_ecutrho_Ry`

保留为空，并标记 `awaiting_selected_UPF_metadata`。这样可以防止界面给出看似精确但没有来源的数值。

下一阶段会在选定 UPF 后读取建议值，按全体系中最严格的元素建立递增测试组，再用实际计算结果选择最终截断能。

## 7. 输出与审计

机器可读 Schema：

- `schemas/masters_compute_setup_v1.schema.json`

程序记录：

- `output/gui_compute_setups/<case_id>/compute_setup_<hash>.json`

记录按 case、元素、UPF 文件哈希和运行环境状态生成标识。相同事实复用原记录；变化会生成新记录，不覆盖历史文件。

