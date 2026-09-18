# 聚合物晶体结构解析：两阶段混合路线实施包

这个实施包把两篇论文的互补思想拆成可执行步骤：

1. **阶段一：Yao 式人工建模基准**。用户提供带连接标记的重复单元并确认基本链构象；用实验晶胞建立少量候选，通过局部优化、分子动力学、能量和衍射进行人工筛选。
2. **阶段二：PXRD 辅助进化搜索**。在阶段一各模块已经验证后，用聚合物安全的候选生成器扩大搜索，并将能量与 PXRD 差异共同用于选择下一代候选。

先阅读 [实施手册](实施手册.md)，再根据是否拥有 Materials Studio 参照 [工具选择矩阵](工具选择矩阵.md)。

## 文件导航

- `templates/`：面向任意线性单一有机聚合物的空白输入模板。
- `examples/polyethylene/`：聚乙烯填表示例，隐藏 Tashiro 参考原子坐标。
- `checklists/`：每一阶段以及最终候选的人工检查项目。
- 同目录之外已有的 `output/pe_starter/`：已经生成聚乙烯几何候选的教学程序，可作为阶段一的候选来源之一。

## 第一次使用只做这六件事

1. 在 `templates/01_polymer_input.json` 的副本中填写重复单元、两个连接标记和链构象。
2. 在 `templates/02_experiment_input.json` 的副本中填写已有实验数据；未知值保持 `null`，不要猜测。
3. 在 VESTA 或 Materials Studio 中打开一个候选，确认链确实跨周期边界连续。
4. 只选择一个候选做几何优化，先验证设置是否能正常完成。
5. 计算该候选的模拟衍射，并确认比较的是同一种实验量。
6. 把结果写入 `templates/04_candidate_record.json` 的副本，未计算字段保持 `null`。

## 当前边界

本实施包提供路线、数据契约、模板和检查表，没有安装第三方软件，也没有执行真实的 MD、DFT、XtalOpt 或衍射拟合。XtalOpt 论文的示例为无机晶体；应用于聚合物前，必须证明候选生成和进化操作能够保持周期聚合物连接。

本次聚乙烯示例已经指定 `1997_tashiro_orthorhombic_polyethylene_source_report_only.cif` 为正式来源输入。先阅读 `examples/polyethylene/00_CIF输入审计.md`；搜索阶段会隔离其中的参考原子坐标和 Fcalc。

`tools/prepare_tashiro_cif.py` 已将该来源拆分到 `examples/polyethylene/prepared_from_source_cif/`：`search_input.json` 用于几何候选生成，`experiment_input_NEEDS_REVIEW.json` 保存待审核Fobs，`reference_holdout_partial.json` 隔离坐标和Fcalc，`split_manifest.json`记录两层的数据边界。

来源拆分后已生成216个规则网格起点。`tools/deduplicate_exact.py` 对固定晶胞的未优化PE起点进行严格等价去重，得到50个唯一代表；结果位于 `examples/polyethylene/prepared_from_source_cif/exact_dedup/`。
