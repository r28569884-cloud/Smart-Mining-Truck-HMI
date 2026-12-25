# 成员 1 · 车外模型下载与安卓接入

成员 3 的 v3.0 模型已在电脑端验证。**先用独立的测试配置加载新文件，保留旧版 `adas9.onnx` 和 `helmet3.onnx` 供对照。** 安卓真机、现场测距和后台事件联调仍待验证。

## 下载模型

将下表中的文件按原名放入安卓工程的 `app/src/main/assets/`。三个链接固定到同一版，共约 30.2 MiB。接入时无需安装训练环境。

| 点击下载 | 识别任务 | 类别顺序，从 0 开始 | 输出形状 |
| --- | --- | --- | --- |
| [helmet11.onnx](https://raw.githubusercontent.com/r28569884-cloud/Smart-Mining-Truck-HMI/70f882672cfac7de41d4b70494a804e25702aed6/models/exterior/helmet11.onnx) | 安全帽 | `helmet`、`head`、`person` | `[1,7,2100]` |
| [road_user11.onnx](https://raw.githubusercontent.com/r28569884-cloud/Smart-Mining-Truck-HMI/70f882672cfac7de41d4b70494a804e25702aed6/models/exterior/road_user11.onnx) | 道路目标 | `pedestrian`、`bicycle`、`motorcycle`、`vehicle`、`animal` | `[1,9,2100]` |
| [road_hazard11.onnx](https://raw.githubusercontent.com/r28569884-cloud/Smart-Mining-Truck-HMI/70f882672cfac7de41d4b70494a804e25702aed6/models/exterior/road_hazard11.onnx) | 交通锥与坑洞 | `roadblock`、`pothole` | `[1,6,2100]` |

[SHA-256 校验值](SHA256SUMS) · [输入输出与阈值](model-io.csv) · [类别编号、训练来源和评估指标](classes.csv) · [下载整个仓库 ZIP](https://github.com/r28569884-cloud/Smart-Mining-Truck-HMI/archive/refs/heads/main.zip)

使用整个仓库 ZIP 时，模型在 `models/exterior/`。在该目录运行以下 PowerShell 命令即可核对下载文件。

```powershell
Get-FileHash -Algorithm SHA256 -LiteralPath .\helmet11.onnx, .\road_user11.onnx, .\road_hazard11.onnx |
    Format-List Path, Hash
```

## 接入顺序

1. **先测安全帽。** 在 `AdasController` 的测试配置中指定 `helmet11.onnx`，类别顺序与旧版相同。按[安全帽规则](../../../training/exterior/code/carout/helmet.py)核对连续三个独立采样帧，区分已佩戴、疑似未戴和无法判断。单个检测框不能直接作为放行依据。
2. **再测道路目标和路障。** 每个模型使用自己的标签数组，按模型和类别编号取标签后再交给规则层。例如类别 1 在道路目标模型中是自行车，在路障模型中是坑洞。不要沿用旧版九类下标。若并行使用旧模型，需合并同一目标的重复提示。
3. **补齐风险提示。** 现有 [monitor.py](../../../training/exterior/code/carout/monitor.py) 的 `risk_of` 对未列入旧表的标签返回 0。成员 1 和 3 需约定 `bicycle`、`motorcycle`、`roadblock` 的风险级别、显示名称、播报和解除条件，并同步到安卓端。显示检测框后还要核对触发、持续与解除。
4. **用同一段素材复测。** 按[联调清单](../../../training/exterior/06_文档/车外模型联调清单.md)对照电脑与安卓结果，再与成员 2 核对事件。记录 APK 版本、模型校验值和未完成的项目。

## 推理参数

| 步骤 | 三个模型共用的设置 |
| --- | --- |
| 输入 | `images`，float32，RGB，形状 `[1,3,320,320]`，通道在前，像素除以 255 |
| 缩放 | 原图宽高为 W、H，按 `min(320/W, 320/H)` 等比缩放并居中，用 RGB(114,114,114) 补边。保留缩放比例和水平、垂直偏移 |
| 解码 | `output0` 的前四个通道为中心点和宽高，其余通道为类别分数。逐候选框取最高分和类别，保留分数 ≥ 0.30 的框 |
| 后处理 | 将框转换为两个角点，减去对应补边偏移并除以缩放比例。按类别做非极大值抑制（NMS），IoU 阈值 0.45。模型内部未集成 NMS |

**已知限制**　交通锥样本不能验证落石识别。道路目标模型在电脑端的 ONNX 测试中仅检出 422/1549 个行人标注框，3 个动物标注框均漏检。联调时保留旧版对照，并增加空场景和遮挡测试。

[电脑端预处理与解码参考](../../../training/exterior/code/tools/onnx_common.py) · [安卓接口交付说明](../../../training/exterior/06_文档/给成员1_接口与模型交付.md) · [训练与评估报告](../../../training/exterior/04_训练与试训/真实数据训练与评估报告.md)
