# 标注格式与文件选择

## 主要文件

`benchmark/annotations/reviewed_original.json` 是人工复核内容的原始快照。用于评分时分别选择 `end2end_scoring.json` 和 `layout_scoring.json`，不要把不同变体混用。`layout_literal_control.json` 是诊断用对照，不是主版面评分金标。

原始JSON顶层为页面数组。每页包含 `page_info`、`layout_dets`、`extra.relation`。页面元数据和场景在外部清单，不增加OmniDocBench核心私有字段。

## 字段

| 字段 | 含义 |
| --- | --- |
| `page_info.image_path` | 相对于 `benchmark/` 的画布路径 |
| `page_info.width/height` | 300 dpi PNG像素尺寸 |
| `page_info.page_no` | 在源PDF中的0-based页索引，不是单页文件中固定的0 |
| `anno_id` | 页内稳定块ID，排序变化时不重编号 |
| `category_type` | 官方细粒度块类别 |
| `poly` | 左上、右上、右下、左下四点，八个数值，PNG像素坐标 |
| `ignore` | 是否排除该块评分 |
| `order` | 1-based页内阅读顺序 |
| `text` | 文本承载块转写，允许内嵌LaTeX |
| `latex` | 独立公式转写 |
| `html` | 表格结构及内容，含 `rowspan`/`colspan` |
| `extra.relation` | 同页逻辑段落续接关系，空时仍保留列表 |

多边形坐标不是PDF点坐标。若工具返回PDF点、归一化坐标或自行渲染图坐标，必须先映射到同一冻结画布。`metadata/pages.json` 提供正确路径、像素尺寸和源页身份。

## 续接、图表与公式

`truncated` 只用于同一个逻辑段落因栏布局、公式或插图被分成多个可见区域。不因两个完整段落同属于实验章节就建立此关系；不用于跨页链接。

图作为图片块标位置；图内轴文字不重复计为普通正文块。图题、表题、表注与主体分别记录。表格HTML不是图片路径。`rowspan` 是跨行合并数，`colspan` 是跨列合并数。

显示公式通常是一个独立块；同一对齐环境的连续推导可作为一个块。公式编号按当前最终标注保留，不能仅依据旧草案机械重新拆分。图片语义、图表裁剪和晶体学字段不在本标注范围。

## 评分适配披露

两个公式块的条件行与表达式行按通用规则规范化为 `aligned`；规则同样作用于预测，不能针对GT答案修复某个工具。见 `benchmark/metadata/FORMULA_REPRESENTATION_CHANGES.json` 与 `FORMULA_ADAPTER_POLICY.json`。

主版面忽略84个区域（83个 `abandon`、1个 `page_number`），预测的忽略过滤阈值为单个忽略区域占预测框面积至少0.5。映射纠正了官方示例 `refernece` 拼写。详见 `benchmark/metadata/CATEGORY_MAPPING_ERRATUM.json` 与适配器源代码。
