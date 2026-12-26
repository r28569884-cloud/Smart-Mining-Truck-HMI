# 成员 3 · 车外预警本机联调

用成员 2 的[正式后台场景接口](../../MineTruck-Backend/scene.py)检查安全帽状态和道路风险。网页只收检测结果，不运行模型，不接入云端或实训板。安卓识别请按[模型与 Java 接入说明](../../../models/exterior/android/)与成员 1 合并。

## 先跑通网页

1. 保留完整仓库目录，准备 Python 3.12，先退出使用 5080 的其他后台。Windows 下双击 [01_exterior.cmd](../01_exterior.cmd)，脚本会自动自检。手动启动可在当前目录、已装好依赖的 Python 环境里执行以下命令。
2. 浏览器打开 [车外预警页](http://127.0.0.1:5080/m3)。已创建车号 `TRUCK-01` 的待确认任务。点“已佩戴”“疑似未佩戴”“无法判断”核对结果，再依次点“触发 L2”“升级 L3”“解除”，看同一条风险从出现、升级到清空。
3. 点“导出测试记录”保存 JSON。页面保留当前状态及最近 200 个场景事件，每轮安全帽检查有效 600 秒。按 Ctrl+C 结束，重启后需重新获取任务标识。

```shell
python -m pip install -r ../../MineTruck-Backend/requirements.txt
python -I -B -X utf8 run_local.py --check
python -I -B -X utf8 run_local.py --no-browser
```

## 再接安卓真机

在成员 1 的安卓工程中为预警模块单独配置 `http://127.0.0.1:5080`。本机联调仅监听电脑回环地址，保留车况与灯控的原配置。在开发电脑的 Android SDK platform-tools 目录打开 PowerShell，执行下列命令。仅在第一条显示一台已授权测试手机后执行第二条。

```powershell
.\adb.exe devices
.\adb.exe reverse tcp:5080 tcp:5080
```

手机浏览器打开上方网页确认可达。测试结束后运行 `.\adb.exe reverse --remove tcp:5080`。无需开放公网、局域网端口或提供云密钥。

### 获取任务

请求 `GET /api/mine/state`。从 `task` 读取 `runId`、`taskId`、`vehicleId`，替换下方占位符。安全帽测试在页面选新开摄像头或合成画面轮次，重读任务，确认 `checkActive` 为真。每次重开都要更新 `checkId`、清空本地检查状态并重置序号。

所有 POST 正文为 UTF-8 JSON，在安卓后台线程串行发送。实拍用 `camera`，合成画面用 `synthetic_view`，按钮测试用 `test_fixture`。对摄像头和合成画面，`capturedAt` 使用实际采集的带时区 ISO 8601 时间，最多落后电脑 60 秒、超前 5 秒。视频播放进度和 `elapsedRealtime` 仅用来计算本地间隔。

### 安全帽

`POST /api/mine/vision-events`

```json
{
  "runId": "<runId>", "taskId": "<taskId>", "vehicleId": "TRUCK-01",
  "checkId": "<checkId>", "source": "camera", "sampleSeq": 1,
  "capturedAt": "<本帧采集时间>", "result": "WORN"
}
```

原样使用 `ExteriorPipeline.Frame.helmetState` 的 `WORN`、`SUSPECTED_NO_HELMET` 或 `UNKNOWN`。来源须与 `task.inputSource` 一致，采集时间不得早于本轮开始，序号从 1 递增。查 `task.vision.result` 复核。安全帽结果仅供提示，不控制车辆放行。

### 道路风险

`POST /api/mine/hazard-events`

```json
{
  "runId": "<runId>", "taskId": "<taskId>", "vehicleId": "TRUCK-01",
  "eventId": "M3-session7-1", "source": "camera", "capturedAt": "<本帧采集时间>",
  "type": "摩托车接近", "status": "active", "riskLevel": "warning",
  "estimatedDistanceM": null
}
```

使用 `ExteriorPipeline.Frame.changes` 的变化，按上方字段组装。优先验证摩托车或行人。标签 pedestrian、bicycle、motorcycle、animal 分别映射到行人接近、自行车接近、摩托车接近、野兽接近。动物按场景选测。vehicle、roadblock（交通锥）、pothole（坑洞）在当前后台无同义类型，先保留安卓本地提示。

| 安卓事件 | status | riskLevel |
| --- | --- | --- |
| L2 触发 | active | warning |
| L3 触发或升级 | active | danger |
| 解除 | cleared | none |

同一事件保持同一个 `eventId`、类型和来源，`capturedAt` 严格递增。事件编号用 1 至 64 位英文字母、数字、短横线或下划线。解除后再次出现要新编号，视频重播也要避免重用。升级时不要提交 `status=escalated`。只有能与当前事件可靠对应的距离才填米数，未知或解除时显式传 `null`。查 `activeRisks` 确认变化。

### 真机复验和回传

- HTTP 201 表示新记录，200 且 `replayed=true` 表示同一请求已受理。400 查字段，403 查入口和允许的路径，409 查任务、轮次、采集时间和帧序号。同步失败时应保留本地预警并提示失败。
- 自检和网页按钮只能验证接口。仍需在真机验证摄像头识别、安全帽状态、风险触发与解除，以及 APK 实际上报、后台回读。记录清楚使用实拍、合成画面还是测试注入。
- 交给成员 1 修改的源码、文件清单和模型版本。交给组长脱敏截图、导出 JSON 与通过、失败、待测项。仅本地识别时注明“上报待联调”。不转发原始画面、个人信息或密钥。
