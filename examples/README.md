# 接口样例 · v2.0 模拟数据

[成员 2 补充案例](member2/)含首交四例、异常恢复和可在浏览器离线打开的对照页。

下列九个 JSON 来自本机模拟测试，使用演示设备和车号。它们可单独作为前端测试数据。时间已固定，事件依赖对应的任务阶段，不能按文件编号直接在空服务上连续执行。

每个文件包含 `method`、`path`、`request`、`http`、`response`。只调页面时取 `response`。对接后台时 POST 只发送 `request` 的内容，GET 不带请求体。

| 示例 | 可以检查什么 |
| --- | --- |
| [01 在线车况](01-online.json) | 七项属性在 `properties` 下，读取车号、采样时间和单位 |
| [02 离线缓存](02-offline-cache.json) | HTTP 200 仍可能是旧值。结合 `online`、`stale`、`cached` 标示数据状态 |
| [03 安卓开灯](03-light-on.json) | 目标为 ON，收到更新且一致的上报，结果为 `confirmed` |
| [04 已受理但超时](04-light-timeout.json) | 旧灯态与目标相同也可能超时。检查 `readback_timeout` 和采样时间 |
| [05 模拟关灯](05-light-off.json) | 使用第二个客户端标识 `dashboard` 发出 OFF，核对回读与状态刷新 |
| [06 安全帽识别](06-helmet.json) | 按当前任务和检查编号关联识别结果 |
| [07 行人横穿](07-hazard-active.json) | 触发预警，显示距离与风险等级 |
| [08 行人离开](08-hazard-cleared.json) | 同一事件解除，清除当前预警 |
| [09 单车任务时间线](09-mine-state.json) | 读取任务阶段、风险列表、历史事件和增量游标 |

[后台接口](../docs/member2/interface.md) · [设备核验](../docs/vehicle.md) · [返回首页](../README.md)
