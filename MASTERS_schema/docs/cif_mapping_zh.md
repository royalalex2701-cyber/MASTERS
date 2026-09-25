# CIF 映射说明

`mappings/cif_mapping_v1.json` 用于说明 PolyCryst JSON 与 Core CIF、pdCIF 之间如何互操作。它是“转换规则表”，不是第二套数据仓库，也不表示本项目把数据库记录或CIF文件作为文献来源。

当前映射声明的目标版本是 `cif_core.dic` 2.4.5/3.0.14 和 `CifPow/cif_pd.dic` 2.5.0。一个看起来合理但尚未进入这些正式版本的数据名，不能当作已经可用的数据名。

## 1. 只保存一份科学事实

一个科学数值只在 PolyCryst 记录中保存一次。例如作者报告的晶胞参数保存在：

```text
source_report.unit_cells[].length_a
```

映射文件只说明导出时可读取其中的 `value`，并写入 `_cell.length_a`（旧式别名 `_cell_length_a`）。Schema中不再增加一个同名CIF字段副本。否则原值修改后，两份数值可能互相矛盾。

同一个CIF目标项若有多个可能来源，也不能生成多个互相竞争的值。例如 `facility`、`beamline` 和 `source_description` 都可能涉及辐射源，但导出器必须按条件选择一个一致表示，不能把三段文字分别重复写入同一 `_diffrn_source.make`。

## 2. 四种映射类型

- `direct`：字段的科学意义相同，通常可以直接对应；
- `encoded`：意义相同，但需做受控编码，例如单位换算、百分数转分数、标准不确定度编码、枚举转换或矩阵组装；
- `contextual`：只有实验类型、统计口径和字段定义都满足条件时才可映射；
- `none`：在当前字典版本中没有可靠的一对一表达，明确禁止强行对应。

`none`不表示这个字段“不重要”。恰恰相反，它常用于保护聚合物专属信息、来源缺失状态和证据链，防止为了生成CIF而扭曲原意。

## 3. 书目信息与页码

`page_first`和`page_last`只映射真正的期刊首页和末页。处理规则如下：

1. 页码范围能够可靠拆开时，分别填写 `page_first` 和 `page_last`，不再复制一份完整页码字符串；
2. 页码写法无法可靠拆开时，只在 `reported_pages_text` 中按书目来源原样保留，不猜测首页和末页；
3. `article_number`是文章编号，不是页码，绝不能写入 `_journal_page_first` 或 `_journal_page_last`；
4. `_journal_article_number`在本映射声明的字典版本中不是正式采用的数据名，因此 `article_number`当前为 `none`；
5. 书目只给出一个页码时，不为了填满两个CIF项而自动把首页复制成末页。

## 4. 名称、物相与显式缺失

作者报告的聚合物名称只有在确实代表当前物相的单一常用化学名称时，才可条件式映射到 `_chemical_name_common`。下面几类信息不能混在一起：

- `reported_polymer_family`表示较宽的聚合物家族，例如“聚烯烃”；它不等于具体物质名称，当前映射为 `none`；
- `identity_missing`表示来源没有给出可识别身份及其缺失理由；它不是名称，不能据上下文猜一个 `_chemical_name_common`；
- `phases[].reported_label.value`在粉末衍射语境下可条件式映射到 `_pd_phase.name`，但必须同时有相应的 `_pd_phase.id`；
- `phases[].reported_label.status=missing`时，不能用内部 `phase_id`、规范化名称、聚合物名称或字符串 `unknown`冒充作者标签。

CIF中的 `?`只能在明确的导出策略下作为有损的“未知”标记使用。PolyCryst的 `missing_value`还保存原因、说明和证据，因此不能简单把它等同于一个问号，更不能把缺失值替换为0。

### 晶体化学式、式量、Z与Z′

`phase_states[].reported_crystal_formula.value`只有在作者明确把它作为当前物相状态的完整晶体化学式时，才可条件式映射到 `_chemical_formula.sum`（旧式别名 `_chemical_formula_sum`）。`reported_formula_mass.value`也只有在与该化学式采用相同formula-unit口径时，才可条件式映射到 `_chemical_formula.weight`。聚合物重复单元式和重复单元摩尔质量不能自动代替这两个字段。

必须严格区分：

```text
Z  = 整个晶胞中的formula units数
Z′ = 不对称单元中的独立formula units数
```

因此，`unit_cells[].z_value`在语义明确时可映射 `_cell.formula_units_Z`；`phase_states[].z_prime`当前明确为 `none`，绝不能写入这个Z数据名。`crystal_components[]`保存来源报告的聚合物、共晶组分、溶剂或添加剂等分组件信息，当前也没有可无损替代它的一对一Core CIF项；导出器不能自行拼出一条作者未报告的总化学式。

