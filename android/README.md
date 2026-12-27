# 成员 1 · Android 车机（HMI v3.2-final 公开脱敏重建）

露天矿山运石车 · 第二组任务二。工程位于本目录 `android/`，保留 Gradle Wrapper、依赖配置和运行所需资源。

- 版本：`3.2-final`（公开重建 **versionCode 8**；删除未引用资源后重新构建）
- 包名：`com.chongqing.carinfo.offline`
- 启动页：`com.chongqing.carinfo.offline/com.chongqing.carinfo.mine.MineTruckActivity`
- 构建：Android Studio JRE 11、AGP 4.0.1、Gradle 6.1.1、Build Tools 30.0.1
- 平台：Android 11+ / minSdk 30 / targetSdk 32 / ARM64 平板
- Release：<https://github.com/r28569884-cloud/Smart-Mining-Truck-HMI/releases/tag/v3.2-final>

## 下载与校验

Release 资产：

| 文件 | 用途 | 大小 | SHA-256 |
| --- | --- | --- | --- |
| `HMI-v3.2-final-public-debug-arm64.apk` | ARM64 平板/真机 | 184,522,388 | `FCA78FCC9DEF5C282C45FDA3570E784F8A9BE73AFF22D5FEDA11F148F01DD9CA` |
| `HMI-v3.2-final-public-debug-x86_64.apk` | x86_64 模拟器自测（可选） | 172,813,587 | `1E31507732C4AA715E155BFF8472136028754DFADDCB40E9E2A699F86FE85E32` |

- APK 为 Android Debug 签名；用于课程组内平板/模拟器验证，不是应用商店发布签名。
- 公开重建删除了 `team.jpg`（含 GPS EXIF，未被调用）和 `op.mp4`（约 57 MiB，未被 Java/XML 引用）后重新打包。详见下方“隐私与脱敏”。
- 构建后已解压检查两版 APK：均不含 `team.jpg`、不含 `op.mp4`；APK 版本为 versionCode 8 / versionName 3.2-final。

## v3.2 功能

主界面右下角 **车辆控制** 弹窗：

| 控制 | 命令 | 参数 / 范围 | 回读 |
| --- | --- | --- | --- |
| 引擎开关 | `enGin` | `engin: ON/OFF` | `egnSt` |
| 空调开关 | `ACon` | `AC: ON/OFF` | `condiStr` |
| 温度 | `Temp` | `degree: 16–30`（℃） | `tempDegree` |
| 风量 | `Fen` | `degree: 0–8`（档） | `fenDegree` |

- 命令经成员 2 `/api/hmi/command` 发送，等待晚于请求的新样本回读；失败/超时/拒绝不改写最后有效状态。
- 主卡显示“空调 ON/OFF · 设定 xx℃ · 风量 x档”。
- 云端车况模式只读；模拟数据与本机模拟后台（`source=test_fixture`）可控制。
- 3.1 的成员 2 灯控/云端只读、成员 3 车外预警、成员 4 车内识别全部保留。

> 成员 2 的 `backend/MineTruck-Backend` 已集成 3.2 的 10 项车况字段和引擎/空调/温度/风量命令；
> 组内 12 月 27 日“平板 → 本机模拟后台”的开关灯、引擎、空调、26℃、风量 3 档回读记录见
> [成员 2 联调记录](../docs/member2/bench-20261227.md)。真实云端入口只读，本轮不宣称真云下发。

## 数据源与连接

打开右上角设置或来源胶囊：

| 模式 | 接口 | 校验 | 控制 |
| --- | --- | --- | --- |
| 模拟数据 | 本机 HMI 模拟 | — | 灯/引擎/空调本地模拟 |
| 联调后台 | `/api/hmi/latest`、`/api/mine/state` | `source=test_fixture`；车号/设备别名 | 灯、引擎、空调、温度、风量 |
| 云端车况 | `/api/hmi/latest`，不调用 `/api/hmi/command` | `source=iotda`/`cloud_simulator`；车号/设备别名 | 只读 |

- 默认地址：`http://127.0.0.1:5080`（回环占位）；平板联调时填写电脑热点 IPv4 的 `:5080`，不要填写公网。
- 临时令牌只在手机本机 `SharedPreferences`；源码/APK/截图/公开日志无令牌。
- 默认别名：车辆 `TRUCK-01`、设备 `DEMO-DEVICE-01`；请按配对页替换，勿把真实设备身份截图上传。
- 后台部署和配对：见 [成员 2 平板 12 月 27 日记录](../docs/member2/bench-20261227.md)、[后台工程](../backend/MineTruck-Backend/)。

