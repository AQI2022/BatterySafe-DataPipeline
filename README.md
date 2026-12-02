# BatterySafe DataPipeline

把电池安全论文、事故调查和实验表格转换为可回查原文的结构化记录。每条文本记录保留源网址、段落或字段、字符区间和原句；实验记录保留工作表坐标。适合用于知识库检索、来源核对和抽样质检。

## 运行离线示例

使用 Python 3.12，在仓库根目录执行：

```sh
python -m pip install -r requirements.txt
python -m demo
python -m unittest discover -s tests -v
```

示例处理一份论文摘要的两句话，以及老化实验工作簿的八行数据。运行后在 `build/demo/outputs/` 查看：

| 文件 | 可以检查什么 |
| --- | --- |
| `knowledge_dataset.jsonl` | 两条文本候选的主题、证据原句和字符区间 |
| `aging_excerpt.jsonl` | 八行、48 个数值及对应单元格。例如第二条的健康状态为 0.975，来源是 `Arkusz1!F6` |
| `quality_metrics.json` | 格式校验、必填字段和证据回查的分子与分母所对应的指标 |
| `demo_summary.json` | 快速检查产出数量。两条文本均通过 Schema 校验和原文定位检查 |

随仓库提供的两份样例均采用 CC BY 4.0。来源、署名、选取范围与转换说明见 [数据声明](DATA_NOTICES.md)。

## 处理流程

1. **采集。** 在线采集器为公开文献和政府材料保存源响应，复用本地缓存。实验工作簿通过发布方的 SHA-256 校验。默认示例直接使用随附样例。
2. **解析与清洗。** 按 JSON 字段、XML 节点、HTML 段落或 PDF 页分割文本，规范化字符和元数据，去除完全重复的片段。原始证据保留独立副本。
3. **抽取与校验。** 生成电池类型、故障、测试方法和防护措施等候选标签。验证器重新打开源记录，按原节点和字符位置取回证据，并使用 [JSON Schema](schemas/knowledge_record.schema.json) 检查记录格式。
4. **导出。** 导出 JSONL、CSV 和带来源的检索片段。原表未标明单位的数值保留原尺度；词面标签和机器生成的问答均需按使用场景复核。

运行完整工作簿的采集与解析：

```sh
python -m src.aging_workbook --root build/workbook
```

第一次运行此命令会下载指定版本的实验工作簿。之后加上 `--offline` 即可复用。工作簿与论文样例分别展示了两种定位方式：单元格适合复核数值，源节点和字符区间适合复核自然语言。

如需自行采集公开文献或政府资料，可运行 `python -m src.collectors.collect --root build/collection`，随后运行 `python -m src.pipeline --root build/collection`。检索结果会随来源更新；采集清单中单独记录各资料的许可状态。示例与网络异常处理共包含 15 项离线测试。

## 完整实验的结果

一次独立的完整实验覆盖 7 个渠道、43 份资料，得到 111 条有标签的文本候选，另保留 107 条检索片段及 252 行实验观测。111 条候选全部能回查源节点。随机 AI 抽核的 20 条中，19 条抽取合格，12 条的四个标签同时正确。出处可查是工程指标，标签能否表达原句含义需要单独评估。完整实验的统计口径与误差见[评估说明](docs/evaluation.md)；本仓库的默认运行规模见上方离线示例。

**English.** A reproducible Python example for evidence-linked battery safety data. Run `python -m demo` to process two openly licensed excerpts offline. The text path retains source offsets; the measurement path retains worksheet coordinates. See the [data notices](DATA_NOTICES.md) for attribution and the [evaluation notes](docs/evaluation.md) for the broader experiment.
