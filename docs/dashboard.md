# 第三组 · Vue 数字孪生大屏

[成员 2 的接口说明与调用示例](member2/interface.md) · [双角色模拟后台](../backend/) · [离线对照页](../examples/member2/)

可以先下载[模拟样例](../examples/)，把每个文件的 `response` 作为页面数据。接入服务时向第二组成员 2 获取当前服务地址与授权方式，和安卓端使用同一个后台。

| 页面需求 | 后台接口 | 处理方式 |
| --- | --- | --- |
| 车况卡片 | `GET /api/hmi/latest` | 读取 `vehicleId`、`sampleTime` 和 `properties`，区分[在线](../examples/01-online.json)与[离线缓存](../examples/02-offline-cache.json)。离线也可能返回 HTTP 200 |
| 大屏关灯 | `POST /api/hmi/command` | 看[关灯请求](../examples/05-light-off.json)，仅发送 `request` 内的对象。客户端填 `dashboard`，每次新的操作分配新的 `requestId` |
| 结果核对 | `GET /api/hmi/latest` | 命令返回 `confirmed` 后刷新，核对同车新的 `lampSt`。遇到 [504 超时](../examples/04-light-timeout.json)显示状态待确认，先重查车况 |
| 任务、风险与时间线 | `GET /api/mine/state` | 首次直接读取[任务快照](../examples/09-mine-state.json)。后续通过 `?after=<上次返回的 cursor>` 获取增量，按 `seq` 去重。若 `historyGap` 为真，重新拉取当前快照 |

## 单车仿真预警

安卓端提交[安全帽结果](../examples/06-helmet.json)和[风险事件](../examples/07-hazard-active.json)，大屏通过任务状态读取。可先用行人横穿的两个样例做页面对照。

- 同一个 `eventId` 收到 `active` 时显示预警，收到 [`cleared`](../examples/08-hazard-cleared.json) 时移除当前预警并保留历史。
- 用 `runId`、`taskId` 和 `vehicleId` 区分任务。最终快照里的已解除事件只在历史中出现。
- 这批样例只覆盖单车仿真和事件数据。驾驶位视频流、三维取帧、路线规划与多车调度需另行约定。

[返回首页](../README.md) · [填写联调记录](README.md)
