# PolyCryst Literature Extraction Schema v1.0 中文顺序说明

本说明对应 schema/record.schema.json 及其引用的 v1.0.0 模块。全文严格按 record.schema.json 的顶层字段顺序展开；进入 source_report 后，又严格按 artifacts、extraction_agents、evidence_spans、coverage 以及其后 19 个科学对象数组的出现顺序展开。这样阅读说明时，可以从上到下对照一条真实记录，不必在不同主题之间来回跳转。

说明：文中的 JSON 用于突出层次和关键字段，部分片段会有意省略重复的必需 ID、claim 或空数组，因此不能单独当作一条通过 Schema 验证的完整记录；完整实例应以 examples 目录和 Schema 本身为准。

## 一、先理解三条边界

### 1. 什么叫“忠实记录文献报告内容”

source_report 只容纳主文献或其明确关联的补充材料、勘误明确报告的事实、数值、文字、模型和过程。这里的“明确报告”包括正文、表格、图、图注以及这些关联资源中的可定位内容。独立论文、数据库记录或未经关联的 CIF 不能因为内容看起来相关就成为这条记录的来源证据。

一个数值即使在科学上显而易见，只要文献没有写出，就不能伪装成原文值。例如，文献给出正交晶系和 a、b、c，却没有逐项写出 α、β、γ，那么 90° 是可以由晶系推出的值，但不是原文报告值；它应进入 derivation_layer，而不是补写进 source_report.unit_cells。

### 2. 六类内容怎样区分

| 标记 | 含义 | 能否当作作者原文结论 |
|---|---|---|
| 原文值 | 作者明确报告的文字、数值、模型或过程，通常使用 reported_* 包装器并连接证据 | 可以 |
| 同义转录 | 把同一段原文拆成结构化字段，例如 reported_group.parsed_fields | 可以追溯到原文，但不能声称作者使用了项目字段名 |
| 项目管理 | ID、文件哈希、提取工具、审核状态、JSON 路径等 | 不可以 |
| 整理分类 | 提取者根据原文作出的有限分类，例如 phase_claim_level、capture_origin | 不可以当作原文逐字表述；必须保留依据 |
| 规范化 | 单位、符号、命名、晶胞设置等可追踪的项目标准化 | 不可以；原文值仍须保留 |
| 派生 | 计算或科学推断产生的新值，例如晶胞体积、隐含角度、变换后的坐标 | 不可以 |

“整理分类”与“科学派生”不同：前者主要给已有原文内容贴标签，后者会产生新的科学数值或判断。

### 3. 空数组、缺失与未知不是一回事

source_report 中 coverage 对象和全部 22 个数组都是必需字段；这 22 个数组包括前面的 artifacts、extraction_agents、evidence_spans 和后面的 19 类科学对象。数组允许为空。空数组本身不能说明“文献没有报告”，因为也可能只是“项目尚未提取”。因此必须同时查看 coverage：source_availability 说明来源有没有，extraction_progress 说明项目做到哪一步。某个关键字段已经查找过但文献未报告时，使用 missing_value；普通可选字段没有出现时通常直接省略，不要把空字符串、0 或 unknown 当作占位值。

missing_value 的字段顺序为：

| 字段 | 说明 |
|---|---|
| status | 固定为 missing |
| reason | not_reported、not_applicable、unavailable、illegible、ambiguous_in_source、conflicting_in_source、not_yet_extracted 或 explicitly_unknown_by_authors |
| note | 对缺失情形的补充解释 |
| evidence_span_ids | 如果“缺失/未知”本身可由原文定位，可链接相应证据 |

## 二、贯穿全 Schema 的公共结构

以下公共结构会在后文反复出现。`common.schema.json` 的 `$defs` 实际顺序是：local_id、global_id、local_id_array、global_id_array、entity_ref、missing_reason、missing_value、source_availability、extraction_progress、coverage_status、risk_level、review_status、review、claim_lifecycle_status、claim_meta、scientific_uncertainty、digitization_uncertainty、reported_text、reported_boolean、reported_number、reported_integer、reported_numeric、reported_quantity、reported_fraction、reported_numeric_range、reported_vector、reported_group、conditions、software、artifact、record_revision。下文为了先解释引用和主张的共同机制，按连续小组说明；每个对象内部仍严格遵循上述 Schema 字段顺序。

### 1. local_id、global_id 与 entity_ref

- local_id 是一条记录内部便于人工阅读和交叉引用的 ID，例如 phase_alpha。
- global_id 是跨文件、跨版本保持稳定的 URI 或 URN。
- local_id_array 与 global_id_array 都是非空、无重复的ID列表；前者在同一文献包内解析，后者可跨文件解析。
- entity_ref 按 entity_type、local_id、global_id 的顺序记录对象类型、本地 ID 和可选全局 ID。它是“指向对象的链接”，不是作者报告的科学值。

### 2. claim_meta：每项原文主张的证据外壳

claim_meta 的字段依次是：

| 字段 | 说明 |
|---|---|
| claim_id | 本记录内的主张 ID |
| global_id | 主张的全局稳定 ID |
| status | active、superseded、rejected 或 conflicted |
| evidence_span_ids | 支撑该主张的原文证据片段 |
| review | 风险与审核状态 |
| replaces_claim_ids | 本主张替代的旧主张 |
| note | 提取说明；不应拿来改写原文 |

review 的字段依次为 risk_level、status、extraction_confidence、reviewer、reviewed_at、note。risk_level 是 low、medium、high 或 critical；status 是 unreviewed、machine_checked、human_verified、rejected 或 conflicted。extraction_confidence 只表示“我们抄录得有多可靠”，不表示实验误差大小。

### 3. reported_* 包装器

这些包装器把“结构化值”和“作者原来的写法”同时保存。

| 包装器 | 内部字段顺序 | 用途 |
|---|---|---|
| reported_text | claim、value、reported_text | 文本 |
| reported_boolean | claim、value、reported_text | 是/否 |
| reported_number | claim、value、reported_text、scientific_uncertainty、digitization_uncertainty | 无量纲数值 |
| reported_integer | claim、value、reported_text、scientific_uncertainty、digitization_uncertainty | 整数 |
| reported_numeric | reported_number 或 reported_quantity 二选一 | 原文是无量纲数、或未明确单位时用 reported_number；原文明示单位时用 reported_quantity |
| reported_quantity | claim、value、unit、reported_text、scientific_uncertainty、digitization_uncertainty | 有单位数值 |
| reported_fraction | claim、value、scale、reported_text、scientific_uncertainty、digitization_uncertainty | 比例；scale 为 fraction、percent 或 other |
| reported_numeric_range | claim、lower_value、upper_value、unit、scale、bound_convention、reported_text、scientific_uncertainty、digitization_uncertainty | 作者明确报告的数值范围；单位和比例标度按原文选择性保存 |
| reported_vector | claim、value、unit、reported_text、digitization_uncertainty | 向量 |
| reported_group | claim、reported_text、parsed_fields | 一段包含多个信息的原文 |

reported_text 不是多余重复。value 是便于检索的结构化转录，reported_text 保留作者的原始符号、有效数字、括号误差、单位和措辞。reported_group.parsed_fields 只是对同一段文字的拆分，不允许在其中偷偷加入推导结果。`reported_numeric` 用于强度、结构因子、轮廓值、目标函数或ADP等“有时带单位、有时来源不写单位”的数值；不得为了通过Schema而替作者补一个单位。`reported_numeric_range` 只有在作者确实给出范围、且上下界可以不加解释地转录时才使用；`bound_convention` 记录开闭区间或作者只作近似界定的情况。PCX-NUM-002 会审核 lower_value 是否大于 upper_value，但不会自动交换两个端点，因为交换会改写原文。

`reported_fraction` 特意不在 JSON Schema 中把数值强制裁剪到 0–1 或 0–100。原因不是这些范围不重要，而是历史文献、背景扣除、拟合或转录中可能真的出现负值或超过通常范围的作者报告值。正确做法是保留 `value`、`scale` 和 `reported_text`，再由语义验证产生异常警告并进入人工审核，不能为了通过结构验证而截断、取绝对值或静默改写原文。

例如：

~~~json
{
  "length_a": {
    "claim": {
      "claim_id": "cl_cell_a_001",
      "global_id": "urn:polycryst:claim:example:cell-a",
      "status": "active",
      "evidence_span_ids": ["ev_table2_cell"],
      "review": {
        "risk_level": "high",
        "status": "human_verified"
      }
    },
    "value": 7.42,
    "unit": "angstrom",
    "reported_text": "a = 7.42 Å"
  }
}
~~~

### 4. 四种“不确定性”必须分开

- scientific_uncertainty 按 value、minus_value、plus_value、lower_bound、upper_bound、unit、kind、confidence_level、reported_text 的顺序记录作者报告的标准不确定度、标准差、置信区间等。这属于原文实验或统计信息。它允许三种表达：`value` 表示非负的对称误差幅值；`minus_value` 与 `plus_value` 表示非负的负向、正向误差幅值；`lower_bound` 与 `upper_bound` 表示区间端点，端点本身可以为负。三种方式至少采用一种，不能把置信区间宽度误写成标准不确定度。PCX-UNC-005 只审核区间端点顺序，不会替换或重排原文数值。
- digitization_uncertainty 按 value、unit、kind、method、calibration_note 的顺序记录从图像读数引入的误差。这是提取过程误差。
- extraction_confidence 属于 review，表示抄录正确性的信心。这不是科学误差。
- propagated_uncertainty 属于 derivation_layer，表示由项目计算产生的结果如何传播输入误差；它不能写回原文的 scientific_uncertainty。

### 5. conditions 与 software

conditions 的字段顺序是 temperature、pressure、relative_humidity、atmosphere、time_or_stage、strain、stress、electric_field、magnetic_field、mechanical_loading、notes。temperature、pressure、stress、电场和磁场可按原文使用带单位单值、数值范围、定性文字或 missing_value；relative_humidity 和 strain 可使用比例单值、数值范围、定性文字或 missing_value；atmosphere 与 time_or_stage 保存原文文字；mechanical_loading 可保存成组描述、文字或 missing_value。这里允许定性词，是为了忠实容纳“室温”“高压”“拉伸状态”等作者写法，而不是要求提取者替作者换算成一个假定数值。

software 的字段顺序是 name、version、uri、citation。source_report 中的软件必须是文献作者实际报告使用的软件；项目自己后来运行的软件应记录在 normalization_event 或 derivation_event 中。

## 三、顶层记录总览

一条顶层记录代表“一篇实验主文献及其明确关联补充材料、勘误的提取包”，而不是一个样品、一个晶型或一套晶胞。样品、晶型、状态和结构结果在 source_report 内拆成独立对象，用 ID 关联。

顶层顺序固定如下：

~~~json
{
  "record_metadata": {},
  "primary_document": {},
  "associated_resources": [],
  "source_report": {},
  "normalization_layer": {},
  "derivation_layer": {},
  "conflict_sets": [],
  "relationships": [],
  "review_events": [],
  "validation_report": {},
  "extensions": {}
}
~~~

除 validation_report 和 extensions 外，其余顶层字段均为必需字段。记录状态为 released 时，validation_report 也必需。

## 1. record_metadata

这是整个提取包的项目级元数据，不是论文作者报告的晶体学内容。字段顺序如下：

