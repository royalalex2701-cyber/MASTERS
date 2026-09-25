# PolyCryst 聚合物晶体学文献提取 Schema v1.0.0

这套文件不是对 v0.3 的简单扩充，而是按“忠实记录文献报告内容”重新组织的完整提取体系。一条顶层记录代表：

> 一篇主文献，以及与它明确关联的补充材料或勘误。

同一篇文献中的多个样品、晶型、温压状态、实验、候选晶胞、结构模型和精修结果，都在记录内部拆成独立对象，并用稳定ID关联。

## 最重要的三层边界

1. `source_report` 只放主文献或明确关联的补充材料、勘误报告的内容，保留作者原值、原单位、原写法、候选/否定/失败状态和证据位置。
2. `normalization_layer` 放单位换算、名称规范化、空间群符号规范化和项目规范实体关联，不覆盖原文。
3. `derivation_layer` 放需要公式、假设或程序计算才能得到的体积、密度、setting变换、坐标变换等结果。

项目参考重复单元只允许用于身份无歧义的常见均聚物。它必须通过 `source_polymer_id` 和经人工审核的 `canonical_entity_link_id` 建立来源身份依据，用 `canonical_polymer_global_id` 指向规范聚合物，写明固定的 `eligibility_scope: unambiguous_common_homopolymer` 与可读的 `eligibility_basis`，并同时标为 `project_reference_only: true` 和 `not_reported_by_source: true`。它始终属于 `normalization_layer`，可以支持后续CSP，但不能被说成论文提供的结构。

Schema 的作用是保存、约束和审计文献提取记录，不会自动完成指标化、结构解析、CSP 搜索或精修。`reported_success` 只表示作者怎样报告过程；是否具有现代出版级的结构报告完整性，要结合独立 assessment、语义规则、原始衍射数据和人工审核判断。

## 这版特别解决的忠实性问题

- `coverage` 分成13个维度，并把“来源有没有”与“项目提取到哪一步”分开；
- 数值既可保存单值，也可保存作者报告的范围；比例异常值不截断，只由语义规则提示；
- 科学不确定度分别支持对称幅值、非对称幅值和区间端点；
- `phase_state` 可保存晶体化学式、式量、Z′及聚合物链、客体、溶剂、水和反离子等晶相组分；
- 空间群确实缺少标识时可显式写 `identifier_missing`；
- 坐标支持分数、笛卡尔、圆柱、螺旋、内坐标和混合表达；Uiso/Biso、Ueq/Beq及各向异性ADP分开；
- 普通键与跨晶胞周期键分开，并可连接来源化学表示；
- 多相精修具有逐相结果；作者计算既可按 phase_state 也可按 polymer 关联；
- 图中数字化的数据集或结构模型必须连接实际标定与审核记录；
- 记录逻辑ID与每个不可变修订ID分开，细粒度对象同时使用局部可读ID和全局稳定ID。

## 文件目录

- `schema/`：模块化 JSON Schema 2020-12 源码；
- `dist/`：自动生成的单文件发布包；
- `examples/`：最低门槛、完整精修、冲突值、图像数字化、项目参考重复单元、接受/否定候选共六个示例；
- `mappings/`：CIF字段映射，只描述对应关系，不复制第二份数值；
- `rules/`：来源筛选、最低门槛C、语义检查、风险审核和CSP/ML/KG可用性规则；
- `docs/`：按Schema顺序编写的字段说明和设计原则；
- `migration/`：从v0.3迁移到v1的字段映射与人工复核清单；
- `scripts/`：打包、结构验证、语义验证和回归测试工具。

## 两种使用方式

开发或维护时使用 `schema/record.schema.json` 及其模块，便于定位和修改。发布给其他系统时使用：

`dist/polycryst-literature-record-1.0.0.schema.json`

后者已经把所有外部模块引用内嵌为一个文件。

## 验证方法

验证脚本需要 Python 3.10 或更高版本以及 `jsonschema`。首次使用可在项目根目录运行：

```powershell
python -m pip install -r MASTERS_schema/requirements.txt
```

随后运行：

```powershell
python MASTERS_schema/scripts/bundle_schema.py
python MASTERS_schema/scripts/run_tests.py
python MASTERS_schema/scripts/validate_record.py MASTERS_schema/examples/minimum_indexed_record.json
```

验证程序只报告问题，不自动修改原文值。即使历史文献确实报告了物理上可疑的数值，也先保留原文，再产生复核提示。

## 为什么最低门槛不写死在核心Schema中

用户选择的最低门槛C是“至少有作者报告的晶胞，或者明确的成功指标化结果”。这个门槛用于决定记录能否进入目标语料库，但不适合写成核心JSON Schema的必填字段。否则：

- 草稿阶段无法逐步提取；
- 只含失败候选、原文冲突或历史残缺信息的记录会被迫丢失；
- 提取人员可能为了通过Schema而补造作者没有报告的值。

因此，核心Schema负责“能否忠实表示”，`rules/release_profile_minimum_c_v1.json`负责“是否满足入库门槛”。来源类型的纳入与排除也同理，记录在 `rules/source_selection_policy_v1.json`，属于提取前的语料策略。

## 发布和修订

草稿可在原记录中继续修改；`released` 记录应视为不可变。发布后发现错误时，应创建新修订，并用claim替代关系保留旧主张，不能直接删除旧数据。作者否定一个候选模型、整理者判定一次提取错误、以及新修订替代旧claim，是三种不同状态，不能混为一谈。
