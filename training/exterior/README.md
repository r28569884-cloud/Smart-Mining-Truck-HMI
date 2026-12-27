# 成员 3 · 车外识别与测距（训练与评估）

**v3.2 安卓实测更新（2026-12-26）**　在成员1 `CarInfoPhone` 基线上完成三个自训 ONNX 接入、`ExteriorReporter` 本机后台上报（`hazard-events` / `vision-events`）和合成回放联调，实测记录、截图与源码改动见 [08_安卓接入实测](08_安卓接入实测/README.md)。原模型权重保持 v3.0，未改训练。

**v3.2 平板实测补交（2026-12-27）**　按 2026-12-27 GitHub 补交清单新建 [09_v3.2平板实测](09_v3.2平板实测/README.md)：汇总安全帽、摩托车、自行车、行人的测试结果与预警触发/解除，区分 Android 模拟器合成回放、PC 规则回放、平板后摄拍屏和矿区实拍；后摄拍屏、矿区实拍、自行车/路障/野兽设备实测及行人近远两点实际距离均如实标为“未测”。模型未改。

**v3.1 接入更新**　原模型权重保持 v3.0。新增 [AdasMonitorV30](code/carout/monitor.py)、[安卓预警模块](../../models/exterior/android/java/) 和 [合成回放测试](../../models/exterior/android/samples/)。使用 `events_by_model(users, hazards, width, height, ts_ms)` 获取去重后的道路事件，空列表表示未检出，`None` 表示本次没有运行该模型。旧版逐帧 `update` 接口保留作对照，不用于重复播报。安全帽连续采样调用 `HelmetCycle`。下方为成员 3 原始训练交付记录。

[安卓模型下载与接入](../../models/exterior/android/) · [安卓接入实测（v3.2）](08_安卓接入实测/README.md) · [v3.2 平板实测补交](09_v3.2平板实测/README.md) · [类别编号和逐类指标](../../models/exterior/android/classes.csv) · [训练参数汇总](04_训练与试训/训练参数汇总.csv) · [训练数据配置](04_训练与试训/data_yaml/) · [依赖版本记录](01_环境验证/requirements_torch_env_soft.txt) · [已知问题和复测分工](06_文档/车外模型联调清单.md)

训练参数汇总中的 `data.yaml` 列指向对应的配置模板。复现时请将模板里的 `<work>` 改为自己的数据工作目录，按实际位置指定预训练权重。依赖列表记录了训练机的软件包版本，安卓接入只需要模型与调用说明。

> 版本：**v3.0（真实数据重训版）**，2026-12-25｜范围：四包真实数据清点与转换划分、上装/道路目标/路障三个 YOLO11n 真实训练与评估、ONNX 导出、安全帽三态规则、车外规则引擎（单目测距 / 风险融合 / TTC）、三组联调事件交付。
> 本目录只放**可公开分享的代码、文档、脱敏统计结果与图表**；原始数据集、训练缓存、原生权重（`.pt`）、含人像/教材原图的图片均**未上传**。三个自训 ONNX 模型在 [../../models/exterior/](../../models/exterior/)。

## 进度（按上传指南格式）