| 字段 | 说明 | 性质 |
|---|---|---|
| schema_version | 固定为 1.0.0 | 项目管理 |
| schema_id | 固定为 urn:polycryst:schema:literature-record:1.0.0 | 项目管理 |
| record_id | 本记录局部可读 ID | 项目管理 |
| global_id | 逻辑记录的跨修订稳定 ID；同一记录发布第 2、3……版时仍保持不变 | 项目管理 |
| revision | 版本对象，见下 | 项目管理 |
| language_policy | 字段语言策略，见下 | 项目管理 |
| extraction_scope_note | 本次提取覆盖和未覆盖的范围 | 项目管理 |
| license | 记录或数据包采用的许可说明 | 项目管理 |

revision 的字段依次是：

| 字段 | 说明 |
|---|---|
| revision_number | 从 1 开始的修订号 |
| revision_global_id | 这一确切修订自己的全局唯一、不可变 URI 或 URN；每产生一个新修订就必须换一个新值 |
| status | draft、machine_reviewed、human_reviewed 或 released |
| created_at | 本修订创建时间 |
| created_by | 创建者或工作流名称 |
| previous_revision_global_id | 紧邻的上一不可变修订的 `revision_global_id`，不是逻辑记录的 `global_id`；从第 2 版起必填 |
| change_summary | 本次修改摘要 |

因此这里有两级全局 ID：`record_metadata.global_id` 回答“这是哪一条逻辑记录”，`revision.revision_global_id` 回答“这是该记录的哪一个不可变版本”。已发布记录发生更正时，应保留逻辑记录 ID，创建具有新 `revision_global_id` 的新修订，并让新 claim 替代旧 claim，不应无痕覆盖。第 1 版没有上一版，可以不写 `previous_revision_global_id`；第 2 版及以后必须用它串起完整修订链。

language_policy 的字段依次是：

| 字段 | 说明 |
|---|---|
| keys | 固定为 english_snake_case |
| schema_descriptions | 固定为 english_with_x_description_zh |
| source_text_language | 原文语言，例如 en、de、ja |

## 2. primary_document

这里描述作为记录中心的主文献。它是书目信息，不是结构值。字段顺序如下：

| 字段 | 说明 |
|---|---|
| document_id | 文献在本记录内的 ID |
| global_id | 文献的全局稳定 ID |
| document_type | journal_article、conference_article、thesis、report、correction、database_record、dataset_record 或 other |
| title | 文献题名 |
| authors | 作者数组 |
| year | 出版年 |
| journal | 期刊名 |
| publisher | 出版者 |
| volume | 卷 |
| issue | 期 |
| page_first | 起始页 |
| page_last | 终止页 |
| article_number | 文章号 |
| reported_pages_text | 来源中原样出现的页码串，例如 123–130、e01234 |
| doi | DOI |
| uri | 文献链接 |
| language | 文献语言 |
| citation_text | 完整引文文本 |
| source_artifact | 主文献文件对象；结构与后文 artifacts 相同 |

authors 中每位 person 的字段顺序是 display_name、given_names、family_name、orcid。display_name 是必需的；拆分名字或补 ORCID 时应避免把项目猜测当成作者原文。

document_type 能表示多类资料，并不意味着项目的纳入政策允许它们进入语料库。本项目已经决定的来源筛选属于提取前流程，不由这一个枚举代替。

## 3. associated_resources

该数组保存与主文献绑定的资源。当前项目把补充材料纳入，但把它作为主文献的关联资源，而不是另一条独立主记录。

每个 associated_resource 的字段顺序如下：

| 字段 | 说明 |
|---|---|
| resource_id | 关联资源本身的局部 ID；证据通过 source_artifact_id 指向其内嵌 artifact |
| global_id | 资源全局 ID |
| relation | supplement_to 或 correction_to |
| title | 资源标题；必需，但无正式题名时可填写 missing_value，不能杜撰 |
| description | 资源说明；可省略 |
| authors | 补充材料或勘误明确列出作者时保存；可省略 |
| year | 关联资源年份；可省略 |
| doi | 关联资源自己的DOI；可省略 |
| uri | 关联资源页面URI；可省略 |
| citation_text | 无法完全结构化时保留的书目原文；可省略 |
| artifact | 资源文件对象，必需 |

除 `resource_id`、`global_id`、`relation`、`title` 和 `artifact` 外，其余字段都可省略。这里让 `title` 必需，是要求对“有标题”或“来源无正式标题”作出明确记录，不是要求人为给补充文件起名。

## 4. source_report

这是“忠实记录原文”的核心层。coverage 对象和 22 个数组均必须出现；不要仅凭空数组判断文献未报告，而应同时读取 coverage。

本层各科学对象中的 `notes` 不是整理者随手写备注的位置，而是作者在来源中报告、且需要整体保留的一段说明，因此采用带 claim 和证据的 `reported_group`。整理者自己的判断应放进 `claim.review.note`、审核事件或相应的规范化/派生事件，不能混入作者原文层。

~~~json
{
  "source_report": {
    "artifacts": [],
    "extraction_agents": [],
    "evidence_spans": [],
    "coverage": {
      "polymer_identity": {
        "source_availability": "reported",
        "extraction_progress": "reviewed_complete"
      }
    },
    "polymer_entities": [],
    "samples": [],
    "phases": [],
    "phase_states": [],
    "diffraction_experiments": [],
    "supporting_observations": [],
    "datasets": [],
    "indexing_results": [],
    "unit_cells": [],
    "symmetry_assignments": [],
    "polymer_crystal_features": [],
    "density_observations": [],
    "morphology_observations": [],
    "structure_models": [],
    "structure_solutions": [],
    "refinements": [],
    "source_reported_computations": [],
    "figure_digitizations": [],
    "advanced_extensions": []
  }
}
~~~

### 4.1 artifacts

artifact 是文件或表格、图、数据附件的可追踪载体。它本身属于项目管理，但所指向的内容可以是原文证据。

字段顺序如下：

| 字段 | 说明 |
|---|---|
| artifact_id | 本记录内文件 ID |
| global_id | 文件全局 ID |
| origin | source_provided 或 extractor_generated |
| role | primary_document、supplementary_document、correction_document、source_table、source_figure、raw_diffraction_data、processed_diffraction_data、reflection_table、profile_data、coordinate_table、extracted_csv、extracted_json、calculation_input、calculation_output 或 other |
| availability | available、unavailable、restricted 或 not_reported |
| uri | 网络位置 |
| relative_path | 发布包内相对路径 |
| media_type | MIME 类型 |
| sha256 | 文件校验值 |
| size_bytes | 文件大小 |
| description | 文件内容说明 |
| source_document_or_resource_id | 对 source_provided 文件，指出它实际来自 primary_document.document_id 还是某个 associated_resource.resource_id |
| derived_from_artifact_ids | 对 extractor_generated 文件，指出它由哪些来源附件直接生成 |
| missing_reason | 文件不可用或未报告的原因 |

availability 为 available 时，uri 与 relative_path 至少有一个；为 unavailable 或 not_reported 时必须写 missing_reason。restricted 表示文件存在但当前访问受限，不能误写成 not_reported。`source_document_or_resource_id` 建立文件与主文献、补充材料或勘误的来源边界；`derived_from_artifact_ids` 建立裁剪图、CSV、JSON等项目生成文件的直接文件谱系。extractor_generated 只说明文件由项目生成，不等于其中数值是原文报告值。

### 4.2 extraction_agents

这里记录谁或什么工具完成了提取，属于项目管理信息。每个 extraction_agent 的字段顺序为：

| 字段 | 说明 |
|---|---|
| agent_id | 提取代理 ID |
| agent_type | human、ocr、rule_based、llm、table_parser、figure_digitizer 或 other |
| name | 人员、模型或软件名称 |
| version | 版本 |
| configuration_or_prompt_hash | 配置或提示的哈希，用于复现 |
| organization | 所属机构 |

### 4.3 evidence_spans

evidence_span 是一段可定位的原文证据。它使每个 claim 可以回答“这项值从哪里抄来”。

字段顺序如下：

| 字段 | 说明 |
|---|---|
| evidence_span_id | 证据片段局部 ID |
| global_id | 证据片段全局 ID |
| source_artifact_id | 指向承载原始证据文件的 artifact.artifact_id；不是 document_id 或 resource_id |
| locator | 页、表、图等定位信息 |
| verbatim_text | 尽量忠实的短原文摘录 |
| capture_method | manual、ocr、rule_based、llm、table_parser 或 figure_digitization |
| extractor_agent_ids | 参与捕获的代理 |
| review | 风险与审核状态 |
| ambiguity_note | 原文含混之处 |
| artifact_id | 证据所在文件或裁剪件 |

locator、verbatim_text、artifact_id 至少有一个。定位信息不能代替原文值，原文摘录也不能代替结构化 value；两者互补。

`source_artifact_id` 必须能解析到主文献 `source_artifact`、关联资源内嵌 `artifact`，或 `source_report.artifacts` 中某个文件的 `artifact_id`。它回答“证据原来在哪个文件里”；同一 evidence_span 内可选的 `artifact_id` 则通常指裁剪图、OCR转录或表格摘录等辅助附件。发布前验证器会检查这两个引用是否存在。

source_locator 内部字段顺序如下：

| 字段 | 说明 |
|---|---|
| page | 页码 |
| section | 小节 |
| paragraph | 段落 |
| table | 表号 |
| figure | 图号 |
| row | 行标签 |
| column | 列标签 |
| line_range | 行范围 |
| bounding_box | 页面中的矩形区域 |

bounding_box 依次包含 values、format、coordinate_unit、origin、page_width、page_height。values 为四个数；format 指明是 x0_y0_x1_y1 还是 x_y_width_height；坐标单位可为 pdf_point、pixel 或 normalized_0_1；origin 可为 top_left 或 bottom_left。

### 4.4 coverage

coverage 是 source_report 中唯一插在证据与科学对象之间的覆盖状态对象。它不保存晶体学结果，而是解决一个很容易造成数据污染的问题：空数组究竟表示“作者没报”，还是“整理人员还没做完”。

它的字段顺序如下，13 项都必需：

| 字段 | 覆盖的内容 |
|---|---|
| polymer_identity | 聚合物名称、组成、重复单元与化学表示 |
| samples | 样品及制备信息 |
| phases | 相与相状态 |
| diffraction | 衍射实验和衍射数据 |
| indexing | 指标化 |
| unit_cell | 晶胞 |
| symmetry | 空间群与对称性 |
| polymer_chain | 链轴、纤维周期、构象与周期连接 |
| structure_models | 坐标和结构模型 |
| structure_solution | 结构解析过程、候选与来源选择结果 |
| refinement | 精修过程与统计量 |
| source_computation | 作者报告的计算过程与结果 |
| supporting_evidence | 结构辅助证据 |

每一项都使用相同的 coverage_status，内部字段顺序为：

| 字段 | 说明 | 性质 |
|---|---|---|
| source_availability | 来源本身提供到什么程度 | 来源可用性分类 |
| extraction_progress | 项目提取到什么程度 | 项目工作流 |
| evidence_span_ids | 支持“未报告、含混、冲突”等判断的证据 | 项目溯源 |
| note | 对覆盖状态的解释 | 项目说明 |

source_availability 可为 reported、not_reported、not_applicable、unavailable、illegible、ambiguous_in_source、conflicting_in_source 或 explicitly_unknown_by_authors。它描述来源，不能随提取进度改变。

extraction_progress 可为 not_started、partially_extracted、extracted 或 reviewed_complete。它描述项目工作流，绝不能解释成来源是否有数据。

两个例子：

