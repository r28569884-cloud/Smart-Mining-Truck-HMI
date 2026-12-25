# 成员 3 车外事件请求样例（给后台 / 安卓对照用）

本目录是把车外识别与测距结果接入后台 `vision-events` / `hazard-events` 的**请求样例**。全部字段使用 `test_fixture` 测试注入，时间与编号为演示值，**不是真机、实车或云端实测结果**，不能直接当验收证据。

| 文件 | 对应接口 | 说明 |
| --- | --- | --- |
| `helmet_worn.json` | `POST /api/mine/vision-events` | 安全帽检查 `WORN`：同一 checkId 连续 3 个独立 sampleSeq 一致 |
| `helmet_suspected_no_helmet.json` | 同上 | `SUSPECTED_NO_HELMET`：裸头未被覆盖；疑似手持帽也归此类并提示人工复核 |
| `helmet_unknown.json` | 同上 | `UNKNOWN`：贴边/遮挡/多人/只见人员框/只见头盔/证据冲突 |
| `hazard_pedestrian.json` | `POST /api/mine/hazard-events` | 行人横穿：`PED-01` 08:02:00 触发（估算 5.2 m）→ 08:02:05 解除（距离 null） |
| `hazard_rockfall.json` | 同上 | 落石占道：`ROCK-01` 触发/解除均不带距离（null） |
| `hazard_vehicle_stopped.json` | 同上 | 前车停驻：`STOP-01` 触发（估算 9.6 m）→ 5 s 后解除（距离 null） |

## 字段约定（与 `02_三组联调/三组联调样例.json` 及仓库 `examples/06~08` 对齐）

- 视觉事件：`runId, taskId, vehicleId, checkId, sampleSeq, source, result, capturedAt`
  - `source`：`camera`（实拍）/ `synthetic_view`（合成前视）/ `test_fixture`（测试注入）；同一 `checkId` 禁止切换来源，切换须另开 `checkId`。
  - `result`：仅 `WORN` / `SUSPECTED_NO_HELMET` / `UNKNOWN`；非法值拒收。
  - 去重与迟到：`checkId+sampleSeq` 重复只记一次；旧轮次在当前生效轮次后到达一律丢弃；不足 3 个独立帧不出稳定结论。
- 风险事件：`runId, taskId, vehicleId, eventId, capturedAt, source, type, status, estimatedDistanceM, riskLevel`
  - `status`：`active` / `cleared`，同一 `eventId` 成对；解除时 `estimatedDistanceM=null`、`riskLevel="none"`。
  - `estimatedDistanceM`：单位米；车内事件（疲劳/遗留）、低置信无框、解除帧一律 `null`，**不得填 0**；5.2 / 9.6 是虚拟估值，不是阈值。
  - `riskLevel`：样例用 `warning` / 清除时 `none`；若后台定为数字等级或 low/warning/critical，以成员 2 定稿为准。
- 更完整的字段说明、未实测项与待确认问题见 `../06_文档/给成员2_事件字段交付.md`。