## 5. 实验设施、束线与扫描说明

Core 3 的 `_diffrn_source.make`表示辐射源装置的名称、型号或make，示例可以包含“设施+束线”。因此：

- `facility.value`只有在它本身就是作者报告的辐射源设施/装置名称，并且不会与其他源描述冲突时，才可条件式映射；
- `beamline.value`只有在该文本本身已构成完整辐射源名称时，才可条件式映射到同一CIF项；
- 当设施和束线分别存放时，不允许两条规则各写一次同一CIF项。经审核的导出器可以组合作者原有的两段文本，但必须保留两段文本的边界和来源，不得补造设施名称；
- `scan_description.reported_text`若描述帧数、步长、角域等扫描细节，可条件式映射到 `_diffrn_measurement.details`；`parsed_fields`不能反过来拼成作者没有写过的新句子。

## 6. 数据集质量指标

`redundancy`与`mean_i_over_sigma`目前明确列为 `none`：

- 整体冗余度不是 `R_int`，也不能因为手头有总反射数和唯一反射数，就反算一个数覆盖作者报告值；
- Core CIF有分辨率壳层的平均I/标准不确定度项，但当前 `mean_i_over_sigma`没有结构化区分“整体还是壳层”以及“全部反射还是显著反射”，因此不能仅按名字相似就映射；
- 若以后增加分辨率壳层对象，可另建带壳层边界和反射集合口径的条件映射。

### 条件范围与外加场

`conditions`现在既能保存单值，也能保存 `reported_numeric_range`、定性文字或明确缺失。CIF中的环境温度、压力等常见目标项通常是标量，因此：

- 单值测量温度或压力只有在确实表示该次衍射测量条件时，才按现有规则条件式导出；
- 范围不能静默取中点、下界或上界写入标量CIF项；上下界、单位、开闭区间和原文保留在PolyCryst；
- phase_state的形成、退火、储存条件不能自动当成衍射测量条件；只有与具体experiment建立明确关系且科学含义相同时，才可从实验路径导出；
- `relative_humidity`、`strain`、`stress`、`electric_field`、`magnetic_field`和`mechanical_loading`在当前声明的Core CIF/pdCIF版本中没有可靠通用的一对一项，因此标为 `none`；
- 应力不等于静水压力，应变不等于晶胞参数，机械加载说明也不能压缩成一个数。

同一套保守原则适用于样品制备历史和结构辅助实验中的 `conditions`：本映射没有逐一复制这些上下文字段，因为它们不是当前CIF数据块的测量标量；但PolyCryst原值和来源证据必须保留。

## 7. 精修描述

已有明确CIF语义的字段继续映射，例如结构因子基准、权重方案、精修参数数目、约束数、限制数及适配的残差指标。以下新增描述性字段暂不强行映射：

- `target_function`可能同时包含实验残差、似然、能量项和约束项，不等于权重方案、结构因子基准或某一个最终R因子；
- `refined_parameters`是作者报告的参数清单或联合说明，不等于 `refined_parameter_count`；
- `parameter_correlations`是参数相关信息，绝不能写入只表示最小二乘矩阵类型的 `_refine_ls_matrix_type`。

这些字段的 `reported_text`和 `parsed_fields`均保留在PolyCryst中。将来若引入结构化参数ID、矩阵顺序和相关系数，可增加专门映射。

### 多相精修

`refinements[].phase_state_ids[]`、`primary_phase_state_id`以及 `phase_specific_results[].phase_state_id`都是PolyCryst对象之间的局部外键，不是 `_pd_phase.id`，因此不能直接复制到CIF。pdCIF导出器必须在当前数据块的物相loop中建立并验证自己的ID对应关系。

逐相的 `reported_phase_fraction`只有在作者明确报告质量百分数，并且与正确的 `_pd_phase.id`配对时，才可条件式映射到 `_pd_phase_mass.percent`。体积分数、摩尔分数、结晶度和口径不明的比例均不能映射。`phase_specific_results[].fit_statistics`默认标为 `none`，因为常见CIF精修残差项多表示整体数据块或整体精修；逐相指标不得覆盖整体指标。逐相 `output_model_ids`同样不导出ID本身，而应在选定模型后导出其科学字段。

## 8. ADP：数值、单位、完整性和约定必须同时成立

ADP最容易产生“格式正确、科学含义错误”的CIF，因此当前规则故意严格。

### 8.1 `reported_number`与`reported_quantity`