| 版本或日期 | 这次能做什么 | 怎样复现 | 验证环境与结果 | 还缺什么 |
| --- | --- | --- | --- | --- |
| **v3.2 平板实测补交 · 2026-12-27** | 新建 `09_v3.2平板实测/`：汇总安全帽 WORN/SUSPECTED_NO_HELMET/UNKNOWN、摩托车 L2→L3、行人 L3→cleared 的 Android 模拟器合成回放记录；补自行车/路障/野兽 PC 规则回放结果；按补交清单列出平板后摄拍屏、矿区实拍、行人近远两点测距未测项与补测清单 | 查看 `09_v3.2平板实测/README.md` 与 3 个 CSV；平板真机按 `03_补测清单.csv` 采集；原始模拟器证据在 `08_安卓接入实测/` | 仓库现有记录：Android x86_64 API30 模拟器合成回放（08）与电脑端 `replay.mp4` 规则回放（samples/README）；**平板后摄拍屏、矿区实拍、行人两点实际距离/估计/误差、自行车/路障/野兽 Android 实测均未测**；无新版模型 | 平板/真机后摄拍屏与矿区授权素材；固定机位两点实际距离；平板真机复测自行车/路障/野兽接口；模型未改无需通知成员1换模型 |
| **v3.2 · 2026-12-26** | 在成员1 `CarInfoPhone` 中接入 `helmet11` / `road_user11` / `road_hazard11`；新增 `ExteriorReporter` 顺序上报 `hazard-events` / `vision-events`，ROAD L2/L3 升级与 cleared、HELMET 三态逐帧上报；新增合成回放联调页 | 本机后台 `M3_Alerts_Local/run_local.py --no-browser`（5080）；模拟器 `adb reverse tcp:5080 tcp:5080`，安装合并 `源码改动/` 后的 APK，`adb shell am start ... --ez openReplay true` 进入回放页点 ROAD/HELMET；详见 `08_安卓接入实测/成员1_合并说明.md` | **Android x86_64 API30 软件模拟器 + 本机后台 + 合成样例（不是真机）**：Gradle 6.1.1 构建成功；`HelmetTest: 83 checks passed`；后台最终 `cursor=27`、`activeRisks=[]`：摩托车 L2→L3 同 eventId、行人 L3（1.54 m）/cleared、摩托车停止补发 cleared 均 201；HELMET 两轮共 16 条 vision-events（含 WORN / SUSPECTED_NO_HELMET / UNKNOWN）均 201；截图 9 张见 `08_安卓接入实测/测试截图/` | 真机/实车/华为云未接；真实相机只验证预览与 `camera` 轮次建立，未完成相机推理；官方 `replay.mp4` A01–C03 回传模板未做；无实距测距；道路解除轮次到期修复需真机复跑空路解除 |
| **v3.0 · 2026-12-25** | 用四包真实数据完成清点（47,825 图 / 95,946 框）、转换与防泄漏划分（MD5+dHash 近重簇，组泄漏 0）、训练 helmet11 / road_user11 / road_hazard11 三个 YOLO11n、test 集评估（逐类 P/R/mAP + 漏检误检清单）、ONNX 导出与 80 图 PT 一致性抽检、真实测试图规则证据；测试包重建 | `python code/training/prepare_real_datasets.py --raw <四包解压目录> --out <工作目录>` → `split_dataset.py --groups-csv ...` → `train_yolo11.py` → `eval_yolo11.py` → `export_onnx.py`；详细命令见 `README` 与报告 | RTX 4050 Laptop + torch 2.14.1+cu126 + ultralytics 8.4.254；helmet11 test P/R/mAP50=0.948/0.565/0.615，road_user11=0.810/0.500/0.556（bicycle 0.706、motorcycle 0.868、pedestrian 0.343），road_hazard11=0.753/0.568/0.636（交通锥 0.844、pothole 0.428）；ONNX 与 PT 匹配 99.13%/99.19%/100% | 落石 0 样本（roadblock 全为交通锥）、无矿卡专用样本、无手持帽/遮挡标注；pedestrian 召回仅 26.6%、pothole 33.8%、animal 0%、helmet person 0%；无安卓真机、无实距测距、无四段视频、无成员2后台联调 |
| v2.1 · 2026-12-25 | 修复安全帽戴帽半身像仅 1 个 helmet 框误判 UNKNOWN；测试包回归说明 | `python -m unittest discover -s tests -p "test_*.py"` | 39 项单测通过、车外 19 项回归通过 | 已被 v3.0 真实数据结果替代（规则未变） |
| v2.0 · 2026-12-25 | 安全帽三态与 3 帧确认、车外规则引擎 V1.1 复刻+V2.0 修复、转换/划分/评估/导出脚本、TTC/测距图表、三组联调字段交付 | 见「快速复现」 | 39 单测 + 19 回归 + 48 样例校验通过 | 第一组 best 模型、真机、现场测距、四段视频 |

## v3.0 真实数据结果速览

### 数据清点（`04_训练与试训/数据清点/数据清点报告.md`）

