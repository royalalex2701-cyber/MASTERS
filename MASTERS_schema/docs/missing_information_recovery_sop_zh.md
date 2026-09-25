# PolyCryst v1：现代出版级 CIF 缺项细分、工具映射与自动化输出门控 SOP

## 1. 目的与边界

本规范用于回答三个问题：

1. 一篇聚合物晶体文献距离现代出版级 CIF 还缺什么；
2. 每个缺项能否通过现有资料计算补全或通过外部资料佐证；
3. 在不同输入完整度下，系统最多允许输出什么，哪些结论必须禁止。

本规范遵循以下不可违反的原则：

- `source_report` 只保存主文献、明确关联的补充材料或勘误中明确报告的内容；
- 规范化结果写入 `normalization_layer`；
- 计算、推导、模型假设和外部佐证写入 `derivation_layer` 或相应关系记录；
- 任何计算值和外部值都不得回填或覆盖原文缺失字段；
- 不把“联系作者、寻找未关联原始数据”列为恢复方法；
- 不把重新开展 X 射线、中子、NMR、密度等实验列为恢复方法；
- 无法在允许范围内补全的字段必须明确输出 `missing_unrecoverable`；
- 理论优化不能代替实验占位率、ADP、标准不确定度或精修统计。

本项目的化学对象范围已经限定为：**只有一种明确组成重复单元的单一有机均聚物**。因此，共聚组成、共聚比例、共混组成和共混比例统一标为 `not_applicable`，不进入缺项数量，也不影响输入等级或CIF发布等级。这里的“不适用”与“原文未报告”不同，不能记作 `missing_unrecoverable`。重复单元结构、主链连接方式，以及可能影响晶体结构的立构规整性和区域规整性仍然属于适用信息。

配套机器规则：`rules/missing_information_recovery_profile_v1.json`。

配套检查程序：`scripts/assess_missing_information.py`。

## 2. 与 v1 Schema 的层级对应

| 数据性质 | v1 承载位置 | 典型内容 |
|---|---|---|
| 原文报告 | `source_report` | 原文晶胞、空间群、坐标、强度、R 值 |
| 无科学含义变化的转换 | `normalization_layer.normalization_events` | 单位换算、空间群标准设置、标签规范化 |
| 计算和推导 | `derivation_layer.derivation_events` | 体积、Wyckoff、完整晶胞、Z、周期键、链数、Fcalc |
| 外部佐证 | `relationships` 或具有 `project_reference` 来源的派生事件 | 其他论文、数据库或外部 CIF 的比对值 |
| 风险、缺项和可用性 | `validation_report.findings`、`assessments` | 缺项列表、验证关卡、允许发布等级 |

外部资料只能回答“目标值是否与已有知识相符”，不能回答“目标文献是否报告了这个值”。

## 3. 输入资料分级与允许输出

### I0：身份级

最低输入：文献身份和聚合物名称。

允许输出：书目记录、作者使用的聚合物名称、来源证据。

禁止输出：晶胞、空间群、原子坐标、Z、链数和 CIF。

### I1：晶格级

最低输入：三条晶胞边，以及晶系或空间群候选。

允许输出：指标化晶胞、晶格约束、候选空间群、受晶胞约束的 CSP 输入框架。

禁止输出：文献原子模型、确定的 Z、占位率、链数和周期连接。

### I2：坐标候选级

最低输入：I1 加上部分或完整坐标，但设置、原点、坐标范围或占位率仍不明确。

允许输出：候选结构和待验证对称展开。

禁止输出：正式 CIF、无条件 Z、确定链数和实验满占位结论。

### I3：完整模型级

最低输入：明确晶胞、空间群设置/原点、化学模型、坐标类型和原子位点。

允许输出：标准化模型、完整晶胞、Wyckoff、条件式 Z、候选周期连接、计算输入文件。

如果占位率未报告，完整晶胞和 Z 必须注明“基于满占位假设”。

### I4a：部分实验验证级

最低输入：I3 加上部分反射、印刷 Fo/Fc、有限粉末剖面或论文 R 值。

允许输出：经实验交叉检查的候选模型、设置变换验证、有限 Fc/R 回算。

禁止输出：重新精修的占位率、完整 ADP、实验 su 和正式结构因子文件。