- source_availability=reported 且 extraction_progress=not_started：论文有坐标，但项目尚未提取。
- source_availability=not_reported 且 extraction_progress=reviewed_complete：项目已经完整核查，确认论文没有报告坐标。

coverage 属于对来源情况的项目级记录，不是作者原文中的科学字段。若判为 ambiguous_in_source 或 conflicting_in_source，应尽量链接 evidence_span_ids。

### 4.5 polymer_entities

一个 source_polymer_entity 表示文献自己所描述的单一有机均聚物实体。不要把外部数据库的规范名称或项目补画的重复单元塞进这里。本Schema限定每种聚合物只有一种明确的组成重复单元，因此不设置共聚组成、共聚比例、共混比例或共聚序列字段。

字段顺序如下：

| 字段 | 说明 | 性质 |
|---|---|---|
| polymer_id | 聚合物局部 ID | 项目管理 |
| global_id | 聚合物全局 ID | 项目管理 |
| reported_names | 文献报告的名称数组 | 原文值 |
| reported_abbreviations | 文献报告的缩写 | 原文值 |
| reported_polymer_family | 文献明确使用的聚合物家族名称，例如 polyamide；不是项目规范分类 | 原文值 |
| repeat_unit_formula | 文献报告的重复单元式 | 原文值 |
| repeat_unit_molar_mass | 文献报告的重复单元摩尔质量 | 原文值 |
| source_chemical_representations | 文献中出现的结构表示 | 原文值 |
| chain_topology | 线型、支化、网络等原文描述 | 原文值 |
| tacticity | 立构规整性 | 原文值 |
| regioregularity | 区域规整性 | 原文值 |
| stereochemical_description | 更完整的立体化学描述 | 原文值 |
| isotopic_labeling | 同位素标记 | 原文值 |
| charge_and_counterions | 电荷及反离子 | 原文值 |
| end_groups | 端基 | 原文值 |
| identity_missing | 当文献确实讨论了某个聚合物对象、却没有给出可识别名称或缩写时，明确记录缺失原因 | 明确缺失 |
| notes | 作者在来源中给出的其他相关说明；使用 reported_group | 原文值 |

`reported_names`、`reported_abbreviations` 和 `identity_missing` 三者至少出现一个。这样既不会强迫提取者为只写缩写的论文杜撰全名，也不会因为作者没有给出可识别名称而丢掉其余可提取的样品或晶体学信息。`identity_missing` 只描述来源中的缺失，不能用来代替尚未完成的提取；后者应在 `coverage.polymer_identity.extraction_progress` 中表达。

source_chemical_representation 的字段依次为 representation_id、global_id、representation_type、value、connection_atom_labels、claim、note。representation_type 可为 structure_figure、connection_table、SMILES、PSMILES、BigSMILES、MOL2、molfile、verbal_formula 或 other。只有文献真正给出的表示才能写入；项目后来从名称生成的 PSMILES 应放在 normalization_layer.project_reference_chemical_models。

共聚单体及其比例不能写入 `source_polymer_entity`。若一篇候选文献研究共聚物或聚合物共混物，应在文献纳入审核阶段标为超出本项目范围，而不是强行迁入本Schema。晶相中的溶剂、客体、水、反离子或添加剂仍使用后文的 `phase_state.crystal_components`，它们不等于共聚单体。

### 4.6 samples

sample 表示作者实际制备、处理或测量的样品。相同聚合物但制备历史、取向、分子量或添加剂不同，应拆成不同 sample。

source_sample 的字段顺序如下：

| 字段 | 说明 | 性质 |
|---|---|---|
| sample_id | 样品局部 ID | 项目管理 |
| global_id | 样品全局 ID | 项目管理 |
| polymer_ids | 指向样品中的唯一聚合物；数组长度固定为1 | 记录结构 |
| reported_label | 作者给样品的标签 | 原文值 |
| sample_form | 纤维、薄膜、粉末等；必需，可用 missing_value | 原文值/明确缺失 |
| number_average_molar_mass | Mn | 原文值 |
| weight_average_molar_mass | Mw | 原文值 |
| dispersity | 分散系数 | 原文值 |
| branching_description | 支化描述 | 原文值 |
| additives | 添加剂数组 | 原文值 |
| preparation_history | 制备和处理步骤 | 原文值 |
| draw_ratio | 拉伸比 | 原文值 |
| crystallinity | 结晶度 | 原文值 |
| bulk_density | 样品体密度 | 原文值 |
| orientation_description | 取向描述 | 原文值 |
| notes | 作者报告的其他样品说明；使用 reported_group | 原文值 |

additive 的字段依次为 name、fraction、role。preparation_step 的字段依次为 step_id、step_type、description、conditions、duration、rate；step_type 可记录 synthesis、casting、crystallization、annealing、cooling、drawing、compression、solvent_treatment、drying 或 other。步骤顺序应与文献叙述一致。

### 4.7 phases

phase 表示文献区分出的晶型或相；不要把同一相在不同温度、压力或处理阶段重复建成多个 phase，那些差异由下一节 phase_states 表达。

source_phase 的字段顺序如下：

| 字段 | 说明 | 性质 |
|---|---|---|
| phase_id | 相局部 ID | 项目管理 |
| global_id | 相全局 ID | 项目管理 |
| polymer_ids | 该相对应的聚合物 | 记录结构 |
| sample_ids | 文献在哪些样品中观察到它 | 记录结构 |
| reported_label | α、Form I 等作者标签；若作者讨论了一个未命名相，则填写 missing_value，不能由项目自行起名 | 原文值/明确缺失 |
| reported_phase_type | 作者对相类型的描述 | 原文值 |
| reported_description | 作者对相的完整描述 | 原文值 |
| reported_stability | 稳定、亚稳等作者表述 | 原文值 |
| phase_claim_level | identified、indexed、space_group_assigned、structure_solved 或 refined | 整理分类 |
| claim_level_basis_claim_ids | 支持上述分类的原文 claim | 分类依据 |
| related_phase_ids | 与其他相的记录内关联 | 记录结构 |
| notes | 作者报告的其他物相说明；使用 reported_group | 原文值 |

phase_claim_level 是提取者对“作者最高完成到哪一步”的分级，不是论文中的标准原字段。必须用 claim_level_basis_claim_ids 说明为什么判为 indexed 或 refined。

`reported_label` 必需并不等于“每个相都必须有名称”。它要求提取者明确二选一：保存作者实际使用的相标签，或保存“来源未给出标签”的缺失状态。局部 ID（例如 `phase-01`）只是记录管理标识，不能冒充作者命名。

### 4.8 phase_states

phase_state 表示“某一个 phase 在特定样品和特定条件下的状态”。温度、压力、湿度、拉伸状态或处理阶段不同，应建立不同 phase_state，再让晶胞、空间群、数据集和模型都指向正确状态。

字段顺序如下：

| 字段 | 说明 | 性质 |
|---|---|---|
| phase_state_id | 状态局部 ID | 项目管理 |
| global_id | 状态全局 ID | 项目管理 |
| phase_id | 指向所属 phase | 记录结构 |
| sample_ids | 对应样品 | 记录结构 |
| reported_state_label | 作者给状态的名称 | 原文值 |
| conditions | 温压湿度、气氛和阶段 | 原文值 |
| reported_crystal_formula | 作者针对该晶相状态报告的晶体化学式 | 原文值 |
| reported_formula_mass | 作者针对该晶相状态报告的式量 | 原文值 |
| z_prime | 作者报告的不对称单元式单元数 Z′ | 原文值 |
| crystal_components | 晶相内实际存在的聚合物链、客体、溶剂、水、反离子或添加剂 | 原文值与记录结构 |
| reported_phase_fraction | 该状态的相分数 | 原文值 |
| notes | 作者报告的其他状态说明；使用 reported_group | 原文值 |

`crystal_components` 中每个 `crystal_component` 的字段顺序为 component_id、global_id、component_role、polymer_id、reported_name、formula、stoichiometric_coefficient、occupancy、formula_mass、description。component_id 供包内引用，global_id 用于跨文件稳定寻址；component_role 是整理分类；名称、化学式、计量数、占有率、式量和说明只有作者明确报告时才进入这里。它解决的是“这个具体晶相里实际有什么”，不能用只描述聚合物重复单元的化学模型替代，也不能自动假定结晶溶剂、结晶水或反离子。

### 4.9 diffraction_experiments

每个对象代表一次或一组作者报告的衍射实验。实验与数据分开：这里描述“怎么测”，datasets 描述“得到什么数据”。

字段顺序如下：

| 字段 | 说明 | 性质 |
|---|---|---|
| experiment_id | 实验局部 ID | 项目管理 |
| global_id | 实验全局 ID | 项目管理 |
| sample_ids | 被测样品 | 记录结构 |
| phase_state_ids | 实验对应的相状态 | 记录结构 |
| experiment_type | powder_diffraction、fiber_diffraction、single_crystal_diffraction、waxd、giwaxs、saxs、electron_diffraction、two_dimensional_diffraction、other_diffraction | 整理分类 |
| probe | x_ray、neutron、electron 或 other | 原文依据的分类 |
| probe_source | laboratory、synchrotron、reactor、spallation、electron_microscope、other 或 not_reported | 原文依据的分类 |
| facility | 作者报告的实验设施名称 | 原文值 |
| beamline | 作者报告的束线名称或编号 | 原文值 |
| radiation_type | 射线或粒子类型的作者描述 | 原文值 |
| wavelength | 波长 | 原文值 |
| energy | 能量 | 原文值 |
| instrument | 仪器描述 | 原文值 |
| source_description | 光源描述 | 原文值 |
| measurement_device | 测量设备 | 原文值 |
| measurement_method | 测量方法 | 原文值 |
| scan_description | 扫描范围、步长、速度或采集方式的原文描述 | 原文值 |
| geometry | 透射、反射、掠入射等几何 | 原文值 |
| detector | 探测器对象 | 原文值 |
| calibration | 标定方法 | 原文值 |
| sample_mounting | 装样方式 | 原文值 |
| sample_orientation | 测量时的样品取向 | 原文值 |
| conditions | 测量条件 | 原文值 |
| exposure_time | 曝光时间 | 原文值 |
| data_processing | 作者的数据处理描述 | 原文值 |
| software | 作者报告使用的软件 | 原文值 |
| notes | 作者报告的其他实验说明；使用 reported_group | 原文值 |

detector 的字段依次为 description、make_model、pixel_size、sample_detector_distance、beam_center、tilt_description。不要根据仪器型号去网页补规格；外部补充不是这篇文献的 source_report。

### 4.10 supporting_observations

这里收录固体 NMR、红外、拉曼、热分析、显微等对结构有帮助但不属于核心衍射实验的证据。

字段顺序如下：

| 字段 | 说明 | 性质 |
|---|---|---|
| observation_id | 观察局部 ID | 项目管理 |
| global_id | 全局 ID | 项目管理 |
| sample_ids | 对应样品 | 记录结构 |
| phase_state_ids | 对应相状态 | 记录结构 |
| method_family | solid_state_nmr、infrared、raman、density、saxs、thermal_analysis、microscopy、spectroscopy_other 或 other | 整理分类 |
| experiment_description | 作者报告的实验描述 | 原文值 |
| conditions | 实验条件 | 原文值 |
| structural_relevance | phase_identification、chain_conformation、packing_constraint、phase_transition、orientation、crystallinity、density_constraint 或 other | 整理分类 |
| reported_observation | 作者观察到什么 | 原文值 |
| author_interpretation | 作者怎样解释这一观察 | 原文值 |
| dataset_ids | 关联数据集 | 记录结构 |

