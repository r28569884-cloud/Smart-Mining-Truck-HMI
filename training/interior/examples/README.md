# 车内事件示例

[`interior_events.json`](interior_events.json) 是疲劳驾驶和交班遗留背包各一对合成触发、解除样例。该文件的数组用于展示，每次请求只提交其中一个对象。使用 [IN-10 本机联调工具](../../../backend/local-alerts/interior/) 时，从 `GET /api/mine/state` 取得当前测试任务的 `runId`、`taskId` 和 `vehicleId` 替换占位符，然后向 `POST /api/mine/hazard-events` 提交。

同一告警沿用 `eventId`、`type`、`source`，时间戳严格递增。触发为 `active`，级别用 `warning` 或 `danger`；解除为 `cleared` / `none`。车内事件的距离字段为 JSON `null`。真实采集用带时区的采集时间；本页数据仅用于 `test_fixture`。
