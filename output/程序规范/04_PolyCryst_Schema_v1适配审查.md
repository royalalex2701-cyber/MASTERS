# PolyCryst Literature Record v1.0.0 适配审查

审查对象：`polycryst_schema_v1_complete_1.0.0.zip`

审查目的：判断该 Schema 能否直接作为“聚合物晶体结构解析程序”的输入规范，并明确还需要增加哪些程序层数据结构。

## 1. 结论

这套 Schema 可以直接作为**上游文献提取记录的正式输入格式**，而且应尽量保持原样使用。它已经较完整地覆盖了文献、证据位置、聚合物身份、样品与物相、实验、晶胞、空间群、链特征、原子坐标、反射数据、精修过程、冲突、规范化和项目派生信息。

它不能单独承担完整程序的全部数据结构。原因是它的核心对象是“一篇文献报告了什么”，并不是“一次结构搜索和 S0/S1/S2 计算如何运行”。程序还需要在它之外增加两个独立的数据层：

1. **计算任务输入层（case input）**：从一篇文献记录中选出本次要处理的主要晶相，补全计算所需的化学拓扑、空间群操作和工作坐标表示，并给出坐标完整性分流结果。
2. **工作流运行与结果层（run record）**：保存候选生成、去重、能量模型、算法参数、S0/S1/S2a/S2b、衍射复算、Pareto选择、失败记录、检查点、文件哈希和软件版本。

推荐关系如下：

```text
PolyCryst Literature Record v1.0.0
        │  原始文献提取记录，保持不可变
        ▼
polycryst_case_input_v1
        │  选相、标准化、补全和任务分流
        ▼
polycryst_run_record_v1
           候选搜索、S0/S1/S2和最终结果
```

因此，“直接拿来用”的准确含义是：**直接作为第一层上游输入使用；不能把它当成三个层次合一的唯一 Schema。**

## 2. 已执行的检查

### 2.1 结构与发布包检查

- JSON Schema 版本：Draft 2020-12。
- 根 Schema ID：`urn:polycryst:schema:literature-record:1.0.0`。
- 单文件发布版：`dist/polycryst-literature-record-1.0.0.schema.json`。
- 模块化源码包括 chemistry、crystallography、experiments、processes、normalization、provenance 和 validation 等模块。
- 单文件发布版通过 JSON Schema 元模式检查。
- 六个随附正例全部通过结构验证。
- 随附回归测试结果：`PASS: 6 positive examples and extended fidelity/readiness regression cases`。

### 2.2 路径兼容性观察

回归测试从纯英文路径运行时全部通过。在本次审查环境中，从包含中文字符的工作目录启动测试脚本内部的子进程时发生过路径乱码并导致写文件失败。这个现象不影响 Schema 的科学内容，但正式程序必须增加以下回归测试：

- 中文目录和中文文件名；
- Windows、WSL 与 Linux 之间的路径转换；
- UTF-8 读写和子进程参数传递；
- 关联文件的相对路径解析。

程序不能要求用户把项目移动到英文目录才能运行。

## 3. 已覆盖的程序输入需求

| 程序需要的信息 | Schema 中的主要位置 | 适配判断 |
|---|---|---|
| 文献与附件 | `primary_document`、`associated_resources`、`source_report.artifacts` | 可直接使用 |
| 原文证据位置 | `source_report.evidence_spans` 与每个字段的 `claim` | 可直接使用 |
| 聚合物名称、重复单元表达 | `polymer_entities[].source_chemical_representations` | 可作为来源记录；计算拓扑仍需规范化 |
| 样品、晶相、温压状态 | `samples`、`phases`、`phase_states` | 可直接使用；每次任务需明确选择一个主晶相状态 |
| 晶胞参数 | `unit_cells[]` | 可直接使用 |
| 空间群名称、编号、setting、显式操作 | `symmetry_assignments[].accepted_space_group` | 可直接读取；允许信息不完整，因此还需程序补全和交叉验证 |
| 链轴、纤维周期、构象、链数 | `polymer_crystal_features[]` | 可直接读取；缺失时不能当作零或默认值 |
| 原子坐标 | `structure_models[].atom_sites` | 可直接读取 |
| 坐标范围 | `structure_models[].coordinate_scope` | 已支持 ASU、完整晶胞、超晶胞、链片段和未知 |
| 坐标完整性 | `structure_models[].model_completeness` | 已支持 full、non_hydrogen、partial、fragment 和 unknown |
| 占位率与无序 | `atom_sites[].occupancy`、`disorder_model_ids`、相关 disorder 对象 | 可用于分流；DFT 前仍需产生确定有序模型 |
| 胞内键与周期键 | `structure_models[].bonds`、`periodic_bonds` | 能表达，但文献未报告时往往为空，需要计算层重建 |
| `hkl + Fobs/Iobs` | `datasets[].reflections[]` | 已支持 F、F²、I 的观测值和计算值 |
| 完整一维衍射曲线 | `dataset_type=one_dimensional_profile` 与 `profile_points[]` | 已支持 |
| 离散峰表 | `dataset_type=peak_list` 与 `reflections[]` 中的 2θ/d/强度 | 已支持 |
| 二维衍射图 | `dataset_type=two_dimensional_pattern` 与 artifact | 已支持保存来源，符合第一版不自动解析的决定 |
| 波长、探针、几何和实验条件 | `diffraction_experiments[]` | 已支持 |
| 文献报道的候选、精修和计算 | `structure_solutions`、`refinements`、`source_reported_computations` | 可直接保存文献事实 |
| 来源值、规范化值、派生值分离 | `source_report`、`normalization_layer`、`derivation_layer` | 与本项目的数据不可覆盖原则一致 |
| 冲突、审核和就绪度 | `conflict_sets`、`review_events`、`validation_report`、`rules/` | 可直接使用并扩展程序界面提示 |

