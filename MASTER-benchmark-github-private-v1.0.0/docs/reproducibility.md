# 复现与完整性验证

## 文件验证

从仓库目录运行以下只读命令，需要Python 3.10或以上，主验证仅用标准库。

```text
python -B tools/verify_package.py
```

检查完整文件清单、SHA-256、182页资产关联、原冻结版本清单、规范化查询元数据一致性和便携浏览入口链接。不运行OCR、模型推理、匹配、评分或Oracle，不产生准确率。

只验证原始冻结目录：

```text
python -B benchmark/verify_frozen_release.py
```

需要更详细的现有输入与适配器测试时，先准备其依赖（输入检查需要NumPy、Pillow和BeautifulSoup4），再运行：

```text
python -B benchmark/tests/test_adapters.py
python -B benchmark/tests/validate_inputs.py
```

这些仍不是正式模型评分或CDM。请用 `-B`，避免在冻结目录生成 `__pycache__` 而触发文件清单变更。

## 图表复现

打包图表是保留的最终结果，原绘图脚本和统计输入同时保存。原脚本有历史本机路径；使用便携入口，不直接执行它们。

```text
python -m pip install -r requirements-figures.txt
python -B tools/reproduce_figures.py --group all --output ../polycryst-reproduced-figures
```

可用 `--group radar` 只生成雷达及二维降维图，用 `--group coverage` 生成四种覆盖图，用 `--group views` 生成六种补充呈现。入口将脚本复制到新的输出目录并替换环境路径；只读访问 `benchmark/`。输出目录必须不存在或为空，且不得位于本包内，避免覆盖已经交付的结果。

中文版需要可用中文字体。Windows优先使用已安装的微软雅黑；其他环境可安装Noto Sans CJK，字体不随包分发。入口在缺少中文字体时停止并提示，避免静默输出缺字图。字体、Matplotlib及渲染后端差异可能改变版面，统计值与数学构型应一致，不承诺重新绘图文件逐字节相同。

流程图的可编辑源SVG、既有PDF及PNG全部保留；旧版本用于设计历史，不是当前统计结论。当前便携入口只复现12种统计覆盖图，不复现历史流程图。

## 评分环境

端到端基于官方提交 `f133a71e9e91c3621c7ce8994200a7b394a06eb3`；版面执行器基于 `59b103c4b47d3a01fada83491585d6512a40c0bc`。二者分别保存在 `benchmark/vendor/end2end/` 和 `benchmark/vendor/layout/`。实际使用代码、读序补丁及校验值记录于 `benchmark/provenance/CODE_PATH_LOCK.json`。

两份代码不是一个已经验证的统一运行环境。后续正式评测仍需锁定模型/API版本、工具输出转换、依赖、指标配置、推理输入和运行日志。当前 `configs/end2end_no_cdm.yaml` 不计算CDM；不能把已有公式LaTeX或CDM源代码存在理解为CDM已跑通。

## 统计口径

候选库对照用986页对179个共同选入页；全冻结集的场景比例用182页，论文覆盖用93篇。同页多标签、同论文多页和角色/来源重复成员应单独处理。来源熵与有效类别数逐字段计算，不拼成没有验证过的质量总分。

聚类是18位场景标签的Jaccard距离加平均连接和最优叶序；PCA中心化、不按特征方差标准化；PCoA用Jaccard。182页参与计算，相同标签仅展示时合并为136个气泡，无抖动。二维误差与负惯量见保留的统计JSON。

## 清单边界

根级 `CHECKSUMS_SHA256.json` 与文本清单不含自身。`validation/package_validation.json` 是检查结果，同样不自哈希；其余交付文件均在根级校验清单内。原冻结包有自己的完整独立清单，验证方法与豁免范围保持原样。ZIP的校验值在压缩包旁边保存。
