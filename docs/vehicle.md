# 第一组 · 实车与华为云

第一组提供可用的 STM32 小车。第二组成员 2 负责 IoTDA 设备和后台，暂用成员 2 的设备。双方私下核对产品模型、固件版本、上报周期与设备身份。样例里的车号和设备别名只用于模拟。

[字段对照表](member2/fields.md) · [后台启动和设备配置](../backend/setup.md) · [现场填写表](member2/checklist.csv)

## 先核对字段

| 方向 | 对接内容 | 参考 |
| --- | --- | --- |
| 板端上报 | 服务 `SmartCockpit`，先核对 `Temp`、`Humi`、`Lumi`、`carSpd`、`btrNum`、`egnSt`、`lampSt` | [经后台整理的车况](../examples/01-online.json) |
| 灯控下发 | 服务 `SmartCockpit`，命令名 `Light`，参数 `Light` 取 `ON` 或 `OFF` | [安卓开灯](../examples/03-light-on.json) · [大屏关灯](../examples/05-light-off.json) |
| 执行后回报 | 设备更新 `lampSt`，后台核对同台设备的新采样时间和灯态 | [超时对照](../examples/04-light-timeout.json) |

JSON 示例描述的是客户端与后台的 HTTP 往来。板端只需按产品模型核对命令和属性，不能将完整 HTTP 样例当作设备报文。

## 首轮怎么验

1. 成员 2 停止占用同一设备身份的模拟端，再与第一组核对实车模式。保留原有可用配置，凭据只在现场配置。
2. 先观察两次真实上报，看采样时间是否推进。安卓和大屏读到相同车辆的状态后，再开始灯控。车辆动力保持断开。
3. 安卓开灯，确认灯亮和新的 `lampSt=ON`。大屏关灯，确认灯灭和新的 `lampSt=OFF`。两次都要看另一端是否同步。
4. 若只收到云端受理回执，或只有屏幕变化，分开记录下发、上报和实灯现象。把脱敏结果填入[联调记录](README.md)。

[返回首页](../README.md) · [查看大屏对接](dashboard.md)
