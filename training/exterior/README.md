# 成员 3 · 车外识别与测距

> 版本：**v2.1**（2026-12-25）｜范围：安全帽三态、车外目标风险融合、单目测距、碰撞预警（TTC）、车外规则引擎、训练/评估/导出脚本与三组联调事件样例。
> 说明：本目录只放**可公开分享的代码、文档与脱敏结果**；原始数据集、训练缓存、原生权重（`.pt`）、含教材原图/人像的图片不在仓库内。模型文件在 [../../models/exterior/](../../models/exterior/)。

## 进度（按上传指南格式）

| 版本或日期 | 这次能做什么 | 怎样复现 | 验证环境与结果 | 还缺什么 |
| --- | --- | --- | --- | --- |
| v2.1 · 2026-12-25 | 修复安全帽戴帽半身像仅检出 1 个 helmet 框时误判 UNKNOWN（固定检查区单人正面、框中心位于画面上半部→WORN）；测试包 OUT-05 三态复测通过、新增 2 项单测；39 项单测通过 | `python -m unittest discover -s tests -p "test_*.py"` | Windows PC + onnxruntime 1.31.0 + helmet3.onnx；合成素材 5 组×3 帧；39/39 通过 | 真实摄像头/多人画面、四包数据与真机仍待补 |
| v2.0 · 2026-12-25 | ① 安全帽三态规则（WORN / SUSPECTED_NO_HELMET / UNKNOWN）与 3 帧稳定确认；② 类别顺序、输入输出与阈值说明；③ 车外规则引擎 V1.1 复刻 + V2.0 修复两处已知缺陷；④ 训练/转换/划分/评估/导出脚本；⑤ 测距误差与 TCC 仿真图表；⑥ 三组联调字段交付与回填表 | 见下方「快速复现」：39 项单测 → 19 项车外回归 → 48 项样例校验 → 图表；训练脚本按 `code/training/README` 说明的命令在真实数据上运行 | 环境：Python 3.10.22 + torch 2.14.1+cu126 + ultralytics 8.4.254 + RTX 4050 Laptop（自检通过）；单测 39/39、车外回归旧版 19/19 一致 / 修复版 19/19 符合预期、三组样例 48/48；合成 40 图 3 轮试训 + ONNX 导出与推理复核跑通（**指标不具业务意义**）。证据：`01_环境验证/`、`03_规则与联调/`、`04_训练与试训/` | 真实四包数据未到位（真实类别清点/划分/训练/指标）；第一组 `best.pt/.onnx` 未提供；Android 真机未实测；现场两点测距、矿道危险区与落石检验、四段预警视频未录；原 Java 源码未拿到。另：包内 `adas9.onnx` 九类不含摩托车/自行车（见 `06_文档/待验证项与协作清单.md` V-17） |

## 安全帽三种结果（第一批）

判定实现在 `code/carout/helmet.py`（输入 `helmet3.onnx` 的 helmet/head/person 框，原图像素坐标），单测覆盖在 `code/tests/test_helmet_events.py`。**结论只作安全员复核提示，不直接放行发车；发车由“通道清空 + 司机确认”决定。**

| 结果 | 含义 | 主要判定条件 | 界面/事件处理 |
| --- | --- | --- | --- |
| `WORN` | 已佩戴 | 1 名 person（或无 person 但 head+helmet 各 1）；helmet 覆盖头部（IoU>0.4 或中心落在头框放宽 25% 内）或中心落在 person 框上部 35% 区域；无额外裸头/多余头盔框；或固定检查区单人正面仅 1 个 helmet 框且中心位于画面上半部（v2.1） | 连续 3 个独立采样帧一致才上报；实拍来源 `camera` |
| `SUSPECTED_NO_HELMET` | 疑似未戴 | 1 个未被覆盖的裸头且无已戴头盔；若另有不在头部的头盔框→注“疑似手持”；无 person 但单个 head（高≥12 px）无 helmet 也归此类 | 提示安全员人工复核；不直接判违规 |
| `UNKNOWN` | 无法判断 | 任一框贴图像边缘（≤2 px）、person≥2、head/helmet≥2、只见 person 框、仅 1 个 helmet 框但位于画面下半部/无尺寸信息、已戴与裸头证据并存、头盔与头框位置冲突、画面无目标 | 不报“已戴”也不报“未戴”，提示调整取景/人工复核 |

