# PolyCryst Schema v0.3 → v1.0 迁移映射

## 1. 文档目的

本文说明如何把工作区根目录的 `polycryst_schema_v0_3.json` 记录迁移到：

```text
MASTERS_schema/schema/record.schema.json
```

及其引用的 v1 模块。

迁移目标不是把字段机械改名，而是在不丢失旧记录的前提下，落实 v1 的核心原则：

> 文献明确报告的内容进入 `source_report`；项目所做的规范化进入 `normalization_layer`；需要公式、变换、计算或科学推断的结果进入 `derivation_layer`。三层之间只允许有可追踪的引用，不能相互覆盖。

本文中的“可自动迁移”只表示结构和语义足够明确，仍必须通过 v1 JSON Schema、语义规则和风险分级审核。任何无法证明来源属性的值都不能自动写入 `source_report`。

## 2. 迁移标记

### 2.1 数据层

| 标记 | 含义 |
|---|---|
| `M` | 记录元数据、文献容器或内部结构关系，不属于三种科学数据层 |
| `S` | `source_report`：主文献或明确关联的补充材料、勘误报告的内容 |
| `N` | `normalization_layer`：单位、符号、标识符或规范实体映射 |
| `D` | `derivation_layer`：公式计算、setting/坐标变换、科学推断或项目计算 |
| `V` | 审核、冲突、语义检查和可用性评价 |
| `X` | 无直接去向；需要丢弃、拆包、放入命名空间扩展或另建外部记录 |

### 2.2 自动化等级

| 等级 | 含义 |
|---|---|
| **直接** | 可按确定规则迁移，但仍需生成v1要求的ID和引用 |
| **条件** | 只有在原文证据、字段来源和上下文满足条件时才能自动迁移 |
| **人工** | 不能安全自动判断，必须人工复核或重新提取 |
| **禁止** | 不得自动写入目标层，否则会把项目判断伪装成作者报告 |

## 3. v0.3 与 v1 的关键结构差异

迁移程序必须先处理以下差异，再处理字段值。

1. **顶层对象变化**：v0.3把文献、样品、物相、实验和模型并列放在顶层；v1以一篇 `primary_document` 及其 `associated_resources` 为一个提取包，科学内容统一放在 `source_report`。
2. **原文、规范化和派生结果分层**：v0.3中的 `normalized_form`、`cell_origin`、`model_origin`、`computations` 等字段可能混合不同来源；v1必须逐项判断进入S、N还是D层。
3. **物相状态独立**：v0.3将条件、晶胞、空间群、密度和模型嵌在 `phase` 中；v1新增 `phase_state`，并把条件相关对象独立到平行数组，通过 `phase_state_id` 连接。
4. **证据模型变化**：v0.3使用顶层 `evidence[]` 和易失效的 `claim_path`；v1使用 `evidence_span`，并在每个 `reported_*` 值中嵌入 `claim_meta`。
5. **候选和作者态度更明确**：v1分别记录 `accepted`、`preferred`、`candidate`、`rejected`、`unresolved`、`failed` 等作者处置状态，不能从“是否被选择”简单推断正负标签。
6. **冲突不再靠覆盖解决**：v1使用 `conflict_sets[]` 保留全部冲突主张，解释性选择单独保存。
7. **验证报告不可沿用**：v1使用版本化语义规则和多维 `assessments`；v0.3的布尔完整性和总分不能直接成为v1当前验证结论。
8. **全局ID成为正式结构的一部分**：v1大多数可寻址对象同时要求局部ID和 `global_id`；这也包括 crystal_component、disorder_feature、atom_site、普通键、周期键和多相精修的逐相结果。记录本身使用跨修订稳定的 `record_metadata.global_id`，每一个确切修订另用不可变的 `record_metadata.revision.revision_global_id` 标识，二者不得混用。

## 4. 顶层字段映射

| v0.3字段 | v1去向 | 层 | 是否拆分 | 自动性 | 主要风险与处理 |
|---|---|---:|---:|---:|---|
| `schema_version` | `record_metadata.schema_version = "1.0.0"`；旧版本另记迁移元数据 | M | 是 | 直接 | 不能把`0.3.x`复制成v1当前版本；建议在 `extensions["polycryst:migration"]` 保存源Schema版本和文件哈希 |
| `record_id` | `record_metadata.record_id` | M | 否 | 直接 | 检查局部ID格式和重复；不要把旧ID直接当全局ID。迁移程序应另生成跨修订稳定的 `record_metadata.global_id`，以及只标识本次迁移修订的 `revision.revision_global_id` |
| `record_status` | `record_metadata.revision.status` | M/V | 否 | 条件 | v0.3与v1均有`draft/machine_reviewed/human_reviewed/released`，但旧`released`记录迁移后必须重新验证，不能自动保持released |
| `claim_level` | 每个 `source_report.phases[].phase_claim_level`；最低门槛另由 `validation_report.assessments` 计算 | S/V | 必须 | 人工 | v0.3是整篇记录的单一层级；多物相文献不能把同一值复制给所有相；必须依据 `claim_level_basis_claim_ids` 分相重算 |
| `created_at` | `record_metadata.revision.created_at` | M | 否 | 条件 | 仅当它确实表示当前迁移版本创建时间；旧记录首次创建时间可放迁移扩展 |
| `updated_at` | 新修订的时间或迁移扩展中的legacy时间 | M | 是 | 人工 | v1 `record_revision`没有`updated_at`；不得把更新时间误当创建时间 |
| `created_by` | `record_metadata.revision.created_by` | M | 否 | 条件 | 应区分旧记录创建者与本次迁移执行者 |
| `documents` | 一个 `primary_document`，其余合格项转为 `associated_resources[]` 或拆成新记录 | M | 必须 | 人工 | v1一包只有一篇主文献；多个独立论文不能塞入一个包。补充材料必须有 `supplement_to`，勘误必须有 `correction_to` |
| `samples` | `source_report.samples` | S | 条件性 | 条件 | 所有内容须转换为 `reported_*` 主张并有证据；旧 `phase_ids` 不再保留在sample内，改由phase/phase_state关系表达 |
| `polymer_entities` | `source_report.polymer_entities`；规范名称和项目参考结构进入 `normalization_layer` | S/N | 经常 | 人工 | v0.3可能把常识补全的重复单元、规范名称和作者原文混在一起，必须逐字段判断来源 |
| `phases` | `source_report.phases`、`phase_states`、`unit_cells`、`symmetry_assignments`、`polymer_crystal_features`、`density_observations`、`morphology_observations` | S | 必须 | 人工 | 这是最大拆分点；必须按样品与条件建立state，不能把所有嵌套对象挂到抽象phase |
| `experiments` | 衍射项进入 `source_report.diffraction_experiments`；非衍射结构证据进入 `supporting_observations` | S | 必须 | 条件 | `solid_state_nmr/spectroscopy/density_measurement`不能迁入衍射数组；光谱类型不明时需人工分类 |
| `datasets` | `source_report.datasets`及 `source_report.artifacts` | S | 条件性 | 条件 | 数据类型、来源方式和处理级别枚举已变化；须区分作者数据、表格转录和图像数字化 |
| `indexing` | `source_report.indexing_results`，候选内嵌晶胞拆到 `source_report.unit_cells` | S | 必须 | 人工 | v1候选引用 `unit_cell_id`；`selected_candidate_id`不一定等于作者明确接受，需要证据 |
| `structure_models` | 作者报告模型进入 `source_report.structure_models`；项目重建/变换模型进入D层 | S/D | 经常 | 人工 | v0.3 `model_origin`混合捕获方式、科学角色和计算来源，不能一对一映射 |
| `structure_solutions` | `source_report.structure_solutions` | S | 条件性 | 人工 | 只有作者明确报告的解析过程才能进入S层；候选状态、最终选择及方法文字须重新建claim |
| `refinements` | `source_report.refinements` | S | 条件性 | 人工 | v1把限制/约束合并为统一对象，并要求phase_state和作者报告方法；不能因旧状态为`reported`自动判断成功 |
| `computations` | 作者报告的计算进入 `source_report.source_reported_computations`；项目后来运行的计算进入 `derivation_layer.derivation_events`或外部计算记录 | S/D/X | 必须 | 人工 | `status=reported`只表示记录状态，不足以证明是作者计算；理论/项目计算不得混入source_report |
| `evidence` | `source_report.evidence_spans`、`extraction_agents`，并为每个来源值生成嵌入式 `claim_meta` | S/V | 必须 | 人工 | `claim_path`迁移后失效；v1 `reported_text`和claim元数据要求更严格，可能需要回到PDF重新定位 |
| `validation_report` | 重新生成v1 `validation_report`；旧报告作为历史附件或迁移扩展保留 | V | 必须 | 禁止直拷 | 完整性布尔值、总分和旧问题代码与v1规则不等价；必须重新运行Schema和语义验证 |
| `notes` | 来源叙述放对应实体的 `notes`/`reported_group`；整理者备注放 `record_metadata.extraction_scope_note`、验证备注或迁移扩展 | S/M/V | 必须 | 人工 | 先判断是作者原文还是整理者说明，不能整段无差别迁移 |
| `extensions` | v1 `extensions`，键改成命名空间格式 | M/X | 条件性 | 人工 | v1键必须匹配 `namespace:key`；未知字段须记录原键、含义和迁移决策，不能静默丢弃 |