### I4b：可重新精修级

最低输入：I3 加上完整观测值、实验不确定度和强度语义。

允许输出：明确标注为“本项目重新精修”的坐标、占位率、ADP 和统计量。

是否达到出版级还取决于实验元数据和验证完整性。

### I5：出版复现级

最低输入：I4b 加上完整仪器、条件、校正、精修、数据质量和验证信息。

允许输出：通过全部验证后生成现代出版级 CIF 和结构因子文件。

## 4. 输出状态

| 状态 | 使用条件 | 能否进入正式实验 CIF 必填字段 |
|---|---|---|
| `source_reported` | 原文明确报告且有证据 | 可以 |
| `normalized` | 可逆或明确映射，不增加科学结论 | 可以，同时保留原值 |
| `derived_deterministic` | 输入充分且结果唯一 | 仅适用于允许计算的字段 |
| `derived_conditional` | 依赖明确假设 | 只能进入候选 CIF |
| `derived_validated` | 已通过独立关卡 | 视字段性质决定 |
| `externally_corroborated` | 其他论文/数据库/CIF支持 | 不能替代目标实验值 |
| `model_assumption` | 为建模而设定 | 不能冒充实验值 |
| `experimentally_refined` | 用充分现有实验数据重新精修 | 可以，但须注明新精修来源 |
| `theory_optimized` | xTB/DFT 等计算得到 | 只能作为计算结构 |
| `missing_unrecoverable` | 允许范围内无法恢复 | 保持缺失，不填默认值 |

## 5. 标准自动化流程

### 步骤 0：冻结来源

工具：PyMuPDF、pdfplumber、OCRmyPDF/Tesseract、Camelot/Tabula，加人工页码核对。

结果：原文报告值、原文字符串、页码/表号/图号、提取方式、科学不确定度和提取置信度。

验证：每个来源值可解析到 `evidence_span_id`；原文未报告的内容使用 `missing_value`。

### 步骤 1：评定输入等级

工具：`assess_missing_information.py`。

结果：I0–I5、当前最大允许发布等级、逐项缺项、首选和备选工具。

验证：等级只能由实际存在且非 `missing_value` 的字段触发。

### 步骤 2：规范化而不补科学结论

工具：spglib、Gemmi、Bilbao、International Tables。

结果：单位、空间群标准设置、Hall 符号、轴变换、原点平移、hkl 变换。

验证：正逆变换往返；变换前后 d 间距和结构因子保持不变。

### 步骤 3：形成条件式完整模型

工具：Gemmi、spglib、RDKit、pymatgen。

结果：完整晶胞原子、Wyckoff、多重性、晶胞组成、候选 Z。

验证：化学式×Z必须等于多重性×占位率；公式单位必须明确。

### 步骤 4：形成周期聚合物拓扑

工具：ASE 或 pymatgen 建立周期邻居；NetworkX 加自定义晶格平移标签分析周期图；VESTA/Mercury人工复核。

结果：普通键、跨胞键、平移向量、链轴、周期维度、每链周期重复单元数和每晶胞链数。

验证：价态、距离、周期连续性、非零绕行向量，以及“Z/每链周期重复单元数”独立计数必须一致。

### 步骤 5：衍射独立回算

工具：Gemmi；有完整数据时可用 GSAS-II、Jana、FullProf 或 TOPAS。

结果：d、系统消光、Fcalc、尺度因子、相关系数和 R 指标。

验证：先证明设置变换不改变物理结构，再与作者 Fc/Fo 比较。不能把计算 Fc 当作实验 Fo。

### 步骤 6：可选能量验证

工具：xTB 预优化；Quantum ESPRESSO、CP2K、VASP 或 CASTEP 做周期色散修正 DFT。

结果：理论优化坐标、晶胞、能量、力、应力和优化后对称性。

验证：优化后化学拓扑、周期链和空间群；再回算衍射。结果状态只能是 `theory_optimized`。

### 步骤 7：发布门控

工具：项目 JSON Schema/语义验证器、Gemmi、PLATON、IUCr checkCIF。

结果：候选 CIF、实验交叉验证候选 CIF，或出版级 CIF。

验证：所有对应关卡通过；不能通过的字段保持缺失并列出禁止用途。

