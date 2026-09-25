# PolyCryst v1 架构与“忠实记录”原则说明

## 1. 这套 Schema 要解决什么问题

PolyCryst v1 用来记录一篇聚合物晶体学主文献及其明确关联的补充材料、勘误实际报告了什么，并让每项晶体学数据都能回到具体来源位置。它同时为后续的单位统一、跨文献检索、polymer CSP、机器学习和知识图谱提供结构化基础。

这里最重要的原则是：

> 文献报告的事实、项目进行的规范化、程序计算出的派生结果，必须始终是三类不同的数据，任何后处理都不能覆盖或改写作者的原始报告。

因此，这套 Schema 不是用来替作者补齐一套“看起来最完整”的晶体结构，也不是用来裁定哪篇文献一定正确。即使原文存在旧式写法、彼此矛盾的数值或明显可疑的数据，也应先忠实保存，再通过冲突、审核和语义验证说明问题。

## 2. 一篇主文献提取包的边界

一条顶层记录代表一个“主文献提取包”，而不是一个聚合物、一个晶型或一个坐标模型。提取包的中心是一个 `primary_document`，与其共同构成正式报告内容的补充材料或勘误使用 `associated_resource` 关联。

其逻辑边界可以理解为：

```text
一篇主文献 primary_document
├── 主文献文件 source_artifact
├── 补充材料 associated_resource（relation = supplement_to）
├── 勘误 associated_resource（relation = correction_to）
├── 文献中研究的聚合物与样品
├── 文献中报告的物相及各条件状态
├── 实验、数据、晶胞、空间群与结构模型
└── 所有主张对应的 evidence_span
```

这样划分有三个原因。

第一，文献是最自然的提取和审核单位。提取人员可以在同一个包中看到正文、补充材料以及二者之间的冲突，而不必在多个互不关联的结构记录之间来回寻找。

第二，同一篇文献常常报告多个样品、多个晶型、不同温度或压力下的晶胞，以及多套候选结构。如果把“一条记录”直接定义成一个晶型或一个模型，就会复制文献元数据，也容易丢失作者比较这些结果时的上下文。

第三，跨文献判断应当发生在规范化或知识图谱层。例如两篇论文分别写“orthorhombic polyethylene”和“form I PE”，项目可以在后续判断它们是否指向同一规范实体，但不能因此改写任何一篇论文的原始名称。

记录身份还要区分“逻辑记录”和“确切修订”。`record_metadata.global_id` 标识整个逻辑提取记录，在第1版、第2版及后续修订中保持不变；`record_metadata.revision.revision_global_id` 标识某一个确切、不可变的修订，每次创建新修订都必须生成新值。这样知识图谱可以稳定引用一条记录，审计或复现实验又能精确引用当时使用的版本。

`artifact.origin` 用来区分来源文件和提取系统生成的文件：

- `source_provided` 表示作者或出版方实际提供的内容；
- `extractor_generated` 表示项目从PDF表格转录、从图片数字化或为了交换数据而生成的CSV、JSON等文件。

提取系统生成的文件即使数值完全来自文献，也不能称为作者提供的原始数据。

文件还要有清楚的父子谱系。来源文件用 `source_document_or_resource_id` 指向真正提供它的主文献、补充材料或勘误；项目生成的 CSV、JSON、裁剪图等可用 `derived_from_artifact_ids` 指向直接输入文件。这样一个未经关联的 CIF 或数据库文件不会仅凭文件角色就变成这篇论文的来源证据。

## 3. 三个严格分离的数据层

### 3.1 原文报告层

原文报告层只记录正文或已关联补充材料、勘误明确表达的内容。当前 Schema 用一组 `reported_*` 包装类型表示这种数据：

- `reported_text`
- `reported_boolean`
- `reported_number`
- `reported_numeric`
- `reported_integer`
- `reported_quantity`
- `reported_fraction`
- `reported_numeric_range`
- `reported_vector`
- `reported_group`

其中 `reported_numeric` 是 `reported_number` 与 `reported_quantity` 的条件式二选一：无量纲或来源没有明确单位时用前者，来源明确给出单位时用后者，不能为了格式完整而补造单位。

`reported_numeric_range` 保存作者明确报告的上下界及开闭区间约定；上下界不能在不确定语义时硬拆。`reported_fraction` 则不在结构层强制截断为0–1或0–100：异常原文值先完整保留，再由语义规则提示复核。结构验证通过绝不等于该比例物理合理。

数值和文本包装对象按类型保存：

