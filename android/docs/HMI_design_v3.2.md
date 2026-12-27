# 成员 1 · HMI 设计稿与界面说明（v3.2-final）

本文件对应公开仓库 `android/` 的 Android 车机工程。界面以横屏平板 2340×1080 为基准，左侧导航、顶部状态、三张主卡和底部告警/控制条；右下角“车辆控制”打开引擎/空调弹窗。

- 结构设计稿：[HMI_wireframe_v3.2.png](HMI_wireframe_v3.2.png)
- 脱敏运行截图：[docs/screenshots/](screenshots/)
- 接口与字段：[成员2 字段与命令](../../docs/member2/fields.md)、[平板 12 月 27 日联调记录](../../docs/member2/bench-20261227.md)

> 结构图是设计示意，不是运行截图；车号 `TRUCK-01`、设备 `DEMO-DEVICE-01`、来源 `模拟数据` / `测试桩（模拟）` 都是演示/占位值，截图不包含真实设备身份、账号、地点或令牌。

## 1. 设计目标

1. **一眼读取**：车号、在线状态、作业阶段、车速、引擎/空调摘要、告警数和数据来源固定位置。
2. **控制可追溯**：车灯和引擎/空调命令都要等待“晚于请求的新回读”再确认；失败、超时、拒绝不覆盖最后一次有效值。
3. **离线可解释**：在线、陈旧、离线有缓存、离线无缓存、连接中断分别有不同文案和颜色。
4. **模式边界清晰**：
   - `云端车况`：只读车况，不发送控制命令；
   - `联调后台`：成员 2 的 test_fixture 后台，可控制车灯/引擎/空调；
   - `模拟数据`：本机离线演示，可用于无后台演示。
5. **安全默认**：令牌只存手机本机 `SharedPreferences`；默认地址为空模板/回环地址；不把账号、令牌、真实设备编号写入源码、APK、截图或公开日志。

## 2. 布局

| 区域 | 内容 | 说明 |
| --- | --- | --- |
| 左侧导航 | 运营总览 / 安全驾驶 / 运输任务 / 告警中心 / 系统设置 | 当前项青色底和左侧亮条；底部显示版本 |
| 顶部状态 | 车名、车号/设备别名、数据源胶囊、时钟/日期、设置入口 | 来源胶囊会区分模拟、联调、云端/离线 |
| 车辆状态卡 | 车号、设备、阶段、车速、限速、引擎、空调摘要、最高风险 | 阶段可点按（仅模拟模式）循环；风险展示活动告警 |
| 环境与能源卡 | 温度、湿度、亮度、电池 | 四项小卡，旧值/离线通过文字和颜色标注 |
| 车灯控制卡 | 灯态、请求按钮、请求编号、回读时间、错误/超时文案 | 状态机在 `MineTruckActivity` |
| 底部条 | 当前告警数、源状态、车辆控制/告警列表/演示场景 | 云端模式下控制按钮变淡，弹窗只读 |
| 车辆控制弹窗 | 引擎/空调开关、温度/风量、确认状态、只读提示 | 430dp 宽，深色弹窗；命令未确认时其他控件禁用 |
| 安全驾驶页 | 车内安全/车外安全、相机预览、模型运行、风险/测距、合成回放入口 | 成员 3/4 管线合并，页面保留模式与来源标签 |

## 3. 运行截图

### 3.1 首页

![首页](screenshots/01_home.png)

- 来源胶囊为“测试桩（模拟）”，即成员 2 联调后台 `source=test_fixture`；车号/设备为演示别名，不是真实云/实车。
- 引擎/空调摘要行：`空调 ON · 设定 26℃ · 风量 3档`；10 项车况里 `condiStr/tempDegree/fenDegree` 已显示。
- 底部“车辆控制”按钮打开弹窗；`告警列表`/`演示场景`保持原入口。
- 使用本机模拟后台和临时测试任务 `HAUL-PUBLIC-01`，不是公开的实车任务。

### 3.2 车外安全

![车外安全](screenshots/02_exterior.png)

- 车外相机页：`CAM-OUT · ADAS`，显示道路风险/行人测距状态和交通锥框。
- 该截图使用模拟器后摄的合成画面，不是真机实拍；如为真机/实体相机需在真机阶段另测。
- 模型：`road_user11`、`road_hazard11`、`helmet11`；合成回放入口保留。
- 截图中的 `CHECK-02 (camera)` 是成员 2 模拟后台的检查轮次，不是真实云端事件。

### 3.3 车内安全

![车内安全](screenshots/03_interior.png)

- 车内相机页：`CAM-IN · DMS`；疲劳驾驶/驾驶行为开启，检测到“香烟”标签（模拟器合成画面）。
- 模型：`fatigue_yolo11_baseline_best.onnx`（5 类）+ `yolov8n.onnx`（遗留物）+ `face_landmarker.task`。
- 画面无真实人脸，属于模型联调/合成场景；真机前摄和真实人脸准确率未在公开包中宣称。