## 6. 缺失信息与工具方法一一对应

### 6.1 文献、样品和物相

本节所称“聚合物身份”专指名称、唯一组成重复单元、重复单元分子式、主链连接方式，以及与晶体结构有关的立构或区域规整信息。由于项目范围已经排除共聚物和共混物，共聚比例与共混比例不再列为缺项。

| 缺失信息 | v1 位置 | 首选工具/方法 | 备选 | 最大允许输出 |
|---|---|---|---|---|
| 题名、作者、年份、DOI | `primary_document` | PDF提取 | Crossref/OpenAlex仅佐证 | 原文值或外部佐证 |
| 主文—补充材料—勘误关联 | `associated_resources`、`artifacts` | 文内链接和附件清单 | 外部书目关系仅佐证 | 关联记录或缺失 |
| 聚合物身份、唯一组成重复单元和主链连接方式 | `polymer_entities`、`samples` | PDF提取 | RDKit规范化化学图和价态检查；外部论文仅佐证 | 原文/规范化身份 |
| 立构规整性、区域规整性 | `polymer_entities`、`samples` | 原文明确报告或结构式明确表达 | 外部资料只能佐证，不能回填原文 | 原文值/佐证/缺失 |
| 共聚组成、共聚比例、共混比例 | 不进入本项目缺项判定 | 无须提取或计算 | 无 | `not_applicable` |
| 分子量、分散度 | `polymer_entities`、`samples` | PDF提取 | 无可计算恢复方法 | 原文值或缺失；通常不阻断CIF |
| 样品制备、热史、取向处理 | `samples` | PDF实验段 | OCR | 原文值或缺失 |
| 晶型和物相状态 | `phases`、`phase_states` | 作者判断 | 现有衍射用GSAS-II/Jana复核 | 原文或计算候选 |
| 相纯度/多相比例 | `phase_states`、`datasets` | 作者报告 | 只有现有完整剖面时Rietveld复算 | 原文/重新分析/缺失 |
| 温度、压力、湿度、外场 | `diffraction_experiments.conditions` | PDF提取 | 无可靠默认补全 | 原文值或缺失 |

### 6.2 实验装置和测量条件

| 缺失信息 | v1 位置 | 首选工具/方法 | 备选 | 最大允许输出 |
|---|---|---|---|---|
| 探针与辐射类型 | `diffraction_experiments.probe` | PDF提取 | 外部资料解释 | 原文值 |
| 波长/能量 | `wavelength`、`energy` | PDF提取 | 辐射线唯一时查权威表规范化 | 规范化或候选 |
| 仪器、光源、设施、束线 | `instrument/facility/beamline` | PDF提取 | 外部设备资料仅佐证 | 原文/佐证/缺失 |
| 衍射几何 | `geometry` | PDF、已有图像元数据 | Fit2D、GSAS-II复算 | 原文或派生 |
| 样品安装和取向 | `sample_mounting/orientation` | PDF提取 | 结构图仅佐证 | 原文或缺失 |
| 探测器型号 | `detector` | PDF提取 | 外部说明不能填目标值 | 原文或缺失 |
| 标定参数 | `calibration` | PDF或已有图像标定 | Fit2D、GSAS-II | 原文/复算/缺失 |
| 曝光、扫描和角度范围 | `exposure_time/scan_description` | PDF提取 | 无可靠计算恢复 | 原文或缺失 |
| 数据处理和校正 | `data_processing` | PDF提取 | 现有数据重新处理须另层记录 | 原文/重新分析 |
| 软件和版本 | `software` | PDF提取 | 软件年代不能反推版本 | 原文或缺失 |

### 6.3 衍射数据