`reported_number`表示来源没有明确给出单位；`reported_quantity`才带作者报告的单位。U/B的Core CIF标量和分量要求平方埃量纲，因此只有来源明确给出兼容单位、并能无歧义换算时才导出。不能看到一个U或B数值就自行补上 `angstrom^2`。

若原表使用“数值乘以10^-4”等比例写法，比例也必须在原文值或约定说明中忠实记录，并在导出时可追溯地应用。比例不清时不导出。

### 8.2 Uiso、Biso、Uij与Bij

- `Uiso`和`Biso`只有在 `isotropic`为非缺失的 `reported_quantity`、单位兼容且约定清楚时，才写入相应CIF项；
- `Uij`和`Bij`只有在 `component_completeness=all_six_explicitly_reported`、六项都是作者明确给出的带单位数值、且指数形式与基底符合Core定义时，才逐项导出；
- `partial`、`ambiguous`、`values_not_reported`和 `symmetry_or_constraint_reconstructable`都不自动导出为完整张量；
- “可由对称性或约束重建”不等于“作者明确报告”。重建结果如需导出，必须进入 `derivation_layer`，保存输入、算法和审核结果，不能写回 `source_report`。

`equivalent_isotropic`必须与 `equivalent_isotropic_parameterization`配套解释：

- `Ueq`仅可条件式写入 `_atom_site_U_iso_or_equiv`；
- `Beq`仅可条件式写入 `_atom_site_B_iso_or_equiv`；
- `unknown`不导出，也不能根据数值大小猜测是哪一种；
- Ueq与Beq的相互换算属于可记录的规范化或派生过程，不能无记录地改变作者原值。

现有 `parameterization` 到 `_atom_site_adp_type`以及Uij/Bij/beta张量的映射仍受完整性、单位、指数公式、基底和setting共同约束。也就是说，仅有“Uij”这个标签而没有六个明确分量和约定，并不足以导出完整CIF张量。

### 8.3 `beta_ij`的Core 3矩阵编码

当且仅当六个beta分量均由作者明确给出，而且原文公式或 `convention_description`证明其约定为

```text
exp[-(beta11 h² + beta22 k² + beta33 l²
      + 2 beta12 hk + 2 beta13 hl + 2 beta23 kl)]
```

时，才可组装为 `_atom_site.tensor_beta`：

```text
[[beta11, beta12, beta13],
 [beta12, beta22, beta23],
 [beta13, beta23, beta33]]
```

这只是把作者的六个独立分量编码成对称矩阵，不是从U/B换算，也不允许用对称性补缺。Core的该beta矩阵为无量纲；只有原文公式/表头足以确定这一约定，或原文明确给出无量纲单位时才可编码。任一分量缺失、顺序不明、单位冲突、比例不明或指数约定不明，整条矩阵映射停用。

`_atom_site.tensor_beta_su`也只有在六个分量都分别带作者报告的绝对 `scientific_uncertainty`时才输出。任一项缺失就不拼装s.u.矩阵。

### 8.4 缺失与不确定度

- `scientific_uncertainty`：作者报告的实验或统计不确定度，可以按CIF的s.u.规则编码；
- `extraction_confidence`：提取是否正确的置信度，不能当作晶体学s.u.；
- `digitization_uncertainty`：从图中读数产生的误差，不能冒充作者s.u.；
- `propagated_uncertainty`：规范化或派生后的传播误差，只在明确导出规范化/派生结果时适用；
- `components_missing`及单个分量的 `missing_value`只保存缺失事实与原因，不用0或猜测值填补。

## 9. 原文值、规范化值与派生值

默认导出读取 `source_report`中的作者报告值。若CIF要求特定单位，可在导出过程中使用 `normalization_layer`中有完整谱系的换算结果，但不能反向覆盖原文。

项目计算的晶胞体积、密度、标准setting坐标或重建ADP，只有在导出策略明确允许且能追溯到 `derivation_layer`时才能写入CIF；导出日志必须标明它们不是作者直接报告值。

`normalization_layer.project_reference_chemical_models[]`中的 `source_polymer_id`、`canonical_entity_link_id`、`canonical_polymer_global_id`、`eligibility_scope` 和 `eligibility_basis` 都是项目规范化层的资格或关联元数据：它们说明哪个来源聚合物经哪一条人工审核的规范实体映射，被判定为身份无歧义的常见均聚物，以及为什么允许关联项目参考重复单元。这五个字段都没有直接 CIF 数据名，必须保留为 `none` 映射；不能写入 CIF 后再把它们解释成作者报告的化学身份、重复单元或 `source_report` 事实。参考模型本身也始终受 `project_reference_only=true` 与 `not_reported_by_source=true` 约束。

## 坐标类型与结构连接

分数坐标和笛卡尔坐标可以映射，但必须按对象实际类型选择：

