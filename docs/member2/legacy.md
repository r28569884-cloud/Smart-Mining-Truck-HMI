# 旧版接口参考 · /api/v1

保留此接口用于本机模拟、原有页面和回归检查。三组对接请优先看 [v2.0 接口说明](interface.md)。以下示例使用公开演示别名。旧接口用下划线字段，不要直接套用到新版。

本机基础地址为 `http://127.0.0.1:5080/api/v1`。手机的 127.0.0.1 指向手机自身。跨设备请按[启动指南](../../backend/setup.md)在可信的测试网络中另行启动。写入采用 `Content-Type: application/json`，正文不超过 8 KiB。开启鉴权后，除 health 外都传 `Authorization: Bearer <本组后台令牌>`。

| 方法和路径（拼在基础地址后） | 谁调用 | 用途 |
| --- | --- | --- |
| GET /health | 所有人 | 后台可达性、source、vehicle_id、阶段和预警类型、是否需令牌 |
| GET /status | 车机、大屏 | 设备连接、车况、当前活动预警、最近一条灯控 |
| POST /light | 车机 | 发送单个灯控命令，等待应答和更新后的回读 |
| GET /commands?limit=20 | 车机、大屏 | 查看灯控状态，按提交序号倒排 |
| POST /events | 识别模块或集成后的车机 | 触发、更新或解除某次预警 |
| GET /events?status=active | 车机、大屏 | 每个未解除事件的最新状态 |
| GET /events?after=0&limit=50 | 车机、大屏 | 按序号从小到大取变更，下一次把 after 设为返回的 cursor |
| GET /events?limit=20 | 调试人员 | 按序号倒排的最近变更，每次更新各占一条 |
| POST /mock | 本地演示 | 设置模拟车况与故障，云端模式关闭此接口 |

实时接口使用 `DEMO-DEVICE-01`。旧的 `examples/sample.json` 使用虚构的 `DEMO-MINE-01`，仅供核对样式和预警顺序。联调提交请使用当前车号并生成新的事件时间。

车况建议每 3 至 5 秒刷新。大屏首次加载可用 `/status` 获得活动预警，需保留快速触发后又解除的事件时，用 `/events?after=0` 开始逐页消费。limit 为 1 至 100。不要混用 active 快照和增量游标。客户端按 seq 去重，按 event_id 更新或移除预警。

### 车况请求和应答

```http
GET /api/v1/status HTTP/1.1
Host: 127.0.0.1:5080
```

以下为模拟响应节选。

```json
{
  "source": "mock",
  "vehicle_id": "DEMO-DEVICE-01",
  "state": "fresh",
  "online": true,
  "stage": "重载运输",
  "sample_time": "2026-12-21T18:30:37.867+08:00",
  "properties": {"Temp":23,"Humi":46,"lampSt":"OFF","carSpd":null,"btrNum":null,"Lumi":null,"elecST":null},
  "active_events": [],
  "last_command": null
}
```

- `source=mock` 指本机模拟，`device_shadow` 指模拟车回查自己的云端影子，`iotda` 指后台通过华为云应用侧读取。即使走云端，设备也可能是 Python 模拟器。判断实板需同时比对板端和采集时间。
- `online` 为连接状态，云端不可用时为 null。`sample_time` 为采样时间，`server_time` 为响应生成时间。均以北京时间、带时区 ISO 8601 输出。
- `state=fresh` 时才使用当前 properties。`offline` 为离线，`missing` 为无有效采样，`stale` 为数据超期或时间倒退，`clock_error` 为明显超前，`unavailable` 为后台无法查询云端。非 fresh 时 properties 和 stage 为 null。`last_valid_time` 和 `last_properties` 是本次进程已见的最后有效快照，首次未读到有效值时两者均为空。界面明确标旧，不能把缺失值画成零。
- 温度 `Temp` 为 ℃，湿度 `Humi` 为 %RH，车速 `carSpd` 为 km/h，电量 `btrNum` 为 %。还保留亮度和百公里耗电。六个整数兼容范围内的十进制整数字符串，超界和缺项置 null。车灯唯一读取 `lampSt`，不能用 `LampST` 替换。
- 默认 60 秒过期，`app.py` 可用 `--ttl 120` 调整。云端常规查询在 `app.py` 缓存 10 秒，在 `cloud_demo.py` 缓存 5 秒。灯控前后强制重查。作业阶段不属于原始 SmartCockpit 物模型，云端暂为空，待任务一与任务三确认来源。