本对象是“结构辅助证据”的轻量描述。若需要保存完整谱图数据，应建立 dataset 或通过 artifact 关联，而不是把大量点塞进 author_interpretation。

### 4.11 datasets

dataset 描述反射表、峰表、轮廓点、结构因子表或其他作者报告的数据集合。

字段顺序如下：

| 字段 | 说明 | 性质 |
|---|---|---|
| dataset_id | 数据集局部 ID | 项目管理 |
| global_id | 数据集全局 ID | 项目管理 |
| experiment_id | 指向产生它的衍射实验 | 记录结构 |
| phase_state_ids | 数据归属的相状态 | 记录结构 |
| dataset_type | peak_list、reflection_table、structure_factor_table、indexed_reflections、one_dimensional_profile、two_dimensional_pattern、coordinate_table 或 other_reported_table | 整理分类 |
| source_origin | source_machine_readable、direct_text、table_transcription、ocr_table 或 digitized_from_figure | 提取方式分类 |
| processing_level | raw、corrected、reduced、integrated、background_subtracted、calculated、mixed 或 unknown | 原文依据的分类 |
| availability | inline、artifact、described_only、unavailable 或 not_reported | 项目管理 |
| artifact_ids | 外部/包内数据文件 | 项目管理 |
| provenance_sidecar_artifact_id | 数据逐项溯源的旁车文件 | 项目管理 |
| digitization_ids | source_origin 为 digitized_from_figure 时，指向 figure_digitizations；此时必需 | 项目溯源 |
| reflections | 内联反射或峰数据 | 原文值/图上数字化值 |
| profile_points | 内联一维轮廓点 | 原文值/图上数字化值 |
| position_axis | two_theta、d_spacing、q、time_of_flight、reciprocal_coordinate 或 other | 原文依据的分类 |
| intensity_semantics | counts_total、intensity_total、intensity_net、structure_factor、squared_structure_factor、arbitrary_units 或 other | 原文依据的分类 |
| resolution_min_d | 最小 d 分辨率 | 原文值 |
| completeness | 数据完整度 | 原文值 |
| redundancy | 数据冗余度 | 原文值 |
| mean_i_over_sigma | 作者报告的平均 I/σ(I) | 原文值 |
| r_int | 合并一致性指标 | 原文值 |
| data_reduction_description | 数据归约描述 | 原文值 |
| excluded_regions | 被排除区域 | 原文值 |
| missing | unavailable/not_reported 时的明确缺失对象 | 项目管理 |
| notes | 作者报告的其他数据集说明；使用 reported_group | 原文值 |

availability 为 inline 时必须含 reflections 或 profile_points；为 artifact 时必须有 artifact_ids；为 unavailable 或 not_reported 时必须有 missing。一维轮廓必须说明 position_axis 和 intensity_semantics。

reflection 的字段顺序如下：

| 字段 | 说明 |
|---|---|
| datum_id | 单条数据 ID |
| index_h | h |
| index_k | k |
| index_l | l |
| d_spacing | 晶面间距 |
| two_theta | 2θ |
| q_value | 散射矢量模 |
| intensity_measured | 实测强度 |
| intensity_calculated | 计算强度；仅当来源报告 |
| f_measured | 实测 F |
| f_calculated | 计算 F；仅当来源报告 |
| f_squared_measured | 实测 F² |
| f_squared_calculated | 计算 F²；仅当来源报告 |
| observed_status | 作者是否视为观测/使用 |
| overlap_group | 重叠峰组 |
| exclusion_reason | 排除原因 |
| evidence_span_ids | 单条数据的证据定位 |

每条 reflection 至少要有完整 hkl、d_spacing、two_theta 或 q_value 中的一种定位方式。不要把 I、F 和 F²混成同一字段。

profile_point 的字段依次为 datum_id、position、observed、calculated、background、weight、evidence_span_ids。position 与 observed 必需；calculated、background 和 weight 只有来源提供时才是 source_report 值。若 calculated 是项目后来模拟的，应放入 derivation_layer 的输出或项目计算产物。

### 4.12 indexing_results

indexing_result 记录作者怎样从衍射峰得到候选或接受的晶胞。它描述文献中的指标化结果，不负责替作者重新指标化。

字段顺序如下：

| 字段 | 说明 | 性质 |
|---|---|---|
| indexing_id | 指标化结果局部 ID | 项目管理 |
| global_id | 全局 ID | 项目管理 |
| phase_state_id | 对应相状态 | 记录结构 |
| dataset_ids | 使用的数据集 | 记录结构 |
| status | accepted_solution、candidates_only、ambiguous 或 failed | 原文依据的整理分类 |
| method | 作者报告的方法 | 原文值 |
| software | 作者报告的软件 | 原文值 |
| candidates | 候选结果数组 | 原文值与分类 |
| selected_candidate_id | status 为 accepted_solution 时指向作者接受的候选；此时必需 | 记录结构 |
| status_basis_claim_ids | 支持 indexing_result.status 的原文 claim；必需 | 分类依据 |
| unindexed_peaks | 作者报告的未指标化峰 | 原文值 |
| author_conclusion | 作者对指标化的结论 | 原文值 |

每个 indexing_candidate 的字段依次为：

| 字段 | 说明 | 性质 |
|---|---|---|
| candidate_id | 候选 ID | 项目管理 |
| unit_cell_id | 指向候选晶胞 | 记录结构 |
| symmetry_id | 指向同时提出的对称性候选 | 记录结构 |
| author_disposition | accepted、preferred、candidate、rejected、unresolved 或 not_stated | 作者态度的整理分类 |
| rank | 作者报告的名次 | 原文值 |
| figure_of_merit | 指标化优值 | 原文值 |
| selection_or_rejection_reason | 作者选择或拒绝它的理由 | 原文值 |
| status_basis_claim_ids | 支持 author_disposition 的原文 claim | 分类依据 |

accepted_solution 必须有 candidates 和 selected_candidate_id；candidates_only 或 ambiguous 也必须保留 candidates。failed 可以没有候选晶胞，但仍须用 status_basis_claim_ids 指向作者明确报告失败的证据。如果论文列出多个候选晶胞，必须全部保留，不能只抄最后一个。项目可以在 conflict_sets 或审核层表达偏好，但不能删除作者报告的失败或备选结果。

### 4.13 unit_cells

unit_cell 保存文献报告的晶胞。每套晶胞必须指向一个明确 phase_state；同一相在不同温度、不同样品或不同候选方案下的晶胞应分别建对象。

字段顺序如下：

| 字段 | 说明 | 性质 |
|---|---|---|
| unit_cell_id | 晶胞局部 ID | 项目管理 |
| global_id | 晶胞全局 ID | 项目管理 |
| phase_state_id | 对应相状态 | 记录结构 |
| reported_completeness | all_six_explicitly_reported、metric_reconstructable_from_reported_symmetry、partial 或 ambiguous | 整理分类 |
| author_disposition | accepted、preferred、candidate、rejected、unresolved 或 not_stated | 作者态度的整理分类 |
| status_basis_claim_ids | 支持完整度和作者态度判断的 claim | 分类依据 |
| reported_determination_context | 作者如何得到或使用该晶胞 | 原文值 |
| length_a | a | 原文值 |
| length_b | b | 原文值 |
| length_c | c | 原文值 |
| angle_alpha | α | 原文值 |
| angle_beta | β | 原文值 |
| angle_gamma | γ | 原文值 |
| volume | 作者明确报告的晶胞体积 | 原文值 |
| crystal_system | 作者明确报告的晶系 | 原文值 |
| bravais_lattice | 作者明确报告的布拉维格子 | 原文值 |
| reported_setting | 作者采用的轴、设置或惯例 | 原文值 |
| z_value | 作者报告的 Z 或等价内容 | 原文值 |
| notes | 作者报告的其他晶胞说明；使用 reported_group | 原文值 |

reported_completeness 的关键作用是防止“看起来完整、实际补算过”的假象：

- all_six_explicitly_reported：六个参数都在来源中明确出现。
- metric_reconstructable_from_reported_symmetry：来源没有逐项写全，但根据其明确报告的晶系/对称性可以重建度量。
- partial：即使利用来源已报信息也不够重建。
- ambiguous：来源内部含混或互相矛盾。

当晶系暗示 α=β=γ=90° 时，source_report 中未出现的角仍然不填；项目若需要完整晶胞，可在 derivation_layer 建 implied_cell_angles 推导，并引用这套晶胞和晶系作为输入。

~~~json
{
  "reported_completeness": "metric_reconstructable_from_reported_symmetry",
  "length_a": {"value": 7.42, "unit": "angstrom", "reported_text": "a = 7.42 Å"},
  "length_b": {"value": 4.95, "unit": "angstrom", "reported_text": "b = 4.95 Å"},
  "length_c": {"value": 2.54, "unit": "angstrom", "reported_text": "c = 2.54 Å"},
  "crystal_system": {"value": "orthorhombic", "reported_text": "orthorhombic"}
}
~~~

上例故意没有把三个 90° 角写进 source_report。

### 4.14 symmetry_assignments

symmetry_assignment 保存作者对空间群或对称性的接受、候选和含混状态。不要把项目根据系统消光重新识别的空间群直接写成作者接受的空间群。

字段顺序如下：

| 字段 | 说明 | 性质 |
|---|---|---|
| symmetry_id | 对称性指派局部 ID | 项目管理 |
| global_id | 全局 ID | 项目管理 |
| phase_state_id | 对应相状态 | 记录结构 |
| assignment_status | accepted_by_source、candidate_only、ambiguous_in_source 或 failed_assignment | 原文依据的整理分类 |
| accepted_space_group | 作者接受的空间群 | 原文值 |
| candidate_space_groups | 作者提出但未最终接受的候选 | 原文值 |
| systematic_absences | 作者报告的系统消光 | 原文值 |
| reported_rationale | 作者指派空间群的理由 | 原文值 |
| status_basis_claim_ids | 支持状态分类的原文 claim；必需 | 分类依据 |

assignment_status 为 accepted_by_source 时必须有 accepted_space_group；为 candidate_only 或 ambiguous_in_source 时必须保留 candidate_space_groups。

space_group 内部字段顺序为：

| 字段 | 说明 |
|---|---|
| name_hm | Hermann–Mauguin 符号 |
| it_number | 国际表编号 |
| name_hall | Hall 符号 |
| identifier_missing | 文献讨论了空间群但未给可识别的名称、编号、Hall符号或对称操作时，明确记录缺失原因 |
| setting | 轴设置 |
| origin_choice | 原点选择 |
| unique_axis | 唯一轴 |
| symmetry_operations_xyz | 作者列出的对称操作 |

space_group 至少要有 name_hm、it_number、name_hall、symmetry_operations_xyz 或 identifier_missing 之一；只有 setting 不能冒充一个已经识别的空间群。这些字段只有来源明确给出时才属于 source_report。根据空间群名称查询 IT 编号、生成对称操作或标准化设置，属于 normalization_layer；根据系统消光识别空间群属于 derivation_layer。

### 4.15 polymer_crystal_features

这是聚合物晶体专属的链周期、链构象、链取向和堆积信息。它连接“普通晶体学晶胞”与“周期聚合物链模型”。

字段顺序如下：

