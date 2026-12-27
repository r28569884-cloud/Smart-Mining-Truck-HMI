# 智慧矿卡 · 第二组（任务二）

本仓库收录第二组的 **Android 车机、华为云与后台接口、车外识别与测距、车内安全预警**。各模块独立提交，接口和测试样例由组内共享。

[第二组技术文档](docs/) · [接口说明](docs/member2/interface.md) · [模拟样例](examples/) · [上传指南](CONTRIBUTING.md) · [下载本组仓库 ZIP](https://github.com/r28569884-cloud/Smart-Mining-Truck-HMI/archive/refs/heads/main.zip)

## 下载后从哪里开始

请先解压完整仓库，保留 `backend` 下各目录的相对位置。

| 目标 | 入口 | 验证内容 |
| --- | --- | --- |
| 第一组实板与 v3.2 平板 | [本次接入和实测记录](docs/member2/bench-20261227.md) · [三种报文样例](backend/MineTruck-Backend/examples/tablet32/) | 5080 配对，真实云端只读 10 项车况。模拟控制单独测试 |
| 旧版手机接入实训板 | [后台 2.1 部署步骤](backend/MineTruck-Backend/BENCH.md) · [现场记录](docs/member2/bench-20261226.md) | 手机用 5082。车速展示和双向灯控分两轮运行 |
| 车外预警 | [成员 3 联调页](backend/local-alerts/exterior/) · [安卓交接包 v3.1](models/exterior/android/) | 双击 `backend/local-alerts/01_exterior.cmd`，核对安全帽三态、道路风险升级和解除 |
| 车内预警 | [成员 4 联调页](backend/local-alerts/interior/) · [安卓上报示例](backend/local-alerts/interior/android/) | 双击 `backend/local-alerts/02_interior.cmd`，核对疲劳驾驶和交班遗留背包 |

两个[预警测试页](backend/local-alerts/)使用本机 5080，同一台电脑一次启动一个。它们接收事件，模型推理在安卓端完成。可先用[车外合成回放](models/exterior/android/samples/)核对预警规则。

## 成员分工与交付

| 负责人 | 工作目录 | 仓库现有内容 | 后续补充 |
| --- | --- | --- | --- |
| 成员 1 · 安卓车机 | [Android](android/) | 车机接入说明、车况与灯控联调记录 | 最终版本说明、七项车况逐项核对、模型集成实测 |
| 成员 2 · 华为云与后台 | [后台工程](backend/) | v3.2 平板配对、实板上云和模拟控制，保留 2.1 手机接口 | 第一组实板适配、平板云端下发与异常恢复验证 |
| 成员 3 · 车外识别与测距 | [训练与评估](training/exterior/) · [模型下载与接入](models/exterior/android/) | 三个 YOLO11n 模型、安卓预警适配、合成回放与本机联调工具 | 安卓真机联调、两点测距、动物误判和行人漏检复测 |
| 成员 4 · 车内安全预警 | [训练与评估](training/interior/) · [模型说明](models/interior/) | 车内事件联调工具与安卓上报代码 | 对齐模型版本、核对真机上的正常与异常片段 |

## 本组自测

1. **车况与灯控**　下载后解压，打开 [离线案例](examples/member2/cases.html)，先核对在线、离线缓存、开灯确认和超时。按[后台启动说明](backend/)运行本机模拟，无需云账号或实车。
2. **车外预警**　按[车外识别说明](training/exterior/)复测规则，使用[事件样例](training/exterior/examples/)核对安全帽、行人、落石和前车风险。落石样例仅供接口回放，当前路障模型的训练样本是交通锥。
3. **安卓集成**　用[接口样例](examples/)核对数据刷新、异常显示、风险触发和解除。接入实际模型后，分别保留车内外测试记录。

在各自目录的 README 中写明版本、复现步骤、验证结果和待办。组长汇总[联调记录](docs/)。本地模拟、安卓真机和实车结果分开记录。

**仓库公开可读。** 只上传可公开的本组成果。真实设备信息、账号密钥、签名文件、原始人像及未获授权的素材请留在本地。需要写入权限时，请私下把 GitHub 用户名发给组长。