| 缺失信息 | v1 位置 | 首选工具/方法 | 备选 | 最大允许输出 |
|---|---|---|---|---|
| 数据类型、来源和处理等级 | `datasets` | 按来源文件分类 | Gemmi检查格式 | 原文分类 |
| hkl/峰位/d/q | `reflections` | 表格提取 | Gemmi按晶胞回算验证 | 原文＋验证值 |
| I、F、F²语义 | `intensity_semantics` | 表头和论文公式 | Gemmi/精修软件复核 | 原文或条件式转换 |
| 实验不确定度σ | 数值的`scientific_uncertainty` | 原文提取 | 仅有计数误差模型时传播 | 原文/重算/缺失 |
| 分辨率 | `resolution_min_d` | 原文提取 | 完整hkl时Gemmi计算 | 原文或派生 |
| 完整度、冗余度、I/σ、Rint | `datasets` | 原文提取 | 完整反射集时重新统计 | 原文/重算/缺失 |
| 重叠反射 | `overlap_group` | 原文分组 | 现有剖面用GSAS-II/Jana重分配 | 原文或重新分析 |
| 排除反射和未指标化峰 | `exclusion_reason/unindexed_peaks` | 原文提取 | 已有完整数据重检 | 原文/重新分析 |
| 完整结构因子文件 | `datasets/artifacts` | 已有完整Fo/F²导出 | Jana/GSAS-II等 | 实验文件或缺失 |

σ不能由OCR置信度、印刷小数位数、模型残差或不同论文之间的离散度代替。

### 6.4 晶胞和空间群

| 缺失信息 | v1 位置 | 首选工具/方法 | 备选 | 最大允许输出 |
|---|---|---|---|---|
| a、b、c | `unit_cells.length_*` | 原文提取 | 完整峰位用GSAS-II/Jana重新拟合 | 原文/重新分析 |
| α、β、γ | `unit_cells.angle_*` | 原文提取 | 晶系明确时在派生层补约束角 | 原文或确定性派生 |
| 体积 | `unit_cells.volume` | Gemmi由六参数计算 | pymatgen/spglib | 确定性派生 |
| 晶胞su | 各数值的`scientific_uncertainty` | 原文提取 | 完整峰位和误差重新拟合 | 原文/重算/缺失 |
| 晶系/Bravais | `crystal_system/bravais_lattice` | 作者判断 | spglib、Gemmi | 原文/规范化/候选 |
| H-M空间群、类型号 | `symmetry_assignments` | 原文提取 | spglib、消光分析产生候选 | 原文或机器候选 |
| Hall、设置、原点、唯一轴 | `accepted_space_group` | spglib＋Bilbao | Gemmi、International Tables | 规范化/验证派生 |
| 完整对称操作 | `symmetry_operations_xyz` | Gemmi/spglib | Bilbao | 确定性派生 |
| 系统消光 | `systematic_absences` | 原文提取 | Gemmi/GSAS-II/Jana计算验证 | 原文/验证派生 |
| Wyckoff、多重性、位点对称性 | `atom_sites` | spglib＋Gemmi | Bilbao、PLATON | 验证派生 |

### 6.5 化学式、Z和聚合物周期结构

| 缺失信息 | v1 位置 | 首选工具/方法 | 备选 | 最大允许输出 |
|---|---|---|---|---|
| 化学重复单元 | `source_chemical_representations` | 原文提取 | RDKit、外部资料佐证 | 原文/规范化 |
| 晶体学重复段 | `polymer_crystal_features` | 链周期＋坐标图 | 周期图分析 | 条件式/验证派生 |
| 完整晶胞组成 | `derivation_events.outputs` | 多重性×占位率 | Gemmi/pymatgen | 条件式派生 |
| Z | `unit_cells.z_value`或派生输出 | 晶胞组成÷明确公式单位 | 密度、F000、checkCIF验证 | 条件式/验证派生 |
| F(000) | 派生输出/CIF映射 | 晶胞电子计数 | Gemmi | 派生验证值 |
| 计算晶体密度 | `density_observations`或派生输出 | Z、式量、体积 | PLATON/checkCIF | 条件式派生 |
| 链轴/纤维轴 | `chain_axis/vector` | 原文提取 | 周期图＋可视化 | 原文/规范化/验证派生 |
| 纤维重复距离 | `fiber_repeat` | 原文层线/晶胞 | Gemmi | 原文/派生 |
| 每纤维周期重复单元数 | `repeat_units_per_fiber_repeat` | 作者链对称性 | 周期图最小平移 | 条件式/验证派生 |
| 每晶胞链数 | `chains_per_unit_cell` | 带平移标签周期图 | Z/链周期计数＋截面目视 | 验证派生 |
| 链构象和螺旋参数 | `chain_conformation/helix_notation` | 原文提取 | 从坐标计算、DFT优化 | 原文/派生/理论 |
| 设置角和轴向链位移 | `chain_setting_angle/axial_chain_shift` | 原文提取或几何计算 | VESTA/Materials Studio | 原文/派生/理论 |
| 胞内键 | `structure_models.bonds` | 坐标、价态、RDKit | Gemmi/pymatgen | 派生 |
| 跨晶胞键 | `structure_models.periodic_bonds` | ASE＋周期平移 | pymatgen、Materials Studio | 条件式/验证派生 |