- 解析出的 `value`，或数值范围的上下界；
- 作者原来的 `reported_text`；
- 嵌入的 `claim`，即 `claim_meta`；
- 作者报告的科学不确定度或图像数字化误差（如适用）。

`reported_group` 没有单一 value，而是保存共同原文，并只在 `parsed_fields` 中放入能够直接从该段话拆出的内容。

例如，论文写“a = 0.7128 nm”时，原文层应保存数值 `0.7128`、原文单位 `nm` 和完整原文片段。不能直接把它改写成 `7.128 angstrom` 后丢掉原值。

原文层允许保存作者自己进行的计算。例如 `density_observation.density_type` 可以是 `crystal_calculated_by_source`。这仍然是来源主张，因为计算是作者报告的；它与项目后来重算的密度不是同一类数据。

### 3.2 规范化层

规范化层用于让不同写法可以比较和检索，但不应制造新的科学结论。典型操作包括：

- 将 `nm` 转换成 `angstrom`；
- 统一空间群符号的排版；
- 将 `PE`、`polythene` 和 `polyethylene` 映射到同一个项目聚合物实体；
- 统一标识符、名称和受控词表写法。

每条规范化结果都应引用输入的来源 `claim_id`，并记录操作类型、规则版本、执行者和审核状态。规范化值不能带有“作者直接报告”的含义，也不能反向覆盖 `reported_*` 对象。

对于论文只写出明确、无歧义的常见均聚物名称，却没有给出结构图的情况，项目可以先把来源聚合物映射到规范聚合物实体，再关联项目标准重复单元。现在这项资格被写成可审计链条：`source_polymer_id` 指向原文层对象，`canonical_entity_link_id` 指向已经人工审核的规范实体映射，`canonical_polymer_global_id` 指向规范聚合物，`eligibility_scope` 固定为 `unambiguous_common_homopolymer`，`eligibility_basis` 说明在当前规范库版本下为何身份无歧义。该重复单元仍必须标明是项目参考结构，不是作者报告结构。若是共聚物、共混物，或组成、序列、连接方式、立构规整性会造成多种可能，就不满足资格，只能保持较宽泛映射或未解析状态。

### 3.3 派生层

派生层保存项目依据来源数据、公式、晶体学规则或明确假设计算得到的结果。例如：

- 由六个晶胞参数计算晶胞体积；
- 根据正交晶系补出三个90°角；
- 由晶胞体积、组成和Z计算密度；
- 从非标准setting变换到标准setting；
- 对晶胞和原子坐标执行基变换；
- 传播输入参数的不确定度。

每条派生记录都应列出全部输入主张或规范化结果、计算方法、公式或软件版本、采用的假设以及输出的不确定度。它必须明确表示“非作者报告”。

特别需要注意：由晶系推得的90°在数学上可能毫无争议，但如果论文没有写出该角度，它仍然不能出现在 `unit_cell.angle_alpha` 等原文报告字段中。它只能作为派生结果存在。

标准setting变换也不能只是把 `Pnam` 改写成 `Pnma`。只要轴、原点、晶胞或坐标发生变化，就必须保存变换矩阵、输入和输出setting以及可逆性检查。

## 4. 为什么采用混合主张粒度

PolyCryst v1 不要求所有信息都用同样大小的主张来表示，而是使用“关键数值逐字段、叙述信息按组”的混合方式。

### 4.1 关键数值逐字段记录

下列数据应各自拥有独立的 `claim_meta`：

- `unit_cell.length_a`、`length_b`、`length_c`和三个角；
- 空间群名称、编号、setting和消光信息；
- `coordinate_triplet.x`、`y`、`z`；
- occupancy和各个ADP分量；
- 链轴、纤维周期、每晶胞链数和链设置角；
- 密度、反射强度和各个精修指标。

这样做的好处是，正文和表格中的某一个数值发生冲突时，可以准确指出冲突对象，而不必把整个晶胞或整张坐标表都标成不可用。

### 4.2 叙述信息按组记录

样品制备过程、取向描述、链构象说明或作者对结构的长段解释，可以用 `reported_group` 表示。它保留一段共同的 `reported_text`，并可在 `parsed_fields` 中保存从该段落直接解析出的多个字段。

例如一句话同时说明“样品在120 °C退火2 h后拉伸四倍”，可以作为一条组级主张支持一个 `preparation_step`，而不必重复保存同一句原文三次。

混合粒度并不意味着证据可以模糊。多个字段可以共享同一个 `evidence_span`，但关键数值仍应有可单独寻址的 `claim_id`。

## 5. claim、evidence_span 与审核

