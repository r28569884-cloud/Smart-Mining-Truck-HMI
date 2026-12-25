# 成员 1 · 车外模型下载与安卓接入

**安卓交接包 v3.1** · 沿用成员 3 的 v3.0 模型，新增预警规则、安卓适配代码和回放素材。仅供离线课堂演示，不连接车辆控制。已完成电脑端模型推理、Java 规则回放和 RC1 接口编译。真机摄像头、音频、现场测距与后台均待联调。

**第一步**　[下载整个仓库 ZIP](https://github.com/r28569884-cloud/Smart-Mining-Truck-HMI/archive/refs/heads/main.zip) 并解压。打开 `models/exterior/android/`，其中 [java](java/) 是要接入的五个类，[samples](samples/) 有 13 张合成图、48 秒回放视频及电脑端输出。

**第二步**　使用下方的[复制脚本与接入示例](#接入车机)。本轮无需训练、云账号或实体小车。先测道路目标，再单独测试安全帽。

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

## 接入车机

### 复制文件

打开解压后的 `models/exterior/android/`，在该目录的 PowerShell 中运行。将路径改为包含 `app` 文件夹的车机工程根目录。

```powershell
.\install.ps1 -ProjectRoot 'D:\Projects\CarInfoPhone' -WhatIf
.\install.ps1 -ProjectRoot 'D:\Projects\CarInfoPhone'
```

[脚本](install.ps1)只复制本地模型和 Java 文件，先核对 SHA-256。已有同名文件内容不一致时会停下，请手动比较。脚本不会编辑控制器或构建 APK。若无法运行脚本，按下表手动复制。

| 从解压目录取 | 放进成员 1 工程 |
| --- | --- |
| `models/exterior/` 上表中三个以 `11.onnx` 结尾的模型 | `app/src/main/assets/` |
| `models/exterior/android/java/` 的五个 Java 文件 | `app/src/main/java/com/chongqing/carinfo/dms/` |
| `samples/` 的图片与视频 | 留在电脑或测试手机上即可，无需打进正式 APK |

保留旧版模型和代码供回退。适配层复用 RC1 的 `YoloDetector`、`Detection`、`DmsMonitor.Alarm`、ONNX Runtime 与原语音资源。包名不同的工程需调整 Java 包名和导入。

### 在 AdasController 接入

1. 给控制器添加字段 `private final ExteriorPipeline exterior;`，在构造器取得 `ctx` 之后初始化 `exterior = new ExteriorPipeline(ctx);`。只有在明确限定单人、固定检查区时才使用 `new ExteriorPipeline(ctx, true)`。
2. 先在测试分支选一个模式。在 `analyze` 完成画面旋转后，使用以下逻辑替换旧模型调用、旧的 `monitor.update` 和原有逐帧播报。沿用现有线程、会话检查、错误回调以及 `finally` 中的资源释放。避免同时跑两套播报。
3. 将 `mode` 接到用户的模式选择。关闭检测、换人、切换任务或摄像头时调用 `exterior.reset()` 并清空上一帧界面。停止取帧后在 `release()` 里调用 `exterior.close()`。

```java
// AdasController.analyze 内，bmp 已转正。每个新采样只调用一次。
final ExteriorPipeline.Mode mode = ExteriorPipeline.Mode.ROAD;
final long capturedMs = image.getImageInfo().getTimestamp() / 1_000_000L;
final ExteriorPipeline.Frame result = exterior.process(bmp, capturedMs, mode);
final int width = bmp.getWidth(), height = bmp.getHeight();
updateFps(SystemClock.elapsedRealtime());
final int currentFps = Math.round(fps);
main.post(() -> {
    if (!bound || frameSession != session) return;
    listener.onFrame(result.boxes, width, height);
    listener.onAlarms(result.alarms, currentFps, width + " × " + height, result.summary(mode));
    if (result.cue != null) voice.play(result.cue);
});
```

- **模式**　`USERS` 测道路目标，`HAZARDS` 测交通锥和坑洞，`ROAD` 同帧运行两路并合并高度重叠的行人和锥桶，`HELMET` 单独检查安全帽。模式切换会清空旧会话。性能不足时先逐个模型验证。
- **界面与声音**　`boxes` 供画框，按 `label` 区分模型，切勿跨模型复用编号。若旧版 `OverlayView.cnLabel` 缺少翻译，添加 `bicycle` 自行车、`motorcycle` 摩托车、`roadblock` 交通锥。`alarms` 是当前告警列表，空时清屏。`cue` 只在新告警或升级时给出一个最高级提示。两轮车、车辆和交通锥复用现有通用道路语音 `f_adas_road`，具体名称显示在屏幕。
- **事件**　`changes` 是本地道路变化，包含 `eventId`、`label`、`state`、`level` 和采样毫秒。标识仅在当次会话有效。它不自动发往后台，接入后台前需补齐任务、车号、来源和实际时间，并约定升级的传输方式。
- **异常**　推理失败时显示检测不可用，切勿当作安全或伪造解除事件。回放视频应用帧的采样时间，每次从头回放前复位。首次加载会耗时，推理放在工作线程。
- **先验收**　跳到[回放对照表](samples/)中的 6 至 12 秒。应先出现摩托车 L2，再升级至 L3，目标移出后解除。若直接屏摄会受裁切、反光和帧率影响，建议先用原图或解码帧。

## 预警规则

| 项目 | 本次课堂联调默认值 |
| --- | --- |
| 道路风险 | 行人和动物为 L3。自行车、摩托车、车辆、交通锥、坑洞起始为 L2。框底超过画面高度的 2/3 时升到 L3 |
| 事件变化 | 每类每帧取最高风险。连续 2 个有效采样命中触发 `active`。同一次事件只在升高时发 `escalated`，连续 3 个有效采样未命中发 `cleared`，等级归 0 |
| 跳帧与误报 | 单模型未运行时传 null，空检测才计未命中。间隔超过 1 秒重新计数。滤除几乎覆盖全画面的摩托车框（宽高各占至少 98%）。同帧行人与交通锥 IoU ≥ 0.80 时优先保留行人提示 |
| 安全帽 | 连续 3 个独立采样一致才给出已佩戴或疑似未佩戴，证据不足回到无法判断。只有固定单人模式允许仅凭画面上半部单个安全帽框连续确认。结果仅供复核 |
| 估距与前车 | 行人和动物按框高估算距离，贴上下边或框高不足图宽 4% 时不显示估距。前车以至少 4 个有效框估计 TTC，目标消失、突变或超时后安卓端重置。现场尚未标定 |

## 推理参数

| 步骤 | 三个模型共用的设置 |
| --- | --- |
| 输入 | `images`，float32，RGB，形状 `[1,3,320,320]`，通道在前，像素除以 255 |
| 缩放 | 原图宽高为 W、H，按 `min(320/W, 320/H)` 等比缩放并居中，用 RGB(114,114,114) 补边。保留缩放比例和水平、垂直偏移 |
| 解码 | `output0` 的前四个通道为中心点和宽高，其余通道为类别分数。逐候选框取最高分和类别，保留分数 ≥ 0.30 的框 |
| 后处理 | 将框转换为两个角点，减去对应补边偏移并除以缩放比例。按类别做非极大值抑制（NMS），IoU 阈值 0.45。模型内部未集成 NMS |

**已知限制**　交通锥样本不能验证落石识别。道路目标模型在电脑端的 ONNX 测试中仅检出 422/1549 个行人标注框，3 个动物标注框均漏检。联调时保留旧版对照，并增加空场景和遮挡测试。

[电脑端预处理与解码参考](../../../training/exterior/code/tools/onnx_common.py) · [安卓接口交付说明](../../../training/exterior/06_文档/给成员1_接口与模型交付.md) · [训练与评估报告](../../../training/exterior/04_训练与试训/真实数据训练与评估报告.md)