## 5. 通用数值、缺失值与主张的迁移

### 5.1 数值包装

| v0.3定义 | v1去向 | 层 | 自动性 | 迁移说明 |
|---|---|---:|---:|---|
| `scalarWithSu` | `reported_number`或`reported_integer` | S | 条件 | 只有来源直接报告时才迁移；每个值需新增 `claim_meta` 和必填 `reported_text` |
| `quantity` / `positiveQuantity` | `reported_quantity` | S | 条件 | 原单位原样保留；v1来源层不应通过物理范围硬改原文异常值 |
| `fraction` | `reported_fraction` | S | 人工 | v1必须给 `scale`。v0.3强制0–1，可能已把作者百分数归一化；需根据 `reported_text` 判断是`fraction`还是`percent` |
| 原文数值区间 | `reported_numeric_range` | S | 人工 | 只有上下界可按原文无解释转录时使用；保留unit、scale及bound_convention，不把区间擅自换成中心值±误差 |
| `standard_uncertainty` | `scientific_uncertainty.value`，`kind = standard_uncertainty` | S | 条件 | 仅当该误差确为作者报告；单位必须与原数量一致或明确记录。value及minus/plus是非负误差幅值，区间lower/upper端点可为负。端点或范围上下界次序异常时交给PCX-UNC-005/PCX-NUM-002审核，迁移程序不得自动交换 |
| `reported_text` | 同名字段 | S | 直接/补提 | v1对所有 `reported_*` 类型均要求该字段；v0.3缺失时不得用格式化数值伪造原文，应回源补提 |
| `evidence_refs` | `claim_meta.evidence_span_ids` | S/V | 条件 | 先将旧evidence转成 `evidence_span`，再重写引用 |
| v0.3裸字符串、裸布尔或枚举 | 相应 `reported_text`、`reported_boolean`或 `reported_group` | S | 人工 | 必须建立claim和原文证据；不能只把值装进包装对象而没有来源文字 |

### 5.2 缺失状态

v0.3的 `missingReason` 应映射到v1 `missing_value.reason`，但须重新判断语义：

```text
not_reported
not_applicable
unavailable
illegible
ambiguous_in_source
conflicting_in_source
not_yet_extracted
explicitly_unknown_by_authors
```

特别注意：

- `not_yet_extracted` 是迁移/提取工作未完成，不是作者未报告；
- `explicitly_unknown_by_authors` 必须有原文证据；
- v0.3的通用 `unknown` 枚举不能一律转成 `explicitly_unknown_by_authors`；多数情况应人工判断为来源未说明、原文歧义或旧Schema占位值。
- v0.3字段为空或省略，只能说明“旧记录没有值”。迁移程序必须通过v1的 `source_report.coverage` 分别填写 `source_availability` 与 `extraction_progress`；在没有回看文献前，绝不能把旧空值自动写成 `not_reported`。
- v1 的 `reported_fraction` 不会截断异常值。若旧记录曾把百分数强制归一化或把异常值裁剪到0–1，必须回到 `reported_text` 恢复作者实际数值；物理异常由语义审核标记，不能在迁移时静默修正。

coverage 必须补齐13个维度：polymer_identity、samples、phases、diffraction、indexing、unit_cell、symmetry、polymer_chain、structure_models、structure_solution、refinement、source_computation、supporting_evidence。旧版没有独立结构解析或作者计算覆盖状态时，必须回源或标成尚未提取，不能从数组为空自动推断not_reported。

## 6. 文献、附件和证据

### 6.1 `document` → `primary_document` / `associated_resources`

| v0.3字段 | v1字段 | 自动性 | 风险 |
|---|---|---:|---|
| `document_id` | `document_id`或关联资源的 `resource_id` | 条件 | 先决定哪一个是主文献；补充材料不再使用独立document对象 |
| `document_type` | `primary_document.document_type` | 条件 | 文献是否准入属于Schema之前的策略；迁移不应借机改变来源类型 |
| `title` | 同名 | 直接 | 保留原文标题 |
| `authors[]`字符串 | `authors[].display_name` | 直接 | 不应自动拆分 `given_names/family_name`，尤其是中文姓名和复姓 |
| `journal_or_publisher` | `journal`或`publisher` | 人工 | 一个旧字段混合两种语义 |
| `pages` | `page_first`、`page_last`、`article_number`、`reported_pages_text` | 人工 | 文章号、页码范围和特殊编号不可仅靠连字符机械判断 |
| `doi/uri/language/citation_text` | 同语义字段 | 条件 | DOI格式和URI需重新验证 |
| `artifacts` | 主文献 `source_artifact`、关联资源 `artifact`或 `source_report.artifacts` | 必须拆 | 根据文件实际角色和归属拆分 |

主文献 `title` 必须是真实题名字符串。关联补充材料或勘误若没有独立正式题名，其 `title` 应使用带证据或说明的 `missing_value`，不能用文件名或整理者自拟名称冒充来源题名。

### 6.2 `artifact`

v1新增必填 `global_id` 和 `origin`。`origin`不能仅由文件扩展名推断：

- 作者/出版方提供：`source_provided`；
- 项目从PDF转录或数字化生成：`extractor_generated`。

对 `source_provided` 文件，应补 `source_document_or_resource_id`，明确它来自主文献、补充材料还是勘误；对 `extractor_generated` 文件，应尽量补 `derived_from_artifact_ids`，指向直接输入附件。`restricted` 表示文件存在但当前访问受限，不得迁成 `not_reported`。

主要角色可按下表初步映射：

| v0.3 `role` | v1建议 | 自动性 |
|---|---|---:|
| `source_document` | `primary_document`、`supplementary_document`或`correction_document` | 人工 |
| `raw_diffraction_data` | `raw_diffraction_data` | 条件 |
| `calibrated_diffraction_data` / `primary_diffraction_data` | `processed_diffraction_data` | 人工 |
| `integrated_profile` / `difference_profile` | `profile_data` | 条件 |
| `reflection_file` | `reflection_table` | 条件 |
| `peak_list` | `source_table`或`other` | 人工 |
| `coordinate_model` | `coordinate_table`或`other` | 人工 |
| `calculation_input/output` | 同名角色 | 条件 |
| `reported_cif` | 不作为v1来源证据自动迁移 | 禁止 |
| `refinement_input/output`、`validation_report` | `other`并在description说明，或历史迁移扩展 | 人工 |