### 3.4 车辆控制

![车辆控制](screenshots/04_vehicle_control.png)

- 引擎 ON/OFF、空调 ON/OFF、温度 16–30℃、风量 0–8 档。
- 只有新回读匹配才显示“已确认”；云端模式下显示只读提示且按钮禁用。
- 该截图来源为联调后台 `source=test_fixture`（来源胶囊“测试桩（模拟）”），Engine/AC 的命令回读由成员 2 本机模拟后台确认；不是真实云下发。
- 组内平板 → 本机模拟后台的 12 月 27 日记录见
  [12 月 27 日记录](../../docs/member2/bench-20261227.md)。

### 3.5 模拟数据模式（补充）

不依赖后台时的同一界面如下；来源胶囊为“模拟数据”，用于离线演示/本机状态机自测。

![模拟数据首页](screenshots/05_home_mock.png)

![模拟数据车辆控制](screenshots/06_vehicle_control_mock.png)

## 4. 数据与状态

### 4.1 来源模式

| 模式 | 请求 | 来源校验 | 控制 |
| --- | --- | --- | --- |
| 模拟数据 | 本机生成 | 不联网 | 本机模拟，灯/引擎/空调可操作 |
| 联调后台 | `GET /api/hmi/latest`、`GET /api/mine/state`（可选） | `source=test_fixture` | 可发送 `Light`、`enGin`、`ACon`、`Temp`、`Fen` |
| 云端车况 | `GET /api/hmi/latest` | `source=iotda`/`cloud_simulator`；校验车号/设备别名 | **只读**，不下发命令 |

后台最新字段为 10 项：`Temp`、`Humi`、`Lumi`、`carSpd`、`btrNum`、`egnSt`、`lampSt`、`condiStr`、`tempDegree`、`fenDegree`。成员 2 的 `backend/MineTruck-Backend` 已包含引擎/空调/温度/风量命令和 `/api/hmi/controls` 历史；旧七项后台会在 app 中显示空调字段未知，控制弹窗提示需要后台支持。

### 4.2 车灯状态机

```
IDLE ──请求──> WAITING ──新 lampSt==目标──> SUCCESS
                 │  ├─ cloudAccepted=false / 4xx ─> REJECTED
                 │  ├─ 服务端 timeout / 本地验证超时 ─> TIMEOUT
                 │  └─ 网络/401/403/5xx ─> ERROR
                 └─ 用户取消/重试/换源 ─> IDLE（清除等待）
```

- 只有 `lampSt` 的采样时间晚于请求时间，且晚于请求前采样，才确认。
- 同号重试、超时/拒绝/离线恢复均有独立文案；`lastCommand` 只用于显示，不代替当前回读。
- 控制失败不会修改 `lampSt` 最后有效值。

### 4.3 引擎/空调状态机

```
IDLE ──enGin/ACon/Temp/Fen──> WAITING
WAITING ──新回读==目标且晚于 sentAt/前采样──> CONFIRMED → 写回界面
WAITING ──rejected/4xx/cloudAccepted=false──> REJECTED（保留旧值）
WAITING ──timeout/504──> TIMEOUT（保留旧值）
WAITING ──网络/5xx──> ERROR（保留旧值）
```

- `enGin` 回读 `egnSt`；`ACon` 回读 `condiStr`；`Temp` 回读 `tempDegree`；`Fen` 回读 `fenDegree`。
- 温度范围 16–30℃；风量 0–8 档。滑条松开才下发，避免拖动中连续发令。
- 同一时间只允许一条引擎/空调命令；确认后禁用其他控制，超时/拒绝后恢复。
- 后端对 `Temp`/`Fen` 的参数名均为 `degree`，`enGin` 参数名为 `engin`，`ACon` 为 `AC`。
- 当前真云入口是只读；真实云下发未测，不宣称已通过。

### 4.4 离线与错误

- 在线/陈旧/离线/离线有缓存/离线无缓存有不同底部文案。
- 云端入口校验来源、车号、设备别名；不匹配时保留最后有效车况样式的离线状态。
- 401/403/503/超时/网络失败保留最后有效值，不把旧值写成新值。
- 云端只读模式不会请求 `/api/hmi/command`。

## 5. 视觉规范

| 用途 | 颜色 |
| --- | --- |
| 背景/面板 | `#050D14` / `#0C1C27` |
| 文本/次要文本 | `#E9F5F8` / `#7E9CAB` |
| 青色主强调 | `#31D7F2` |
| 琥珀警示 | `#FFBE4D` |
| 绿色正常/确认 | `#42E6A4` |
| 危险/异常 | `#FF6666` |

