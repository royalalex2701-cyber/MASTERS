# 语义验证、风险审核与可用性说明

## 为什么不能只靠JSON Schema

JSON Schema擅长检查对象结构、数据类型、必填字段和枚举，但它不能可靠判断：

- 一个 `phase_state_id` 是否指向正确对象；
- 晶胞是否与晶系、空间群相容；
- 坐标、晶胞和空间群是否处于同一setting；
- 冲突选择是否真的属于冲突集合；
- 图像数字化结果是否完成标定和人工复核；
- 某条记录是否够用于CSP、某一种机器学习任务或知识图谱。

因此，本套件把这些检查放入 `rules/semantic_validation_rules_v1.json`。语义验证器只能产生问题报告，不能自动覆盖或删除作者原值。

## 严重度与用途阻断分开

- `fatal`：记录结构已经无法可靠解释，例如悬空ID或循环替代；
- `error`：项目规范化、派生或对象关系违反明确不变量；
- `review_required`：原文可能特殊、矛盾或存在高风险提取，需要人工判断；
- `warning`：信息不足或异常，但不一定是错误；
- `info`：用途提示。

“文献没有报告链轴”不是科学错误，因此通常不是 `error`；但它可以阻断特定CSP配置。反过来，原文自身的冲突可以在人工确认“原文确实冲突”后保存发布，但依赖该值的下游用途必须降级。

比例类数值同样遵守“先忠实保存，再提示异常”。`reported_fraction.value` 即使是负数或超出常见物理范围，也不能因此被截断、改写或导致JSON Schema结构验证失败。语义规则 `PCX-NUM-001` 只产生待审核提示：`scale=fraction` 可对0到1之外的值提示，`scale=percent` 可对0到100之外的值提示；`scale=other` 的含义由原文定义，不能硬套上述范围。审核要判断它是合理的特殊定义、原文异常还是提取错误，但无论结论如何都保留原始报告值。

数值范围也遵循同一原则。若 `reported_numeric_range.lower_value` 大于 `upper_value`，`PCX-NUM-002` 会要求复核它究竟是作者按反向扫描顺序书写、转录错误，还是原文本身异常；验证器不会偷偷交换两个端点。

`scientific_uncertainty` 的 `value`、`minus_value`、`plus_value` 表示误差幅值，必须非负；`lower_bound` 和 `upper_bound` 表示区间端点，端点本身可以是负数。`PCX-UNC-005` 只在下界大于上界时要求复核，并同样保留原值。

## validation_report中的评价快照必须可复核

`validation_report.assessments[]` 是一次验证运行留下的评价快照，不是可以脱离规则配置任意填写的结论。语义规则 `PCX-VAL-001` 检查每条内嵌 assessment 是否仍满足它所声明的 profile 契约，防止记录升级了规则却继续携带旧状态、错用另一个评价维度的 profile，或只保存一个状态而丢失解释该状态所需的清单。

检查分为三层：

1. **配置可解析且身份一致。** `profile_id` 必须解析到当前已安装的 profile；内嵌的 `profile_version` 和 `assessment_type` 必须与该 profile 声明一致。这里比较的是 profile 的 ID、版本和评价类型，不是要求每次运行产生相同的 `assessment_id`。
2. **输出契约完整。** assessment 必须包含 profile 集合声明的完整输出字段：assessment_id、global_id、assessment_type、profile_id、profile_version、target_refs、status、basis、available_inputs、missing_items、ambiguous_items、conflicting_items、review_required_items、blocking_rule_ids、warning_rule_ids、evaluated_at 和 validator_version。即使某类问题没有出现，也应按Schema和profile约定保留相应空数组，而不能通过删字段隐藏“未检查”与“检查后为空”的区别。
3. **可重算时状态一致。** 当当前验证器能够用同一 profile 对同一 `target_refs` 目标重新计算时，重算得到的 status 必须与内嵌 status 一致。规则并不要求不能复算的历史评价伪装成已经复算；这种能力边界应由验证结果明确说明。

比较时有意忽略 `assessment_id`、`global_id`、`evaluated_at` 和 `validator_version`。这些字段会随一次合法的新验证运行而变化，不能仅因动态ID、时间戳或执行器版本不同就判定科学状态陈旧；真正必须稳定一致的是 profile_id、profile_version、assessment_type 和可重算的 status。