| 字段 | 说明 | 性质 |
|---|---|---|
| feature_set_id | 特征集局部 ID | 项目管理 |
| global_id | 全局 ID | 项目管理 |
| phase_state_id | 对应相状态 | 记录结构 |
| chain_axis | 作者指出的链轴，例如 c | 原文值 |
| chain_axis_vector | 作者给出的链轴向量 | 原文值 |
| fiber_repeat | 纤维周期/链重复距离 | 原文值 |
| repeat_units_per_fiber_repeat | 每个纤维周期中的化学重复单元数 | 原文值 |
| chains_per_unit_cell | 每晶胞链数 | 原文值 |
| chain_conformation | 平面锯齿、螺旋等构象描述 | 原文值 |
| helix_notation | 作者使用的螺旋记号 | 原文值 |
| chain_direction_relationship | 相邻链平行、反平行等 | 原文值 |
| chain_setting_angle | 链相对于晶轴或晶面的设置角 | 原文值 |
| axial_chain_shift | 链沿链轴的相对位移 | 原文值 |
| packing_description | 链堆积描述 | 原文值 |
| periodic_bonds | 穿越晶胞边界的成键关系 | 原文值 |
| disorder | 无序特征数组 | 原文值与结构化分类 |
| two_dimensional_lattice | 二维晶格/只具二维有序的信息 | 原文值 |
| diffuse_scattering_description | 漫散射描述 | 原文值 |

不要因为 CSP 需要链轴、每周期重复单元数或周期连接关系，就从结构图猜出后写到这里。猜测、重建或项目参考链模型必须进入 derivation_layer 或 normalization_layer.project_reference_chemical_models。

periodic_bond 的字段依次为 atom_1、atom_2、cell_translation、bond_order、claim、reported_text。cell_translation 是三个整数，说明第二个原子相对于第一个原子跨越了几个晶胞。它是周期高分子连接性的关键字段；若只是项目从坐标距离推断的键，不属于 source_report。

disorder_feature 的字段依次为 disorder_id、global_id、disorder_type、description、modeled。前两个字段分别支持包内可读引用和跨文件稳定引用；disorder_type 可为 occupational、conformational、orientational、chain_direction、rotational、stacking、paracrystalline、vacancy、average_structure 或 other；modeled 表示作者是否在结构模型中显式处理了它。

### 4.16 density_observations

每条 density_observation 保存一种密度及其语义。晶体计算密度、实验体密度和表观密度不能混为一列。

字段顺序如下：

| 字段 | 说明 | 性质 |
|---|---|---|
| density_id | 密度观察局部 ID | 项目管理 |
| global_id | 全局 ID | 项目管理 |
| phase_state_id | 对应相状态 | 记录结构 |
| density_type | crystal_reported、crystal_calculated_by_source、bulk_measured、amorphous、apparent 或 other | 原文依据的分类 |
| value | 密度值 | 原文值 |
| method | 测量或计算方法 | 原文值 |
| z_value | 该密度计算使用的 Z | 原文值 |
| structure_model_id | 作者计算密度所依据的模型 | 记录结构 |

crystal_calculated_by_source 表示论文作者已经计算并报告的密度，因此可以留在 source_report。项目根据晶胞、组成和 Z 后来重算的密度必须放入 derivation_layer。

### 4.17 morphology_observations

这里保存片晶、长周期、折叠和宏观/介观取向等形貌信息，使它们不会与原子级晶胞结构混杂。

字段顺序如下：

| 字段 | 说明 | 性质 |
|---|---|---|
| morphology_id | 形貌观察局部 ID | 项目管理 |
| global_id | 形貌观察全局稳定 ID | 项目管理 |
| phase_state_id | 对应相状态 | 记录结构 |
| lamellar_thickness | 片晶厚度 | 原文值 |
| long_period | 长周期 | 原文值 |
| fold_description | 链折叠描述 | 原文值 |
| orientation_factor | 取向因子 | 原文值 |
| description | 其他形貌描述 | 原文值 |

这里的“链折叠”通常描述层片尺度的折叠形貌，不等于允许一条无限周期链在小晶胞内任意折回。用于原子级 CSP 时仍需明确区分晶胞内周期链构象与片晶表面的折叠。

### 4.18 structure_models

structure_model 保存作者给出的候选、初始、解出或精修后的原子/联合原子/伪原子模型。模型与“作者如何得到模型”的过程分开：坐标本体在这里，解析和精修过程在后两节。

字段顺序如下：

| 字段 | 说明 | 性质 |
|---|---|---|
| model_id | 模型局部 ID | 项目管理 |
| global_id | 模型全局 ID | 项目管理 |
| phase_state_id | 对应相状态 | 记录结构 |
| unit_cell_id | 模型采用的晶胞 | 记录结构 |
| symmetry_id | 模型采用的对称性 | 记录结构 |
| model_role | initial、candidate、accepted_solution、refined、average_structure、comparison 或 other | 整理分类 |
| author_disposition | accepted、preferred、candidate、rejected、alternative、unresolved、failed 或 not_stated | 作者态度的整理分类 |
| capture_origin | direct_table_transcription、source_machine_readable、direct_prose_transcription 或 digitized_from_figure | 提取方式分类 |
| model_completeness | full、non_hydrogen、partial、fragment 或 unknown | 整理分类 |
| coordinate_type | fractional、cartesian、cylindrical、helical、internal、mixed 或 unknown | 原文依据的分类 |
| coordinate_scope | asymmetric_unit、unit_cell、supercell、chain_fragment 或 unknown | 原文依据的分类 |
| coordinate_convention | 圆柱、螺旋、内坐标或混合坐标所采用的作者约定；也可明确记为缺失 | 原文值/明确缺失 |
| atom_sites | 原子位点数组 | 原文值/图上数字化值 |
| source_chemical_representation_ids | 与模型原子标签或连接表相对应的来源化学表示 | 记录结构 |
| bonds | 不跨越晶胞边界的普通成键关系 | 原文值 |
| periodic_bonds | 周期成键 | 原文值 |
| hydrogen_treatment | 氢原子如何处理，可明确缺失 | 原文值/明确缺失 |
| disorder_model_ids | 指向作者报告的无序模型 | 记录结构 |
| reported_setting_description | 坐标与晶胞设置的作者描述 | 原文值 |
| status_basis_claim_ids | 支持模型角色和作者态度分类的 claim | 分类依据 |
| digitization_ids | capture_origin 为 digitized_from_figure 时，指向实际数字化过程；此时必需 | 项目溯源 |
| artifact_ids | 坐标表或机器可读文件 | 项目管理 |

模型必须至少有 atom_sites 或 artifact_ids。capture_origin 明确排除了“项目后来重建”：由项目补氢、对称展开、坐标变换或能量优化生成的模型应作为 derivation_event 输出及其 artifact 保存，不能伪装为 direct transcription。

atom_site 的字段顺序如下：

| 字段 | 说明 | 性质 |
|---|---|---|
| atom_site_id | 位点局部 ID | 项目管理 |
| global_id | 位点全局稳定 ID | 项目管理 |
| label | 作者使用的位点标签 | 原文值 |
| site_representation | atom、united_atom 或 pseudoatom | 原文依据的分类 |
| type_symbol | 元素或作者定义的位点类型 | 原文值 |
| site_composition | 联合原子、伪原子或混占的组成 | 原文值 |
| coordinate_type | 该位点的 fractional、cartesian、cylindrical、helical、internal 或 unknown 坐标类型；混合模型中每个位点必需 | 原文依据的分类 |
| coordinates | 与坐标类型相符的坐标三元组、圆柱/螺旋位置或内坐标集合 | 原文值 |
| occupancy | 占有率 | 原文值 |
| wyckoff_symbol | Wyckoff 字母 | 原文值 |
| site_multiplicity | 位点多重性 | 原文值 |
| adp | 原子位移参数 | 原文值 |
| disorder_group | 无序组 | 原文值 |
| is_symmetry_unique | 项目对该表是否为对称独立位点的结构标记 | 整理分类 |

坐标定义按 Schema 出现顺序解释如下：

- `coordinate_triplet` 的字段依次为 coordinate_system、x、y、z、unit，适用于 fractional 或 cartesian；x、y、z 是逐分量的 `reported_number`。笛卡尔坐标要求 unit，分数坐标通常没有单位。
- `cylindrical_coordinate_triplet` 的字段依次为 coordinate_system、radial、azimuthal、axial、convention_description，适用于 cylindrical 或 helical。三项均使用 `reported_numeric`，而 `convention_description` 必须保存作者的半径、方位角、轴向和手性/相位约定，或明确标记约定缺失。
- `internal_coordinate_parameter` 的字段依次为 parameter_id、parameter_type、atom_refs、value、reported_definition，可记录键长、键角、二面角、螺旋参数或其他作者定义的内坐标。
- `internal_coordinate_set` 的字段依次为 coordinate_system、parameters、convention_description；必须至少有一个参数，并明确保存内坐标约定或其缺失。

模型级 coordinate_type 为 mixed 时，每个 atom_site 必须写自己的 coordinate_type。模型级 coordinate_type 为 cylindrical、helical、internal 或 mixed 时，`coordinate_convention` 必需。不要因坐标类型看起来明显而擅自改变数值，也不要把一种坐标换算成另一种后回写 source_report；换算结果属于 derivation_layer。

普通键和周期键必须分开。`intra_cell_bond` 的字段依次为 bond_id、global_id、atom_1、atom_2、bond_order、claim、reported_text；`periodic_bond` 的字段依次为 bond_id、global_id、atom_1、atom_2、cell_translation、bond_order、claim、reported_text。两者都有包内 bond_id、跨文件 global_id 和来源 claim；periodic_bond 还必须给出跨晶胞平移向量。项目根据坐标猜出的键不能伪装为作者报告，应进入派生层或外部计算记录。

adp 的字段顺序为 parameterization、component_completeness、isotropic、equivalent_isotropic_parameterization、equivalent_isotropic、anisotropic_11、anisotropic_22、anisotropic_33、anisotropic_12、anisotropic_13、anisotropic_23、components_missing、convention_description、constraint_description。parameterization 可为 Uiso、Biso、Uij、Bij、beta_ij、none 或 unknown。`isotropic` 保存作者给出的 Uiso/Biso；`equivalent_isotropic` 保存从各向异性参数表示出的 Ueq/Beq，并由 `equivalent_isotropic_parameterization` 明确是哪一种，二者不能混用。

isotropic、equivalent_isotropic 和六个 anisotropic 分量使用 `reported_numeric` 或 `missing_value`：来源明确给出单位才写单位；来源没有写单位时保留为 reported_number，不能补造。对 Uij、Bij 或 beta_ij，`component_completeness` 必需，可选 all_six_explicitly_reported、symmetry_or_constraint_reconstructable、partial、values_not_reported 或 ambiguous。`all_six_explicitly_reported` 要求六个位置全部是真实 reported_numeric，不能用六个 missing_value 冒充完整；`symmetry_or_constraint_reconstructable` 要求至少有一个真实数值分量并保存 constraint_description；`partial` 也要求至少有一个真实数值分量；`values_not_reported` 则要求 components_missing，且不得同时放入真实数值分量。旧文献只列对称独立分量时，应逐项保存已有分量，并用 constraint_description 与完整度状态说明其余分量，不得补造。

特别注意：beta_ij、Uij 和 Bij 不是可无条件互换的同一个数。来源未说明约定时，应把 convention_description 记为 missing 或保存原文含混描述；任何换算都进入 derivation_layer，并显式记录公式、晶胞和变换。

### 4.19 structure_solutions

structure_solution 记录作者怎样从数据、化学模型和搜索空间得到候选结构或接受模型。这里是“来源报告的结构解析过程”，不是项目后来运行的 CSP。