Z必须与公式单位绑定。例如同一个C4H8晶胞可以写成Z(CH2)=4，也可以写成Z(C2H4)=2。

### 6.6 原子模型、占位、无序和ADP

| 缺失信息 | v1 位置 | 首选工具/方法 | 备选 | 最大允许输出 |
|---|---|---|---|---|
| 坐标类型/范围/单位 | `coordinate_type/scope/convention` | 表头和公式 | Gemmi/spglib验证 | 原文/规范化 |
| 原子标签与元素 | `atom_sites` | 表格提取 | 化学图和价态检查 | 原文/规范化 |
| 原子坐标 | `coordinates` | 表格提取 | CSP/DFT只能生成候选 | 原文/模型/理论 |
| 氢位置 | `hydrogen_treatment` | 作者差值图/几何说明 | RDKit、xTB、周期DFT | 原文/模型/理论 |
| 占位率 | `atom_sites.occupancy` | 原文或I4b数据重新精修 | Jana、GSAS-II、FullProf、TOPAS | 原文/重新精修/假设 |
| 无序类型和比例 | `disorder` | 原文或完整数据模型比较 | Jana、GSAS-II、理论枚举 | 原文/重精修/候选 |
| Uiso/Ueq或Biso/Beq | `atom_sites.adp` | 原文提取 | 有完整数据重新精修 | 原文/规范化/缺失 |
| Uij/Bij完整张量 | `atom_sites.adp` | 原文提取 | 位点对称性只能确定强制为零项 | 原文/重精修/缺失 |
| ADP坐标约定 | `adp.convention_description` | 原文公式 | International Tables、软件文档 | 原文/规范化/缺失 |

静态DFT不能生成实验ADP。声子计算可以得到理论热振动量，但必须标记为 `theory_optimized`，不能填入目标文献的实验ADP。

### 6.7 精修、统计和发布验证

| 缺失信息 | v1 位置 | 首选工具/方法 | 备选 | 最大允许输出 |
|---|---|---|---|---|
| 解析方法和软件版本 | `structure_solutions/refinements` | PDF提取 | 无可靠反推 | 原文或缺失 |
| 输入/输出模型关系 | `structure_solutions/refinements` | 原文流程和ID关联 | 人工审核 | 原文关系 |
| 自由参数数目 | `refinements` | 原文/精修日志 | 完整重精修重新统计 | 原文/重算/缺失 |
| 约束和限制 | `refinements` | 原文提取 | 新精修日志 | 原文/重算/缺失 |
| 权重和目标函数 | `refinements` | 原文公式 | 新精修方案另存 | 原文/重算/缺失 |
| R、wR、Rwp、GoF、χ² | `fit_statistics` | 原文提取 | Gemmi/精修软件复算 | 原文/验证/重精修 |
| 参数su、最大shift/su | 坐标及`refinements` | 原文/协方差矩阵 | 完整重精修 | 原文/重算/缺失 |
| 差值密度极值 | `refinements` | 原文提取 | 完整数据重精修 | 原文/重算/缺失 |
| 公式—Z—晶胞内容 | `validation_report` | checkCIF＋Gemmi | PLATON | 验证结果 |
| 空间群变换往返 | `normalization_events`、`validation_report` | spglib＋Gemmi | Bilbao/PLATON | 验证结果 |
| 周期链连续性 | `validation_report` | ASE＋NetworkX | pymatgen＋可视化 | 验证结果 |
| Fc和R复算 | `validation_report` | Gemmi | GSAS-II/Jana | 验证结果 |
| CIF语法和警报 | `validation_report` | IUCr checkCIF | Gemmi、PLATON | 发布门控 |