执行顺序也很重要：验证器先完成最低门槛、CSP、精修可复现性等任务评价，再运行 `PCX-VAL-001` 核验已有快照。不能先让 PCX-VAL-001 产生一个阻断，再把这个阻断反过来加入正在重算的同一任务状态，否则会形成“规则检查自己的检查结果”的递归，导致结果随执行次序变化。PCX-VAL-001 只判断快照是否符合配置和当前重算结果，不修改被比较的任务状态。

该规则严重度为 `error`、会阻断发布并影响 `source_fidelity`。它发现的是验证报告自身的完整性或陈旧问题，不会修改 source_report，也不等于推翻论文的科学结论。修复方法是用当前已安装的版本化 profile 重新生成对应目标的 assessment，再整体更新 validation_report，而不是手工只改一个 status 字符串。

## 最低门槛C

`rules/release_profile_minimum_c_v1.json` 按以下状态评价：

- `met`：存在作者接受的可重建晶胞，或明确成功并选定晶格的指标化结果，且关键审核完成；
- `conditionally_met`：只有候选、未决、冲突或尚未完成人工复核的潜在合格内容；
- `not_met`：只有峰位、晶系、纤维周期、晶型名、失败指标化、被否定晶胞，或只有项目派生晶胞；
- `not_evaluated`：记录或验证器缺少评估能力。

二维明确指标化在科学定义上可以满足最低门槛C，但当前核心Schema没有独立的“指标化维数”和“选定二维晶格”字段，不能仅凭 `two_dimensional_lattice` 推断成功指标化。因此该路径在规则中标为“核心Schema暂不可执行”；只有版本化扩展同时保存维数、选定二维晶格、作者状态、状态依据claim和证据谱系后才能启用。即使启用并满足门槛，也不会因此获得普通三维polymer CSP可用性。

合格内容的来源不再使用虚构的 `linked_supplement` 枚举。规则按Schema中的真实字段追溯：claim的 `evidence_span_ids` 指向 `source_report.evidence_spans`，再由 `source_artifact_id` 指向完整文献包的artifact并集，即 `primary_document.source_artifact`、`associated_resources[].artifact` 或 `source_report.artifacts[]`；artifact必须是 `origin=source_provided`。允许的文献来源共有三种：主文献；`relation=supplement_to` 且artifact角色为 `supplementary_document` 的补充材料；`relation=correction_to` 且artifact角色为 `correction_document` 的勘误或更正文献。

若来源文件放在通用的 `source_report.artifacts[]` 中，而不是直接嵌在主文献或关联资源对象下，它还必须填写 `source_document_or_resource_id`，指向实际提供该文件的 `primary_document.document_id` 或 `associated_resources[].resource_id`。这样一份来历不明的独立CIF、数据库下载或网络文件不会仅因写成 `origin=source_provided` 就被误当成本文证据。

一个artifact只有在 `availability=available` 或 `availability=restricted` 时，才能作为“可解析到的来源文件”。`restricted` 表示文件确实存在且身份、位置可以追溯，只是访问受限；它不会因为受限而丧失来源资格，但使用者仍须在缺失清单中说明访问限制。`unavailable` 和 `not_reported` 没有可供定位的实际内容，不能支撑证据片段。

## 风险分级审核

`rules/risk_review_profile_v1.json` 对晶胞、空间群、链轴和周期、坐标、ADP、普通键与周期键、反射表、图像数字化、setting变换、冲突选择、项目参考重复单元映射以及ML标签设置高风险触发器。数据集和结构模型只要声明 `digitized_from_figure` 都会触发数字化审核；不能只检查数据集而漏掉从图中读取的坐标模型。规则中的变换名称直接采用Schema枚举：`basis_change`、`origin_shift`、`coordinate_transform`、`supercell`、`subcell`；规范化事件还检查 `setting_standardization`、`coordinate_standardization`，派生事件检查 `setting_transformation`、`coordinate_transformation`。

人工复核不一定要“解决”原文冲突。审核人员也可以确认：原文在正文和补充材料中确实给出了两个不一致的值，此时两个claim都保留。

## CSP不是一个布尔值

本套件分别评价：