字段顺序如下：

| 字段 | 说明 | 性质 |
|---|---|---|
| solution_id | 解析过程局部 ID | 项目管理 |
| global_id | 全局 ID | 项目管理 |
| phase_state_id | 对应相状态 | 记录结构 |
| status | reported_success、candidates_only、ambiguous 或 reported_failure | 原文依据的分类 |
| reported_method | 作者对完整方法的描述 | 原文值 |
| primary_method | 主要解析方法 | 原文值 |
| secondary_method | 辅助解析方法 | 原文值 |
| input_dataset_ids | 作者使用的数据集 | 记录结构 |
| input_model_ids | 作者使用的初始模型 | 记录结构 |
| search_variables | 搜索了哪些自由度 | 原文值 |
| objective_terms | 目标函数各项 | 原文值 |
| software | 作者报告的软件 | 原文值 |
| independent_run_count | 独立搜索次数 | 原文值 |
| candidates | 候选模型及结果 | 原文值与分类 |
| selected_model_id | 作者选中的模型 | 记录结构 |
| status_basis_claim_ids | 支持解析过程 status 的原文 claim；必需 | 分类依据 |
| author_conclusion | 作者结论 | 原文值 |

status 为 reported_success 时必须记录 selected_model_id，但不强制文献一定列出候选清单；只有作者确实报告候选时才填写 candidates。status 为 candidates_only 时至少保留 candidates。失败结果也应忠实记录，因为它们对判断结构确定性和建立训练数据同样重要。

objective_term 的字段依次为 term_name、reported_definition、weight、unit。candidate_model_result 的字段依次为 candidate_id、model_id、author_disposition、rank、objective_value、energy、diffraction_agreement、selection_or_rejection_reason、status_basis_claim_ids。作者报告多个候选时全部保留，并用 author_disposition 与依据 claim 区分接受、候选和拒绝。

### 4.20 refinements

refinement 描述作者对晶胞、轮廓、坐标、占有率或其他参数进行的精修。Pawley/Le Bail 的轮廓拟合、Rietveld 结构精修和能量最小化不是同一层级，必须由 refinement_type 区分。

字段顺序如下：

| 字段 | 说明 | 性质 |
|---|---|---|
| refinement_id | 精修过程局部 ID | 项目管理 |
| global_id | 全局 ID | 项目管理 |
| phase_state_ids | 本次精修涉及的一个或多个相状态；必需且非空 | 记录结构 |
| primary_phase_state_id | 多相精修中作者或记录明确的主要相状态；可选 | 记录结构 |
| status | reported_success、reported_partial、reported_failure、method_only 或 ambiguous_in_source | 原文依据的分类 |
| refinement_type | rietveld、whole_pattern、pawley、le_bail、single_crystal_least_squares、fiber_least_squares、coordinate_refinement、energy_minimization、combined 或 other | 原文依据的分类 |
| reported_method | 作者报告的完整精修方法 | 原文值 |
| target_function | 作者报告的最小化目标或目标函数 | 原文值 |
| input_dataset_ids | 输入数据 | 记录结构 |
| input_model_ids | 输入模型 | 记录结构 |
| output_model_ids | 输出模型 | 记录结构 |
| phase_specific_results | 联合多相精修中按 phase_state 拆开的模型、相分数、拟合统计或说明 | 原文值与记录结构 |
| structure_factor_basis | 基于 F、F²等 | 原文值 |
| weighting_scheme | 权重方案 | 原文值 |
| profile_function | 峰形/轮廓函数 | 原文值 |
| background_model | 背景模型 | 原文值 |
| preferred_orientation_model | 择优取向修正 | 原文值 |
| restraints_and_constraints | 几何、对称和参数约束/限制 | 原文值 |
| refined_parameters | 作者说明实际放开或精修了哪些参数 | 原文值 |
| parameter_correlations | 作者报告的参数相关性或协方差信息 | 原文值 |
| refinement_sequence | 分阶段放开哪些参数 | 原文值 |
| observation_count | 观测数 | 原文值 |
| refined_parameter_count | 精修参数数 | 原文值 |
| restraint_count | restraint 数量 | 原文值 |
| constraint_count | constraint 数量 | 原文值 |
| hydrogen_treatment | 氢处理 | 原文值 |
| fit_statistics | 拟合统计量 | 原文值 |
| software | 作者报告的软件 | 原文值 |
| convergence_or_failure_description | 收敛或失败描述 | 原文值 |
| status_basis_claim_ids | 支持精修 status 的原文 claim；必需 | 分类依据 |
| artifact_ids | 精修输入输出文件 | 项目管理 |

reported_success 或 reported_partial 只表示作者怎样报告结果；Schema 不强迫历史论文一定同时给出 output_model_ids 或 fit_statistics，避免为了“完整”而补造模型或指标。reported_failure 必须保留失败描述。只有 R 值而没有模型变化时，不应自动判定为“现代出版级原子坐标精修”；反过来，缺少 R 值也不应由 Schema 擅自否定作者的成功表述，而应在独立的结构报告完整性或用途可用性评价中列为缺项。

`phase_refinement_result` 的字段顺序为 phase_result_id、global_id、phase_state_id、output_model_ids、reported_phase_fraction、fit_statistics、notes。前两个字段使逐相结果在包内和跨文件都能稳定寻址；该对象用于一个联合精修内部的逐相结果，并至少包含后四项中的一项。总体 fit_statistics 与逐相 fit_statistics 不能互相冒充；同一结果若只对某个相成立，应放在对应 phase_specific_results 条目中。

weighting_scheme 的字段依次为 code、details。

每个 restraint_or_constraint 的字段依次为 item_id、kind、target、atom_or_parameter_refs、reported_definition、target_value、weight_or_sigma。kind 可为 restraint、constraint、fixed_parameter、soft_penalty 或 other；target 可区分 bond_length、bond_angle、torsion、planarity、occupancy、adp、coordinate、unit_cell、symmetry、chain_geometry、profile 或 other。

fit_statistics 的字段顺序为：

| 字段 | 说明 |
|---|---|
| r_p | Rp |
| r_wp | Rwp |
| r_exp | Rexp |
| r_bragg | Bragg R |
| r_factor | 常规 R |
| weighted_r_factor | 加权 R |
| r_f_squared | F²相关 R |
| goodness_of_fit | 拟合优度 |
| chi_squared | χ² |
| custom_statistics | 来源自定义统计量 |

custom_statistics 中每项字段依次为 name、reported_definition、value。必须保留作者对自定义指标的定义，不能只抄一个没有语义的数字。

### 4.21 source_reported_computations

这里保存论文作者明确报告的计算，例如能量评价、几何优化或衍射模拟。它与项目后来为了补数据、CSP 或验证而运行的计算严格分开。

字段顺序如下：

| 字段 | 说明 | 性质 |
|---|---|---|
| computation_id | 计算局部 ID | 项目管理 |
| global_id | 全局 ID | 项目管理 |
| phase_state_ids | 涉及的相状态 | 记录结构 |
| polymer_ids | 不依赖某个明确晶相状态、而是针对聚合物本身的作者计算 | 记录结构 |
| purpose | energy_evaluation、geometry_optimization、diffraction_simulation、density_calculation、conformation_search、model_comparison 或 other | 原文依据的分类 |
| reported_method | 作者报告的方法 | 原文值 |
| software | 作者报告的软件 | 原文值 |
| input_model_ids | 作者使用的输入模型 | 记录结构 |
| output_model_ids | 作者产生的输出模型 | 记录结构 |
| reported_results | 作者报告的结果 | 原文值 |
| author_disposition | accepted、preferred、candidate、rejected、unresolved、failed 或 not_stated | 作者态度的整理分类 |
| status_basis_claim_ids | 支持 author_disposition 的原文 claim；必需 | 分类依据 |
| artifact_ids | 来源提供的计算文件 | 项目管理 |

该对象必须通过 phase_state_ids、polymer_ids、input_model_ids 或 output_model_ids 至少一种方式明确计算上下文。因此，作者对一个具体晶相的能量计算可按 phase_state 关联，作者对尚未绑定晶相的聚合物构象计算可按 polymer 关联。判断数据层的简单规则仍是看“谁做的”：论文作者做并报告的计算放这里；数据整理项目后来做的计算放 derivation_layer。

### 4.22 figure_digitizations

figure_digitization 记录项目如何从来源图中读取数值。数字化得到的数值仍然基于原文证据，但并非作者直接给出的精确表格值，所以必须保留方法、坐标标定和数字化误差。

字段顺序如下：

| 字段 | 说明 | 性质 |
|---|---|---|
| digitization_id | 数字化任务局部 ID | 项目管理 |
| global_id | 全局 ID | 项目管理 |
| evidence_span_id | 指向被数字化的图 | 项目管理 |
| method | 人工点选、曲线追踪等方法 | 项目管理 |
| software | 数字化软件 | 项目管理 |
| axis_calibration | 各坐标轴的标定 | 项目管理 |
| output_artifact_ids | 输出 CSV 等文件 | 项目管理 |
| review | 风险与审核状态 | 项目管理 |
| notes | 说明遮挡、线宽、分辨率等问题 | 项目管理 |

axis_calibration 中每项依次包含 axis、unit、calibration_points；至少要有两个标定点，每个点是“像素坐标—数据坐标”对。数字化值应在对应 reported_number/quantity 中携带 digitization_uncertainty，不能假装具有图中未支持的有效数字。凡 dataset 的 source_origin 或 structure_model 的 capture_origin 为 digitized_from_figure，相应对象都必须通过 `digitization_ids` 指向这里的实际数字化记录；仅写“来自图”而没有数字化谱系是不完整的。

### 4.23 advanced_extensions

这是 source_report 的最后一个数组，用于少数核心 Schema 尚不能完整展开的高级结构现象。

每个 advanced_structure_extension 的字段顺序如下：

| 字段 | 说明 | 性质 |
|---|---|---|
| extension_id | 高级扩展局部 ID | 项目管理 |
| global_id | 高级扩展全局稳定 ID | 项目管理 |
| phase_state_id | 扩展现象所属的具体相状态 | 记录结构 |
| extension_type | superspace_group、incommensurate_modulation、complex_diffuse_scattering 或 other | 原文依据的分类 |
| description | 作者报告的详细内容 | 原文值 |

它适合暂存超空间群、非公度调制和复杂漫散射等原文内容，但不应成为绕过核心字段的“杂物箱”。如果普通晶胞、空间群、坐标或精修信息已有明确核心字段，仍应使用前面的标准对象。

## 5. normalization_layer

从这里开始，内容不再是作者原文值。normalization_layer 保存项目为跨文献比较而做的规范实体关联、参考化学模型和可追踪标准化。它必须可回溯到 source_report，且永远不能覆盖或替换原文。

顶层内部字段顺序如下，三个数组都必需，即使为空：

~~~json
{
  "normalization_layer": {
    "canonical_entity_links": [],
    "project_reference_chemical_models": [],
    "normalization_events": []
  }
}
~~~

### 5.1 canonical_entity_links

这个数组回答“文献中的这个名称或相，和项目规范库里的哪个实体对应”。它建立链接，不修改 source_polymer_entity.reported_names。

每个 canonical_entity_link 的字段顺序如下：