## 4. 为什么“Schema 验证通过”仍不一定能马上计算

该 Schema 的目标是忠实保存文献。因此很多字段允许缺失，也允许把“文献没有报告”“尚未提取”“原文冲突”“只有候选”等状态如实保存。

例如，一个 `structure_factor_table` 在通用结构层可以存在，但结构层本身不会强制每一行都一定同时具有 h、k、l 和 Fobs；一个空间群记录也可以只有 HM 名称，没有国际编号或完整对称操作。这样的 JSON 仍然可能是完全正确的文献记录，但还没有达到某项计算的输入条件。

程序导入时必须依次执行：

1. **JSON Schema 结构验证**：字段、类型、枚举和必填对象是否合法。
2. **语义与引用验证**：ID 是否能解析，晶胞、空间群、setting、坐标和 hkl 是否一致。
3. **任务专属就绪度验证**：本次要进行的是已知结构验证、补氢、重原子重建、候选搜索，还是 S0/S1/S2；每种任务检查不同的必需输入。

界面上不能把第一步显示的 `PASS` 解释成“已经可以直接运行 DFT”。

## 5. 对实际 Tashiro 聚乙烯 JSON 的验证结果

使用随附的单文件 Schema 和验证器检查：

`1997_tashiro_orthorhombic_polyethylene.json`

得到以下结果：

- JSON Schema：通过；
- 语义检查：未发现结构性错误；
- 最低入库门槛 C：`conditionally_met`；
- `csp_source_input_complete`：`not_ready`；
- `csp_energy_search_ready`：`not_ready`；
- `csp_diffraction_guided_ready`：`not_ready`；
- 文献精修可复现性：`not_ready`。

该记录实际已经保存了：

- 一套正交晶胞；
- 作者接受的 `Pnam` 空间群名称；
- 一个 `full + asymmetric_unit + fractional` 的结构模型；
- 3 个 ASU 原子位点，即 C、H(A)、H(B)；
- 59 条带 hkl、d、Fobs 和文献 Fcalc 的结构因子数据，其中 25 条带峰重叠组信息；
- 波长 0.71073 Å；
- 一个只描述来源、没有直接解析的二维衍射图记录；
- 链轴、纤维周期、链构象、链设置角及氢处理说明。

它还缺少或尚未完成计算级确认的内容包括：

- `Pnam` 对应的国际编号、Hall/setting 解释和完整对称操作；
- ASU 对称展开后的完整晶胞原子列表；
- 明确的重复单元计算图、键级、连接端口和总电荷；
- 胞内键与跨晶胞周期键；
- 每胞链数或等价的晶胞内容确认；
- 若干关键晶体学字段的人工审核状态。

这里的 `csp_* = not_ready` 不表示这份记录不能用于本项目。该记录已经有完整 ASU 坐标，正常路线本来就不需要默认全局 CSP 搜索。它应进入以下路线：

```text
选择主 phase_state
→ 补全并验证 Pnam 对称操作
→ ASU 展开为完整晶胞
→ 建立和验证聚乙烯周期化学图
→ 核对化学计量、链数和重复周期
→ 生成 S0_reported
→ 复算 Fcalc 并与 59 条 Fobs 比较
→ S1
→ S2a
→ S2b
```

因此，这个实例证明了两件事：Schema 能正确接收实际文献数据；程序仍需一个适配与计算准备层。

## 6. 必须增加的计算任务输入层

建议新建独立的 `polycryst_case_input_v1`，由程序自动生成，用户只在分阶段向导中确认关键选择。至少应包含以下内容。

### 6.1 来源选择

- 上游记录的 `record_id`、`revision_global_id` 和文件 SHA-256；
- 本次选中的 `phase_state_id`；
- 选中的晶胞、空间群、结构模型、实验和数据集 ID；
- 单主相假设及无法解释的额外峰处理规则。

### 6.2 计算化学图

现有 Schema 能保存 PSMILES、BigSMILES、molfile 或文字结构，但没有强制形成统一的原子—键计算图。计算层需要明确保存：

- 原子 ID、元素、同位素、形式电荷；
- 键端点与键级；
- 聚合连接端口；
- 跨重复单元的周期键；
- 立构和序列信息；
- 重复单元净电荷与晶胞总电荷；
- 来源是原文、规范库、坐标推断还是人工确认。