用户已经把CIF排除在本项目正式来源范围之外。因此旧 `reported_cif` 可作为迁移审计中的“未纳入资源”保留哈希和旧路径，但不能成为v1来源主张的证据。

### 6.3 `evidence` → `evidence_span` + `claim_meta`

| v0.3字段 | v1去向 | 自动性 | 风险 |
|---|---|---:|---|
| `evidence_id` | `evidence_span_id` | 直接 | 仍需生成全局ID |
| `document_id` | `evidence_span.source_artifact_id` | 人工 | v1指向承载证据的具体artifact，不再仅指文献对象 |
| `claim_path` | 用于定位迁移目标，迁移后改由嵌入claim关联 | 人工 | 数组重排后JSON Pointer失效；必须解析旧路径并记录legacy→new ID映射 |
| `location` | `locator` | 条件 | 页码、表格、行列可直迁；bounding box需补坐标单位、原点和格式 |
| `reported_text` | `verbatim_text`，并按需进入各 `reported_*` 的 `reported_text` | 条件 | 一个证据片段可能支持多个字段，不能把整段文字机械复制成每个数值的原始词元 |
| `extraction_method` | `capture_method` | 条件 | `manual/ocr/rule_based/llm`可映射；`imported_cif/imported_database/calculated`不得成为来源证据 |
| `extractor` | `extraction_agents[]`及 `extractor_agent_ids` | 人工 | v1要求agent类型、名称及可选版本；旧自由字符串可能无法拆分 |
| `extraction_confidence` | `review.extraction_confidence` | 直接 | 不能转成scientific uncertainty |
| `review_status/reviewer/reviewed_at` | `review`及必要的 `review_events[]` | 条件 | 高风险字段须新建风险分级审核事件 |
| `ambiguity_note` | 同语义字段 | 直接 | 若涉及冲突，还需建立 `conflict_set` |
| `artifact_id` | `artifact_id` | 条件 | 检查目标附件已迁移且ID有效 |

旧 `extraction_method = calculated` 应按其实际产生过程迁入D层；`imported_database`和`imported_cif`不得伪装成正文或补充材料证据。

## 7. 聚合物化学身份与样品

### 7.1 `polymerEntity` → `source_polymer_entity` + 规范化层

| v0.3字段 | v1去向 | 层 | 自动性 | 风险 |
|---|---|---:|---:|---|
| `polymer_entity_id` | `polymer_id` | M/S | 直接 | 生成全局ID并重写所有引用 |
| `primary_name` | `reported_names[]` | S | 条件 | 必须是作者实际使用的名称 |
| `synonyms` | `reported_names[]`或`reported_abbreviations[]` | S/N | 人工 | 只有文献出现过的别名进入S层；项目词表别名进入规范实体注册表 |
| 空名称且文献确实讨论了该聚合物对象 | `identity_missing` | S | 条件 | 只能在核查来源后填写明确缺失原因；不能把旧版空字符串自动解释为 `not_reported` |
| `polymer_family` | 作者明确报告时进入 `reported_polymer_family`；项目分类进入 `canonical_entity_links` | S/N | 人工 | 必须区分作者家族用语与项目规范分类，不能相互覆盖 |
| `composition_type` | 不迁移 | — | 人工审核 | v1当前范围仅接受具有一种明确组成重复单元的单一有机均聚物；共聚物或共混物记录应标为超出范围 |
| `repeat_unit_formula`、`repeat_unit_molar_mass` | 同语义source字段 | S | 条件 | 只有作者明确报告才进入S层；项目按常识计算的质量进入D层 |
| `repeat_unit_representations` | `source_chemical_representations` | S | 条件 | 只有正文/补充材料实际给出的结构；需要生成representation ID/global ID/claim |
| 项目标准重复单元 | `normalization_layer.project_reference_chemical_models` | N | 人工 | 仅限身份无歧义的常见均聚物；必须生成source_polymer_id、经人工审核的canonical_entity_link_id、canonical_polymer_global_id、固定eligibility_scope及可读eligibility_basis，并保持两个非来源护栏为true |
| `components` | 不迁移 | — | 人工审核 | 该旧字段用于共聚组成时超出v1当前范围；溶剂、客体、反离子或添加剂应按其真实语义迁入 `phase_state.crystal_components` |
| `chain_topology` | 同名source字段 | S | 条件 | 不能根据常见聚合物自动填充 |
| `sequence_type` | 不迁移 | — | 人工审核 | 共聚序列超出v1当前范围；立构与区域连接信息分别迁入 `tacticity`、`regioregularity` 或 `stereochemical_description` |
| `tacticity` | 同名 `reported_group` | S | 条件 | 保存作者原文和解析字段 |
| `regioregularity`、`stereochemical_description`、`isotopic_labeling`、`charge_and_counterions`、`end_groups` | 同语义source字段 | S | 条件 | 每项需证明来自文献 |

如果v0.3仅凭聚合物名称补全了重复单元，迁移时应把名称保留在S层，并先人工确认它是否为身份无歧义的常见均聚物。只有满足资格、建立来源聚合物→已审核规范实体链接→规范聚合物的完整链条后，标准结构才能进入N层；否则删除当前断言并保留为待审核线索。任何情况下都不能继续把补全结构当作作者报告。

迁移生成的 `project_reference_chemical_model` 应按v1字段顺序填写：reference_model_id、global_id、source_polymer_id、canonical_entity_link_id、canonical_polymer_global_id、eligibility_scope、eligibility_basis、representation_type、representation、connection_atom_labels、stereochemical_scope、registry、project_reference_only、not_reported_by_source、review。除两个可选描述字段外，不能仅靠旧重复单元字符串补足这些资格与审核信息。

### 7.2 `sample` → `source_sample`

| v0.3字段 | v1字段 | 自动性 | 说明 |
|---|---|---:|---|
| `sample_id` | 同名 | 直接 | 生成全局ID |
| `polymer_entity_ids` | `polymer_ids` | 直接 | 使用新的ID映射表 |
| `label` | `reported_label` | 条件 | 必须包装为来源主张 |
| `sample_form` | 同名，类型为 `reported_text`或 `missing_value` | 人工 | 旧`unknown`不能直接成为作者明确未知 |
| `molecular_weight_number_average` | `number_average_molar_mass` | 条件 | 保留原单位与科学不确定度 |
| `molecular_weight_weight_average` | `weight_average_molar_mass` | 条件 | 同上 |
| `dispersity`、`branching_description`、`additives`、`preparation_history`、`draw_ratio`、`crystallinity`、`bulk_density` | 同语义字段 | 条件 | 全部转换为 `reported_*` 结构并建claim |
| `phase_ids` | 删除反向数组；由 `source_phase.sample_ids` 与 `phase_state.sample_ids` 表达 | M | 人工 | 检查双向关系是否一致，不得只选一方 |
| `evidence_refs` | 拆到各字段 `claim_meta.evidence_span_ids` | S/V | 人工 | 样品级总证据通常不足以支持每个关键数值 |
| `notes` | `notes` (`reported_group`) | S | 条件 | 整理者备注不能迁入此字段 |

`preparationStep` 需要新增 `step_id`。旧description、conditions、duration和rate应共享或分别建立claim，具体粒度由原文组织方式决定。

## 8. phase、phase_state 与晶体学对象

### 8.1 `phase`拆分规则