- 深色工业仪表风格；青色表示当前/可操作，琥珀表示等待/风险，绿色表示正常/已确认。
- 数字和单位分字号；卡片标题小字号+英文副标题；来源/版本固定在角落。
- 背景使用深色渐变/网格和青绿/青色柔光，避免真实场景照片作背景。

## 6. 模块与模型

- 成员 1：HMI、模拟数据、车灯状态机、引擎/空调控制、设置、来源模式、安全页入口。
- 成员 2：`/api/hmi/latest`、`/api/mine/state`、`/api/hmi/command`、Bearer、灯控/空调/引擎/风量回读；联调页面/模拟后台。
- 成员 3：`helmet11.onnx`、`road_user11.onnx`、`road_hazard11.onnx`；`Exterior*` 管线、L2/L3/解除、安全帽三态、合成回放、上报。
- 成员 4：`fatigue_yolo11_baseline_best.onnx`（Open Eye/Closed Eye/Cigarette/Phone/Seatbelt，输入 320×320，置信度 0.35，NMS 0.45）；`yolov8n.onnx` 用于历史/COCO 遗留物品；`face_landmarker.task` 用于人脸关键点。

模型文件与 SHA-256 见 [android/README.md](../README.md) 和
[成员 4 模型说明](../../models/interior/README.md) / [成员 3 车外模型说明](../../models/exterior/README.md)。

## 7. 安全与脱敏

- 公开源码已移除未引用的 `app/src/main/res/drawable-nodpi-v24/team.jpg`：该 JPEG 含 GPS/拍摄设备 EXIF；移除后 APK 不再包含。
- 公开源码已移除未引用的 `app/src/main/res/raw/op.mp4`（约 57 MiB）：当前播放页使用外部存储中的 `hktk1/mv*.mp4`，`op.mp4` 未被 Java/XML 引用；如后续确认授权，可另放 Release 并写明路径，不把原视频塞进公开提交。
- 默认后台地址为 `http://127.0.0.1:5080`（本机回环占位），不再包含开发电脑的私有地址。
- 临时令牌只在本机 `SharedPreferences`；源码、APK、截图、日志不包含令牌。
- 不提交 `local.properties`、签名密钥、`.gradle/`、`build/`、旧 APK、原始训练权重；公开截图只用 `DEMO-DEVICE-01`/`TRUCK-01` 演示值。
- 公开包不包含 `team.jpg`/`op.mp4` 的历史提交；从 `android/` 源码重新构建可复现脱敏 APK。

## 8. 构建与验证

```powershell
copy local.properties.example local.properties
# 填本机 Android SDK 路径；JDK 11
.\gradlew.bat assembleDebug -PmineAbi=arm64-v8a
.\gradlew.bat assembleDebug -PmineAbi=x86_64
```

- AGP 4.0.1 / Gradle 6.1.1 / Build Tools 30.0.1 / compileSdk 32 / minSdk 30 / NDK 21.0.6113669。
- 公开重建使用 versionCode **8**（versionName 仍是 `3.2-final`），因为去除了未引用资源并重新签名。
- 测试环境为 Android 11 x86_64 模拟器；本机模拟后台（成员 2 接口）；组内平板记录链接见上。
- 未做：Android 真机/平板安装启动验收（成员 1 本轮）、真实 IoTDA/实体车、真机原始录屏、05 串口实板。

## 9. 当前公开包的验证结论

| 项目 | 结果 |
| --- | --- |
| 首页/安全页/控制弹窗 | 3.2 公共脱敏包 x86_64 模拟器安装、启动、切换通过 |
| 引擎/空调/温度/风量 | 模拟数据本地确认；组内平板 → 本机模拟后台的 12/27 记录见成员 2 文档 |
| 车灯回归 | 成员 1 本机 3.2 自测与本机模拟后台 Light ON 确认；公开包仅去除未引用资源 |
| 云端只读 | 成员 1 本机 3.2 自测弹窗只读；公开包源码逻辑保持不变 |
| 脱敏 | 公共源码/构建 APK 无 `team.jpg`、无 `op.mp4`、无真实私有 IP、无令牌 |
| 真机/真实云 | **未测**，不宣称通过 |

## 10. 已知限制

1. 真实云端入口为只读；本版没有真实云下发/真车控制验证。要看联调后台可控样例请按成员 2 文档启动模拟后端。
2. 公开包没有真实平板测试记录；本轮通过模拟器和组内既有平板记录交叉核对。
3. 05 实板串口网关的引擎/空调通用控制需成员 2 进一步扩展。
4. 公开包移除了未引用的课程视频 `op.mp4`；这不是运行时必需资源，但视频播放页依旧依赖设备外部存储文件。
5. 成员 3/4 的真机准确率、原始人像和原始视频不在公开包中，详见对应成员目录。