| 字段 | 说明 | 性质 |
|---|---|---|
| link_id | 规范关联局部 ID | 项目管理 |
| global_id | 关联全局 ID | 项目管理 |
| source_entity_ref | 指向 source_report 中的聚合物、相等对象 | 项目输入 |
| canonical_entity_global_id | 规范实体的稳定 ID | 项目规范化 |
| canonical_entity_type | polymer、polymer_family、polymorph、chemical_component 或 other | 项目规范化 |
| canonical_label | 规范显示名 | 项目规范化 |
| mapping_strength | exact_match、close_match、family_only、possible_match 或 unresolved | 项目判断 |
| registry | 使用的规范库 | 项目管理 |
| input_claim_ids | 支持匹配的原文 claim | 溯源 |
| mapping_method | 名称规则、人工判断、标识符映射等方法 | 项目方法 |
| confidence | 0–1 的实体匹配信心 | 项目判断 |
| review | 风险审核 | 项目管理 |
| not_reported_by_source | 固定为 true | 分层护栏 |
| note | 匹配限制或歧义说明 | 项目说明 |

registry 的字段顺序为 name、version、uri。版本是必需的，因为规范库更新后，同一个名称可能得到不同映射。

### 5.2 project_reference_chemical_models

该数组保存项目为了 CSP、机器学习或知识图谱准备的规范化化学连接模型。只有论文中的来源聚合物能够通过已经人工审核的规范实体链接，被确定为身份无歧义的常见均聚物，而论文又没有给出可计算的重复单元结构时，才可以在这里关联项目参考模型。它始终位于 normalization_layer，绝不是 source_report 中的文献提取事实。

字段顺序如下：

| 字段 | 说明 | 性质 |
|---|---|---|
| reference_model_id | 参考模型局部 ID | 项目管理 |
| global_id | 参考模型全局 ID | 项目管理 |
| source_polymer_id | 指向 source_report.polymer_entities 中被补充参考模型的来源聚合物 | 记录结构 |
| canonical_entity_link_id | 指向建立无歧义身份依据、且已经人工审核的 canonical_entity_link | 规范化依据 |
| canonical_polymer_global_id | 所属规范聚合物 | 项目关联 |
| eligibility_scope | 固定为 unambiguous_common_homopolymer | 资格护栏 |
| eligibility_basis | 用通俗文字说明为何该来源身份在当前规范库版本下属于常见均聚物且没有歧义 | 项目判断与审核依据 |
| representation_type | PSMILES、BigSMILES、SMILES_with_connection_atoms、connection_table、graph 或 other | 项目参考 |
| representation | 实际字符串或序列化表示 | 项目参考 |
| connection_atom_labels | 聚合物向前/向后连接原子标签 | 项目参考 |
| stereochemical_scope | 模型覆盖了哪些立体化学信息 | 项目参考 |
| registry | 模型来源库的 name、version、uri | 项目管理 |
| project_reference_only | 固定为 true | 分层护栏 |
| not_reported_by_source | 固定为 true | 分层护栏 |
| review | 参考模型的风险审核 | 项目管理 |

这条链路应读作：来源聚合物 → 经人工审核的规范实体链接 → 规范聚合物 → 项目参考化学模型。它使记录既能忠实说“原文只报告名称”，又能为后续 CSP 提供一个明确标注来源的链结构起点。`eligibility_scope` 不是泛化授权；共聚物、共混物、身份不明、连接方式不明或立构信息会改变唯一结构的情况均不在此资格范围内。参考模型不是对原文缺失的悄悄填补，也不能反向写入 source_chemical_representations。

### 5.3 normalization_events

normalization_event 记录一次具体标准化：输入是什么、使用哪条规则、产生什么输出以及能否反变换。

字段顺序如下：

| 字段 | 说明 | 性质 |
|---|---|---|
| normalization_id | 标准化事件局部 ID | 项目管理 |
| global_id | 全局 ID | 项目管理 |
| operation_class | lexical_normalization、unit_conversion、symbol_normalization、identifier_normalization、entity_resolution、setting_standardization、coordinate_standardization 或 other | 项目方法分类 |
| inputs | 输入引用数组 | 项目溯源 |
| rule_id | 使用的规则 ID | 项目方法 |
| rule_version | 规则版本 | 项目方法 |
| method_description | 人能读懂的方法说明 | 项目方法 |
| software | 项目用于标准化的软件 | 项目方法 |
| transformation | 明确的变换 | 项目方法 |
| outputs | 标准化输出数组 | 项目结果 |
| review | 风险审核 | 项目管理 |
| performed_at | 执行时间 | 项目管理 |
| not_reported_by_source | 固定为 true | 分层护栏 |

input_reference 的字段顺序为 reference_type、local_id、global_id、field。reference_type 可为 claim、entity、normalization、derivation、artifact 或 external_registry_entity；field 可把引用缩小到对象的具体字段。记录内部对象必须给出 local_id；外部注册表实体必须给出 global_id，local_id 仅在项目确实为它建立了本地别名时填写，不能为了通过Schema而虚构。

output_value 的字段顺序为 output_id、subject_ref、predicate、value、unit、value_origin、not_reported_by_source、note。value_origin 在本层通常是 normalized 或 project_reference；not_reported_by_source 固定为 true。

transformation 的字段顺序如下：

| 字段 | 说明 |
|---|---|
| transformation_type | basis_change、origin_shift、coordinate_transform、unit_conversion、supercell、subcell 或 other |
| description | 用自然语言说明变换 |
| matrix | 3×3 变换矩阵 |
| translation | 三维平移向量 |
| equation_or_rule | 公式或规则 |
| reversibility | reversible、reversible_with_metadata、noninvertible 或 unknown |
| inverse_description | 逆变换说明 |

标准化采用“引用后产生输出”，不复制两份来源数据。例如，将 7.42 Å 标准化为 0.742 nm 时，原来的 length_a 仍留在 source_report，normalization_event.inputs 指向该 claim，outputs 单独保存 0.742 nm。

~~~json
{
  "normalization_id": "norm_cell_a_nm_001",
  "operation_class": "unit_conversion",
  "inputs": [
    {"reference_type": "claim", "local_id": "cl_cell_a_001"}
  ],
  "rule_id": "PCX-UNIT-ANGSTROM-TO-NM",
  "rule_version": "1.0",
  "outputs": [
    {
      "output_id": "out_cell_a_nm_001",
      "subject_ref": {"entity_type": "unit_cell", "local_id": "cell_alpha_001"},
      "predicate": "length_a",
      "value": 0.742,
      "unit": "nm",
      "value_origin": "normalized",
      "not_reported_by_source": true
    }
  ],
  "review": {"risk_level": "low", "status": "machine_checked"},
  "not_reported_by_source": true
}
~~~

## 6. derivation_layer

derivation_layer 保存项目后来计算或科学推断的结果。它与 normalization_layer 的区别是：规范化通常是在不改变科学含义的前提下换名字、单位或表示；派生会通过公式、算法或假设产生新的科学信息。

本层只有一个必需数组，顺序如下：

~~~json
{
  "derivation_layer": {
    "derivation_events": []
  }
}
~~~

### 6.1 derivation_events

每个 derivation_event 的字段顺序如下：

| 字段 | 说明 | 性质 |
|---|---|---|
| derivation_id | 派生事件局部 ID | 项目管理 |
| global_id | 全局 ID | 项目管理 |
| derivation_type | unit_cell_volume、implied_cell_angles、density_calculation、space_group_identification、setting_transformation、coordinate_transformation、hydrogen_reconstruction、diffraction_simulation、energy_evaluation、periodic_chain_model 或 other | 项目科学方法分类 |
| inputs | 输入引用 | 项目溯源 |
| assumptions | 计算中采用的假设 | 项目科学说明 |
| method | 方法对象 | 项目科学方法 |
| transformation | 若有坐标/设置变换，完整记录 | 项目方法 |
| outputs | 派生输出 | 项目结果 |
| uncertainty_propagation | 输入误差如何传播 | 项目结果质量 |
| review | 风险审核 | 项目管理 |
| performed_at | 计算时间 | 项目管理 |
| not_reported_by_source | 固定为 true | 分层护栏 |

method 的字段顺序为 name、version、equation_or_algorithm、software。不能只写“计算得到”；至少要给方法名称和版本，最好给公式/算法及软件。

uncertainty_propagation 使用 propagated_uncertainty，字段顺序为：

| 字段 | 说明 |
|---|---|
| status | calculated、not_calculated、not_possible 或 not_applicable |
| value | 传播后的不确定度 |
| unit | 单位 |
| method | 传播方法 |
| input_uncertainty_refs | 输入不确定度引用 |
| reason | 未计算或无法计算的原因 |

status=calculated 时必须有 value 和 method；status=not_calculated 或 not_possible 时必须写 reason。没有作者误差不等于误差为零。

下面的例子表示“由作者报告的正交晶系补出三个角”，但补出的角被明确标记为项目派生：

~~~json
{
  "derivation_id": "der_implied_angles_001",
  "derivation_type": "implied_cell_angles",
  "inputs": [
    {
      "reference_type": "entity",
      "local_id": "cell_alpha_001",
      "field": "crystal_system"
    }
  ],
  "assumptions": [
    "按文献明确报告的 orthorhombic 晶系采用常规定义"
  ],
  "method": {
    "name": "crystal-system metric implication",
    "version": "1.0",
    "equation_or_algorithm": "orthorhombic => alpha = beta = gamma = 90 degrees"
  },
  "outputs": [
    {
      "output_id": "out_alpha_001",
      "subject_ref": {"entity_type": "unit_cell", "local_id": "cell_alpha_001"},
      "predicate": "angle_alpha",
      "value": 90,
      "unit": "degree",
      "value_origin": "derived",
      "not_reported_by_source": true
    }
  ],
  "uncertainty_propagation": {
    "status": "not_applicable"
  },
  "review": {
    "risk_level": "medium",
    "status": "human_verified"
  },
  "not_reported_by_source": true
}
~~~

用于 polymer CSP 的补氢、周期链连接、空间群再识别、能量搜索、几何优化和衍射模拟也都按同样原则记录：输入、假设、方法、输出、不确定性和审核必须齐全。

## 7. conflict_sets

该数组显式保留来源内部或主文献与补充材料之间的冲突。忠实提取不是替作者“修正”冲突，而是保留所有 claim，再说明它们互相矛盾。

每个 conflict_set 的字段顺序如下：

| 字段 | 说明 | 性质 |
|---|---|---|
| conflict_id | 冲突集局部 ID | 项目管理 |
| global_id | 冲突集全局 ID | 项目管理 |
| conflict_type | different_values、different_units、different_assignments、text_table_mismatch、main_supplement_mismatch 或 other | 项目分类 |
| claim_ids | 所有互相冲突的 claim；至少两个 | 原文主张引用 |
| status | unresolved、explained 或 selection_available | 项目处理状态 |
| description | 冲突具体是什么 | 项目说明 |
| selection | 可选的解释性选择 | 项目判断 |

selection 的字段顺序为 selection_status、preferred_claim_id、rationale、review。selection_status 只能是 machine_suggested 或 human_confirmed。它表示下游使用时可以优先采用哪一项，不会删除其他 claim，也不会把“首选”改写成“唯一真值”。

~~~json
{
  "conflict_id": "conf_cell_b_001",
  "conflict_type": "main_supplement_mismatch",
  "claim_ids": ["cl_b_main", "cl_b_si"],
  "status": "selection_available",
  "description": "正文表 2 与补充表 S1 的 b 参数不同",
  "selection": {
    "selection_status": "human_confirmed",
    "preferred_claim_id": "cl_b_si",
    "rationale": "补充表注明为最终精修值；正文值仍保留",
    "review": {
      "risk_level": "high",
      "status": "human_verified"
    }
  }
}
~~~

