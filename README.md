# 聚合物晶体结构预测：数据模型第一版

这一目录中的代码实现项目的第一层基础设施：

1. 用 Pydantic 定义正式标准 JSON；
2. 把输入问题分成“致命错误、警告、可自动补全”三级；
3. 把原始来源、规范化数据、处理记录和计算结果分开保存；
4. 为 `S0 → S1 → S2a → S2b` 建立互不覆盖的结果槽位；
5. 用文件哈希、派生事件和数据使用清单保存完整来源链。

## 目录含义

- `src/polycrystal_data/models.py`：标准 JSON 的 Pydantic 模型；
- `src/polycrystal_data/validation.py`：三级科学验证；
- `src/polycrystal_data/provenance.py`：只读原始快照、哈希和安全写入；
- `schemas/polycryst_case_input_v1.schema.json`：单主相计算任务输入的正式 JSON Schema；
- `src/polycrystal_data/converters/polycryst_v1.py`：PolyCryst 文献记录 1.0.0 的第一版适配器；
- `src/polycrystal_data/crystallography.py`：空间群补全、ASU 展开、setting 变换、消光检查和周期拓扑初检；
- `scripts/prepare_crystallography.py`：生成经过晶体学准备的 case input；
- `scripts/export_prepared_cifs.py`：导出 source、standard 和 working 三种复核用 CIF；
- `src/polycrystal_data/structure_factors.py`：使用文献坐标、占位率和 ADP 复算 S0 X 射线结构因子；
- `scripts/confirm_case_assumptions.py`：记录人工确认并生成 `ready_for_s0` 的任务输入；
- `scripts/build_s0_reported.py`：生成 S0 CIF、逐反射 Fcalc 和 S0 记录；
- `src/polycrystal_data/qe.py`：由前一阶段结果自动生成可追溯的 S1 与 S2a Quantum ESPRESSO 输入；
- `src/polycrystal_data/qe_results.py`：解析 S1/S2a 输出，复核收敛、晶胞约束、空间群、周期拓扑、位移和衍射变化；
- `src/polycrystal_data/dft.py`：正式派生记录中的 DFT 校准、赝势指纹、S1 预检、完成登记和阶段后 Fcalc；
- `scripts/build_s1_qe_input.py`、`scripts/analyze_s1_qe.py`：S1 输入生成与结果登记入口；
- `scripts/build_s2a_qe_input.py`、`scripts/analyze_s2a_qe.py`：固定链周期、仅放松横向晶胞的 S2a 输入与结果登记入口；
- `scripts/build_s2b_qe_input.py`、`scripts/analyze_s2b_qe.py`：保持正交、放松 `a/b/c` 三个长度的 S2b 输入与结果登记入口；
- `src/polycrystal_data/stage_comparison.py`、`scripts/build_stage_comparison.py`：生成 GUI 可直接读取的四阶段比较记录；
- `src/polycrystal_data/gui_logic.py`：标准 JSON、正式 Schema 与阶段记录之间的只读界面数据层；
- `src/polycrystal_data/gui.py`、`scripts/run_gui.py`：分阶段本地桌面向导第一版；
- `src/polycrystal_data/task_control.py`：QE 任务发现、运行环境检查、旧输出保护与 WSL 安全启动；
- `src/polycrystal_data/workflow_control.py`：从晶体学准备、人工确认、S0 到各 DFT 输入的 GUI 工作流；
- `src/polycrystal_data/cli.py`：命令行入口；
- `tests/`：不覆盖原始数据、三级验证、通用案例显示和历史案例转换的回归测试；
- `output/标准数据模型_v1/`：开发与回归测试数据，不会作为用户任务自动载入。

## 数据层为什么分开

- `PolyCryst Literature Record`：只记录文献报告内容和来源证据；
- `polycryst_case_input_v1`：选择主晶相，形成计算化学图、坐标分流、衍射计算视图和待补全清单；
- 后续 `polycryst_run_record_v1`：分别保存候选搜索和 S0、S1、S2a、S2b，任何阶段都不能覆盖前一阶段。