- 去重与迟到：同一 `checkId` 按 `sampleSeq` 去重，重复帧只记一次不重复告警；旧轮次结果在当前生效轮次后到达一律丢弃；切换来源（camera/synthetic_view/test_fixture）必须另开 `checkId`。
- 参考图对照（非精度评估）：教材工地安全帽图仅检出 5 个 `helmet` 框、无 person/head 且贴边 → 按规则返回 `UNKNOWN`。**教材参考图已烧录标注，且涉课程素材，未上传仓库**；数值见 `02_模型对照实测/detections_summary.json`。

## 类别顺序（部署口径）

| 模型 | 输出 | classId → 标签 |
| --- | --- | --- |
| `adas9.onnx` | `[1,13,2100]` | 0 pedestrian、1 pothole、2 vehicle、3 animal、4 speed_breaker、5 left_hand_curve、6 right_hand_curve、7 bridge_ahead、8 name_board |
| `helmet3.onnx` | `[1,7,2100]` | 0 helmet、1 head、2 person |

输入均为 `[1,3,320,320]` float32；预处理为等比缩放 + 居中补 RGB(114,114,114) 到 320×320、RGB/255/CHW；后处理 conf=0.30、逐类 NMS IoU=0.45。完整说明、哈希、预期结果见 [../../models/exterior/README.md](../../models/exterior/README.md)。

> **类别缺口提醒**：包内 `adas9.onnx` 九类不含摩托车、自行车；自训统一方案 `mine_road` 为 12 类（新增 motorcycle、bicycle，`label_map.json` 可查）。若验收要求端侧四类目标分别可辨，需要老师/组长确认后替换模型并同步修改 Java 类别表/风险表。

## 目录说明

```
training/exterior/
├─ README.md                 本文件
├─ code/
│  ├─ carout/                规则引擎：types / monitor(V1.1+V2.0) / helmet(三态) / events(联调状态机) / fixture
│  ├─ configs/               label_map.json、helmet_data.yaml、mine_road_data.yaml
│  ├─ tests/                 39 项单测 + 19 项车外回归场景
│  ├─ tools/                 inspect_models / onnx_common / run_onnx_images / validate_fixture / run_regression / make_charts
│  └─ training/              convert_voc / convert_labelme / split_dataset / train_yolo11 / eval_yolo11 / export_onnx / make_smoke_dataset
├─ 01_环境验证/              训练环境自检原始输出
├─ 02_模型对照实测/          ONNX/APK 元信息、4 张参考图推理与规则输出 JSON（图片未上传）
├─ 03_规则与联调/            规则回归报告与 JSON、三组联调样例校验报告与 JSON
├─ 04_训练与试训/            试训记录、转换/划分验证、脚本集成测试、eval_smoke、exports（含自训试训 ONNX）、smoke_evidence
├─ 05_图表/                  测距误差曲线、TTC V1.1/V2.0 对比、试训曲线/逐类指标、ttc_simulation.json
├─ 06_文档/                  设计章节、给成员1/2/组长的交付说明、环境与模型实测报告、待验证项、版本与 AI 记录
├─ 07_回填表格/              训练数据清单、联调记录、距离实测模板、四段预警素材录制清单
└─ examples/                 给后台/安卓的车外事件请求样例（安全帽三态 + 3 类矿道风险触发/解除）
```

## 快速复现（本机模拟/离线验证）