## 7. 验证关卡

### VG-PROV：来源层级

- 每个原文值必须有证据定位；
- 计算、规范化和外部值不得出现在 `source_report`；
- 缺失原因必须是明确状态，而不是空字符串。

### VG-SYM：空间群与设置

- 设置、原点和轴关系明确；
- 正逆变换返回原晶格和坐标；
- 对称操作形成正确群；
- 变换前后 d 和 Fcalc 不变。

### VG-CELL：晶胞

- 度量张量正定；
- 体积与六个晶胞参数一致；
- 晶系约束在容差内成立；
- 原文值和派生值不相等时二者并存并产生警告。

### VG-CONTENT：晶胞组成

- 每种元素满足 `formula × Z = Σ(multiplicity × occupancy)`；
- Z的公式基准明确；
- 密度和F000只作交叉检查；
- 占位率为假设时，Z只能是条件式结果。

### VG-TOPO：聚合物拓扑

- 周期键端点存在；
- 平移是整数三向量；
- 元素对距离和价态合理；
- 周期图具有预期维度；
- 链数的图论结果与重复单元计数一致；
- 人工可视化不发现断链、错误交联或碰撞。

### VG-DIFF：衍射回算

- hkl按正确逆变换转换；
- d间距保持；
- 标准化前后Fcalc保持；
- 比较作者Fc/Fo时记录尺度和反射集合；
- 部分反射验证不能冒充完整精修。

### VG-REFINE：实验精修

- 有完整观测值和实验σ；
- 记录自由参数、约束、权重和软件；
- 审查占位率—尺度—ADP相关性；
- 给出su、拟合统计和残差诊断。

### VG-RELEASE：CIF发布

- v1 Schema和语义验证通过；
- CIF字段之间一致；
- checkCIF报告存在；
- 阻断缺项已经补全或明确保持缺失；
- 候选或理论值没有被包装成实验结果。

## 8. 发布等级

### 候选 CIF

最低I3，并通过来源、空间群、晶胞、组成和拓扑关卡。必须标记：

```text
candidate_not_for_deposition
```

### 实验交叉验证候选 CIF

最低I4a，并进一步通过有限衍射回算。必须标记：

```text
experimentally_cross_checked_but_not_rerefined
```

### 现代出版级 CIF

必须达到I5，并通过全部关卡。正式实验字段不能依赖：

- 外部佐证；
- 满占位假设；
- CSP预测；
- xTB/DFT优化；
- 无法恢复的缺项。

## 9. 运行方法

只输出缺失或不完整项：

```powershell
python MASTERS_schema/scripts/assess_missing_information.py record.json
```

同时输出已经存在的项目：

```powershell
python MASTERS_schema/scripts/assess_missing_information.py record.json --include-present
```

写出JSON报告：

```powershell
python MASTERS_schema/scripts/assess_missing_information.py record.json --output missing_assessment.json
```

程序只生成决策和工具调用建议，不会自动修改 `source_report`，也不会未经授权启动商业程序、在线服务或昂贵计算。

## 10. Tashiro 1997聚乙烯示例的正确输出权限

| 项目 | 当前状态 | 允许表述 |
|---|---|---|
| 原文Pnam和晶胞 | `source_reported` | 作者报告值 |
| 标准Pnma、Hall、变换矩阵 | `normalized`＋`derived_validated` | 经验证标准化结果 |
| 完整晶胞C4H8 | `derived_conditional` | 基于三个位点满占位假设 |
| Z(CH2)=4 | `derived_conditional` | 必须附公式基准和占位假设 |
| Z(C2H4)=2 | `derived_conditional` | 同一晶胞的另一公式基准 |
| 两条链/晶胞 | `derived_supported` | 组成和邻接支持；完成周期图自动计数后升级 |
| C—C周期连接 | `derived_validated` | 距离、价态和Fc回算支持 |
| 占位率1.0 | `model_assumption` | 不得称为实验精修值 |
| 现代出版级CIF | 不允许 | 缺完整σ、实验元数据、ADP和重新精修证据 |

现有结构因子验证能够证明Pnam→Pnma转换没有改变物理结构，并能够近似复现论文Fc和R值；它不能单独把满占位假设升级为实验事实。