上游 JSON 不要求提供 `schema_version`。派生记录会自动写入本解析器的数据模型版本和程序版本。

## 本阶段的科学边界

这一版已经能表达并检查通用标准输入，并支持 Gemmi 对称操作补全、ASU 展开、周期去重、spglib 复核、系统消光核对、周期成键初检、S0 结构因子复算、S1 固定实验晶胞的原子优化、S2a 固定链周期的横向晶胞优化，以及 S2b 受控晶胞放松。赝势指纹、收敛依据、输入、原始输出、最终结构和每阶段衍射结果均可登记，并可生成统一的四阶段比较记录。已有聚乙烯完整流程仅作为后端回归证据保留，不是产品的默认研究对象。

## Windows 下运行验证

工作区路径含中文时，直接使用源码路径最稳定：

```powershell
$env:PYTHONPATH = (Resolve-Path 'src').Path
python -m pytest
```

生成新派生文件使用独占创建模式；如果同名文件已经存在，程序会停止，不会覆盖旧结果。

## 启动图形界面

在项目根目录设置源码路径后运行：

```powershell
$env:PYTHONPATH = (Resolve-Path 'src').Path
python scripts/run_gui.py
```

界面以通用空白任务启动，点击“导入标准 JSON”后选择上游
`PolyCryst Literature Record 1.0.0` 或已有的 `polycryst_case_input_v1` 文件。首页会根据当前案例动态显示聚合物、晶体学输入、处理路线、阶段进度和建议下一步。界面读取真实 Schema 验证、路线判定和阶段比较记录，
不会修改原始 JSON 或覆盖计算结果。

Windows 用户也可以直接双击项目根目录的 `启动_MASTERS图形界面.cmd`。

“结构精修”页面现已支持 QE 运行环境检查、阶段清单发现、运行前检查、安全启动和
实时日志。任何已有输出都会触发防覆盖锁；已完成阶段只能查看，不能重复启动。

QE 正常结束后会自动提取最终结构、复核空间群和周期连接、重算 Fcalc、登记阶段结果；
S2b 后自动生成新的四阶段比较记录并刷新界面。结果比较页包含 R1 和晶胞变化图。

图形界面现已接通标准 JSON、晶体学准备、人工假设确认、S0 与 S1/S2 输入生成。所有
GUI 工作流按 case id 和来源哈希保存在 `output/gui_workflows/`，整体使用现代实验室浅色界面；计算日志保留深色终端样式。

在结构优化页的高级计算准备区，用户可以逐元素选择具体 UPF，读取并核对泛函、赝势类型、`ecutwfc` 与 `ecutrho` 建议值。全部人工确认后，程序会保存可追溯的 UPF 选择记录，并自动生成四组 Quantum ESPRESSO 截断能收敛测试输入；该操作只生成文件，不自动运行计算。

生成后可在同一区域执行运行前检查并顺序运行四组 QE 计算。程序提取每原子总能、最大原子力、压力与 SCF 迭代次数，以最高截断能点为参考分别判定三项阈值，保存独立结果 JSON/CSV，并在证据充分时给出推荐截断能。

截断能收敛后，界面可固定推荐截断能并生成粗、中、细三组 k 点输入，执行同样的运行保护、结果提取和三指标独立判定。k 点收敛结果将作为正式 S1/S2 DFT 输入的参数依据。

k 点收敛后，程序把具体 UPF、截断能、k 点和电子/离子优化参数冻结为带哈希证据链的 DFT 参数基线。图形界面的正式 S1 生成器读取该基线，检查元素组成，并生成固定实验晶胞、显式全晶胞原子的 QE `relax` 输入。

六个工作流页面使用统一的“输入—验证—输出—下一步”模板。算法对照、计算环境、校准准备、运行日志和变化图按需展开；ASU、PBC、DFT、S0/S1/S2、Fcalc 与 R1 等术语可在页面内直接查看。底部状态栏显示载入、检查、计算和分析进度，并支持 1366×768 至 1920×1080 的常用桌面尺寸。