只有一个聚合物名称或分子式不足以自动建立这个对象。

### 6.3 三种坐标表示

- `source_representation`：保留原文晶胞、setting、坐标和 hkl；
- `standard_crystallographic_representation`：标准空间群 setting；
- `polymer_working_representation`：链轴统一为 c 的程序工作表示。

每次变换保存基变换矩阵、原点平移、逆变换和验证结果。晶胞、坐标、空间群操作、hkl 和张量必须同步变换。

### 6.4 坐标分类与任务分流

- `full_cell`；
- `asymmetric_unit`；
- `non_hydrogen`；
- `partial_heavy_atoms`；
- `none`；
- `fractional_occupancy_average`。

同时保存分类证据、自动处理方案、阻断项、警告和需要用户确认的事项。

### 6.5 衍射计算视图

从来源数据生成三个强类型计算对象：

1. 反射表：必须检查 hkl、观测量类型、波长或适用的结构因子定义、setting 和尺度语义；
2. 一维轮廓：必须检查横轴单位、波长、观测强度、数据间隔和背景/归一化状态；
3. 离散峰表：必须检查 2θ 或 d、相对强度、波长和峰重叠信息。

二维图像只生成来源引用和人工查看入口，不进入第一版自动评分。

### 6.6 假设清单

所有补全信息写入 `assumption_manifest`，至少包括：假设内容、依据、替代方案、是否进入优化、敏感性检查和人工确认状态。

## 7. 必须增加的工作流运行与结果层

建议新建独立的 `polycryst_run_record_v1`，至少包含：

- 任务 ID、状态、创建时间和检查点；
- 算法名称、版本、参数、随机种子和停止条件；
- 能量模型、赝势、色散修正、截断能、k 点和收敛阈值；
- 候选谱系、搜索变量、生成原因和父候选；
- 去重特征、去重阈值和结构家族；
- 力场预优化结果；
- S0、S1、S2a、S2b 各自的输入结构、输出结构、能量、力、应力、晶胞和收敛状态；
- 每阶段的衍射复算结果和相对 S0 的变化警告；
- 独立保存的能量指标、衍射指标、化学合理性指标和 Pareto 关系；
- 分数占位平均模型与各有序分支的关系；
- 软件、版本、命令参数、运行环境和计算资源；
- 输入、输出、日志和关联文件的 SHA-256；
- 单候选失败、恢复记录和最终人工选择理由。

现有 `derivation_layer.derivation_events` 可记录体积、对称补全、坐标变换、补氢、衍射模拟和单次能量求值等科学派生，但它过于通用，不能替代上述完整工作流记录。

## 8. 版本与兼容策略

该 Schema 明确要求：

```json
"record_metadata": {
  "schema_version": "1.0.0",
  "schema_id": "urn:polycryst:schema:literature-record:1.0.0"
}
```

这与程序此前确定的“通用上游 JSON 不一定都有 schema_version”并不冲突。建议导入器采用适配器注册机制：

- 检测到上述 `schema_id` 时，严格使用 PolyCryst 1.0.0 适配器和发布版 Schema；
- 其他来源若没有版本字段，由对应适配器依据结构识别并记录识别结果；
- 程序生成的 case input 和 run record 始终写明自己的 Schema 与解析器版本。

不要删除这套 Schema 已有的版本字段，也不要为了兼容其他来源而放宽它。

## 9. 文件使用建议

正式导入优先使用单文件发布版：

`dist/polycryst-literature-record-1.0.0.schema.json`

原因是它已经内嵌模块引用，部署和版本锁定更简单。模块化 `schema/` 用于维护和阅读。以下内容也值得直接纳入项目测试资源：

- `examples/`：导入回归测试；
- `rules/semantic_validation_rules_v1.json`：语义检查；
- `rules/readiness_profiles_v1.json`：多维就绪度；
- `mappings/cif_mapping_v1.json`：以后导出/核对 CIF 时使用；
- `scripts/validate_record.py`：可作为早期原型验证器，正式程序应封装其能力并补充任务专属检查。

上游 ZIP 和输入 JSON 保持只读。程序派生出的补全对称操作、完整晶胞、周期拓扑、S0/S1/S2 结构和计算结果写入新的任务目录及新 Schema，不回写并覆盖原文层。

## 10. 下一步实施顺序

1. 冻结 PolyCryst Literature Record v1.0.0 为第一个受支持的上游适配器。
2. 编写 `polycryst_case_input_v1.schema.json`。
3. 用 Tashiro JSON 实现第一个转换器并生成完整的 case input。
4. 在转换器中实现主相选择、Pnam 补全、ASU 展开、周期拓扑建立和三类衍射计算视图。
5. 编写 `polycryst_run_record_v1.schema.json`。
6. 把已有聚乙烯 LAMMPS/QE 示例结果迁移成 S0/S1/S2a/S2b 运行记录。
7. 用中文路径、缺氢、部分重原子、分数占位和无坐标案例建立回归测试。

当前最合适的下一项工作是第 2 步：先定义计算任务输入层，避免程序开发时把文献原始记录、自动补全内容和计算结果混在同一个 JSON 中。