## 8. relationships

relationships 把聚合物、样品、相、状态、数据集、晶胞、模型等组织成知识图谱边。许多基本关联已经通过对象内的 ID 字段表达；这里主要容纳需要显式语义、跨层或跨记录表达的关系，避免复制完整对象。

每个 relationship 的字段顺序如下：

| 字段 | 说明 | 性质 |
|---|---|---|
| relationship_id | 关系局部 ID | 项目管理 |
| global_id | 关系全局 ID | 项目管理 |
| subject_ref | 主语对象引用 | 记录结构 |
| predicate | 关系谓词，例如 has_polymorph、derived_from | 项目语义 |
| object_ref | 宾语对象引用 | 记录结构 |
| relationship_layer | source_reported、record_structural、normalized 或 derived | 分层标记 |
| mapping_strength | exact_match、close_match、broader_match、possible_match 或 unresolved | 项目判断 |
| basis_claim_ids | 若关系由原文报告，链接依据 claim | 原文依据 |
| normalization_ids | 若关系来自规范化，链接事件 | 项目溯源 |
| derivation_ids | 若关系来自派生，链接事件 | 项目溯源 |
| confidence | 0–1 的关系判断信心 | 项目判断 |
| review | 风险审核 | 项目管理 |

relationship_layer 决定如何理解关系：

- source_reported：作者明确说出了该关系，Schema 要求 basis_claim_ids。
- record_structural：只是当前 JSON 的组织关系，例如模型属于某 phase_state。
- normalized：来自实体规范化，Schema 要求 normalization_ids。
- derived：来自计算或科学推断，Schema 要求 derivation_ids。

这三个条件性依据字段是防止“只贴层级标签却没有谱系”。record_structural 表示 JSON 内部组织边，本身不产生新的来源或科学主张，所以不强制附加上述事件 ID。

## 9. review_events

review_events 保存风险分级审核的实际决策。它与每个 claim 内的简短 review 状态互补：claim.review 告诉你当前状态，review_event 告诉你谁在何时、按什么政策、针对哪些字段作了什么决定。

每个 review_event 的字段顺序如下：

| 字段 | 说明 |
|---|---|
| review_event_id | 审核事件局部 ID |
| global_id | 审核事件全局 ID |
| risk_category | critical_crystallographic_field、low_confidence_ocr、digitized_figure、nonstandard_setting、coordinate_transformation、entity_resolution、conflict_preference、candidate_label、periodic_connectivity、large_dataset_transcription 或 other |
| risk_level | low、medium、high 或 critical |
| targets | 被审核的对象或字段 |
| decision | verified、verified_source_conflict、needs_correction、rejected 或 unresolved |
| rationale | 审核理由 |
| reviewer | 审核者 |
| reviewed_at | 审核时间 |
| policy_id | 使用的审核政策 |
| policy_version | 政策版本 |

targets 中每个 review_target 的字段顺序为 target_type、local_id、field。target_type 枚举按 Schema 顺序为 document、artifact、claim、evidence_span、polymer_entity、sample、phase、phase_state、crystal_component、diffraction_experiment、supporting_observation、dataset、indexing_result、unit_cell、symmetry_assignment、polymer_crystal_features、density_observation、morphology_observation、structure_model、atom_site、bond、periodic_bond、structure_solution、indexing_candidate、phase_refinement_result、refinement、source_reported_computation、figure_digitization、advanced_structure_extension、canonical_entity_link、project_reference_chemical_model、normalization、derivation、conflict_set、conflict_selection、candidate_label、relationship、validation_assessment 和 other。field 可进一步精确到一个高风险字段。这样审核事件能够准确落到晶相组分、单个原子位点、单条键、单个指标化候选或多相精修的逐相结果，不必把这些高风险对象含糊地标成 other。

verified_source_conflict 很重要：它表示“已核对，来源确实矛盾”，不是“数据提取错误”。这使忠实保留冲突与质量审核可以同时成立。

## 10. validation_report

validation_report 是项目验证器生成的快照，不是作者的精修报告。它同时给出 JSON Schema 结构是否合法、语义规则发现了什么问题，以及数据是否满足不同用途。draft、machine_reviewed 或 human_reviewed 记录可以暂不带它；released 记录必须带它。

validation_report 的字段顺序如下：

| 字段 | 说明 |
|---|---|
| report_id | 验证报告局部 ID |
| global_id | 验证报告全局 ID |
| schema_valid | 是否通过 JSON Schema 结构验证 |
| schema_id | 验证所用 Schema ID |
| semantic_rule_set_id | 语义规则集 ID |
| semantic_rule_set_version | 语义规则集版本 |
| generated_at | 报告生成时间 |
| validator_version | 验证器版本 |
| findings | 逐条语义发现 |
| assessments | 多维可用性评价 |
| open_fatal_count | 尚未关闭的 fatal 数 |
| open_error_count | 尚未关闭的 error 数 |
| notes | 报告说明 |

schema_valid=true 只表示 JSON 的结构、类型和条件满足 Schema，并不表示晶体结构科学上正确，也不表示达到出版级精修。后者要看 findings、assessments、证据和人工审核。

### 10.1 findings

每个 semantic_finding 的字段顺序如下：

| 字段 | 说明 |
|---|---|
| finding_id | 发现局部 ID |
| rule_id | 形如 PCX-CELL-001 的规则 ID |
| rule_set_version | 规则集版本 |
| result | pass、fail、not_applicable 或 not_evaluated |
| severity | fatal、error、review_required、warning 或 info |
| status | open、acknowledged、resolved、accepted_source_conflict 或 not_applicable |
| entity_refs | 涉及的实体 |
| json_pointers | 精确到字段的 JSON Pointer |
| related_claim_ids | 相关原文 claim |
| related_evidence_span_ids | 相关证据 |
| blocks_dimensions | 该问题阻断哪些可用性维度 |
| message | 英文或机器可读消息 |
| message_zh | 中文消息 |
| remediation_note | 建议怎样处理 |

accepted_source_conflict 与审核中的 verified_source_conflict 对应：规则可以确认来源有冲突，同时不把它错误归咎于提取过程。

与结构模型连接关系直接相关的语义规则还包括 PCX-MOD-011 和 PCX-MOD-012：前者检查普通 `bonds` 与跨晶胞 `periodic_bonds` 是否分开表达、周期键是否具有必要的晶胞平移；后者检查 `structure_model.source_chemical_representation_ids` 是否能解析到来源层中的化学表示。它们只报告或阻断用途维度，不会根据坐标自动生成键，也不会替项目猜测模型与化学表示的对应关系。

### 10.2 assessments

assessment_type 可为 source_fidelity、evidence_coverage、risk_review、minimum_scope_c、crystallographic_consistency、refinement_reproducibility、csp_source_input_complete、csp_energy_search_ready、csp_diffraction_guided_ready、ml_eligibility 或 kg_linkability。它们是彼此独立的维度；例如记录可以忠实完整，却仍因没有坐标而不具备 CSP 衍射引导就绪性。`refinement_reproducibility` 检查现代出版级结构报告的要素是否足以复核或复现，不重新精修数据，也不以一个总分替代逐项缺失、歧义、冲突和待审核清单。

每个 assessment 的字段顺序如下：

| 字段 | 说明 |
|---|---|
| assessment_id | 评价局部 ID |
| global_id | 评价全局 ID |
| assessment_type | 评价维度 |
| profile_id | 使用的评价配置 |
| profile_version | 配置版本 |
| target_refs | 评价针对哪些对象 |
| status | ready、conditionally_ready、not_ready、not_applicable、not_evaluated、met、conditionally_met 或 not_met |
| basis | source_report_only、source_plus_normalized、source_plus_derived、project_reference_used、mixed 或 not_applicable |
| available_inputs | 已具备的输入 |
| missing_items | 缺失项 |
| ambiguous_items | 含混项 |
| conflicting_items | 冲突项 |
| review_required_items | 待审核项 |
| blocking_rule_ids | 阻断该维度的规则 |
| warning_rule_ids | 仅警告的规则 |
| metrics | 可复算的汇总指标 |
| evaluated_at | 评价时间 |
| validator_version | 评价器版本 |

`PCX-VAL-001` 把这里的 assessment 当成版本化评价快照核验。每条快照的 profile_id 必须解析到已安装 profile，profile_version 和 assessment_type 必须一致，并包含 profile 集合声明的全部输出字段。当前验证器能对同一 target_refs 目标重算时，内嵌 status 也必须与重算状态一致。比较忽略 assessment_id、global_id、evaluated_at 和 validator_version 这类合法动态字段。验证器必须先完成任务评价，再执行该完整性规则，避免规则自身产生的 finding 递归改变正在比较的状态。失败表示验证报告陈旧或不完整，不表示 Schema 会自动修改来源数据。

basis 必须明确说明评价使用了哪一层数据。若 CSP 可用性依赖项目补画的链结构，就应写 project_reference_used 或 mixed，不能声称完全来自 source_report。

available_inputs、missing_items、ambiguous_items、conflicting_items 和 review_required_items 都使用 readiness_item。其字段顺序为：

| 字段 | 说明 |
|---|---|
| code | 项目定义的检查项代码 |
| message | 人可读说明 |
| expected_at | 期望该信息出现的位置 |
| entity_refs | 涉及的对象 |
| input_origin | source_reported、normalized、derived、project_reference、missing 或 conflicting |
| related_rule_ids | 相关语义规则 |

input_origin 是避免“后补信息伪装成文献信息”的最后一道护栏。

## 11. extensions

extensions 是顶层最后一个字段，也是唯一允许开放内容的核心入口。它用于尚未进入正式 Schema、但确有项目需求的命名空间扩展。

键名必须采用 namespace:name 形式，并满足“两个部分都以英文字母开头，只含字母、数字、下划线、点或连字符”。例如：

~~~json
{
  "extensions": {
    "myLab:legacyFiberIndexing": {
      "description": "本实验室旧数据中的特殊纤维指标"
    }
  }
}
~~~

extensions 中的内容不会自动获得 source_report 的“原文值”身份。扩展必须自己说明属于 source_reported、normalized 还是 derived，并建立证据或事件链接。成熟且跨记录反复使用的扩展，应在后续 Schema 版本中升级为正式模块。

## 四、按这份 Schema 阅读一条记录时的最短路径

先看 primary_document 和 associated_resources 确认资料范围，再按 artifacts → extraction_agents → evidence_spans → coverage 确认文件边界、提取者、证据与覆盖状态；随后沿 polymer_entities → samples → phases → phase_states 确认对象拆分，再依 Schema 顺序检查 diffraction_experiments、supporting_observations、datasets、indexing_results、unit_cells、symmetry_assignments、polymer_crystal_features、density_observations、morphology_observations、structure_models、structure_solutions、refinements、source_reported_computations、figure_digitizations 和 advanced_extensions。最后分别检查 normalization_layer、derivation_layer、conflict_sets、relationships、review_events 和 validation_report，确认哪些内容是原文、哪些只是整理分类、哪些经过规范化或派生，以及当前数据能否用于精修复现性审核、CSP、机器学习或知识图谱。

这套顺序设计的核心不是让每条记录看起来“尽可能完整”，而是让任何一个值都能回答五个问题：谁报告或生成了它、它来自哪里、它属于哪一层、是否存在冲突、经过了什么审核。只有先保证这些边界清楚，后续结构预测和现代精修才有可靠输入。