| v0.3 `phase`字段 | v1去向 | 层 | 自动性 | 风险 |
|---|---|---:|---:|---|
| `phase_id` | `source_phase.phase_id` | M/S | 直接 | 生成全局ID |
| `polymer_entity_ids` | `source_phase.polymer_ids` | M | 直接 | 重写ID |
| `sample_ids` | `source_phase.sample_ids`和 `phase_state.sample_ids` | M | 条件 | v1要求非空；原文未区分样品时需建立“来源未细分样品”对象，不能虚构制备信息 |
| `phase_type` | `reported_phase_type` | S | 条件 | 需恢复作者词语，不仅复制规范枚举 |
| `form_label` | `reported_label` | S | 条件 | 原始α、I、orthorhombic等写法不规范化覆盖 |
| `normalized_form` | `normalization_layer.canonical_entity_links` | N | 人工 | 必须标为项目映射，不得进入 `reported_label` |
| `phase_description` | `reported_description` | S | 条件 | 使用 `reported_group` |
| `stability` | `reported_stability` | S | 条件 | v0.3 `unknown`需判断是否作者明确未知 |
| `phase_fraction` | `phase_state.reported_phase_fraction` | S | 必须拆 | 相分数属于具体样品和条件状态 |
| `conditions` | `phase_state.conditions` | S | 必须拆 | 不同条件生成不同state；缺失不等于常温常压 |
| `unit_cell` | `source_report.unit_cells[]` | S/N/D | 必须拆 | 链接 `phase_state_id`，并按 `cell_origin`重新分层 |
| `symmetry` | `source_report.symmetry_assignments[]` | S/N/D | 必须拆 | 非标准setting原值保留，标准化变换另存N/D层 |
| `polymer_crystal_features` | 同名顶层数组 | S | 必须拆 | 链接phase_state并生成feature_set ID/global ID |
| `density_measurements` | `density_observations[]`或D层 | S/D | 必须拆 | 先区分作者报告、作者计算和项目计算 |
| `morphology` | `morphology_observations[]` | S | 必须拆 | 关联phase_state；层片折叠不能混入晶胞内周期链模型 |
| `evidence_refs` | 各字段claim | S/V | 必须拆 | 不能用一条phase证据代替所有晶胞和空间群证据 |

### 8.2 如何建立 `phase_state`

建议以以下组合建立状态：

```text
phase_id
+ sample_ids
+ 来源明确报告的温度/压力/湿度/气氛/时间阶段/应变/应力/电磁场/机械载荷
```

迁移时应同时检查v0.3 `phase.conditions`、`unit_cell.conditions`、`density_measurement.conditions`和实验条件。只有来源明确表明它们属于同一状态时才能合并。

若旧记录含晶相化学式、式量、Z′、结晶水、溶剂、客体、反离子或添加剂，应迁入 `phase_state.reported_crystal_formula`、`reported_formula_mass`、`z_prime` 和 `crystal_components`。每个 crystal_component 生成 component_id/global_id；不得把聚合物重复单元公式自动当成完整晶相化学式，也不得按常识补组分。

不得进行以下自动操作：

- 把未报告条件填成室温常压；
- 仅因晶胞相同而合并两个温度状态；
- 仅因相名相同而合并不同样品；
- 把实验采集条件自动当作样品制备条件。

### 8.3 `unitCell` → `unit_cell`

| v0.3字段/值 | v1去向 | 层 | 自动性 | 说明 |
|---|---|---:|---:|---|
| `cell_status=complete` | `reported_completeness` | S | 人工 | 只有六参数均明确写出时用 `all_six_explicitly_reported`；若角由晶系隐含，用 `metric_reconstructable_from_reported_symmetry` |
| `partial` | `partial` | S | 条件 | 保留已报告参数，禁止自动补入来源字段 |
| `candidate` | `author_disposition=candidate` | S | 条件 | 同时需要status依据claim |
| `unknown` | `reported_completeness=ambiguous`或缺失状态 | S/V | 人工 | 旧占位值含义不足 |
| `cell_origin=reported/indexed/refined` | `reported_determination_context`、`author_disposition`及关联过程 | S | 人工 | `reported`不等于作者接受；`refined`也要关联refinement证据 |
| `cell_origin=reindexed/calculated/dft_optimized` | N或D层，若为作者操作则另建source process | S/N/D | 人工 | 先判断执行者和文献是否明确报告 |
| 六参数、体积、晶系、Bravais格 | 同语义source字段 | S | 条件 | 每个值单独claim；作者未写的角不能补入S层 |
| `setting_label` | `reported_setting` | S | 条件 | 保留原字符串 |
| `conditions` | `phase_state.conditions` | S | 必须拆 | 与其他状态条件核对 |
| `transformation_to_standard` | `normalization_event.transformation`或 `derivation_event.transformation` | N/D | 人工 | 记录矩阵、平移、可逆性、输入输出；不得覆盖原cell |

v1 `unit_cell`还要求 `unit_cell_id`、`global_id`、`phase_state_id`、`author_disposition`和 `status_basis_claim_ids`，均需在迁移时生成或人工确认。

### 8.4 `symmetry` / `spaceGroup`

| v0.3字段 | v1去向 | 自动性 | 风险 |
|---|---|---:|---|
| `assignment_status=reported` | `accepted_by_source`或`candidate_only` | 人工 | “文献报告过”不等于作者最终接受 |
| `inferred/reassigned` | S、N或D层 | 人工 | 必须判断是作者推断、提取者推断还是项目标准化 |
| `ambiguous` | `ambiguous_in_source` | 条件 | 候选空间群需全部保留 |
| `unknown` | 缺失/歧义 | 人工 | 不自动转成作者明确未知 |
| `space_group` | `accepted_space_group` | 条件 | 仅在作者明确接受时 |
| `candidate_space_groups` | 同名 | 条件 | 每个候选保留来源claim |
| `name_hm_alt` | `name_hm` | S | 条件 | 保留作者字符串，不静默改setting |
| IT编号、Hall符号、setting、origin、unique axis、对称操作 | 同语义字段 | S | 条件 | 只有作者报告才进入S层；由符号查表所得值属于N/D层 |
| `assignment_confidence` | 不直接映射为科学置信度 | V | 人工 | 判断它是作者置信度还是提取者置信度；后者放review |
| `assignment_rationale` | `reported_rationale` | S | 条件 | 建立 `reported_group` |
| `transformation_to_standard` | normalization/derivation event | N/D | 人工 | 见晶胞setting规则 |

若原文确实讨论空间群却未给可解析的名称、编号、Hall符号或对称操作，应迁为 `identifier_missing` 并保留缺失理由。只有 setting 的旧对象不能自动升级成已识别的 space_group。

### 8.5 聚合物链、密度和形貌

- `polymerCrystalFeatures`字段总体映射到 `source_report.polymer_crystal_features[]`，但必须新增 `feature_set_id/global_id/phase_state_id`，并给每个来源值建立claim。
- `periodicBond`在v1中必须新增 bond_id/global_id 并带独立 `claim`。v0.3只有模型级或特征级证据时不能自动断言周期键；需回原文确认。
- `disorderFeature`需新增 `disorder_id/global_id`；`modeled`迁入 `reported_boolean`，不能从描述自动推断。
- `densityMeasurement.density_type=crystal_calculated`必须结合 `status`和证据判断：作者计算时映射为 `crystal_calculated_by_source`，项目计算时进入D层。
- `densityMeasurement.status=calculated`没有说明计算者，属于高风险字段，禁止仅靠枚举自动分层。
- `morphology`拆成独立 `morphology_observation`并关联phase_state；`fold_description`描述层片/表面链折叠，不应转成 `periodic_bonds`或晶胞内链构象。

## 9. 实验、数据集与指标化

### 9.1 `experiment`

