# 图表目录

保留所有最终图稿，不包括临时PDF检查渲染和同版低分辨率预览。当前覆盖图只描述覆盖及来源，不证明标注准确率。

| 图形 | 用途及解释边界 | 目录 |
| --- | --- | --- |
| A_scene_matrix | 页面×18场景矩阵 | [中文SVG](../figures/coverage_figures_v1/A_scene_matrix_zh.svg) · [English SVG](../figures/coverage_figures_v1/A_scene_matrix_en.svg) |
| B_coverage_depth | 各场景页数与独立来源论文数 | [中文SVG](../figures/coverage_figures_v1/B_coverage_depth_zh.svg) · [English SVG](../figures/coverage_figures_v1/B_coverage_depth_en.svg) |
| C_source_breadth | 类别、年代、期刊、出版社的分布及多样性 | [中文SVG](../figures/coverage_figures_v1/C_source_breadth_zh.svg) · [English SVG](../figures/coverage_figures_v1/C_source_breadth_en.svg) |
| D_cross_coverage | 场景×年代/文档来源交叉覆盖 | [中文SVG](../figures/coverage_figures_v1/D_cross_coverage_zh.svg) · [English SVG](../figures/coverage_figures_v1/D_cross_coverage_en.svg) |
| 1_source_alluvial | 年代→出版社→期刊→主场景联系；非因果 | [中文SVG](../figures/coverage_views_v2/1_source_alluvial_zh.svg) · [English SVG](../figures/coverage_views_v2/1_source_alluvial_en.svg) |
| 2_scenario_upset | 登记标签共现组合，非经验证的阴性模式 | [中文SVG](../figures/coverage_views_v2/2_scenario_upset_zh.svg) · [English SVG](../figures/coverage_views_v2/2_scenario_upset_en.svg) |
| 3_clustered_matrix | Jaccard场景属性聚类排序；非图像视觉簇 | [中文SVG](../figures/coverage_views_v2/3_clustered_matrix_zh.svg) · [English SVG](../figures/coverage_views_v2/3_clustered_matrix_en.svg) |
| 4_layout_atlas | 真实版面示例和182页缩略图；含第三方原页 | [中文SVG](../figures/coverage_views_v2/4_layout_atlas_zh.svg) · [English SVG](../figures/coverage_views_v2/4_layout_atlas_en.svg) |
| 5_pool_comparison | 986页候选库与179共同选入页同口径对照 | [中文SVG](../figures/coverage_views_v2/5_pool_comparison_zh.svg) · [English SVG](../figures/coverage_views_v2/5_pool_comparison_en.svg) |
| 6_source_treemap | 出版社→期刊→论文树图；面积表示页数 | [中文SVG](../figures/coverage_views_v2/6_source_treemap_zh.svg) · [English SVG](../figures/coverage_views_v2/6_source_treemap_en.svg) |
| 7_scene_radar | 18项比例；不使用多边形面积作质量总分 | [中文SVG](../figures/coverage_radar_projection_v1/7_scene_radar_zh.svg) · [English SVG](../figures/coverage_radar_projection_v1/7_scene_radar_en.svg) |
| 8_2d_projection | PCA与Jaccard-PCoA；182页计算、136构型展示 | [中文SVG](../figures/coverage_radar_projection_v1/8_2d_projection_zh.svg) · [English SVG](../figures/coverage_radar_projection_v1/8_2d_projection_en.svg) |

每项另有中文/英文高清PNG；三个目录分别有8页、12页和4页双语PDF合辑，以及统计JSON和HTML说明。

## 流程图版本

- 当前：`figures/selection_workflow_v3/`，以图形表示属性矩阵和版面审计。
- 历史：`figures/archive/annotation_workflow_v1/`、`figures/archive/selection_workflow_v2/`。旧稿保留设计过程，不应按其中旧措辞宣称当前验收状态。

## 复现和来源

统计输入与源代码保留在各图目录；便携入口见 `tools/reproduce_figures.py`。原统计文件内的历史本机路径是来源记录，不是团队运行入口。图表HTML副本的绝对原页链接已改为包内相对链接；修改记录在 `metadata/HTML_PORTABILITY_CHANGES.json`。

完整文件源清单及原文件SHA-256见 `metadata/figure_files.json`。
