# 成员 4 · 车内预警模型

本轮模型：`fatigue_yolo11_baseline_2026-12-25`。下载 [ONNX](fatigue_yolo11_baseline_best.onnx) · [机器可读规格](model_spec.json) · [训练与评估](../../training/interior/) · [场景实测摘要](../../training/interior/scenario_results.md)。

| 文件 | 版本与用途 |
|---|---|
| `fatigue_yolo11_baseline_best.onnx` | 自训 YOLO11n，五类 DMS 检测，ONNX opset 17。公开版 SHA-256：`2729a6123f2db33cd18360859503c50bf94296e88360369148a654806a6b69a8`。 |
| `yolov8n.onnx` | 现有 Android 资产，实验 9-4 遗留物检测；YOLOv8n COCO 80 类，Ultralytics 导出版本 `8.4.82`、opset 12。沿用成员 1 工程里的资产。 |
| `face_landmarker.task` | 现有 Android 资产，对应 [MediaPipe Face Landmarker float16/1](https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task)，已核对两者哈希一致。成员 4 测试版使用 MediaPipe Tasks Vision `0.10.14`。 |

公开 ONNX 仅把内嵌训练配置的本机绝对路径改成数据集名称，模型计算图、权重和许可证元数据保持原样。原内部导出文件的 SHA-256 为 `704a6e48d6ebed549352d16e1e657a6f73df9503e14033c4a09e7392f6538acd`，与成员 4 独立测试 APK 中的新模型对应。使用公开文件构建时以公开版哈希为准。

## Android 输入与输出

1. 成员 1 把模型放到 `app/src/main/assets/`，让 `DmsController.MODEL_DMS` 指向该文件。构建后核对 APK 中实际加载的文件名和哈希。
2. 先根据相机方向纠正图像；居中 letterbox 到 `320×320`，填充值 114，保留缩放比例和填充偏移。按 RGB 排列成 `[1,3,320,320]` 的 `float32` 张量 `images`，像素除以 255。
3. 读取 `output0`，形状 `[1,9,2100]`，类型 `float32`。每个候选框的前 4 个通道是输入图尺度上的 `cx, cy, w, h`，后 5 个通道是各类别分数，无独立 objectness。类别顺序：`0 Open Eye`、`1 Closed Eye`、`2 Cigarette`、`3 Phone`、`4 Seatbelt`。
4. 取每框最大类别分数，过滤低分框，撤销 letterbox 后映射至原画面，再做逐类 NMS。成员 4 独立测试源码使用置信度 **0.35**、NMS IoU **0.45**；早期文档的 0.25 是初始建议。合并版以实际源码和实测记录为准。

ONNX checker 和 ONNX Runtime `1.32.0` CPU 验证通过。用形状为 `[1,3,320,320]` 的全零与渐变合成输入验证：两版各返回一个 `[1,9,2100]` 张量，元素均为有限值，逐元素相同。该检查用于核对接口和计算一致性。

## 告警触发与解除

以下参数来自成员 4 Android 独立测试版的 `FatigueGate` / `DmsMonitor`。合并版实机结果单独记录。

- **疲劳：** 有效人脸优先计算闭眼用的 EAR、哈欠用的 MAR 和头姿。EAR `< 0.21` 进入、`> 0.26` 退出；连续闭眼达到 200 ms 可提示，超过 500 ms 升 L2，超过 1500 ms 升 L3。人脸信号丢失时短时保持 250 ms，随后以 YOLO `Closed Eye` 检测兜底。MAR `> 0.50` 持续至少 1 秒可提示，连续 3 帧回落退出；前 40 个有效人脸帧建立头姿基线，偏差 `> 0.20` 持续 600 ms 可提示。多个判据同时成立可升 L2，60 秒内累计 3 次 L2 片段可升 L3。
- **解除：** 判据恢复后结束计时；Android 的 UI 告警由最后一次规则输出起保持约 4 秒，片段定级也可能刷新保持时间。后台解除应对应同一活动事件并显式发送 `cleared`。规则回放中已观察到短眨眼在 250 ms 保持期间误触发，复测情况见[场景摘要](../../training/interior/scenario_results.md)。
- **遗留物：** 使用 COCO 框，比较中心是否落在归一化 ROI `[0.34, 0.20, 0.98, 0.96]`，人员为 `person(0)`、背包为 `backpack(24)`。ROI 内无人且仍持续有物品达到 10 秒触发；物品信号保持 2 秒以容忍短时漏检。人员出现在 ROI 内，或物品超过 2 秒未检测到后解除。现行参考实现也会对“没有人员历史但一直有背包”的画面计时，这与确认人员真实离座有区别。
- **水瓶：** Android 参考实现全画面检出 `bottle(39)` 即提示，当前检测帧失去水瓶信号时停止即时提示。此提示与交班背包事件分开。训练目录里的 Python 参考规则将水瓶限制在 ROI 内并设 2 秒保持；Android 联调以成员 1 整合后的实现为准。

事件对接见[合成样例与说明](../../training/interior/examples/)；成员 1 维护合并版 Android 源码。