### 灯控

```json
{"vehicle_id":"DEMO-DEVICE-01","request_id":"HMI-001","Light":"ON"}
```

发到 `POST /light`。只接受大写 ON、OFF。每次操作使用新 request_id，重试同一操作沿用旧编号，避免重复下发。若省略，服务器会生成。以下为成功响应节选。

```json
{"source":"mock","vehicle_id":"DEMO-DEVICE-01","request_id":"HMI-001","Light":"ON","status":"confirmed","observed_lamp":"ON","http_status":200,"replayed":false}
```

客户端先显示等待。只有设备应答成功、采样时间比下发前更新且 `lampSt` 等于目标值时才返回 confirmed。`pending` 为等待中，`rejected` 为未下发，`unconfirmed` 为结果未确认。回读过期、时间相同或仅有旧值时不判成功。replayed 为 true 说明返回历史结果，请同时读取最新状态。建议客户端命令请求超时设为 65 秒，避免阻塞 UI 主线程。超时后先核对命令记录和新车况。

### 预警

```json
{"vehicle_id":"DEMO-DEVICE-01","event_id":"PED-01","event_time":"2026-12-21T18:30:42.101+08:00","type":"行人接近","status":"active","estimated_distance_m":5.2}
```

发到 `POST /events`。以上时间为样例，联调时使用当前采集时间。每次新风险生成不同编号。距离更新沿用编号和类型，使用更新的时间和 active。解除时发送如下内容。

```json
{"vehicle_id":"DEMO-DEVICE-01","event_id":"PED-01","event_time":"2026-12-21T18:30:42.189+08:00","type":"行人接近","status":"cleared","estimated_distance_m":null}
```

| 分类 | type 约定 | estimated_distance_m |
| --- | --- | --- |
| 车外 | 行人接近、摩托车接近、自行车接近、野兽接近 | 触发时可传非负米数，未知或解除填 null |
| 车内 | 疲劳驾驶、遗忘物品 | 省略或填 null，不上传人脸、照片或视频 |

event_id 和 request_id 均使用 1 至 64 位英文字母、数字、下划线或连字符。时间精度为毫秒，含 Z 或时区偏移。相同事件同毫秒同内容的重传返回 200 和 replayed=true，新记录返回 201。旧消息不能覆盖较新状态。已解除的编号不可重新触发。`examples/sample.json` 保留组内原文件，其中 `DEMO-MINE-01` 为讨论用车号，接入本服务时改成 `DEMO-DEVICE-01`。样例中的温度及距离不代表实测或风险阈值。预警独立存入本机 SQLite，不改动云端物模型。

### 模拟故障与错误码

仅模拟模式可向 `POST /mock` 发送 `{"vehicle_id":"DEMO-DEVICE-01","online":true,"stage":"重载运输","Temp":23,"Humi":46,"fault":"normal"}`。除车号外其余字段可按需选传。阶段可选采场装载、重载运输、破碎站卸料、空载返回。fault 可选 normal、timeout、reject、stale。

| HTTP | 示例 | 客户端处理 |
| --- | --- | --- |
| 400、413、415 | wrong_vehicle、invalid_time、json_required | 检查车号、时间、类型、正文长度和请求头 |
| 401、403 | unauthorized、origin_denied | 核对本组后台令牌及大屏来源 |
| 404 | mock_disabled | 云端模式禁止模拟配置 |
| 409 | offline、stale、busy、simulator_unverified、event_conflict、out_of_order | 刷新状态、等待下一份核对通过的样本、检查编号与顺序，不重复触发 |
| 502、503 | cloud_auth、cloud_error、device_rejected | 标记异常，检查应用侧权限及接口返回 |
| 504 | cloud_timeout、readback_timeout | 结果未知，查询回读，不能直接显示执行成功 |