### 车况字段逐项（3.2 的 10 项）

| 字段 | 界面位置 | 说明 |
| --- | --- | --- |
| `Temp` | 环境与能源·温度 | 环境温度（℃），不是设定温度 |
| `Humi` | 环境与能源·湿度 | 相对湿度（%RH） |
| `Lumi` | 环境与能源·亮度 | Nits |
| `carSpd` | 车辆状态·车速 | km/h |
| `btrNum` | 环境与能源·电池 | % |
| `egnSt` | 车辆状态·引擎 / 控制回读 | ON/OFF |
| `lampSt` | 车灯控制·灯态 | ON/OFF，灯控回读字段 |
| `condiStr` | 空调摘要 / 控制回读 | 空调 AC，ON/OFF |
| `tempDegree` | 空调摘要 / 控制回读 | 设定温度（℃） |
| `fenDegree` | 空调摘要 / 控制回读 | 风量档位 |

- 成员 2 的 12/27 记录：真实云端只读读到 10 项；平板 → 本机模拟后台的开关灯、引擎、空调、温度 26℃、风量 3 档均有回读。
- 成员 1 的 3.2 本机模拟后台自测读取全部 10 项并下发上述四类控制；真实 IoTDA 上这些都是只读或未测，不能写成真机通过。

## 车灯/引擎/空调回读

- 车灯：请求 → 等待 → 新 `lampSt` 晚于请求且匹配 → 确认；云端模式不发命令。
- 引擎/空调：新回读匹配 `egnSt`/`condiStr`/`tempDegree`/`fenDegree` 才确认；同号重试与状态锁在代码中保留。
- 真实云端只读；真实云下发、真云离线/超时/拒绝/恢复 **未测**。
- 本机模拟后台可做灯/引擎/空调/温度/风量控制；成员 2 的 `docs/member2/bench-20261227.md` 记录平板控制回读。05 串口实板的通用控制需成员 2 扩展。

## 模型版本与来源

运行资源在 `app/src/main/assets/`，不做压缩。当前车外管线使用成员 3 三个模型；成员 4 模型用于车内。

| 模型 | 角色 | 大小 | SHA-256 |
| --- | --- | --- | --- |
| `helmet11.onnx` | 安全帽三态（当前车外） | 10,539,072 | `22F117769BAEF952605DCE7C02321D4A2AB04F359FF50A41CFAA931A4EB0E954` |
| `road_user11.onnx` | 道路参与者（当前车外） | 10,541,057 | `DE7601325D281ABE6930EE3CC4323E9708A7690B7E5DDBABA722F69B95F3D2A4` |
| `road_hazard11.onnx` | 道路风险（当前车外） | 10,538,098 | `180E78B4079BD130C45F87BE78B34472F69540A566E6B156B5688CE3128F5A45` |
| `fatigue_yolo11_baseline_best.onnx` | 成员 4 车内五类 | 10,541,125 | `704A6E48D6EBED549352D16E1E657A6F73DF9503E14033C4A09E7392F6538ACD` |
| `yolov8n.onnx` | COCO 遗留物/历史路径 | 12,725,040 | `BFF9451E222D2E31CFD6D08334A32AF228B440926A3FB4926308BE14799B608C` |
| `face_landmarker.task` | 人脸关键点 478（MediaPipe） | 3,758,596 | `64184E229B263107BC2B804C6625DB1341FF2BB731874B0BCC2FE6544E0BC9FF` |

- 历史/兼容资产：`adas9.onnx`（12,145,604，`F52BFD6FA7AF8F0F69180E3CF4AEF0959A5C206F7F59A7AACF905B577B914121`）、`helmet3.onnx`（12,140,805，`CCCAFFAA883A6D534A6FCDCEE1A17E4281E91359555F0D07923487AEC107C94D`）仍保留在 `assets/`，当前 `ExteriorPipeline` 不引用；成员 3 文档和历史包如需要可继续用。
- 输入/输出/阈值：成员 4 五类模型输入 320×320，置信度 0.35，NMS IoU 0.45；`Open Eye`/`Closed Eye`/`Cigarette`/`Phone`/`Seatbelt`。成员 3 规则见 [models/exterior/android](../models/exterior/android/README.md) 与源码 `Exterior*`。
- 公开示例：`assets/exterior_samples/` 与 `assets/exterior_samples/replay.csv` 已随仓库公开；真实训练集、原始 `.pt`、原始人像不在本目录。

## HMI 设计资料