| v0.3字段 | v1去向 | 自动性 | 风险 |
|---|---|---:|---|
| `experiment_id` | 同名 | 直接 | 生成global ID |
| `sample_id` | `sample_ids[]` | 直接 | 重写为数组 |
| `technique=xray/neutron/electron_diffraction` | `diffraction_experiments[].probe` | 条件 | 还需根据geometry映射experiment_type |
| `solid_state_nmr/spectroscopy/density_measurement` | `supporting_observations[]` | 人工 | 光谱必须区分IR、Raman或other；需填写structural_relevance |
| `geometry` | `experiment_type`和来源 `geometry` | 人工 | v0.3把受控分类和作者几何描述混合；v1二者分开 |
| `availability` | 数据集availability、缺失状态或notes | 人工 | v1实验对象没有同名字段，不应随意丢弃 |
| `probe_source` | 同名 | 条件 | `not_reported`需与旧`other`区分 |
| `facility/beamline` | 同名来源字段 | 条件 | 只保存论文明确报告的设施和束线；不能从仪器网页或 DOI 元数据外推 |
| `wavelength/energy/exposure_time` | 同名 `reported_quantity` | S | 条件 | 必须有原单位、文本和claim |
| `instrument` | `instrument` (`reported_group`) | S | 人工 | 旧结构化字段可放 `parsed_fields`，但共同原文必须存在 |
| `detector` | v1 `detector` | S | 条件 | 制造商和型号合并为 `make_model`时不得丢失原文 |
| `calibration_standard` | `calibration` | S | 条件 | 使用reported_group |
| `sample_geometry` | `sample_mounting`或geometry | S | 人工 | 根据语义拆分 |
| `sample_orientation` | 同名 | S | 条件 | reported_group |
| `scan_description/corrections` | 采集扫描进入 `scan_description`；处理修正进入 `data_processing` 或 dataset reduction | S | 人工 | 需要判断描述的是采集还是后处理 |
| `artifacts` | `source_report.artifacts`并由dataset引用 | M/S | 必须拆 | 避免在多个对象重复嵌入同一附件 |

只有来源明确把实验与某一物相状态关联时，才设置 `phase_state_ids`。

### 9.2 `dataset`

建议的数据类型映射：

| v0.3 `data_kind` | v1 `dataset_type` | 自动性 |
|---|---|---:|
| `peak_list` | `peak_list` | 直接 |
| `structure_factors` | `structure_factor_table` | 条件 |
| `integrated_reflections` | `reflection_table`或`indexed_reflections` | 人工 |
| `powder_profile` | `one_dimensional_profile` | 条件 |
| `detector_images` / `fiber_pattern_2d` | `two_dimensional_pattern` | 条件 |
| `other` | `other_reported_table`或扩展 | 人工 |

其他字段：

- `experiment_id`直接引用迁移后的衍射实验；若旧实验变成 `supporting_observation`，需人工判断数据集是否仍适用v1 dataset。
- `phase_ids`必须转换成 `phase_state_ids`，不能只凭phase ID自动选择温度状态。
- `processing_level=raw`可映射为`raw`；`calibrated/corrected`通常为`corrected`；`integrated`为`integrated`；`merged/reported_summary`需人工判断为`reduced/mixed/unknown`或仅描述。
- `availability`须转换为 `inline/artifact/described_only/unavailable/not_reported`，并与实际附件一致。
- `source_origin`是v1新增关键字段：必须区分 `source_machine_readable`、`direct_text`、`table_transcription`、`ocr_table`和 `digitized_from_figure`。
- `source_origin=digitized_from_figure`时必须生成或链接 `figure_digitization`，并把其ID写入dataset的 `digitization_ids`；只有digitization uncertainty而没有方法、标定和审核谱系不够。
- `uncertainties_available=true`不能生成具体scientific uncertainty；它只能作为来源说明或完整性提示。
- `resolution_min_d`、`completeness`、`redundancy`、`mean_i_over_sigma`和`r_int`均有直接字段；每个来源数值仍须保留自己的claim、原文和不确定度。
- `corrections`与`integration_software`迁入 `data_reduction_description`及相关software信息时，需要保留来源文字。

### 9.3 reflection与profile point

v1中的每条数据需要稳定 `datum_id`，而h、k、l及每个强度值均改为 `reported_*`。迁移时：

- 给每个反射和profile point生成稳定ID；
- h、k、l分别生成claim，可以共享同一表格行 `evidence_span`；
- 保留量的原单位和科学不确定度；
- `included=false`不能只被删除，应迁移 `exclusion_reason`；
- v0.3 `included=true`不自动等于v1某个作者报告状态；
- v0.3 `profilePoint`缺少每个值的单位和证据时，不能机械转成v1 `reported_quantity`，应回源补提或改为附件＋provenance sidecar。

### 9.4 `indexingRecord`

迁移步骤：

1. 为每个 `indexingCandidate.unit_cell`创建独立v1 `unit_cell`；
2. 给候选设置 `unit_cell_id`，必要时设置 `symmetry_id`；
3. 将 `phase_id`解析到具体 `phase_state_id`；
4. 根据作者证据设置每个候选的 `author_disposition`；
5. 把M20、F20、indexed/unindexed count和score保存在 `figure_of_merit.parsed_fields`；
6. 将 `selection_rationale`或失败原因放入 `selection_or_rejection_reason`/`author_conclusion`；
7. 为结果及每个候选建立 `status_basis_claim_ids`，指向作者接受、拒绝、未决或失败表述的claim；
8. 保存所有候选和失败结果。

v0.3 `status=reported`只说明作者报告过指标化，不能自动映射成 `accepted_solution`。只有存在作者明确选择及依据时才可如此映射；否则为 `candidates_only`或 `ambiguous`。`reported_failure` 可以在作者只报告失败而未列出任何候选时不含 `candidates`；不能为了形式完整而虚构一个失败晶胞。

## 10. 原子模型、结构解析和精修

### 10.1 `structureModel`

| v0.3字段 | v1去向 | 自动性 | 风险 |
|---|---|---:|---|
| `model_id` | 同名 | 直接 | 生成global ID |
| `phase_id` | `phase_state_id` | 人工 | 必须选择具体样品和条件状态 |
| `model_origin` | 拆成 `model_role`、`author_disposition`、`capture_origin`，必要时转D层 | 必须人工 | 旧字段把“来源、处理方法和科学角色”混在一起 |
| `reported` | capture origin根据表格/机器文件/正文决定 | 人工 | 不能自动判断是否被作者接受 |
| `digitized` | `capture_origin=digitized_from_figure` | 条件 | 必须有 `figure_digitization`和digitization uncertainty |
| `reconstructed` | D层或人工捕获说明 | 人工 | 若为整理者重建，不得进入source model；若是对作者描述的直接转录，需证据 |
| `solved/refined` | `model_role=accepted_solution/refined` | 人工 | capture origin仍需另判，且要有作者状态证据 |
| `predicted/dft_optimized` | S层作者模型＋source computation，或D层项目结果 | 人工 | 执行者不同决定数据层 |
| `model_completeness`、`coordinate_type`、`coordinate_scope` | 同语义字段 | 条件 | coordinate_type可为fractional、cartesian、cylindrical、helical、internal、mixed或unknown；不能随意升级完整度 |
| 圆柱、螺旋、内坐标约定 | `coordinate_convention`及对应坐标对象 | 人工 | 必须保留作者的轴、角度、手性、相位或内坐标定义；不清楚时用missing_value，不能强转为分数坐标 |
| `atom_sites` | 同名数组 | 条件 | 每个站点需新增 `atom_site_id`、`global_id`、`site_representation`、必要的逐站点coordinate_type及字段claim |
| 普通连接 | `bonds` | 人工 | 每条普通键新增bond_id/global_id及claim；不得与周期键混在一起 |
| `periodic_bonds` | 同名 | 人工 | 每条周期键新增bond_id/global_id、cell_translation及claim，不能从坐标自动生成后称为来源报告 |
| 来源化学表示对应 | `source_chemical_representation_ids` | 人工 | 只引用确实与模型标签或连接表对应的source_chemical_representation，不能指向项目参考结构冒充来源 |
| `hydrogen_treatment` | 同名来源字段 | 条件 | v1用reported_text或missing_value；保留作者原说法 |
| `disorder_model` | `disorder_model_ids`及独立disorder对象 | 人工 | 旧内嵌结构需拆分并生成ID |
| `setting_description` | `reported_setting_description` | S | 条件 | 保留reported group |
| 图中数字化模型谱系 | `digitization_ids` | M/V | 条件 | capture_origin=digitized_from_figure时必需，并须解析到figure_digitization |
| `artifacts` | `artifact_ids` | M/S | 条件 | 先迁移附件 |