`claim_meta` 嵌入每一个来源主张，主要字段包括：

- `claim_id`：文献包内可读且唯一的ID；
- `global_id`：发布后稳定的全局URI或URN；
- `status`：`active`、`superseded`、`rejected`或`conflicted`；
- `evidence_span_ids`：支持该主张的原文证据；
- `review`：风险等级、审核状态和提取置信度；
- `replaces_claim_ids`：修订时所替代的旧主张。

`evidence_span` 描述证据在哪里，而不是重复表达科学结论。它可以定位到：

- 页码、章节和段落；
- 表号、行和列；
- 图号；
- PDF或图片中的 `bounding_box`；
- 一段 `verbatim_text`；
- 提取后生成的定位附件。

一个证据片段可以支持多个主张，一个主张也可以由多个证据片段共同支持。正文和补充材料若报告同一结果，应分别建立证据；若数值不同，则分别建立主张并进入冲突集。

`review.extraction_confidence` 只表示“提取系统是否正确读出了原文”，不评价论文的科学可信度。例如提取置信度0.99并不等于晶胞参数的误差是1%。

## 6. phase 与 phase_state 为什么必须分开

`source_phase` 表示文献所讨论的晶型概念，例如“orthorhombic phase”或“α form”。它保存作者使用的标签和物相描述。`phase_claim_level` 则是提取系统依据 `claim_level_basis_claim_ids` 对文献最高成功主张所做的分类，不是作者原文中的一个字段，也不能高于其证据所支持的层级。

`phase_state` 表示：

> 某个物相在一个或多个特定样品中、特定温度、压力、湿度或时间阶段下的具体状态。

例如同一篇论文报告正交PE在4.5 K、100 K和300 K的晶胞，应建立一个 `source_phase` 和三个 `phase_state`，而不是把三套晶胞放进一个没有条件区分的物相对象。

当前晶体学对象通过 `phase_state_id` 关联具体状态，包括：

- `unit_cell`
- `symmetry_assignment`
- `polymer_crystal_features`
- `density_observation`
- `morphology_observation`
- `structure_model`

这种安排避免三类常见错误：

1. 用一个温度下的晶胞覆盖另一个温度的数据；
2. 把同一晶型在不同样品中的结构差异误认为不同晶型；
3. 在文献未报告条件时自动填入“室温、常压”。

`phase_state.conditions` 使用 `conditions` 对象保存来源报告的温度、压力、湿度、气氛、时间阶段、应变、应力、电场、磁场和机械载荷。它可以忠实保存单值、范围或“室温”“高压”等定性原文；未报告条件就是未报告，不能用常识补齐。

`phase_state` 还可保存该具体晶相的 `reported_crystal_formula`、`reported_formula_mass`、`z_prime` 与 `crystal_components`。这些字段回答的是“该晶相状态实际包含什么”，与抽象聚合物重复单元不同。结晶水、溶剂、客体、反离子和添加剂只有来源报告时才写入，不能由化学常识自动补齐。

同一忠实原则也用于空间群和坐标。文献讨论空间群却没有给出可识别符号、编号或对称操作时，用 `identifier_missing` 明确表示，不能仅凭 setting 补出空间群。结构模型可保存分数、笛卡尔、圆柱、螺旋、内坐标或混合坐标；后四类必须保存作者约定或约定缺失。把坐标换成另一套表达是派生操作，不是原文转录。

原子位点、无序特征、普通键、周期键、晶相组分和多相精修的逐相结果均同时具有局部可读ID与全局稳定ID。普通 `bonds` 与跨晶胞 `periodic_bonds` 分开，后者必须带晶胞平移；两类键都必须有来源主张。`source_chemical_representation_ids` 只建立来源化学表示与晶体模型的对应，不授权程序根据坐标自动猜键。

ADP 把 Uiso/Biso、Ueq/Beq 和 Uij/Bij/beta_ij 分开。各向异性完整度分类必须与真实报告分量一致：六分量齐全才可写 all_six_explicitly_reported，部分或可由约束重建时至少要有一个真实数值，整组未报告时则明确记录缺失。

过程状态也只忠实反映作者表述。成功结构解析要求指向作者选中的模型，但不要求捏造作者未列出的候选；精修成功或部分成功不强制来源必须同时给出输出模型或拟合统计。联合多相精修用 `phase_state_ids` 和 `phase_specific_results` 拆开逐相结果。作者计算既可关联一个具体 phase_state，也可只关联 polymer；项目后来运行的 CSP、优化或模拟仍属于派生层。图像数字化的数据集或坐标模型必须用 `digitization_ids` 连接标定与审核记录。

