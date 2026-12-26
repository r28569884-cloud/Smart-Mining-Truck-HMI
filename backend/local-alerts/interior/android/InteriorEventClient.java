package com.chongqing.carinfo.dms;

import org.json.JSONException;
import org.json.JSONObject;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.Proxy;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.time.Instant;
import java.util.UUID;

/** 单次车内告警。仅在本机调试版的串行工作线程调用，不在 UI 或推理线程联网。 */
public final class InteriorEventClient {
    private static final String BASE = "http://127.0.0.1:5080/api/mine/";
    private final String type, source;
    public final String eventId;
    private String runId, taskId, acceptedLevel;
    private long lastTime;
    private JSONObject pending;

    public InteriorEventClient(String type, String source) {
        String prefix;
        if ("疲劳驾驶".equals(type)) prefix = "FAT-";
        else if ("交班遗留背包".equals(type)) prefix = "BAG-";
        else if ("遗忘物品".equals(type)) prefix = "ITEM-";
        else throw new IllegalArgumentException("未知车内事件类型");
        if (!"camera".equals(source) && !"synthetic_view".equals(source) && !"test_fixture".equals(source))
            throw new IllegalArgumentException("未知事件来源");
        this.type = type;
        this.source = source;
        eventId = prefix + UUID.randomUUID();
    }

    /** 返回后台确认的事件序号。仅在触发、升级或解除时调用。 */
    public synchronized long update(String level, long epochMillis) throws IOException, JSONException {
        if (pending != null) throw new IllegalStateException("先核对上次请求结果");
        boolean first = acceptedLevel == null;
        boolean warn = "warning".equals(level), danger = "danger".equals(level);
        boolean clear = "none".equals(level);
        if (!(first && (warn || danger) || "warning".equals(acceptedLevel) && danger
                || clear && !first && !"none".equals(acceptedLevel)))
            throw new IllegalStateException("无效的告警状态变化");
        if (epochMillis <= lastTime) throw new IllegalArgumentException("时间须严格递增");
        if (first) {
            JSONObject state = call("state", null);
            JSONObject task = state.getJSONObject("task");
            if (!state.optBoolean("simulationOnly") || !"TRUCK-01".equals(task.optString("vehicleId")))
                throw new IOException("请确认连接的是 TRUCK-01 本机联调包");
            runId = task.getString("runId");
            taskId = task.getString("taskId");
        }
        pending = new JSONObject().put("runId", runId).put("taskId", taskId)
                .put("vehicleId", "TRUCK-01").put("eventId", eventId)
                .put("source", source).put("type", type).put("status", clear ? "cleared" : "active")
                .put("riskLevel", level).put("estimatedDistanceM", JSONObject.NULL)
                .put("capturedAt", Instant.ofEpochMilli(epochMillis).toString());
        lastTime = epochMillis;
        return retryPending();
    }

    public synchronized boolean hasPending() { return pending != null; }

    /** 仅在核实属于同一任务、同一次请求且结果不明后使用。保留原时间和原编号。 */
    public synchronized long retryPending() throws IOException, JSONException {
        if (pending == null) throw new IllegalStateException("没有待核实的请求");
        JSONObject reply = call("hazard-events", pending);
        JSONObject task = reply.getJSONObject("task");
        long seq = reply.getLong("seq");
        if (!reply.optBoolean("accepted") || !reply.optBoolean("simulationOnly") || seq <= 0
                || !runId.equals(task.optString("runId")) || !taskId.equals(task.optString("taskId"))
                || !"TRUCK-01".equals(task.optString("vehicleId")))
            throw new IOException("未确认当前任务的事件");
        acceptedLevel = pending.getString("riskLevel");
        pending = null;
        return seq;
    }

    private static JSONObject call(String route, JSONObject body) throws IOException, JSONException {
        HttpURLConnection c = (HttpURLConnection) new URL(BASE + route).openConnection(Proxy.NO_PROXY);
        try {
            c.setConnectTimeout(2000);
            c.setReadTimeout(3000);
            c.setInstanceFollowRedirects(false);
            c.setUseCaches(false);
            if (body != null) {
                byte[] data = body.toString().getBytes(StandardCharsets.UTF_8);
                c.setRequestMethod("POST");
                c.setRequestProperty("Content-Type", "application/json; charset=utf-8");
                c.setDoOutput(true);
                c.setFixedLengthStreamingMode(data.length);
                try (OutputStream out = c.getOutputStream()) { out.write(data); }
            }
            int code = c.getResponseCode();
            if (code != 200 && !(code == 201 && body != null))
                throw new IOException("HTTP " + code + "，请在本机查看任务、时间和事件记录");
            try (InputStream in = c.getInputStream(); ByteArrayOutputStream out = new ByteArrayOutputStream()) {
                byte[] buf = new byte[4096];
                for (int n; (n = in.read(buf)) != -1; ) {
                    if (out.size() + n > 1048576) throw new IOException("响应过大");
                    out.write(buf, 0, n);
                }
                return new JSONObject(out.toString("UTF-8"));
            }
        } finally {
            c.disconnect();
        }
    }
}