| 压缩包 | 图片 | 标注框 | 格式 / 主要发现 |
| --- | --- | --- | --- |
| 工人头盔数据集 | 5000（416×416 附近） | 25,502（helmet 18966 / head 5785 / person 751） | VOC XML；无手持帽/遮挡标注、无单人裸头整图 |
| 汽车数据集 | 3000（train 2100 / valid 900） | 3,835（6 类） | YOLO txt；无矿卡/运石车；MD5 重复 55 组；**只标车辆不标人** |
| 马路经典目标 | 38,922（300×300） | 65,465（36 类 COCO） | 已脱敏（黑块+椒盐噪声）；MD5 重复 336 组（跨 split 133 组） |
| 智能驾驶ADAS | 903（842 LabelMe JSON） | 1,144（9 类，与 adas9 同名） | 39 组同图多副本不同标注按 MD5 合并；62 图无 JSON；**无路障/落石类** |

### 数据集划分（dHash64 汉明≤4 + MD5 并查集聚类分组，70/15/15，seed=42，组泄漏 0）

| 数据集 | 类别 | train / val / test 图 |
| --- | --- | --- |
| helmet | helmet, head, person | 3500 / 750 / 750 |
| road_user | pedestrian, bicycle, motorcycle, vehicle, animal | 8419 / 1805 / 1804 |
| road_hazard | roadblock(=交通锥 traffic_cone), pothole | 2241 / 481 / 481 |

### 模型与 test 集指标（YOLO11n，320 输入；`04_训练与试训/真实数据训练与评估报告.md`）

| 模型 | 轮数/耗时 | test 总体 P / R / mAP50 / mAP50-95 | 逐类要点 |
| --- | --- | --- | --- |
| helmet11 | 25 轮 / 273.5 s | 0.948 / 0.565 / 0.615 / 0.386 | helmet 0.917、head 0.905、person 0.025（仅 77 测试框） |
| road_user11 | 18 轮 / 425.0 s | 0.810 / 0.500 / 0.556 / 0.381 | pedestrian 0.343（召回 26.6%）、bicycle 0.706、motorcycle 0.868、vehicle 0.841、animal 0.023（3 框全漏且被判行人） |
| road_hazard11 | 20 轮 / 277.4 s | 0.753 / 0.568 / 0.636 / 0.381 | roadblock(交通锥) 0.844、pothole 0.428（召回 33.8%） |

- **两轮车单列核实**：bicycle 召回 66.27%、motorcycle 召回 80.58%；跨类混淆 bicycle→motorcycle 6 框(1.42%)、motorcycle→bicycle 1 框(0.15%)，无“只报 vehicle”。
- **ONNX 与 PT 一致性**（conf 0.30、IoU≥0.5，各 80 张 test 图）：helmet 99.13%、road_user 99.19%（ONNX 侧 100%）、road_hazard 100%。导出记录在 `04_训练与试训/exports/*_export_record.json`。
- **真实测试图规则证据**（仅统计数据，不含人像图）：头盔整图 750 张以多人合影为主，标注推导 WORN 94 / SUSPECTED 0 / UNKNOWN 656；单人单目标干净子集 94 张 helmet11/helmet3 准确率均 65.96%；真实裁剪样例（只裁剪不生成）WORN 64 / 单人裸头 SUSPECTED 49 / 多人 UNKNOWN 43，各 3 帧过 `HelmetCycle` 稳定输出三态。汽车 valid 708 张“仅标 vehicle”图中 road_user11 报 5 张（pedestrian 4 图、motorcycle 1 图），逐张查看 5 张均有未标注真实人员 → 确定误报 0，但**不能计算误报率**（需补确认无人的空路/纯车辆反例）。
- **测试包**（成员3_测试记录.xlsx）：10 条执行记录 = 8 未测试 + 2 待联调（无真机/连续视频/实距/成员2后台）；已填 9 行真实样本评估；测距对照留空不造数。

> **必须保留的缺口**：落石 0 样本（`roadblock` 全为交通锥，不能当落石模型）；无矿卡/运石车专用样本；无手持帽/遮挡/单人裸头整图；pedestrian/pothole/animal/person 指标不达现场可用；无安卓真机实测；新模型换成端侧需成员1 同步改 Java 类别表、风险表与输出通道。

## 安全帽三种结果（规则：`code/carout/helmet.py`）

