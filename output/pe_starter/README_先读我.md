# 聚乙烯入门示例

这是配合《聚合物晶体结构解析方法指南》的教学包。

**已实现并运行**：读取简化数据或原始 Tashiro 提取 JSON，隔离坐标/Fcalc/派生密度，生成两条无限聚乙烯链的几何堆积起点，检查组成、价数与周期键长，输出 CIF 和记录。

**尚未完成的科学计算**：真实 DFT/MD 优化、强度审核、实验拟合、候选去重与最终结构判定。本例不代表一个已经验证的通用预测程序。

## 1. 首次体验

安装官方 64 位 Python，确认 `py --version` 有版本号。在此文件夹打开 PowerShell：

```text
py pe_starter.py demo --out my_first_run
```

如果 `py` 不存在而 `python --version` 正常，把命令中的 `py` 换为 `python`。已有输出目录不会被覆盖，换个目录名即可。

查看这几个文件：

- `my_first_run/audit/audit_report.md`：输入审核报告。
- `my_first_run/audit/search_input.json`：真正用于生成的数据。
- `my_first_run/audit/reflections_NEEDS_REVIEW.json`：反射信息待复核，不参与评分。
- `my_first_run/candidates/manifest.csv`：全部尝试，包括被过滤的起点。
- `my_first_run/candidates/*.cif`：用 VESTA 打开合格的几何起点。
- 同名 `*.json`：保存原子、未折回坐标和周期键位移。该键表对应 JSON 坐标，不对应 CIF 折回后新的镜像选择。

默认网格为 6×6×6=216 个起点；它们并未按对称性去重。能量与实验分数留空。

## 2. 它做了哪些假设

固定 a=7.432、b=4.929、c=2.545 Å 正交晶胞；两条沿 c 轴的平面全反式链，链中心固定于分数 xy=(0.25,0.25)、(0.75,0.75)。扫描两条链的方向角与第二条链的轴向错位。初始键长 C-C=1.54 Å、C-H=1.09 Å；链间最短距离 1.6 Å 仅作为过近接触过滤条件。

这些是明确的教学先验。没有从参考坐标反推链角度；没有声称遍历所有聚乙烯堆积；也没有原样实现 PSP 2020 的全部 α、θ、d 算法。真正推广时必须增加链中心采样、链数、晶胞、链构象与去重模块。

## 3. 读取你的完整提取文件

```text
py pe_starter.py audit "D:/ProgramFiles/Desktop/刘国明-聚合物晶体结构解析程序/extractions/1997_tashiro_orthorhombic_polyethylene.json" --out audit_real
py pe_starter.py generate audit_real/search_input.json --out seeds_real
```

原文件不会被修改。本适配器只针对一个正交晶胞的此类聚乙烯记录，不会自动解决任意聚合物、多相态、多单位输入。所有强度默认关闭评分，因为反射重叠分配、独立性及误差需要回到原始文献核对。

## 4. 准备一个真实 QE 优化

你需要先有可运行的 Quantum ESPRESSO，以及实际的碳和氢 PBE UPF v2 赝势文件。按赝势建议与收敛测试选择截断能。下面 60/480 Ry 只是命令示例，不是对任意赝势的保证。

```text
py pe_starter.py qe-input my_first_run/candidates/seed_0001.json --pseudo-dir pseudos --carbon 实际碳赝势名.UPF --hydrogen 实际氢赝势名.UPF --ecutwfc 60 --ecutrho 480 --out qe_one
```

把文件名换为实际英文字母文件名；没有文件时脚本会拒绝。若候选编号 0001 不存在，改用实际存在的合格候选。

该输入是固定晶胞 `relax`、PBE-D3(BJ)，并非论文的 PBE-TS 或 vdW-DF2。初始 k 点 3×4×8 及其他数值必须检验收敛。整个 `qe_one` 目录复制到可运行 QE 的 Linux/WSL 环境，进入目录：

```text
pw.x -in pe_relax.in > pe_relax.out
```

每个任务单独一个目录。检查电子和离子优化真正收敛；`JOB DONE` 不是唯一判断条件。未收敛结果不能参与最终排名。

## 5. 可选后处理

先安装附加工具：

```text
py -m venv .venv
.venv\Scripts\python -m pip install ase pymatgen spglib
.venv\Scripts\python -m pip freeze > environment.txt
```

读取已收敛的本例 C4H8 晶胞输出：

```text
.venv\Scripts\python qe_result.py qe_one/pe_relax.out --out qe_one_result
```

脚本检查结束、BFGS 收敛、能量、力和组成，输出 `final.cif` 与 `energy.json`。仍需人工和周期键图检查是否断链、交联等；脚本不会把这一步标为已完成。

生成理想粉末峰图：

```text
.venv\Scripts\python powder_sticks.py qe_one_result/final.cif --wavelength 1.5406 --out powder_demo
```

1.5406 Å 为教学波长，实际使用时替换为实验值。输出不是纤维反射 Fobs，不能直接拿去拟合你给出的表格；也不是含背景、织构和展宽的完整 Rietveld 模型。

以上附加库与真实 QE 后处理本次未实际运行；详细软件入口、比较标准和通用路线见主指南。示例没有自动下载或安装第三方计算软件。

## 6. 文件与数据来源

`pe_example_extraction.json` 从用户提供的提取 JSON 整理，只含审计需要的晶胞、观测表行与来源信息，没有参考原子坐标及 Fcalc。源提取本身仍需要人工核验。

`verified_demo` 为本次已运行的参考输出，方便你在安装 Python 前先打开结果。再次运行请使用新目录名。

程序只向新建的输出目录写入，不覆盖旧结果；不修改原始文献与原始提取记录。