`atomSite`的特殊处理：

- 用“模型ID＋原标签＋顺序”生成稳定 `atom_site_id`，再生成独立global_id，并检查重复标签；
- v0.3没有 `site_representation`，不能默认所有站点都是普通atom，历史聚合物模型可能使用united atom或pseudoatom；
- `type_symbol`、x/y/z、occupancy、Wyckoff、multiplicity及每个ADP分量都需要来源claim；
- v0.3 ADP在对象级保存一个 `unit`，v1每个ADP分量使用 `reported_numeric`：作者明确给单位时迁入 `reported_quantity`，未明确给单位或参数本来无量纲时迁入 `reported_number`，不得替作者补单位。Uiso/Biso写入isotropic；Ueq/Beq写入equivalent_isotropic并配套parameterization；Uij/Bij/beta_ij不得无公式互换；
- 迁移component_completeness时检查真实数值：all_six_explicitly_reported必须有六个真实分量，partial与symmetry_or_constraint_reconstructable至少有一个真实分量，values_not_reported必须有components_missing且不能同时保留真实数值；
- v0.3 `is_symmetry_unique`若没有直接证据，不应当成作者主张自动迁移。

每个来源模型还必须用 `status_basis_claim_ids` 连接支持其 `author_disposition` 的作者表述。不能仅依据模型在数组中的位置、文件名或迁移者判断，把它标成 accepted、preferred、rejected 或 failed。

### 10.2 `structureSolution`

| v0.3字段 | v1去向 | 自动性 | 风险 |
|---|---|---:|---|
| `solution_id` | 同名＋global ID | 直接 |  |
| `phase_id` | `phase_state_id` | 人工 | 选择具体状态 |
| `method` | `primary_method`和 `reported_method` | 人工 | v1既保存规范类别也保存作者方法原文 |
| `status=reported` | `reported_success`或`candidates_only` | 人工 | 有报告不等于成功 |
| `ambiguous/failed` | `ambiguous/reported_failure` | 条件 | 需作者原文证据 |
| `dataset_ids` | `input_dataset_ids` | 直接 | 重写ID |
| `polymer_entity_ids` | 通过关系或input models表达 | 人工 | v1 solution无同名字段；建立结构关系时勿丢失 |
| `search_variables`、算法、对称和链周期限制 | `reported_method`、`search_variables`、`objective_terms`或扩展 | 人工 | v1没有所有旧专用字段，须保留来源文字 |
| `independent_runs` | `independent_run_count` | 条件 | 需reported_integer claim |
| `candidates` | v1 candidates | 人工 | `accepted=false`不等于作者明确rejected，可能只是未选或未决 |
| `output_model_ids` | candidates/input-output关系 | 条件 | 所有模型必须存在 |
| `selected_model_id` | 同名 | 条件 | 必须属于候选集合且有作者选择证据 |
| `selection_rationale` | `author_conclusion`或候选reason | S | 条件 | reported_group |
| `computation_ids` | `relationships[]`连接source computation | M/S | 人工 | 不能用不存在的直接字段硬塞 |

旧 `objectiveTerm.value` 在v1 `objective_term`中没有独立同名字段。若它是候选最终目标值，放入 `candidate_model_result.objective_value`；若是方法定义的一部分，则保存在 `reported_definition.parsed_fields`或扩展中。

`structure_solution`本身和其中每个候选模型都要求 `status_basis_claim_ids`。`selected_model_id`只是结构引用，不能代替作者为什么选择它的证据claim。reported_success 必须指向选中模型，但若旧文献没有列候选，不能为了验证而制造 candidates；只有 candidates_only 才强制保留候选数组。

### 10.3 `refinement`

主要映射：

- `refinement_id` → 同名＋global ID；
- 单相 `phase_id` → `phase_state_ids[]`；多相联合精修把所有参与状态列入该数组，并按需要指定 `primary_phase_state_id`；
- `dataset_ids` → `input_dataset_ids`；
- `input_model_id/output_model_id` → `input_model_ids[]/output_model_ids[]`；
- `method` → `refinement_type`及 `reported_method`；
- `restraints[]`、`constraints[]`和 `fixed_parameters` → 统一的 `restraints_and_constraints[]`；
- `refinement_sequence` → v1 `reported_group`；
- profile、background、preferred orientation等模型 → 同语义来源字段；
- observation/parameter/restraint count → 同语义 `reported_integer`；
- fit statistics → v1 `fit_statistics`；
- `converged`和失败说明 → `status`及 `convergence_or_failure_description`。
- 多相逐相输出、相分数或拟合结果 → `phase_specific_results[]`；每项生成 `phase_result_id/global_id` 并链接具体phase_state。

高风险点：

1. v0.3 `status=reported`不能自动等于v1 `reported_success`；也可能只是 `method_only`、`reported_partial`或原文歧义。
2. v0.3分别定义restraint与constraint，v1合并后仍必须保留 `kind`，不可丢失软限制与硬约束的区别。
3. v0.3 `target_function`、`refined_parameters`、`parameter_correlations`现在均有同名 `reported_group` 字段；只有确有来源文字和claim时才迁移，不能把旧版项目概括冒充作者原文。
4. `r_f`应根据作者定义映射到 `r_factor`，不能仅凭名称猜测；`pawley_r_wp`和 `other_statistics`可进入 `custom_statistics`。
5. 所有拟合指标需各自claim；不能只引用整个精修段落的一条总证据。
6. 精修的成功、部分完成、失败或仅报告方法等 `status` 必须有 `status_basis_claim_ids`；程序“收敛”不能自动等同于作者接受最终结构。
7. v1不会因status为reported_success或reported_partial就强制要求output_model_ids或fit_statistics；缺项要忠实保留并交给完整性评价，不能从旧记录补造。reported_failure则必须迁移作者的失败描述。

### 10.4 `computation`

先回答两个问题：

1. 该计算是否由来源作者明确报告？
2. 该记录描述的是一个计算过程，还是项目后来从来源值推导出的单个结果？

若为作者报告的计算，迁入 `source_report.source_reported_computations`。v0.3 `calculation_type`只能作为purpose的候选映射：

```text
geometry_optimization → geometry_optimization
simulated_diffraction → diffraction_simulation
single_point_energy / free_energy → energy_evaluation（需人工确认）
csp_search / molecular_dynamics → conformation_search、model_comparison或other
phonon → other
```

`method_family`、参数、cell treatment、能量和收敛说明应保存在 `reported_method`与 `reported_results`中，并继续引用作者证据。

作者报告计算的 `author_disposition` 也必须由 `status_basis_claim_ids` 支撑，以区分作者接受、拒绝、作为备选保留、报告失败和未表态。计算上下文至少由 `phase_state_ids`、`polymer_ids`、`input_model_ids` 或 `output_model_ids` 之一表达：针对具体晶相的计算连接phase_state，只针对聚合物构象的作者计算可连接polymer，不能强造一个相状态。

若计算是整理者或迁移程序后来运行的，则按具体结果建立 `derivation_event`，如 `unit_cell_volume`、`density_calculation`、`setting_transformation`、`coordinate_transformation`、`diffraction_simulation`或 `energy_evaluation`。复杂模拟若v1 derivation不能完整表达，保留在命名空间扩展或独立计算系统中。

禁止仅根据v0.3 `status=reported`或 `method_family`判断数据层。

### 10.5 高级结构扩展

旧版中无法由普通三维晶胞、平均结构或常见无序字段表达的超空间群、非公度调制和复杂漫散射，可迁入 `advanced_extensions[]`。每项必须生成 `extension_id`、`global_id`，连接具体 `phase_state_id`，并用带 claim 的 `description` 保存作者原文。不要把普通空间群、坐标或精修信息塞入扩展来绕过核心字段。

## 11. 规范化与派生内容的识别

v0.3没有独立N/D层，因此迁移程序应主动扫描以下字段：

