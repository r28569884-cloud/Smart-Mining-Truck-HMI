# 三组对接草案 v2.0

给安卓端和大屏开发者。下载仓库 ZIP 并解压后，用浏览器打开 [首交四例](../../examples/member2/cases.html)，再取 [JSON](../../examples/member2/initial.json)。大屏关灯、拒绝和故障恢复见[补充记录](../../examples/member2/extra.json)。这些记录来自两个本机 HTTP 客户端。组内[三组联调样例](../../backend/MineTruck-Backend/examples/team_fixture.json)保留了最初的虚构时间线，可另行离线回放。

> 联调样例中的 lightCases 含判定用字段。真实 POST 只发送请求体，请参考[安卓开灯样例](../../examples/03-light-on.json)的 request 对象。

## 地址和时间

- 演示电脑本机基址为 http://127.0.0.1:5080 ，联调台路径为 /team。手机和其他电脑使用演示电脑私网 IPv4 及端口。实际主机、端口、网络和服务维护人待第三组确认。本版在共用 Flask 进程中提供接口。对接时保留一个后台。
- 请求正文用 JSON，最多 8 KiB。仅本机模拟可免令牌。局域网和应用侧均用 Authorization 请求头，值为 Bearer 加一个空格及临时后台令牌。请勿向安卓或大屏发放云端密钥。跨设备测试限定在可信内网。
- 服务端返回带 +08:00 的 ISO 8601 时间。提交 capturedAt 可带 Z。示例参数为轮询 3 秒，车况有效 60 秒，检查窗口 45 秒。收到同步应答后，本机模拟最多等待新回报 2.5 秒，云端为 6 秒。HTTPS 调用本身另计，客户端命令读取超时建议 65 秒。最终参数待联调确认。
- 业务字段使用驼峰命名，物模型命令保留 service_id、command_name 和 Light 的原拼写。旧接口 /api/v1 用 DEMO-DEVICE-01 及下划线字段。新版以 /api/hmi 与 /api/mine 为准。命令请求编号在整个服务内唯一，新请求换号，同一请求重试保留原号和客户端。
- 演示映射为 DEMO-DEVICE-01 对应 TRUCK-01。设备全 ID 仅放服务端私有配置，客户端只拿一致的 deviceId 别名。正式映射等组长和第一组确定。deviceId 与 vehicleId 不可互换。服务端不接受客户端指定其他云设备。

## 同车核验

GET /api/hmi/latest 返回 deviceId、vehicleId、source、online、sampleTime、stale、cached、properties、units 和最后一条灯控。两端对照同一条 sampleTime。在线有效时显示当前读数，离线、上游失败、时钟异常或过期时只能标旧展示。无有效历史时 sampleTime 和 properties 为 null。上游查询错误也要解析 503 正文，online 为 null，不能据此判断车辆已离线。绝不以 0 补空。

|属性|单位或值|用途|
|---|---|---|
|Temp|℃|温度|
|Humi|%RH|相对湿度|
|Lumi|Nits|亮度，实板单位待核|
|carSpd|km/h|车速|
|btrNum|%|剩余电量|
|egnSt|ON、OFF|引擎上报状态，只读|
|lampSt|ON、OFF|车灯回读，不读取 LampST 代替|

[完整模型字段](fields.md)包含 18 项。串口示例的 17 项没有 LampST，六项整数含 elecST，示例的 Temp 和 Humi 按四舍五入转换。上述七项用 egnSt，不含 elecST。车况来源 test_fixture 为本机模拟，cloud_simulator 为受控模拟车连云，iotda 表示从应用侧查询，实际硬件来源仍须另核。

## 灯控与错误码

POST /api/hmi/command 只允许 SmartCockpit 的 Light 指令，参数同名。安卓角色发 ON，大屏角色以新的 requestId 发 OFF。请求中的 deviceId 为可选校验字段，禁止发送整条公共样例中的 expected、cloudAccepted、lastReport 等预期响应字段。

~~~json
{"requestId":"HMI-101","client":"android","deviceId":"DEMO-DEVICE-01","vehicleId":"TRUCK-01","command":{"service_id":"SmartCockpit","command_name":"Light","paras":{"Light":"ON"}}}
~~~

GET /api/hmi/commands 获取最近的新版命令，按 requestId 对照。requestedAt 为后台登记时间，sentAt 为发令前记录时间。acceptedObservedAt 和 deviceAckObservedAt 是后台收到同步响应的时间，两者可能相同，不能推断实体亮灯时刻。test_fixture 的 cloudAccepted 和应答码只模拟该环节。boardExecutedAt 无独立板端证据时留 null，现场另记板端执行和实体灯。

只有设备应答成功且同车 lampSt 与目标一致，确认的采样还必须同时晚于 sentAt 和 previousSampleTime。时间相等也不能确认。无新上报就等待至时限。回读未确认时不能只看 observedLamp，需看 status 和 confirmedSampleTime。设备若只提供秒级时间，同秒样本可能无法证明先后，应等下一次有效上报。历史 v1.3 的云端记录不能代替本轮验证。