- 模型为 `fractional`时，x/y/z映射到 `_atom_site.fract_x/y/z`；
- 模型为 `cartesian`时，x/y/z映射到 `_atom_site.Cartn_x/y/z`，且单位必须明确；
- 模型为 `mixed`时，必须逐个atom site读取其 `coordinate_type`，不能把全表统一解释为一种坐标；
- `cylindrical`、`helical`和`internal`的径向、方位、轴向、键长、键角、扭转角等参数没有直接Core CIF原子坐标项。若要转成分数或笛卡尔坐标，必须在规范化/派生层保存约定、输入、变换和审核，不能只改字段名。

`structure_models[].source_chemical_representation_ids[]`是模型与来源化学表示的内部外键，无直接CIF项。`bonds[].bond_id`和 `periodic_bonds[].bond_id`也是项目内可寻址ID，不是CIF标签或对称操作ID。

为了让这些细粒度对象可跨版本稳定引用，`crystal_components[]`、`disorder[]`、`atom_sites[]`、普通 `bonds[]`和 `periodic_bonds[]`还具有必填 `global_id`；逐相精修结果具有 `phase_result_id`和 `global_id`。这些ID全部标为 `none`：它们不能替代 `_atom_site.label`、`_pd_phase.id`、CIF数据块名、键的原子标签或空间群操作ID。原子位点的label、元素、分数/笛卡尔坐标等科学字段仍按各自已有规则导出；“对象ID不映射”不等于“对象科学内容不导出”。

普通 `bonds[]`只有在专用导出器能验证atom label、键语义和setting时，才可另行构造geom_bond loop；默认映射为 `none`。周期键还含 `cell_translation`，它不能未经空间群、对称操作和setting解析就改写为CIF对称码，因此 `periodic_bonds[]`同样默认 `none`。这里的 `none`是为了阻止错误直译，不表示周期连接可以丢弃。

## 10. 证据附件与来源定位

`source_report.evidence_spans[].source_artifact_id`是PolyCryst内部外键，用来指出证据来自主文献PDF、关联补充材料还是勘误/更正artifact。它不是：

- 论文页码；
- CIF数据块ID；
- DOI；
- CIF自身的审计记录。

因此它与整个 `evidence_spans[]`一样保留为 `none`映射。导出CIF不能替代PolyCryst保存的页码、表号、图号、原文片段、OCR方式和人工审核链。

同理，`source_report.symmetry_assignments[].status_basis_claim_ids[]`保存“本次空间群状态判断依据了哪些来源主张”。它属于项目内溯源关系，没有直接CIF数据名。导出接受的空间群或对称操作时仍可使用相应科学字段，但不能把这些claim ID冒充空间群ID、对称操作ID或CIF审计字段。

artifact的 `source_document_or_resource_id`说明文件究竟来自主文献、补充材料还是勘误；`derived_from_artifact_ids[]`说明提取系统生成文件所依据的来源附件。两者都属于文件级来源谱系，无直接CIF映射，CIF audit字段也不能替代它们。

`datasets[].digitization_ids[]`和 `structure_models[].digitization_ids[]`指向图像数字化事件，保存证据区域、坐标标定、方法、数字化误差和人工审核关系。数字化得到的科学数值可在满足相应字段定义时导出，但这些数字化外键本身均为 `none`。导出CIF不能让数字化谱系消失。

`validation_report.assessments[]`中 `assessment_type=refinement_reproducibility` 的现代出版级结构报告完整性/精修可复现性评价也是PolyCryst审核层内容，不对应任何CIF数据名，更不能被压成一个“质量分数”写入CIF。

## 11. 聚合物专属信息与常见错误等同

当前Core CIF和pdCIF不能一对一表达所有聚合物晶体学信息。必须特别防止以下错误：

```text
fiber_repeat ≠ cell_length_c
chains_per_unit_cell ≠ cell_formula_units_Z
Z′ ≠ cell_formula_units_Z (Z)
repeat_unit_formula ≠ chemical_formula_sum
bulk_density ≠ crystal_density_measured
redundancy ≠ R_int
chi_squared ≠ goodness_of_fit
digitization_uncertainty ≠ crystallographic_standard_uncertainty
extraction_confidence ≠ crystallographic_standard_uncertainty
```

二维探测器完整几何、GIWAXS专用描述、重复单元连接位点、周期键、链轴、螺旋、链向关系、链无序、CSP可用性和文献证据链等没有可靠的一对一项时，应完整保留在PolyCryst JSON中。只有原文明确建立等价关系，而且目标CIF定义完全相同时，才能增加有依据的条件映射。不能为了“成功导出CIF”而丢失、补造或改写科学信息。
