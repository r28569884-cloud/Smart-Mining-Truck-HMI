# 成员 3 · 安卓接入实测（本机后台联调）

> 版本：**v3.2 · 2026-12-26**｜范围：把 `helmet11.onnx`、`road_user11.onnx`、`road_hazard11.onnx` 接入成员1 的 `CarInfoPhone` 安卓源码，并对接成员2 本机后台子集 `M3_Alerts_Local` 的 `hazard-events` / `vision-events`。
>
> **边界**：本目录记录的是 **本机后台 + Android 软件模拟器 + 13 张合成样例（`synthetic_view`）** 的实测；**不是真机、不是实车、未连接华为云或成员2 正式后台**。训练/模型指标仍以 v3.0 为准，本版未改模型权重。

## 进度（按上传指南格式）

| 版本或日期 | 这次能做什么 | 怎样复现 | 验证环境与结果 | 还缺什么 |
| --- | --- | --- | --- | --- |
| **v3.2 · 2026-12-26** | 成员1 `CarInfoPhone` 接入成员3 三个 ONNX：`ExteriorPipeline` + 新写 `ExteriorReporter`；ROAD 事件 L2/L3 上报与空路/停止解除，HELMET 三态 `WORN`/`SUSPECTED_NO_HELMET`/`UNKNOWN` 逐帧上报；`ExteriorReplayActivity` 合成回放联调页 | 本机运行 `M3_Alerts_Local/run_local.py --no-browser`（5080）；模拟器 `adb reverse tcp:5080 tcp:5080`；安装由 `源码改动` 合并后构建的 APK；`adb shell am start -n com.chongqing.carinfo.offline/com.chongqing.carinfo.mine.MineTruckActivity --ez openReplay true` 进入回放页，依次点 ROAD / HELMET；或真机在车外安全页进入；详见 `成员1_合并说明.md` | **Gradle 6.1.1 构建成功**；`HelmetTest: 83 checks passed`；本机后台最终 `cursor=27`、`activeRisks=[]`：ROAD 收到摩托车 L2(warning)→L3(danger) 同 eventId 升级、行人 L3(danger, 1.54 m)、行人 cleared、摩托车停止补发 cleared，均 201；HELMET 两轮各 8 帧（`UNKNOWN→WORN→UNKNOWN→SUSPECTED_NO_HELMET→UNKNOWN`）共 16 条 201；截图见 `测试截图/` | 真机相机方向/帧率/声音听测、`replay.mp4` 官方 A01–C03 回传模板未做；真实相机路径只验证到 CameraX 预览与 `camera` 轮次建立，未完成相机推理；无实距测距/实车/华为云；道路解除的轮次到期修复已编译，需真机复跑空路解除；完整 APK（253 MB，含成员1旧模型）未入库，需在本地或 Release 获取 |

## 文件说明

| 路径 | 内容 |
| --- | --- |
| [`测试结果.md`](测试结果.md) | 完整测试范围、逐项结果、后台事件时间线、失败/局限与待办 |
| [`成员1_合并说明.md`](成员1_合并说明.md) | 改动文件清单、模型规格、接口行为、合并点与真机复测建议 |
| [`测试截图/`](测试截图/) | 9 张模拟器截图（道路 5 张、安全帽 3 张、相机预览补充 1 张） |
| [`后台最终state_cursor27.json`](后台最终state_cursor27.json) | 本机后台 `/api/mine/state` 最终快照（含 27 条事件历史、`activeRisks=[]`） |
| [`后台请求日志.txt`](后台请求日志.txt) | 本机后台 `POST` 请求与 201 状态码日志 |
| [`PC规则测试_HelmetTest.txt`](PC规则测试_HelmetTest.txt) | 官方 `HelmetTest` 输出：83 checks passed |
| [`Gradle构建日志_build9.txt`](Gradle构建日志_build9.txt) | 最终 APK 构建成功日志（`BUILD SUCCESSFUL in 11s`） |
| [`源码改动/`](源码改动/) | 成员3 在成员1 `CarInfoPhone` 基线上的新增/修改文件（保持 `app/src/main/...` 相对路径，可直接覆盖合并）；仅含本模块改动，目录 `android/` 仍由成员1维护 |

> 注：为控制仓库体积，入库截图由原始 2340×1080 压为 1600 px 宽 256 色 PNG（约 50–300 KB/张），不影响识别结果与状态文字判读。

## 与仓库其他目录的关系

- 安卓适配五类（`ExteriorAlerts` / `ExteriorDetector` / `ExteriorHelmet` / `ExteriorPipeline` / `ExteriorTtc`）、模型下载说明、13 张合成样例与 `replay.mp4` 在 [`../../models/exterior/android/`](../../models/exterior/android/)；本目录的 `源码改动/` 是在此基础上的**接入实现与实测版本**。
- 三个 ONNX 在 [`../../models/exterior/`](../../models/exterior/)（`helmet11.onnx`、`road_user11.onnx`、`road_hazard11.onnx`，哈希与类别顺序见模型 README）；本目录不重复存放模型副本。
- 后台联调包由成员2 提供并在仓库 [`../../backend/local-alerts/exterior/`](../../backend/local-alerts/exterior/) 维护；本目录只记录成员3 侧调用结果。

## 一句话结论

本机模拟器范围内，成员3 三个 ONNX 已真实在 Android 上完成推理并通过后台接口完成识别、预警、升级、上报、解除；源码改动和证据可复现，但真机与实车项仍明确保留为待测。