### 11.1 通常进入规范化层

- `phase.normalized_form`；
- 项目统一的polymer name/family；
- 单位转换后的数值；
- 空间群符号的纯排版规范；
- DOI、标识符和受控词表映射；
- 跨文献规范聚合物/晶型实体映射。

对应v1对象：

```text
canonical_entity_links
project_reference_chemical_models
normalization_events
```

### 11.2 通常进入派生层

- 由晶系补出的晶胞角；
- 计算晶胞体积和密度；
- 通过查表或科学判断得到的空间群；
- setting、晶胞和坐标变换；
- 氢原子重建；
- 模拟衍射、能量评价和项目周期链模型。

对应v1 `derivation_events`。每条记录必须有：

```text
inputs
assumptions
method及版本
outputs
uncertainty_propagation
review
not_reported_by_source = true
```

若无法证明某个旧字段属于哪一层，迁移程序应将其列入人工队列，而不是默认放入S层。

## 12. 冲突、关系和版本

### 12.1 建立冲突集

v0.3没有独立 `conflict_set`。迁移时应检测：

- 同一语义字段存在不同值；
- 正文与表格不一致；
- 主文献与补充材料不一致；
- 相同模型或晶胞出现多个版本；
- `review_status=conflicted`；
- 原始值与所谓normalized值相互矛盾。

所有来源值均保留为独立claim并加入 `conflict_sets[].claim_ids`。只有v0.3或原文明确提供选择依据时，才能建立 `conflict_selection`。数组顺序、最后出现的值或补充材料位置不能自动决定 `preferred_claim_id`。

### 12.2 建立关系

v0.3中通过ID数组隐含的关系在v1中有两种表达：

- 核心结构引用，例如phase_state→phase/sample、model→cell/symmetry；
- `relationships[]`中的来源、规范化或派生图关系。

每条relationship必须注明 `relationship_layer`。source_reported关系必须迁移 `basis_claim_ids`，normalized关系必须链接 `normalization_ids`，derived关系必须链接 `derivation_ids`；record_structural只表达记录内组织。项目判断的“同一晶型”不能写成 `source_reported`，缺少对应依据ID时也不能只改一个层级标签蒙混通过。

### 12.3 版本

迁移产生新的v1修订：

```text
revision_number = 1（对该v1记录而言）
revision_global_id = 本次迁移修订的全局唯一、不可变URI或URN
status = draft 或 machine_reviewed
created_at = 本次迁移时间
created_by = 迁移工具/人员
change_summary = "Migrated from PolyCryst v0.3"
```

同时应生成 `record_metadata.global_id` 作为这条逻辑记录跨后续修订保持不变的全局ID。上面是该v1记录的第1版，所以不需要 `previous_revision_global_id`；以后生成第2版或更高修订时，必须保留逻辑记录ID、创建新的 `revision_global_id`，并让 `previous_revision_global_id` 指向紧邻上一不可变修订的 `revision_global_id`。即使旧记录是 `released`，迁移结果在重新完成v1人工审核和语义验证前也不应自动设为 `released`。

建议在命名空间扩展或独立迁移日志保存：

```text
legacy_schema_version
legacy_record_id
legacy_record_checksum
migration_tool_version
migration_timestamp
legacy_json_pointer → v1 local/global ID
```

## 13. validation_report 的迁移

v0.3 `validation_report`只能作为历史记录，不能成为v1当前验证结论。

| v0.3内容 | v1处理 |
|---|---|
| `schema_valid` | 对v1记录重新运行Schema验证后生成 |
| `overall_status` | 不直接迁移；由新findings和开放严重问题决定 |
| `completeness.identity_ready`等布尔值 | 不直接迁移；按v1 profile生成多维 `assessments` |
| `overall_score` | 删除为现行指标；可作为历史迁移元数据保留 |
| `missing_critical_items` | 可作为人工复核线索，最终由v1 `readiness_item`重算 |
| `validationIssue` | 只有存在明确新规则映射时才转为 `semantic_finding`；否则保留历史附件 |
| `checkcif_status` | 作为历史说明或单独finding/扩展，不自动等同于v1整体有效 |

v1至少需要重新评估：

```text
source_fidelity
evidence_coverage
risk_review
minimum_scope_c
crystallographic_consistency
refinement_reproducibility
csp_source_input_complete
csp_energy_search_ready
csp_diffraction_guided_ready
ml_eligibility
kg_linkability
```

## 14. 推荐迁移算法

### 步骤1：冻结并登记旧记录

1. 以只读方式载入v0.3 JSON；
2. 计算SHA-256；
3. 使用v0.3 Schema验证并记录所有既有错误；
4. 保存源Schema版本、文件路径、哈希和迁移工具版本；
5. 不在原文件上就地修改。

### 步骤2：建立ID注册表

1. 收集所有旧局部ID；
2. 检测跨类型重复和悬空引用；
3. 为缺ID对象生成可读局部ID，例如atom site和phase state；
4. 使用稳定、可重复的规则生成URN/global ID；
5. 保存 `legacy_json_pointer → v1 ID` 映射；
6. 在迁移结束前保持ID冻结。

### 步骤3：确定文献包边界

1. 从 `documents[]`人工或按已审核规则选择唯一主文献；
2. 识别补充材料和勘误；
3. 多个独立论文拆成多个v1记录；
4. 迁移主文献和关联资源附件；
5. 记录未纳入来源，如旧CIF或数据库导入文件。

### 步骤4：先迁移附件、提取者和证据

1. 给每个artifact指定 `origin`、role和global ID；
2. 把旧extractor字符串转为 `extraction_agent`；
3. 将旧evidence转为 `evidence_span`；
4. 把document引用改成具体resource/artifact引用；
5. 修复bounding box约定；
6. 把不能成为来源证据的CIF、数据库和calculated记录移出S层。

### 步骤5：生成来源claim

对每个候选来源字段：

1. 解析旧 `claim_path`；
2. 确认值确实由正文或补充材料报告；
3. 选择正确 `reported_*` 类型；
4. 保留原值、原单位和原文词元；
5. 转换作者标准不确定度；
6. 生成 `claim_id/global_id`；
7. 关联 `evidence_span_ids`和review；
8. 对关键晶体学字段使用逐字段claim；
9. 对叙述信息使用 `reported_group`；
10. 缺失原文或证据时加入人工队列。

### 步骤6：迁移聚合物和样品

1. 迁移来源明确报告的名称、组成和样品信息；
2. 把项目规范名称移到N层；标准重复单元只有在满足unambiguous_common_homopolymer资格并建立完整身份链后才能迁入N层；
3. 对共聚组成、序列和立构信息不确定的记录保持未解析；
4. 修复sample/polymer引用；
5. 对缺少sample对象但phase必须引用sample的旧记录，人工建立“来源未细分样品”对象并明确缺失原因。

### 步骤7：拆分phase和phase_state

1. 保留作者原phase标签；
2. 收集phase、cell、density、experiment中的条件；
3. 按phase＋sample＋明确条件建立state；
4. 把相分数和状态条件迁入phase_state；
5. 把cell、symmetry、chain features、density、morphology和model拆成平行对象；
6. 给每个对象设置phase_state_id；
7. 不自动补室温常压。

### 步骤8：迁移实验、数据和指标化

1. 把衍射实验与辅助结构观察分开；
2. 规范映射dataset type，但保留作者描述；
3. 区分source machine-readable、表格转录、OCR和图像数字化；
4. 为大型数据表建立artifact和provenance sidecar；
5. 给反射/profile datum生成ID和证据；
6. 把候选unit cell拆出并保留全部候选；
7. 依据作者证据设置候选处置状态。

### 步骤9：迁移模型和过程谱系

1. 为每个模型确定phase state、cell和symmetry；
2. 拆分model role、capture origin和author disposition；
3. 确定site representation并补ID；
4. 把structure solution、refinement和source computation连接到输入/输出数据和模型；
5. 保留候选、被拒绝、失败和未决结果；
6. 把项目重建、DFT优化和模拟结果路由到D层或外部计算记录。