1. `csp_source_input_complete`：只用文献直接报告内容是否完整；
2. `csp_energy_search_ready`：能否进行受晶胞与空间群约束的能量搜索；
3. `csp_diffraction_guided_ready`：除能量搜索条件外，是否还有可比较的峰表、反射或完整轮廓。

使用项目参考重复单元时，结果只能明确标示 `project_reference_used`。它可能使能量搜索达到 `conditionally_ready`，但不能提高文献本身的报告完整度。

配置中的 `expected_at` 表示一个真实JSON Pointer；一个输入可来自多个位置时使用 `expected_at_any` 数组。例如晶胞内容可由 `polymer_crystal_features[].chains_per_unit_cell` 或 `unit_cells[].z_value` 提供，不能把两个路径拼成一个不可解析的字符串。

## 现代出版级结构报告与精修可复现性

`refinement_reproducibility` 是一个独立评价维度。它回答的不是“这篇论文对不对”，而是：“只根据本记录忠实保存的文献内容，另一位晶体学研究者能否识别研究对象、重建结构模型、理解精修过程并审核结果？”它不与CSP、机器学习或最低门槛C合并，也不产生一个百分制总分。

评价单位是一项 `source_report.refinements[]` 及其关联的phase_state、实验、数据集、晶胞、对称性和结构模型。如果论文只做了物相鉴定、指标化或结构解析候选搜索而没有报告精修，则该维度是 `not_applicable`，不是“不合格”。如果相关章节或补充材料尚未检查到足以判断，也应写 `not_evaluated`，不能抢先说原文没有报告。

评价按Schema中的顺序和关系检查八组内容：

1. 材料、样品与物相状态：聚合物身份、组成、样品、物相、温压等状态以及晶胞内容能否对应到同一次精修；
2. 实验与观测数据：探针、波长或能量、仪器与几何、输入数据集、数据处理、排除数据和峰重叠处理是否可理解；
3. 晶胞与对称性：晶胞是否可重建，空间群或对称操作及setting是否明确，数据、晶胞、对称性和模型是否对齐；
4. 结构模型：适用时检查输出模型、坐标、占位率、无序、ADP、普通键和跨晶胞周期连接；只有晶胞/轮廓精修而没有原子模型时，这一组中的原子级项目应标为 `not_applicable`；
5. 精修策略：精修类型、方法、目标函数、软件、精修/固定参数、步骤、约束与限制、氢原子处理、权重和数据—参数数量；
6. 方法专属模型：粉末或纤维精修检查峰形、背景、择优取向和重叠处理；单晶精修检查结构因子基础、权重和观测选择；坐标或能量精修检查目标函数、约束和收敛条件；多相精修检查各phase_state的结果归属；
7. 拟合与结果验证：使用与方法相符的拟合指标，不强求所有方法都具有同一套R因子；同时检查观测—计算比较、化学/几何合理性和科学不确定度；
8. 来源、文件与审核：关键值能否追溯到合格来源文件，机器可读或人工转录数据是否可定位，图像数字化是否标定和复核，冲突和高风险变换是否仍然可见。

“现代出版级”不等于把现代单晶论文的字段表硬套在所有旧聚合物论文上。粉末、纤维、单晶、坐标精修和能量最小化分别只检查适用项；不适用项写 `not_applicable`，不能列为缺失。旧论文没有报告某一项时，评价结果可以因可复现性不足而降为 `conditionally_ready` 或 `not_ready`，但这只是当前记录的复现能力说明，不是对原论文科学有效性的判罚。

每一个适用检查项都单独输出，并至少区分：

- `available`：原文有报告，已经提取，并且证据可追溯；
- `source_not_reported`：已经检查可访问原文，确认原文没有报告；
- `not_yet_extracted`：原文可能有，但提取尚未完成；
- `source_unavailable`：相关文件无法访问，不能判断原文是否报告；
- `illegible`、`ambiguous_in_source`、`conflicting_in_source`：分别表示不可辨认、原文含糊和原文冲突；
- `review_required`：数据已经提取，但高风险项目还需要人工审核；
- `not_applicable`：对该精修方法或结果类型不适用。

