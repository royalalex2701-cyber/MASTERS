# polycryst_case_input_v1 实施说明

## 1. 这份文件解决什么问题

上游 PolyCryst JSON 的任务是忠实记录“一篇文献报告了什么”。`polycryst_case_input_v1` 的任务是回答：

> 从这篇文献的多个对象中，本次究竟选择哪个晶相、晶胞、空间群、坐标模型和衍射数据；在进入计算前还缺什么、需要补什么、需要谁确认什么？

它位于文献记录和计算工作流之间。它不是最终晶体结构，也不是 S0、S1 或 S2 结果。

## 2. 文件位置

- 正式 Schema：`schemas/polycryst_case_input_v1.schema.json`
- PolyCryst v1 转换器：`src/polycrystal_data/converters/polycryst_v1.py`
- 生成脚本：`scripts/build_case_input.py`
- 验证脚本：`scripts/validate_case_input.py`
- Tashiro 示例：`output/标准数据模型_v1/tashiro_1997_pe_case_input.json`
- 回归测试：`tests/test_case_input.py`

## 3. 顶层内容

### `source_record`

记录原始上游 JSON 的路径、SHA-256、Schema 版本、记录 ID 和修订 ID。`immutable=true` 表示后续任何补全和计算都不能覆盖它。

### `selection`

明确本次选择的一个主要 `phase_state`，以及对应的晶胞、空间群、结构模型、实验和数据集。上游记录可以包含多个样品或物相，但一个第一版计算任务只处理一个主要晶相。

### `chemistry`

保存能够用于计算的周期聚合物化学定义，包括：

- 重复单元原子；
- 胞内键和键级；
- head/tail 聚合连接端口；
- 跨重复单元连接方向；
- 净电荷；
- 链平移周期和链轴。

Tashiro 文献确认材料是 polyethylene，但没有给出机器可读原子—键图。因此当前示例使用项目聚乙烯参考图，并明确标记为 `proposed + unreviewed`，尚未冒充文献原值。

### `symmetry_resolution`

同时保存来源空间群身份和补全状态。Tashiro 当前只有来源报告的 `Pnam` 名称，没有显式操作，因此状态是 `database_completion_required`。Gemmi 补全、spglib 交叉核对和系统消光核对均为 `pending`。

### `coordinate_assessment`

把 `model_completeness=full` 和 `coordinate_scope=asymmetric_unit` 分开解释：

- `full`：文献模型所需的 C、H(A)、H(B) 均已给出；
- `asymmetric_unit`：这 3 个位置还不是完整晶胞中的所有原子；
- 因而程序路线是 ASU 展开，而不是补氢或全局结构搜索。

### `representations`

保留三种表示：

1. `source`：原文 Pnam setting、晶胞、3 个 ASU 原子和原始链轴；
2. `standard`：以后生成的国际标准空间群 setting；
3. `working`：以后生成的链轴沿 c 的程序工作表示。

当前只有 `source=available`，另外两种为 `pending`。任何轴交换必须同时变换晶胞、坐标、空间群操作、hkl 和 ADP。

### `diffraction_inputs`

Tashiro 示例生成两个输入视图：

- `hkl_fobs + compute_and_compare`：59 条 hkl、d、Fobs 和文献 Fcalc，可在 S0 后复算和比较；
- `two_dimensional_source_only`：二维成像板图只保留来源，不进入第一版自动解析。

### `occupancy_treatment`

原文坐标没有逐原子填写 occupancy。程序保留 `null`，没有偷偷改成 1。满占位只写成一项 `proposed` 假设，必须确认后才能用于确定原子模型和 DFT。

### `assumption_manifest`

当前记录五项内容：

- 正交晶系推出 alpha=90°；
- 正交晶系推出 beta=90°；
- 正交晶系推出 gamma=90°；
- 项目聚乙烯参考重复单元图；
- 未报告占位率时采用满占位的建议。

前三项是确定的晶体学推导，状态为 `accepted`；后两项仍需审核，状态为 `proposed`。

### `route_decision`

Tashiro 当前结果为：

```text
route  = known_asymmetric_unit
status = preparation_required
global_search_required = false
```

这表示文献已有可信原子坐标，不运行默认全局搜索；但它还不能直接称为 S0，因为显式对称操作、满占位确认、ASU 展开和周期拓扑验证尚未完成。

## 4. Tashiro 晶体学准备进度

以下自动步骤现已完成：

1. 用 Gemmi 按来源 Pnam setting 补全空间群操作；
2. 验证 Pnam/Pnma 关系、系统消光和晶胞度量；
3. 用已验证操作展开 3 个 ASU 位点；
4. 合并特殊位置或周期等价重复；
5. 核对完整晶胞的 C/H 数量、链数和周期连接；
6. 建立 source、standard、working 三种可逆表示；
7. 用 spglib 独立复核空间群；
8. 导出三种复核用 CIF。

聚乙烯参考重复单元图和满占位建议已由项目用户确认；`S0_reported` 已生成，并已完成 Fcalc 与 Fobs、文献 Fcalc 的比较。

S0 完成以后，才进入 S1 固定实验晶胞优化，然后进入 S2a 和 S2b。

## 5. 已完成的验证

- case-input Schema 通过 Draft 2020-12 元模式检查；
- Tashiro case input 通过完整 Schema 验证；
- Python 文件通过编译检查；
- 当前项目 16 项自动测试全部通过，包括：
  - Tashiro 示例合法；
  - 识别为 ASU 已知结构且不启动全局搜索；
  - 59 条 Fobs/Fcalc 反射完整保留；
  - 未报告 occupancy 不会被静默填成 1；
  - 非法路线枚举会被 Schema 拒绝。

## 6. 下一项程序工作

Tashiro case input 已进入 `ready_for_s0` 并完成 S0。下一步建立 S1 固定实验晶胞的 DFT 原子优化输入。详细结果见 `output/程序规范/06_ASU与Tashiro晶体学准备结果.md` 和 `07_为什么使用Tashiro及当前阶段.md`。