### 步骤10：建立N/D层

1. 建立polymer/phase规范实体链接；
2. 仅为身份无歧义的常见均聚物建立项目参考重复单元，并记录source_polymer、人工审核的canonical link和eligibility basis；
3. 把单位转换和符号规范化写成 `normalization_event`；
4. 把体积、密度、隐含角、setting和坐标变换写成 `derivation_event`；
5. 记录输入、规则/方法版本、输出和不确定度传播；
6. 所有输出设置 `not_reported_by_source=true`。

### 步骤11：检测冲突并建立关系

1. 对同一subject/predicate的来源claim做冲突检测；
2. 区分数值冲突、单位冲突、assignment冲突及正文—补充材料冲突；
3. 保留所有claim；
4. 只有存在依据时迁移/建立preferred选择；
5. 建立包内结构关系及跨文献规范关系。

### 步骤12：重新验证和发布

1. 使用v1单文件Schema验证；
2. 运行ID、证据、晶胞、空间群、坐标、周期连接等语义规则；
3. 运行风险分级人工审核；
4. 生成全新的 `validation_report`和各用途assessment；
5. 无开放fatal/error且关键风险完成复核后，才将revision设为released；
6. 保留旧记录、迁移日志和新记录三者的哈希。

## 15. 人工复核清单

### 15.1 文献包与证据

- [ ] 已选定唯一主文献，其他独立论文已拆包；
- [ ] 补充材料和勘误关系正确；
- [ ] 每个source claim都能定位到主文献或明确关联的补充材料、勘误；
- [ ] `reported_text`是来源原文，不是程序格式化字符串；
- [ ] `artifact.origin`正确，项目生成文件没有被标成原始数据；
- [ ] 来源artifact能解析到正确的document/resource，项目生成artifact保留直接输入文件谱系；
- [ ] 旧CIF、数据库导入和calculated evidence未进入S层；
- [ ] bounding box坐标单位、原点和页尺寸明确；
- [ ] 高风险OCR、LLM和图像数字化结果已人工确认。

### 15.2 化学身份与样品

- [ ] 作者名称、项目规范名称和项目参考重复单元三者已分层；每个参考模型都满足常见均聚物资格并有完整、已审核的身份链；
- [ ] 共聚组成、序列、立构和区域规整性没有按常识强行补全；
- [ ] 每个sample与正确polymer关联；
- [ ] sample form、制备条件和分子量均保留原单位及原文；
- [ ] “unknown”已逐项判断，而非统一转成作者明确未知。

### 15.3 phase_state与晶体学

- [ ] 每个phase state对应明确的phase、sample和条件集合；
- [ ] 不同温度、压力、时间和样品未被错误合并；
- [ ] 晶相化学式、式量、Z′及客体/溶剂/反离子等组分只按来源迁移；
- [ ] 未报告条件没有被填成室温常压；
- [ ] 每个cell、symmetry、density、feature和model指向正确phase_state；
- [ ] v0.3全局claim_level已按phase重新判定；
- [ ] 六个晶胞参数中哪些是作者明确报告、哪些是晶系隐含已经分开；
- [ ] 候选晶胞和候选空间群全部保留；
- [ ] 原文缺少空间群标识时使用identifier_missing，而非从setting补出标识；
- [ ] 非标准setting原值、变换矩阵和输出setting均保存；
- [ ] 作者计算密度与项目重算密度已分层；
- [ ] 周期键有直接来源claim，未从坐标静默推断。

### 15.4 实验与数据

- [ ] 衍射实验和辅助结构证据已正确分类；
- [ ] dataset `source_origin`与实际提取方式一致；
- [ ] 图中数字化dataset和model均链接digitization_ids；
- [ ] phase_id已正确解析到phase_state_id；
- [ ] intensity、F和F²语义没有混淆；
- [ ] fraction与percent标度已根据原文确认；
- [ ] 每个反射的hkl、强度和排除状态可追溯；
- [ ] 图中数字化值具有标定、方法、误差和人工审核；
- [ ] 旧profile point缺少单位或证据时没有被伪装成完整inline数据。

### 15.5 模型、解析、精修和计算

- [ ] 每个模型已拆分 `model_role`、`author_disposition`和 `capture_origin`；
- [ ] v0.3 `model_origin`没有被一对一机械映射；
- [ ] atom/united atom/pseudoatom已人工确认；
- [ ] 分数、笛卡尔、圆柱、螺旋、内坐标和混合坐标的约定均正确保留；
- [ ] 每个坐标、occupancy和ADP分量有独立claim；
- [ ] Uiso/Biso、Ueq/Beq及Uij/Bij/beta_ij参数化、单位和完整度迁移正确；
- [ ] 普通键和周期键分开，均具有local/global ID和来源claim，来源化学表示引用可解析；
- [ ] 候选、未决、拒绝与过程失败没有混成二元正负标签；
- [ ] `accepted=false`没有自动转成rejected；
- [ ] refinement的软restraint、硬constraint和fixed parameter保持区别；
- [ ] 多相精修列出所有phase_state，并为逐相结果生成phase_result_id/global_id；
- [ ] 拟合统计量定义与作者含义相符；
- [ ] 作者计算与项目后来运行的计算已严格分层；
- [ ] 作者计算按实际上下文关联phase_state或polymer，没有虚构状态；
- [ ] input/output model和dataset引用无悬空或循环。

### 15.6 冲突、版本与验证

- [ ] 正文、表格、补充材料和勘误之间的冲突均建立conflict set；
- [ ] 解释性preferred值没有覆盖其他claim；
- [ ] machine suggested与human confirmed已区分；
- [ ] v0.3旧验证报告仅作为历史记录；
- [ ] v1 validation report已重新生成；
- [ ] 所有对象ID唯一、引用可解析；
- [ ] released旧记录没有未经复核直接保持released；
- [ ] 旧文件、新文件和迁移日志均有校验值。

## 16. 禁止自动迁移的典型情况

以下情况应直接进入人工队列：

1. v0.3值没有 `reported_text`且没有可定位证据；
2. `normalized_form`、规范polymer name或标准重复单元来源不明，或参考重复单元缺少source_polymer/canonical link/eligibility basis；
3. `cell_origin`为 `calculated/dft_optimized/reindexed`但不知道执行者；
4. symmetry为 `inferred/reassigned`但不知道是作者还是项目判断；
5. 一个phase对应多个样品或条件，但旧记录只有一个嵌套cell/model；
6. 多document记录无法识别主文献和补充材料；
7. evidence来自CIF、数据库或`calculated`；
8. `model_origin=reconstructed/predicted/dft_optimized`；
9. v0.3 candidate只有 `accepted=false`，没有作者否定理由；
10. 数据集的intensity/F/F²或fraction/percent语义不清；
11. 原子站点可能是united atom或pseudoatom；
12. 非标准setting没有完整变换约定；
13. v0.3验证总分、publication_ready或claim_level需要复制到v1；
14. 冲突值只有数组顺序，没有作者或人工选择依据。

## 17. 迁移完成标准

只有同时满足以下条件，才可认为一条记录完成v1迁移：

- v1 JSON Schema验证通过；
- 所有局部和全局ID唯一且引用完整；
- 每个来源值可追溯到有效 `evidence_span`；
- S/N/D三层没有交叉冒充；
- phase state拆分完成且条件关系明确；
- 候选、失败、冲突和旧版本均未丢失；
- 四类不确定性没有混用；
- 关键迁移风险已完成人工复核；
- v1语义规则和多维readiness assessment已重新运行；
- 迁移日志可以从任一v1对象追溯回v0.3 JSON Pointer和原文件哈希。

迁移程序的正确目标不是“尽量填满v1字段”，而是“在不改变文献含义的前提下，将可证明的来源内容迁入source层，并把项目处理明确放到其自己的层中”。