上述判断应同时读取 `source_report.coverage` 中相应类别的 `source_availability` 与 `extraction_progress`，必要时再读取具体字段的 `missing.reason`。尤其不能把 `not_yet_extracted` 自动改成 `source_not_reported`，也不能把访问受限或文件缺失写成“文献未报告”。

最终状态仍是多维清单式判断：`ready` 表示所有适用且对重建关键的项目均已报告、提取、追溯并完成必要审核；`conditionally_ready` 表示主要结果可解释，但仍有逐项列明的来源缺失、歧义、冲突、访问限制或待审核内容；`not_ready` 表示缺少重建或审核所必需的适用输入；`not_evaluated` 表示还不能可靠地区分原文缺失和提取未完成；`not_applicable` 表示没有适用的来源精修。无论哪一种状态，都禁止把各组项目加权平均成一个总分。

## 机器学习按任务评价

空间群分类、晶胞参数学习、候选排序、原子结构学习和衍射到结构是不同任务，不能共用一个 `ml_ready`。标签至少分为：

```text
accepted_by_source_positive
rejected_by_source_negative
unresolved_candidate
conflicted_candidate
process_failure
unlabeled
```

算法未收敛是过程失败，不等于结构负例；作者未选择的候选也不能自动变成负例。训练/测试划分还应按文献、模型谱系、样品和phase_state分组，防止近重复泄漏。

## 知识图谱按三层评价

- `record_graph_ready`：单篇文献内部对象和关系是否完整；
- `cross_document_link_ready`：规范聚合物、晶型关联是否稳定且经过审核；
- `structure_graph_ready`：原子、周期键和晶格平移是否能形成可用的周期结构图。

结构图把 `structure_model.bonds` 的胞内普通键与 `structure_model.periodic_bonds` 的跨边界周期键分开。`PCX-MOD-011` 检查普通键端点及类型，`PCX-MOD-009` 检查周期键端点与整数晶格平移，`PCX-MOD-010` 再判断作者声称的聚合物链是否周期连续。模型之外、只在 `polymer_crystal_features` 中出现的抽象周期连接仍可忠实保留，但若没有唯一模型上下文，不能冒充“已经验证的原子结构图”。`PCX-MOD-012` 还检查结构模型所引用的来源化学表示是否真实存在；原子对应关系不能仅靠数组顺序猜测。

`relationships[].relationship_layer` 也不是装饰标签。`PCX-NORM-006` 要求：`source_reported` 关系给出 `basis_claim_ids`，`normalized` 关系给出 `normalization_ids`，`derived` 关系给出 `derivation_ids`；`record_structural` 仅表示记录本身的明确连接。这样知识图谱中的每条边都能说明它是作者报告、项目规范化、项目推导，还是单纯的记录结构。

规则中的“节点”分两类。`primary_document`、`phase_states`、`structure_models` 等是具有真实JSON路径的Schema节点；`source_claims` 是从各处嵌入的 `claim_meta` 递归汇集而成的虚拟集合，规范聚合物与规范晶型则是由 `canonical_entity_global_id` 指向外部注册表的外部虚拟节点。规则会明确写出 `node_kind`，不会把概念节点名误当成JSON路径。

跨文献同名晶型不能只因名字或晶胞相似就写成绝对 `same_as`。两类Schema对象的强度枚举不同：`canonical_entity_link.mapping_strength` 允许 `exact_match`、`close_match`、`family_only`、`possible_match`、`unresolved`；普通 `relationship.mapping_strength` 允许 `exact_match`、`close_match`、`broader_match`、`possible_match`、`unresolved`。`not_same_as` 若使用，应作为自由文本的 `relationship.predicate`，不是mapping strength；`candidate_match` 和 `narrower_match` 不是当前Schema枚举。未人工核实的机器关联只能使用 `possible_match` 或 `unresolved`。

还要区分两个容易混淆的“拒绝”：`claim.status=rejected` 表示提取主张在审核生命周期中被否决；`author_disposition=rejected` 才表示来源作者对某个科学候选的否定。前者不能自动生成机器学习负例。

## 禁止单一总分

来源忠实性高，不能抵消CSP关键输入缺失；坐标完整，也不能抵消证据不可追溯。因此 `rules/readiness_profiles_v1.json` 明确禁止跨维度加权成一个总分。每个维度都要单独给出状态、缺失项、冲突项、待审核项和阻断规则。
