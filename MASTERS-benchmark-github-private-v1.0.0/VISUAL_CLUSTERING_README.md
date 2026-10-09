# MASTERS 页面视觉聚类图与视觉簇图

本补充包用于在原私有基准仓库中新增页面视觉聚类分析图。包含聚类总览、代表页图册和簇标签散点图的中英文 SVG 与高清 PNG，以及四页中英文 PDF 合辑。182 页来自 93 篇论文，主切分为 C01 的 74 页与 C02 的 108 页。本包不改变原标注、冻结清单或基准版本。

## 上传方式

解压后，将 `figures/visual_page_clustering_v1/` 和本说明文件放到已有 GitHub 仓库的对应位置，再提交新增文件即可。无需重新上传旧的基准压缩包，不要覆盖原 README、标注文件或校验清单。若仓库已经启用 Git LFS，沿用原仓库规则。

这是之前私有团队仓库的补充包。缩略图、代表页图册及 PDF 合辑含第三方论文页面内容；私有使用也不自动获得转载许可。转为公开仓库前应核查出版商许可和机构授权，并评估移除页面缩略图、图册等论文衍生图像。不新增覆盖第三方内容的开源许可证。

## 图形文件

| 内容 | 文件前缀 | 用途 |
| --- | --- | --- |
| 页面视觉聚类总览 | `visual_cluster_overview` | 层次树、二维投影、候选 K 诊断 |
| 代表页与组内差异 | `visual_cluster_atlas` | 每簇中心代表页及两张差异示例 |
| 视觉簇散点图 | `visual_cluster_labeled_scatter` | 彩色页面散点、簇编号与页数 |

每个前缀均有 `_zh.svg`、`_zh.png`、`_en.svg`、`_en.png`。PNG 为 450 dpi；SVG 为矢量图，但中文文字显示依赖字体。`visual_page_clusters_bilingual.pdf` 为已有的四页合辑，包含总览和代表页，不含新增的标签散点图。

![聚类总览](figures/visual_page_clustering_v1/visual_cluster_overview_zh.png)

![视觉簇散点图](figures/visual_page_clustering_v1/visual_cluster_labeled_scatter_zh.png)

## 浏览与数据

下载仓库后，在浏览器打开 `figures/visual_page_clustering_v1/页面视觉聚类说明.html` 可查看全部 182 页缩略图、掩模、诊断和 K 为 2 至 12 的展示切分。`视觉簇散点图.html` 单独展示中英文标签散点图。GitHub 文件预览通常不执行 HTML 交互脚本，需下载后本地打开；无需公开部署 GitHub Pages。

缩略图和掩模随包提供。原 PDF 和 300 dpi 页面图像不重复打包，浏览页中的这些链接只有在本包并入原基准仓库后可用。`visual_cluster_statistics.json` 保存方法参数、分组、坐标、来源标识、原图 SHA256 和软件版本；`visual_features.npz` 保存特征矩阵、层次树、簇标签、坐标与叶序；`alternative_cuts.json` 保存其他 K 的切分。`audit/` 包含组内联系表和边界页图。

## 方法与结论边界

将原页按比例放入 384 × 528 灰度画布，提取密度、膨胀占据率、横纵投影、方向纹理和几何特征，共 564 维；各块中心化及均方根归一化后，按 40%、30%、20%、7%、3% 加权。在完整特征空间进行欧氏距离 Ward 层次聚类；PCA 二维只用于展示，不用于分组。候选 K 为 2 至 12，在每簇至少 3 页的切分中取最高平均轮廓系数，同分偏好较小 K。

不使用 OCR、预训练视觉模型、金标框、18 项场景标签或文献元数据来构造特征或选择 K。文献属性只用于事后诊断。主结果平均轮廓系数 0.173，二维保留 39.8% 方差，分组有明显重叠且对权重与来源删减敏感。因此图形是探索性版式描述，不证明存在恰好两种自然版式，也不能据此证明标注准确率或未来文献总体代表性。

中心代表页为组内距离和最小的真实页面；差异示例使与已选页的距离尽量大，优先来自新论文。代表页不是随机样本；各簇可共享同一篇论文，各簇论文数不能直接相加。

方法定义可参考 [SciPy 层次聚类说明](https://docs.scipy.org/doc/scipy/reference/generated/scipy.cluster.hierarchy.linkage.html) 与 [轮廓系数说明](https://scikit-learn.org/stable/modules/generated/sklearn.metrics.silhouette_score.html)。本特征方案是人工设计的探索性基线，不宣称为通用标准。

## 复现

环境为 Python 3.11，依赖版本见图形目录 `requirements.txt`。中文重绘需要 Microsoft YaHei、Noto Sans CJK SC、Source Han Sans SC 或 SimHei 中的一种；字体文件不随包分发，英文支持 Arial 或 DejaVu Sans。跨平台字体和线性代数实现可能导致图形字节或极近数值差异，不能以 PNG 字节完全相同作为方法复现的唯一标准。

在仓库根目录运行：

```sh
python -m pip install -r figures/visual_page_clustering_v1/requirements.txt
python figures/visual_page_clustering_v1/reproduce.py
```

默认从现有数据重绘，输出到新建 `reproduced/`，不覆盖发行图。若要从 182 张原始页面图重新提取特征并计算聚类，先确保原基准仓库中的 `metadata/pages.json` 和对应图像齐全：

```sh
python figures/visual_page_clustering_v1/reproduce.py --full-analysis --benchmark-root /path/to/benchmark-repository
```

直接运行图形目录内的绘图脚本会覆盖该目录的输出，建议使用上述隔离入口。重新生成的验证记录不代表重新进行了人工视觉复核。完整重算应比较页面 ID、标签、特征、坐标和诊断；若切分发生变化，应报告环境与差异，不要将它静默替换为原结果。

`provenance/` 保存本机分析时的原始脚本，历史绝对路径只保留在这份档案中，不作为便携入口。便携副本只修改路径、字体回退和查看链接，未改变特征、权重、聚类规则或原统计数据。`verify_addon.py` 可校验本补充包文件完整性；ZIP 外另附 SHA256。原冻结包的校验记录只对应原发行内容，新文件由本包独立清单管理。

```sh
python figures/visual_page_clustering_v1/verify_addon.py
```


补充包名称：`MASTERS-visual-clustering-github-addon-v1.0.0`。本次仅统一包名、脚本环境变量和相关路径，并更新本补充包校验清单；图形、特征数据与聚类结果保持原始字节。原测试集发行清单保持不变。