|HTTP|典型结果|客户端处置|
|---|---|---|
|200、201|confirmed、accepted、replayed|区分原回执和新记录。重复帧复用原回执。|
|400、415|wrong_vehicle、invalid_request、json_required|检查车号、命名、字段类型和 Content-Type。|
|401、403|unauthorized、origin_denied|核对后台令牌及网页来源。|
|409|busy、stale、offline、old_check、frame_conflict、blocked_channel|刷新车况、轮次或任务版本，拒绝覆盖新状态。|
|502|device_rejected、cloud_rejected|设备拒绝与云端拒绝分别显示，勿点亮图标。|
|503|cloud_error、上游不可用|最后值标过期，场景仍可独立查询。|
|504|readback_timeout、cloud_timeout|新回报缺失或云端超时。先查记录再决定是否重试。|

## 局域网状态与回执

GET /api/mine/state 返回仿真任务 task、活动风险 activeRisks、变更 events、cursor 和 simulationOnly。轮询可传 ?after=上次cursor。保留本进程最近 200 条变更，historyGap 为真时重新取当前快照。重启后新建批次，游标归零。场景不连接设备网关。

|POST 路径|发起方和正文|
|---|---|
|/api/mine/tasks|大屏提交 vehicleId。可选 runId、taskId、loadZone、unloadZone。演示仅单车单趟，返回当前任务。|
|/api/mine/tasks/{taskId}/progress|大屏提交三项关联 ID、当前 revision 和 stage。装载结束传待确认及 channel，可为未知、占用或清空。运输后依次传卸料、完成。|
|/api/mine/tasks/{taskId}/checks|提交三项 ID、revision 和 source 申请新检查。切换来源必须换轮。|
|/api/mine/vision-events|提交三项 ID、checkId、sampleSeq、capturedAt、source、result。|
|/api/mine/hazard-events|提交三项 ID、eventId、capturedAt、source、type、status、estimatedDistanceM 和 riskLevel。可选 sampleSeq、pixelBox、checkId。|
|/api/mine/tasks/{taskId}/departure|车机提交三项 ID、revision 和 driverConfirmed=true。在待确认且通道清空时进入仿真运输。|

三项 ID 为 runId、taskId、vehicleId。每次先取当前 task 的关联 ID 和 revision。成功回执含 accepted、seq、replayed、task。版本过旧时返回 409。创建下一个任务须完成上一任务并解除活动预警。装载结束时服务端开启检查，使用服务器时钟判定窗口，重发同帧同内容只记录一次。同帧不同内容、旧轮次、错误来源、低序号或旧采集时间拒收。camera 为实拍，synthetic_view 为合成前视，test_fixture 为测试注入。实拍与合成事件采集时间须在过去 60 秒至未来 5 秒内，测试回放保留原始日期。结果为 WORN、SUSPECTED_NO_HELMET 或 UNKNOWN，只更新佩戴提示。

风险示例覆盖行人横穿、落石占道、前车停驻、疲劳驾驶和交班遗留背包，也接受原六类预警。相同 eventId 依时间递增写入 active 和 cleared。活动风险用 warning 或 danger，解除用 none。距离不可靠、车内及解除事件写 null，其余以米计。识别接口只收结果元数据。JPEG 传输、实际调度、寻路及改道由三组另定负责人。

## 安卓 Java 参考调用

在应用已有的后台线程或线程池中调用。base 传后台电脑地址，path 传上述路径，token 为本组临时后台令牌，查询时 body 传 null。代码返回 HTTP 状态和 JSON，示例未在安卓真机编译。移动端网络权限及测试环境的网络策略由成员 1 核对。

~~~java
static String call(String base, String path, String token, String body)
        throws java.io.IOException {
    java.net.HttpURLConnection c = (java.net.HttpURLConnection)
        new java.net.URL(base + path).openConnection();
    try {
        c.setConnectTimeout(5000);
        c.setReadTimeout(65000);
        c.setInstanceFollowRedirects(false);
        if (token != null && !token.isEmpty())
            c.setRequestProperty("Authorization", "Bearer " + token);
        if (body != null) {
            c.setRequestMethod("POST");
            c.setDoOutput(true);
            c.setRequestProperty("Content-Type", "application/json");
            try (java.io.OutputStream out = c.getOutputStream()) {
                out.write(body.getBytes("UTF-8"));
            }
        }
        int code = c.getResponseCode();
        java.io.InputStream in = code >= 400 ? c.getErrorStream() : c.getInputStream();
        if (in == null) return Integer.toString(code);
        try (java.io.BufferedReader r = new java.io.BufferedReader(
                new java.io.InputStreamReader(in, "UTF-8"))) {
            StringBuilder s = new StringBuilder(code + " ");
            String line;
            while ((line = r.readLine()) != null) s.append(line);
            return s.toString();
        }
    } finally { c.disconnect(); }
}
// call(base, "/api/hmi/latest", token, null)
// call(base, "/api/hmi/command", token, jsonBody)
// call(base, "/api/mine/vision-events", token, eventJson)
~~~

## 大屏 JavaScript 查询示例

~~~javascript
async function readTruck(base, token) {
  const headers = token ? {Authorization: 'Bearer ' + token} : {};
  const r = await fetch(base + '/api/hmi/latest', {headers, cache: 'no-store'});
  const data = await r.json();
  if (!r.ok && r.status !== 503) throw new Error(data.message || '查询失败');
  return {sample: data, showAsCurrent: r.ok && data.online && !data.stale};
}
~~~

网络请求失败时保留上一次时间并标为过期，场景状态轮询应与云端状态查询独立进行。