| 结果 | 含义 | 主要判定条件 |
| --- | --- | --- |
| `WORN` | 已佩戴 | 1 名 person（或无 person 但 head+helmet 各 1）；helmet 覆盖头部（IoU>0.4 或中心落在头框放宽 25% 内）或中心落在 person 框上部 35% 区域；无额外裸头/多余头盔框；或固定检查区单人正面仅 1 个 helmet 框且中心位于画面上半部 |
| `SUSPECTED_NO_HELMET` | 疑似未戴 | 1 个未被覆盖的裸头且无已戴头盔；若另有不在头部的头盔框→注“疑似手持”；无 person 但单个 head（高≥12 px）无 helmet 也归此类 |
| `UNKNOWN` | 无法判断 | 任一框贴图像边缘（≤2 px）、person≥2、head/helmet≥2、只见 person 框、仅 1 个 helmet 框但位于画面下半部/无尺寸信息、已戴与裸头证据并存、头盔与头框位置冲突、画面无目标 |

- 连续 3 个独立采样帧一致才上报；同一 `checkId` 按 `sampleSeq` 去重；来源（`camera`/`synthetic_view`/`test_fixture`）不可混用；结论只作安全员复核提示，不直接放行发车。
- 真实数据验证：见 `04_训练与试训/真实测试集证据/helmet_confusion.json`、`helmet_realcrop_summary.json`、`helmet_realcrop_three_state.csv`（仅统计与脱敏坐标，无图片）。

## 类别顺序（部署口径）

| 模型 | 输出形状 | classId → 标签 |
| --- | --- | --- |
| `adas9.onnx`（课程包原模型） | `[1,13,2100]` | 0 pedestrian、1 pothole、2 vehicle、3 animal、4 speed_breaker、5 left_hand_curve、6 right_hand_curve、7 bridge_ahead、8 name_board |
| `helmet3.onnx`（课程包原模型） | `[1,7,2100]` | 0 helmet、1 head、2 person |
| **`helmet11.onnx`（v3.0 自训）** | `[1,7,2100]` | 0 helmet、1 head、2 person（与 helmet3 完全一致，可直接替换） |
| **`road_user11.onnx`（v3.0 自训）** | `[1,9,2100]` | 0 pedestrian、1 bicycle、2 motorcycle、3 vehicle、4 animal |
| **`road_hazard11.onnx`（v3.0 自训）** | `[1,6,2100]` | 0 roadblock（样本全部=traffic_cone 交通锥）、1 pothole |

输入均为 `[1,3,320,320]` float32；预处理为等比缩放 + 居中补 RGB(114,114,114) 到 320×320、RGB/255/CHW；后处理 conf=0.30、逐类 NMS IoU=0.45。完整哈希、预期结果与接入注意见 [../../models/exterior/README.md](../../models/exterior/README.md)。

> **类别缺口**：包内 `adas9.onnx` 不含摩托车/自行车；v3.0 的 `road_user11.onnx` 已含 `bicycle`/`motorcycle` 两类，但 pedestrian 召回仅 26.6%、animal 几乎不可用，**不建议直接替换端侧主模型**；`road_hazard11.onnx` 只有交通锥/坑洞，**不能识别落石**。替换端侧须老师/组长确认后由成员1 同步改 Java 类别表、`ADAS_RISK` 表与输出通道（见 `06_文档/给成员1_接口与模型交付.md` 第 11 节与 V-17）。

## 目录说明