显式关系同样有条件谱系：`source_reported` 关系必须有 `basis_claim_ids`，`normalized` 必须有 `normalization_ids`，`derived` 必须有 `derivation_ids`；只有 `record_structural` 表示不产生新科学主张的记录组织边。

## 7. 缺失值为什么不能只写 null

对普通选填信息，文献未涉及时可以省略字段。对于会影响结构理解或CSP可用性的关键字段，应使用 `missing_value`，并通过 `missing_reason` 说明缺失原因。

当前原因包括：

- `not_reported`：文献没有报告；
- `not_applicable`：该字段不适用于当前对象；
- `unavailable`：来源或附件不可获得；
- `illegible`：来源存在，但无法辨认；
- `ambiguous_in_source`：原文本身含义不明确；
- `conflicting_in_source`：来源内部存在冲突；
- `not_yet_extracted`：项目尚未完成提取；
- `explicitly_unknown_by_authors`：作者明确声明未知或未确定。

这些状态不能互换。尤其要区分：

```text
not_reported          文献没有给
not_yet_extracted     项目还没有做完
ambiguous_in_source   文献写了，但无法唯一理解
explicitly_unknown_by_authors  作者明确说不知道
```

`not_yet_extracted` 是工作流状态，不是文献事实。后续语义验证和完整性报告应把它单独视为未完成工作，不能把它统计为“作者未报告”。

此外，`source_report.coverage` 对13类内容分别保存两个独立维度：polymer_identity、samples、phases、diffraction、indexing、unit_cell、symmetry、polymer_chain、structure_models、structure_solution、refinement、source_computation 和 supporting_evidence。`source_availability` 回答“来源有没有、是否可读”，`extraction_progress` 回答“项目提取到哪一步”。因此，某个数组为空时不能仅凭空数组判断 `not_reported`；例如“来源有坐标，但尚未开始提取”应写成 `source_availability = reported` 与 `extraction_progress = not_started`。

## 8. 四类不确定性为什么必须分开

### 8.1 作者报告的科学不确定度

`scientific_uncertainty` 保存作者明确给出的标准不确定度、标准差、置信区间或其他科学误差。例如 `7.128(2) Å` 中的 `0.002 Å` 属于这一类。它分别支持：`value` 表示对称误差，`minus_value`/`plus_value` 表示非对称误差，`lower_bound`/`upper_bound` 表示区间上下界。三种表达不能不加区分地相互替换。

作者没有报告时就保持缺失，项目不能自行给作者补一个标准不确定度。

### 8.2 提取置信度

`review.extraction_confidence` 表示OCR、LLM、表格解析器或人工转录是否正确读取了来源内容。它描述提取过程，不描述实验精度。

### 8.3 图像数字化误差

`digitization_uncertainty` 表示从曲线、二维图或其他图片读取数值时产生的误差。与之配套的 `figure_digitization` 还应记录轴标定点、方法、软件、输出附件和审核状态。

### 8.4 派生结果的传播不确定度

由多个输入计算体积、密度或变换后参数时，派生记录应单独保存传播不确定度及传播方法。它不能写回任何输入主张的 `scientific_uncertainty`。

四者分别回答：

```text
作者的实验结果有多不确定？
项目是否正确读出了作者的文字或表格？
从图片取数产生了多大误差？
后续公式计算传播出了多大误差？
```

把它们混成一个 `confidence` 会使数据无法科学解释。

## 9. 冲突为什么要全部保留

同一文献中可能出现正文与表格不同、正文与补充材料不同，或同一坐标存在两个版本。PolyCryst v1 使用 `conflict_set` 将这些 `claim_ids` 关联起来，而不是按固定优先级覆盖其中一个。

`conflict_set` 保存：

- `conflict_type`；
- 所有冲突的 `claim_ids`；
- `status`：`unresolved`、`explained`或`selection_available`；
- 冲突说明；
- 可选的 `selection`。

`conflict_selection.preferred_claim_id` 只是项目为了后续使用给出的解释性选择。`selection_status` 必须区分 `machine_suggested` 与 `human_confirmed`，并保存选择理由和审核信息。

即使项目选出了推荐值：

- 其他冲突主张仍然保留；
- 作者原本未解决的状态不能被改写成“作者已确认”；
- 机器建议不能冒充人工决定；
- CSP或机器学习使用推荐值时必须知道它来自项目选择，而非来源唯一值。

## 10. 版本与不可变发布

`record_revision` 保存：

