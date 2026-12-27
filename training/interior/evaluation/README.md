# 训练与评估报告

模型：`fatigue_yolo11_baseline_2026-12-25`，YOLO11n，从 `yolo11n.pt` 预训练权重开始。2026-12-25 完成训练和导出。输入 320×320、batch 8、30 个 epoch、种子 42、patience 10；Ultralytics 自动选择 AdamW。完整命令见[训练说明](../README.md#复现)，数据和划分见[数据来源](../data_source.md)。

| 划分 | 图片 | Precision | Recall | mAP50 | mAP50–95 |
|---|---:|---:|---:|---:|---:|
| 验证集（训练结束后的最佳权重验证） | 2389 | 0.8729 | 0.8044 | 0.8739 | 0.5732 |
| 测试集（最佳权重，独立 `split=test`） | 1538 | 0.8680 | 0.7903 | 0.8626 | 0.5885 |

### 测试集分类别

| 类别 | Precision | Recall | mAP50 | mAP50–95 |
|---|---:|---:|---:|---:|
| Open Eye | 0.846 | 0.932 | 0.952 | 0.702 |
| Closed Eye | 0.860 | 0.597 | 0.782 | 0.567 |
| Cigarette | 0.806 | 0.576 | 0.671 | 0.324 |
| Phone | 0.915 | 0.958 | 0.965 | 0.704 |
| Seatbelt | 0.913 | 0.888 | 0.943 | 0.646 |

闭眼类召回率为 0.597，低于睁眼类的 0.932。检测指标在数据集上计算，不等于设备上的告警正确率或眨眼误报率。

- **训练与验证：** [逐轮 CSV](validation/results.csv)、[训练曲线](validation/results.svg)、[PR 曲线](validation/BoxPR_curve.svg)、[F1 曲线](validation/BoxF1_curve.svg)、[混淆矩阵](validation/confusion_matrix_normalized.svg)。
- **独立测试：** [PR 曲线](test/BoxPR_curve.svg)、[F1 曲线](test/BoxF1_curve.svg)、[混淆矩阵](test/confusion_matrix_normalized.svg)。
- **ONNX：** opset 17，静态 batch 1，输出 `[1,9,2100]`。原导出文件通过 ONNX checker 和 ONNX Runtime；公开文件重新通过 checker，并用两组无个人信息的合成输入核对计算一致性。另用提交包内的导出脚本从私存 `best.pt` 复导，生成的模型通过 ONNX checker。哈希和输入输出见[模型规格](../../../models/interior/model_spec.json)。
- **设备和规则：** [场景对照摘要](../scenario_results.md)单独记录旧版平板、规则回放和事件按钮测试。