```
training/exterior/
├─ README.md                    本文件
├─ code/
│  ├─ carout/                   规则引擎：types / monitor(V1.1+V2.0) / helmet(三态) / events / fixture
│  ├─ configs/                  label_map.json（helmet / road_user / road_hazard / mine_road）、data.yaml 模板
│  ├─ tests/                    39 项单测 + 19 项车外回归场景
│  ├─ tools/                    inspect_models / onnx_common / run_onnx_images / validate_fixture / run_regression /
│  │                            make_charts / real_data_evidence / helmet_crop_evidence
│  └─ training/                 prepare_real_datasets / split_dataset / train_yolo11 / eval_yolo11 / export_onnx /
│                               check_onnx_vs_pt / convert_voc / convert_labelme / common
├─ 01_环境验证/                 训练环境自检原始输出
├─ 02_模型对照实测/             包内 adas9/helmet3/APK 元信息、4 张参考图推理 JSON（图片未上传）
├─ 03_规则与联调/               规则引擎回归报告与 JSON、三组联调样例 48 项校验报告与 JSON
├─ 04_训练与试训/
│  ├─ 数据清点/                 四包真实数据清点报告、inventory/class_counts/prepare_summary、
│  │                            *_source/{convert_report,split_report,split_manifest}、onnx_consistency/
│  ├─ 真实数据转换与划分记录.md
│  ├─ 真实数据训练与评估报告.md
│  ├─ runs/<name>/              results.csv、args.yaml、train_record.json、训练曲线 SVG（不含权重/图片）
│  ├─ eval_<name>/              test 集逐类指标 CSV、漏检/误检清单 CSV、eval_report.json、confusion/PR 曲线 SVG
│  ├─ exports/                  三个模型的导出记录 JSON（ONNX 在 models/exterior/）
│  ├─ 真实测试集证据/           头盔三态/两轮车/路障/车辆初筛的统计 JSON 与 CSV（不含人像图片）
│  ├─ 训练日志/                 三个模型完整训练日志
│  └─ 脚本集成测试/             合成边界样例（仅脚本分支自测，非训练数据）
├─ 05_图表/                     测距误差、TTC 仿真、真实训练曲线、真实逐类指标、真实划分分布 + ttc_simulation.json
├─ 06_文档/                     设计章节、给成员1/2/组长、待验证项、环境/模型报告、版本与 AI 记录
├─ 07_回填表格/                 训练数据清单（已按真实数据回填）、联调记录、距离实测模板、四段预警素材清单
├─ 08_安卓接入实测/             v3.2：成员1工程接入改动源码、合并说明、测试结果/截图、后台 state/日志证据
├─ 09_v3.2平板实测/             v3.2 补交：安全帽/摩托/自行车/行人记录、路障/野兽/两点测距未测清单（3 个 CSV）
└─ examples/                    给后台/安卓的车外事件请求样例（安全帽三态 + 3 类矿道风险触发/解除）
```

## 快速复现（离线验证）

```powershell
cd training/exterior/code
# 1) 39 项单元测试（纯标准库，Python 3.10+）
python -m unittest discover -s tests -p "test_*.py" -v
# 2) 车外 19 项回归（输出到 03_规则与联调）
python tools/run_regression.py ..\03_规则与联调
# 3) 三组联调样例 48 项校验（传入仓库根的 02_三组联调/三组联调样例.json 与 组内联调样例.json）
python tools/validate_fixture.py "<三组联调样例.json>" ..\03_规则与联调 "<组内联调样例.json>"
# 4) 参考图推理（需本机有 adas9.onnx / helmet3.onnx 与试拍参考图；图不在仓库）
python tools/run_onnx_images.py --adas ../../models/exterior/adas9.onnx --helmet ../../models/exterior/helmet3.onnx --images <试拍参考目录> --out ..\02_模型对照实测
# 5) 图表（需 matplotlib 与微软雅黑/黑体字体；从本目录真实 results/eval 重新生成）
python tools/make_charts.py
```

真实数据训练复现（需自备四包数据集解压目录，产物写 `<work>`，不在仓库内提交原数据）：

```powershell
cd training/exterior/code
python training/prepare_real_datasets.py --raw <四包解压目录> --out <work>
python training/split_dataset.py --src <work>/helmet_all --out <work>/helmet_split --schema helmet --ratios 0.7 0.15 0.15 --seed 42 --groups-csv <work>/helmet_all/groups.csv
python training/train_yolo11.py --data <work>/helmet_split/data.yaml --model <yolo11n.pt> --epochs 25 --imgsz 320 --batch 32 --device 0 --workers 4 --patience 12 --project <runs> --name helmet_yolo11
python training/eval_yolo11.py --weights <runs>/helmet_yolo11/weights/best.pt --data <work>/helmet_split/data.yaml --split test --imgsz 320 --device 0 --out ..\04_训练与试训\eval_helmet --conf 0.3
python training/export_onnx.py --weights <runs>/helmet_yolo11/weights/best.pt --out ../../models/exterior/helmet11.onnx --imgsz 320 --opset 12
```

road_user / road_hazard 同流程（schema 分别 `road_user` / `road_hazard`，`--groups-csv <work>/<name>_all/groups.csv`）；命令参数与真实输出记录在 `04_训练与试训/真实数据训练与评估报告.md` 与 `runs/*/args.yaml`。