```powershell
cd training/exterior/code
# 1) 39 项单元测试（纯标准库，任意 Python 3.10+）
python -m unittest discover -s tests -p "test_*.py" -v
# 2) 车外 19 项回归（输出到 03_规则与联调）
python tools/run_regression.py ..\03_规则与联调
# 3) 三组联调样例 48 项校验（按仓库根目录的 02_三组联调/三组联调样例.json 与 组内联调样例.json 路径传入）
python tools/validate_fixture.py "<三组联调样例.json>" ..\03_规则与联调 "<组内联调样例.json>"
# 4) 参考图推理（需本机有 adas9.onnx / helmet3.onnx 与试拍参考图；图不在仓库）
python tools/run_onnx_images.py --adas ../../models/exterior/adas9.onnx --helmet ../../models/exterior/helmet3.onnx --images <试拍参考目录> --out ..\02_模型对照实测
# 5) 图表（需 matplotlib 与微软雅黑/黑体字体）
python tools/make_charts.py
```

训练/导出脚本用法与真实数据到位后的执行顺序见 `06_文档/车外识别与测距_设计章节.md` 与 `06_文档/给组长_交付清单与说明.md`。

## 给安卓与后台的对接入口

- **给成员 1（Android/端侧）**：[`06_文档/给成员1_接口与模型交付.md`](06_文档/给成员1_接口与模型交付.md) —— 模型哈希、类别顺序、预处理/后处理、阈值表、测距/TTC 公式、头盔三态、两处缺陷的 Java 修法、4 张参考图对照结果。
- **给成员 2（后台/事件）**：[`06_文档/给成员2_事件字段交付.md`](06_文档/给成员2_事件字段交付.md) —— 视觉事件 8 字段、风险事件 8 字段、遥测/灯光/任务闸门规则、距离单位与 null 规则、未实测字段；可直接 POST 的样例在 [`examples/`](examples/)。
- **给组长**：[`06_文档/给组长_交付清单与说明.md`](06_文档/给组长_交付清单与说明.md) 与 [`06_文档/待验证项与协作清单.md`](06_文档/待验证项与协作清单.md)。

## 测距与误检/误报复测（当前证据与边界）

- 测距公式：`d = H × 0.8 × 图宽 / 框高`（H：行人 1.65 m、动物 0.6 m；车辆不参与测距），分级 `<5 m L3 / <10 m L2 / <20 m L1`；最小框高 `0.04×图宽`。误差随距离放大，曲线见 `05_图表/01_行人测距曲线与误差.png`。**固定机位两个已知距离的实测误差尚未做**，模板在 `07_回填表格/距离实测记录模板.csv`。
- 误检/误报复测：规则层已覆盖“纯车辆不报行人测距”“切远车旧 L3 解除”；模型层漏检/误检清单脚本 `code/training/eval_yolo11.py` 已实测输出 `04_训练与试训/eval_smoke/misdetections.csv`（**合成数据 3 轮试训，仅验证清单格式，非真实误检结论**）；真实数据误检/误报记录待补。
- 两处已修复的旧版问题：① 纯车辆因 `nearestPersonOrAnimal` 未过滤标签误报“行人测距 L3 约 4m”；② `ttcStep(NaN)` 冻结旧等级导致切远车/持续远离后旧 L3 不解除。修复在 `code/carout/monitor.py::AdasMonitorV20`，回归证据在 `03_规则与联调/规则引擎回归测试报告.md`，仿真见 `05_图表/02_TTC分级仿真_V11与V20对比.png`。

## 待办（还需补齐）

1. 四包真实数据领取 → 类别表核对（含两轮车）→ 转换/分组划分 → YOLO11 训练 → test 集指标与真实误检/漏检样例；当前所有模型数值均来自合成图 3 轮试训，不可当验收指标。
2. 第一组 `best.pt/.onnx` 与训练记录对照；确认任务图 `.pth` 与 Ultralytics `.pt` 的口径（**不改后缀冒充**）。
3. Android 真机试测（`CarInfo-Offline-1.1.apk`，按试测指引一次只开一项）；头盔三态实拍与成员 4 抽查争议样本。
4. 固定机位两个已知距离实测、矿道危险区内外与落石单独检验、四段预警素材（摩托车/自行车/行人/野兽 触发+解除+无目标对照）录制。
5. 确认 `.pth` 口径、灯光超时时间、riskLevel 枚举、两轮车类别方案（V-17）；把 v2.0 修复与三态逻辑合入 Android 后复跑回归。

[上传车外模型](../../models/exterior/) · [返回分工表](../../README.md)