- [HMI 设计稿及界面说明](docs/HMI_design_v3.2.md)
- [结构设计图](docs/HMI_wireframe_v3.2.png)
- 脱敏运行截图：
  - [首页（联调后台）](docs/screenshots/01_home.png)
  - [车外安全](docs/screenshots/02_exterior.png)
  - [车内安全](docs/screenshots/03_interior.png)
  - [车辆控制（联调后台）](docs/screenshots/04_vehicle_control.png)
  - 模拟数据模式补充：[首页](docs/screenshots/05_home_mock.png)、[车辆控制](docs/screenshots/06_vehicle_control_mock.png)

结构图与截图只使用 `DEMO-DEVICE-01`/`TRUCK-01`；无真实设备身份、账号、令牌、真实地点或真实人像。

## 构建

环境：JDK 11；Android SDK 32；Build Tools 30.0.1；NDK `21.0.6113669`（缺失时可打包但无法 strip 原生库，成品不受影响）。首次构建需要访问 Google/Maven 依赖；Gradle Wrapper 和依赖配置一并保留。

```powershell
copy local.properties.example local.properties
# 把 sdk.dir 改成本机 Android SDK 路径，不要提交 local.properties

.\gradlew.bat assembleDebug -PmineAbi=arm64-v8a
.\gradlew.bat assembleDebug -PmineAbi=x86_64
```

输出：`app/build/outputs/apk/debug/app-debug.apk`。本工程不包含 APK、`.gradle/`、`build/`、`local.properties` 或签名文件。

安装（平板）：

```powershell
adb install -r HMI-v3.2-final-public-debug-arm64.apk
```

## 公开验证记录

| 环境 | 项目 | 结果 |
| --- | --- | --- |
| Android 11 x86_64 模拟器 | 安装/启动、首页、车辆控制、安全页切换 | 通过（本公开包） |
| 模拟数据 | 引擎/空调 ON/OFF、温度 26/30℃、风量 3 档、灯控状态机 | 通过（成员 1 本机自测与公共包页面复测） |
| 本机模拟后台（Bearer/无令牌） | 3.2 引擎/空调/温度/风量命令与回读 | 通过（成员 1 本机自测；组内 12/27 平板记录另有交叉证据） |
| 成员 3/4 页面 | ADAS/DMS 模型运行、安全页联动 | 通过（模拟器合成画面；公开包页面复测；真机未测） |
| 真实云端 | 只读 10 项车况 | 只读；**真实云下发未测** |
| 真机平板 | 安装、启动、前后摄像头、真实人像/场景 | **未测** |

- 组内 12 月 27 日平板测试由成员 2/组长记录，含平板 → 本机模拟后台的灯/引擎/空调/温度/风量回读；本成员 1 未把该记录改写成自己的真机结果。
- 未完成项：真机原始录屏、真实 IoTDA/实体车、05 串口实板通用控制、成员 3 要求的 A01–A06/B04–B05 真机表。相关表在 `docs/member2` 与组内交付材料中另行填写。

## 隐私与脱敏

1. **team.jpg**：`app/src/main/res/drawable-nodpi-v24/team.jpg` 含 GPS/相机 EXIF，且未被调用。公开分支不包含该文件，公开 APK 也不含。未把含图历史提交到公开仓库。
2. **op.mp4**：`app/src/main/res/raw/op.mp4` 约 57 MiB，当前 Java/XML 未引用。多媒体页播放的是设备外部存储中的 `hktk1.mp4`/`mv*.mp4`，因此公开源码和 APK 不包含 `op.mp4`。原始文件保留本机，不公开转发；如后续确认课程授权并需要，可另放 Release 并写明路径。
3. **私有地址**：默认后台地址为 `http://127.0.0.1:5080`（回环占位），不包含开发电脑的私有 IPv4。
4. **凭据**：无令牌、密钥、`.jks`/`.keystore`、`local.properties`、构建缓存、旧 APK 或真实设备信息。成员 2 后台的账号/授权文件在仓库外。
5. **截图**：只用模拟/合成画面与演示别名；没有真实人脸、车牌、定位或原始路采。
6. 构建后已解压检查 APK 资源：没有 `team.jpg`，没有 `op.mp4`；无历史旧 APK 引用。

## 已知边界

- 成员 3/4 的真机准确率、真实前摄疲劳/行为、真实 `replay.mp4`、真实 IoTDA/实体车不在本轮公开包结论中；模拟器和合成回放不能当真实结果。
- 成员 2 的 05 串口网关需另行扩展；真实云端入口只读。
- `android/` 只包含成员 1 车机工程；成员 2 后台、成员 3 训练/模型、成员 4 训练/模型按分工目录提交，不在此目录覆盖。