- `revision_number`；
- `revision_global_id`：这一确切修订自己的全局唯一、不可变ID；
- `status`：`draft`、`machine_reviewed`、`human_reviewed`或`released`；
- `created_at`和`created_by`；
- `previous_revision_global_id`：紧邻的上一不可变修订的 `revision_global_id`，不是逻辑记录的 `global_id`；
- `change_summary`。

推荐执行规则是：

- 草稿阶段可以直接修正；
- 一旦 `released`，该版本内容不可原地修改；
- 发现OCR错误、表格错位或新的补充证据时，保留 `record_metadata.global_id`，并用新的 `revision_global_id` 发布一个新修订；
- 第1版可以没有 `previous_revision_global_id`，第2版及以后必须用它指向紧邻上一修订，从而形成可追溯的修订链；
- 新主张通过 `replaces_claim_ids` 指向旧主张；
- 旧主张改为 `superseded`，但不删除。

这里还要区分两种“拒绝”：

- 作者否定一个结构候选，是科学结果，应体现在模型的 `author_disposition` 或相应来源状态中；
- 项目发现某条提取记录读错了，是数据维护行为，应通过主张生命周期和新修订处理。

二者不能共用一个含义模糊的状态。

## 11. 为什么准入规则不放进核心 Schema

本项目当前的最低内容门槛C是：文献至少报告一套可用晶胞，或明确报告一次成功指标化；来源类型范围由项目在提取前另行筛选。这些是语料建设政策，不是晶体学数据本身的结构定义。

因此，`documents.schema.json` 明确说明 corpus eligibility 位于核心 Schema 之外。核心 Schema 不应因为记录暂时没有完整晶胞，就拒绝保存以下情况：

- 提取尚未完成；
- 原文存在候选或相互冲突的晶胞；
- 预筛选误判，需要留下可审计的排除记录；
- 二维指标化或特殊聚合物结构需要专用判断；
- 旧文献只报告部分参数，但其失败或候选信息对机器学习仍有价值。

更合理的分工是：

```text
JSON Schema
  检查字段类型、必填关系、枚举和对象结构

独立准入/发布规则
  判断是否满足“最低门槛C”、是否允许进入正式语料

语义验证器
  检查ID引用、证据覆盖、晶胞—晶系一致性、setting、周期连接等

用途评估器
  分别判断精修可复现性以及CSP、机器学习和知识图谱是否可用
```

准入规则独立后，项目可以调整语料政策而不需要改变科学数据格式，也不会为了通过Schema验证而迫使提取者编造文献没有的信息。

其中 `refinement_reproducibility` 是现代出版级结构报告完整性的独立、逐项评价：它检查实验与数据、晶胞与对称性、组成与坐标、occupancy/ADP、精修方法、参数处理、拟合统计、引用关系和审核状态。它不会自动运行精修，也不会把历史文献压缩成一个质量总分。

内嵌 validation assessment 还必须通过 `PCX-VAL-001` 的快照自洽性检查：配置ID、版本和评价类型与已安装 profile 一致，输出字段完整，并在当前验证器能重算同一目标时保持状态一致。动态ID、评价时间和执行器版本不作逐值比较；验证器先重算任务结果，再核验旧快照，避免完整性规则递归影响自身比较对象。

## 12. 忠实记录的最终检查清单

发布一个文献提取包之前，应至少确认：

- 每个 `reported_*` 值都能通过 `claim_meta.evidence_span_ids` 回到主文献或明确关联的补充材料、勘误；
- 原始数值、单位、空间群写法、setting和限定语没有被规范化值覆盖；
- 项目参考重复单元明确标为非作者报告，并且只用于具有完整、人工审核资格链的身份无歧义常见均聚物；
- 所有晶胞、空间群和模型都关联正确的 `phase_state_id`；
- 普通键与周期键分开，化学表示引用、图像数字化谱系和多相逐相结果均可解析；
- `scientific_uncertainty`、`extraction_confidence`、`digitization_uncertainty`和传播不确定度没有混用；
- 正文、表格和补充材料的冲突均完整保留；
- 作者接受、候选、拒绝、失败和未解决结果没有被压缩成单一“最终值”；
- `extractor_generated` 文件没有被标成作者原始数据；
- 已发布主张没有被删除或静默改写；
- 准入、CSP、ML和知识图谱可用性是独立规则的结果，而不是通过补写来源数据获得。

如果这些边界始终保持清楚，PolyCryst v1 才能同时做到两件事：既忠实保存文献历史，又为现代计算提供可审计、可重建的数据基础。