## 给安卓与后台的对接入口

- **给成员 1（Android/端侧）**：[`06_文档/给成员1_接口与模型交付.md`](06_文档/给成员1_接口与模型交付.md) —— 包内模型哈希/类别、预处理/后处理、阈值表、测距/TTC 公式、头盔三态、两处缺陷 Java 修法、4 张参考图对照；第 11 节给出 v3.0 三个新模型类别、输出形状、指标与接入注意。
- **给成员 2（后台/事件）**：[`06_文档/给成员2_事件字段交付.md`](06_文档/给成员2_事件字段交付.md) —— 视觉事件 8 字段、风险事件 8 字段、遥测/灯光/任务闸门规则、距离单位与 null 规则；可 POST 样例在 [`examples/`](examples/)。
- **给组长**：[`06_文档/给组长_交付清单与说明.md`](06_文档/给组长_交付清单与说明.md)、[`06_文档/待验证项与协作清单.md`](06_文档/待验证项与协作清单.md)、[`06_文档/车外识别与测距_设计章节.md`](06_文档/车外识别与测距_设计章节.md)。

## 测距与误检/误报复测（当前证据与边界）

- 测距公式：`d = H × 0.8 × 图宽 / 框高`（H：行人 1.65 m、动物 0.6 m；车辆不参与测距），分级 `<5 m L3 / <10 m L2 / <20 m L1`；最小框高 `0.04×图宽`。误差随距离放大，曲线见 `05_图表/01_行人测距曲线与误差.png`。**固定机位两个已知距离的实测误差尚未做**，模板在 `07_回填表格/距离实测记录模板.csv`。
- 真实误检/漏检清单（`04_训练与试训/eval_*/misdetections.csv`，conf=0.30、IoU≥0.5）：
  - helmet11：FP helmet 268 / head 76；FN helmet 375 / head 114 / person 77；
  - road_user11：FP 636（pedestrian 205、vehicle 273、motorcycle 75、bicycle 83）；FN 1682（pedestrian 1126、motorcycle 127、vehicle 284、bicycle 142、animal 3）；
  - road_hazard11：FP roadblock 80 / pothole 34；FN roadblock 204 / pothole 151。
- 两处已修复旧版规则问题：① 纯车辆因 `nearestPersonOrAnimal` 未过滤标签误报“行人测距 L3 约 4m”；② `ttcStep(NaN)` 冻结旧等级导致切远车/持续远离后旧 L3 不解除。修复在 `code/carout/monitor.py::AdasMonitorV20`，回归证据见 `03_规则与联调/规则引擎回归测试报告.md`，仿真见 `05_图表/02_TTC分级仿真_V11与V20对比.png`。

## 待办（还需补齐）

1. 落石/矿道、矿卡/运石车、手持安全帽/遮挡样本补拍后按同流程重训，更新 `04_训练与试训/真实数据训练与评估报告.md` 指标；
2. 行人/坑洞/animal/person 弱项：补样、提高输入分辨率（416/640）重训并对比端侧性能；
3. 第一组 `best.pt/.onnx` 与训练记录对照；确认 `.pth` 与 Ultralytics `.pt` 口径（不改后缀）；
4. 安卓真机试测；确认是否用 v3.0 模型替换端侧（需成员1 改 Java 类别/风险/输出通道）；头盔三态实拍与成员4 抽查；
5. 固定机位两个已知距离实测、矿道危险区与落石检验、四段预警素材（摩托车/自行车/行人/野兽 触发+解除+无目标对照）录制；
6. 成员2 模拟后台就绪后完成 OUT-09/OUT-10 联调；确认灯光超时、riskLevel 枚举、两轮车类别口径（V-17）。

## 合规说明
- 仓库内不含原始数据集、原生 `.pt` 权重、训练缓存、含人像的测试图/裁剪图、教材截图或 APK；仅有代码、文本报告、统计 JSON/CSV、matplotlib 图表与三个自训 ONNX（每个约 10.5 MB）。
- 文本中的本机绝对路径已替换为 `<work>`、`<conda_env>` 等占位符；无账号、密钥、令牌、设备 ID、私有地址。

[车外模型](../../models/exterior/) · [上传指南](../../CONTRIBUTING.md) · [返回分工表](../../README.md)
