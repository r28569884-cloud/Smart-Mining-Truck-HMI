package com.chongqing.carinfo.mine;

import android.os.Handler;
import android.os.Looper;
import android.text.TextUtils;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.IOException;
import java.time.LocalDateTime;
import java.time.OffsetDateTime;
import java.time.ZoneOffset;
import java.time.format.DateTimeFormatter;
import java.time.format.DateTimeParseException;
import java.util.concurrent.TimeUnit;

import okhttp3.Call;
import okhttp3.Callback;
import okhttp3.MediaType;
import okhttp3.OkHttpClient;
import okhttp3.Request;
import okhttp3.RequestBody;
import okhttp3.Response;

/**
 * Member-2 service adapter for the v2.0 joint interface.
 *
 * GET  {base}/api/hmi/latest   -> telemetry, online/stale, sampleTime, lampSt
 * GET  {base}/api/mine/state   -> task, activeRisks, simulationOnly
 * POST {base}/api/hmi/command  -> SmartCockpit Light readback command
 *
 * All three requests carry Authorization: Bearer &lt;temporary token&gt;.
 * The token is supplied at runtime by the settings dialog and is never
 * written to this source, the APK, logs or the repository.
 *
 * The adapter never treats an accepted command as a lamp confirmation. It
 * only parses state reports; MineTruckActivity decides whether a report is
 * newer than the request and contains the requested lampSt.
 */
public class HttpMineRepository implements MineRepository {

    private static final MediaType JSON = MediaType.parse("application/json; charset=utf-8");

    private final String baseUrl;
    private final String token;
    private final String[] expectedSources;
    private final String expectedVehicleId;
    private final String expectedDeviceId;
    private final boolean cloudOnly;
    private final OkHttpClient stateClient;
    private final OkHttpClient commandClient;
    private final Handler main = new Handler(Looper.getMainLooper());

    public HttpMineRepository(String baseUrl, String token) {
        this(baseUrl, token, null, null, null, false);
    }

    /**
     * @param expectedSources accepted source values for the selected mode; null/empty keeps legacy permissive parsing
     * @param expectedVehicleId alias that every /api/hmi/latest response must match
     * @param expectedDeviceId  alias that every /api/hmi/latest response must match
     * @param cloudOnly         true for the read-only cloud telemetry mode (do not call /api/mine/state)
     */
    public HttpMineRepository(String baseUrl, String token, String[] expectedSources,
                              String expectedVehicleId, String expectedDeviceId, boolean cloudOnly) {
        String base = baseUrl == null ? "" : baseUrl.trim();
        while (base.endsWith("/")) {
            base = base.substring(0, base.length() - 1);
        }
        this.baseUrl = base;
        this.token = token == null ? "" : token.trim();
        this.expectedSources = expectedSources;
        this.expectedVehicleId = expectedVehicleId == null ? "" : expectedVehicleId.trim();
        this.expectedDeviceId = expectedDeviceId == null ? "" : expectedDeviceId.trim();
        this.cloudOnly = cloudOnly;

        stateClient = new OkHttpClient.Builder()
                .connectTimeout(5, TimeUnit.SECONDS)
                .readTimeout(15, TimeUnit.SECONDS)
                .writeTimeout(15, TimeUnit.SECONDS)
                .build();
        commandClient = new OkHttpClient.Builder()
                .connectTimeout(5, TimeUnit.SECONDS)
                // The server waits for a new report (2.5 s mock / 6 s cloud),
                // and the interface recommends a 65 s read timeout for commands.
                .readTimeout(65, TimeUnit.SECONDS)
                .writeTimeout(15, TimeUnit.SECONDS)
                .build();
    }

    public String getBaseUrl() {
        return baseUrl;
    }

    @Override
    public void fetchState(final String vehicleId, final StateCallback callback) {
        if (TextUtils.isEmpty(baseUrl)) {
            postStateError(callback, "CONFIG", "后台地址为空");
            return;
        }
        Request request = addAuth(new Request.Builder()
                .url(baseUrl + "/api/hmi/latest")
                .get()).build();
        stateClient.newCall(request).enqueue(new Callback() {
            @Override
            public void onFailure(Call call, IOException e) {
                postStateError(callback, "NETWORK", "车况接口连接失败: " + safeMessage(e));
            }

            @Override
            public void onResponse(Call call, Response response) {
                String body;
                try {
                    body = response.body() == null ? "" : response.body().string();
                } catch (IOException e) {
                    postStateError(callback, "NETWORK", "读取车况响应失败: " + safeMessage(e));
                    response.close();
                    return;
                }
                final int code = response.code();
                response.close();

                // 503 may carry the last valid snapshot with stale=true. The
                // interface explicitly asks clients to parse that body instead
                // of assuming the vehicle is offline.
                if (code != 200 && code != 503) {
                    postStateError(callback, "HTTP_" + code, errorMessage(code, body));
                    return;
                }
                final MineState hmi;
                try {
                    hmi = parseHmi(new JSONObject(body));
                } catch (Exception e) {
                    postStateError(callback, "PARSE", "车况 JSON 解析失败");
                    return;
                }
                String rejection = validateHmi(hmi);
                if (rejection != null) {
                    postStateError(callback, rejection.split("\\|", 2)[0],
                            rejection.split("\\|", 2).length > 1 ? rejection.split("\\|", 2)[1] : rejection);
                    return;
                }
                if (TextUtils.isEmpty(hmi.vehicleId)) {
                    hmi.vehicleId = vehicleId;
                }
                if (cloudOnly) {
                    postState(callback, hmi);
                    return;
                }
                fetchMine(vehicleId, hmi, callback);
            }
        });
    }

    private void fetchMine(final String vehicleId, final MineState hmi, final StateCallback callback) {
        Request request = addAuth(new Request.Builder()
                .url(baseUrl + "/api/mine/state")
                .get()).build();
        stateClient.newCall(request).enqueue(new Callback() {
            @Override
            public void onFailure(Call call, IOException e) {
                postStateError(callback, "NETWORK", "任务接口连接失败: " + safeMessage(e));
            }

            @Override
            public void onResponse(Call call, Response response) {
                String body;
                try {
                    body = response.body() == null ? "" : response.body().string();
                } catch (IOException e) {
                    postStateError(callback, "NETWORK", "读取任务响应失败: " + safeMessage(e));
                    response.close();
                    return;
                }
                int code = response.code();
                response.close();
                if (code < 200 || code >= 300) {
                    postStateError(callback, "HTTP_" + code, errorMessage(code, body));
                    return;
                }
                try {
                    JSONObject root = new JSONObject(body);
                    mergeMine(hmi, root, vehicleId);
                } catch (Exception e) {
                    postStateError(callback, "PARSE", "任务 JSON 解析失败");
                    return;
                }
                final MineState snapshot = hmi;
                main.post(new Runnable() {
                    @Override
                    public void run() {
                        callback.onState(snapshot);
                    }
                });
            }
        });
    }

    @Override
    public void requestLight(final String vehicleId, final String target, final String requestId,
                             final CommandCallback callback) {
        if (TextUtils.isEmpty(baseUrl)) {
            postCommandError(callback, "CONFIG", "后台地址为空");
            return;
        }
        final JSONObject command = new JSONObject();
        final JSONObject body = new JSONObject();
        try {
            command.put("service_id", "SmartCockpit");
            command.put("command_name", "Light");
            command.put("paras", new JSONObject().put("Light", target));
            body.put("requestId", requestId);
            body.put("client", "android");
            body.put("vehicleId", vehicleId);
            if (!TextUtils.isEmpty(expectedDeviceId)) {
                body.put("deviceId", expectedDeviceId);
            }
            body.put("command", command);
        } catch (Exception e) {
            postCommandError(callback, "PARSE", "无法构造灯控指令");
            return;
        }
        Request request = addAuth(new Request.Builder()
                .url(baseUrl + "/api/hmi/command")
                .post(RequestBody.create(JSON, body.toString())))
                .build();

        commandClient.newCall(request).enqueue(new Callback() {
            @Override
            public void onFailure(Call call, IOException e) {
                postCommandError(callback, "NETWORK", "灯控接口连接失败: " + safeMessage(e));
            }

            @Override
            public void onResponse(Call call, Response response) {
                String text;
                try {
                    text = response.body() == null ? "" : response.body().string();
                } catch (IOException e) {
                    postCommandError(callback, "NETWORK", "读取灯控响应失败: " + safeMessage(e));
                    response.close();
                    return;
                }
                final int code = response.code();
                response.close();
                JSONObject result = null;
                if (!text.isEmpty()) {
                    try {
                        result = new JSONObject(text);
                    } catch (Exception ignored) {
                        // A non-JSON body is only used for status/error text.
                    }
                }
                String status = result == null ? "" : result.optString("status", "");
                String reason = result == null ? null : firstString(result, "message", "reason", "error");
                if (code < 200 || code >= 300) {
                    String errorCode = result == null ? "" : result.optString("error", "");
                    if (code == 504 || "readback_timeout".equals(errorCode) || "cloud_timeout".equals(errorCode)
                            || "timeout".equals(status)) {
                        postTimedOut(callback, reason == null ? "后台等待灯态回读超时" : reason);
                    } else if (code == 401 || code == 403 || code == 400 || code == 415
                            || code == 409 || code == 502) {
                        postRejected(callback, reason == null ? errorMessage(code, text) : reason);
                    } else {
                        postCommandError(callback, "HTTP_" + code, reason == null ? errorMessage(code, text) : reason);
                    }
                    return;
                }
                if (result != null && "timeout".equals(status)) {
                    postTimedOut(callback, reason == null ? "后台等待灯态回读超时" : reason);
                    return;
                }
                if (result != null && "rejected".equals(status)) {
                    postRejected(callback, reason == null ? "后台拒绝了本次灯控" : reason);
                    return;
                }
                if (result != null && result.has("cloudAccepted")
                        && !result.isNull("cloudAccepted")
                        && !result.optBoolean("cloudAccepted", false)) {
                    postRejected(callback, reason == null ? "车端未接受本次灯控指令" : reason);
                    return;
                }
                // accepted / confirmed / replayed: still not a lampSt confirmation.
                main.post(new Runnable() {
                    @Override
                    public void run() {
                        callback.onAccepted(requestId);
                    }
                });
            }
        });
    }

    @Override
    public void sendControl(final String vehicleId, final String commandName, final String target,
                            final String requestId, final ControlCallback callback) {
        if (TextUtils.isEmpty(baseUrl)) {
            postControlError(callback, "CONFIG", "后台地址为空");
            return;
        }
        final JSONObject command = new JSONObject();
        final JSONObject body = new JSONObject();
        try {
            command.put("service_id", "SmartCockpit");
            command.put("command_name", commandName);
            JSONObject paras = new JSONObject();
            if ("enGin".equals(commandName)) {
                paras.put("engin", target);
            } else if ("ACon".equals(commandName)) {
                paras.put("AC", target);
            } else if ("Temp".equals(commandName) || "Fen".equals(commandName)) {
                paras.put("degree", Integer.parseInt(target));
            } else {
                postControlError(callback, "PARSE", "不支持的车辆控制命令");
                return;
            }
            command.put("paras", paras);
            body.put("requestId", requestId);
            body.put("client", "android");
            body.put("vehicleId", vehicleId);
            if (!TextUtils.isEmpty(expectedDeviceId)) {
                body.put("deviceId", expectedDeviceId);
            }
            body.put("command", command);
        } catch (Exception e) {
            postControlError(callback, "PARSE", "无法构造车辆控制指令");
            return;
        }
        Request request = addAuth(new Request.Builder()
                .url(baseUrl + "/api/hmi/command")
                .post(RequestBody.create(JSON, body.toString())))
                .build();
        commandClient.newCall(request).enqueue(new Callback() {
            @Override
            public void onFailure(Call call, IOException e) {
                postControlError(callback, "NETWORK", "车辆控制接口连接失败: " + safeMessage(e));
            }

            @Override
            public void onResponse(Call call, Response response) {
                String text;
                try {
                    text = response.body() == null ? "" : response.body().string();
                } catch (IOException e) {
                    postControlError(callback, "NETWORK", "读取车辆控制响应失败: " + safeMessage(e));
                    response.close();
                    return;
                }
                final int code = response.code();
                response.close();
                JSONObject result = null;
                if (!text.isEmpty()) {
                    try {
                        result = new JSONObject(text);
                    } catch (Exception ignored) {
                    }
                }
                String status = result == null ? "" : result.optString("status", "");
                String reason = result == null ? null : firstString(result, "message", "reason", "error");
                if (code < 200 || code >= 300) {
                    String errorCode = result == null ? "" : result.optString("error", "");
                    if (code == 504 || "readback_timeout".equals(errorCode) || "cloud_timeout".equals(errorCode)
                            || "timeout".equals(status)) {
                        postControlTimedOut(callback, reason == null ? "后台等待车辆控制回读超时" : reason);
                    } else if (code == 400 || code == 401 || code == 403 || code == 409 || code == 415
                            || code == 501 || code == 502) {
                        postControlRejected(callback, reason == null ? errorMessage(code, text) : reason);
                    } else {
                        postControlError(callback, "HTTP_" + code, reason == null ? errorMessage(code, text) : reason);
                    }
                    return;
                }
                if (result != null && "timeout".equals(status)) {
                    postControlTimedOut(callback, reason == null ? "后台等待车辆控制回读超时" : reason);
                    return;
                }
                if (result != null && "rejected".equals(status)) {
                    postControlRejected(callback, reason == null ? "后台拒绝了本次车辆控制" : reason);
                    return;
                }
                if (result != null && result.has("cloudAccepted")
                        && !result.isNull("cloudAccepted")
                        && !result.optBoolean("cloudAccepted", false)) {
                    postControlRejected(callback, reason == null ? "车端未接受本次车辆控制指令" : reason);
                    return;
                }
                if (!"confirmed".equals(status)) {
                    postControlTimedOut(callback, "后台未确认本次车辆控制");
                    return;
                }
                final String observed = result == null ? target : firstString(result, "observed");
                main.post(new Runnable() {
                    @Override
                    public void run() {
                        callback.onConfirmed(requestId, commandName, target,
                                observed == null ? target : observed);
                    }
                });
            }
        });
    }

    private void postControlError(final ControlCallback callback, final String code, final String message) {
        main.post(new Runnable() {
            @Override
            public void run() {
                callback.onError(code, message);
            }
        });
    }

    private void postControlRejected(final ControlCallback callback, final String reason) {
        main.post(new Runnable() {
            @Override
            public void run() {
                callback.onRejected(reason);
            }
        });
    }

    private void postControlTimedOut(final ControlCallback callback, final String reason) {
        main.post(new Runnable() {
            @Override
            public void run() {
                callback.onTimedOut(reason);
            }
        });
    }

    private Request.Builder addAuth(Request.Builder builder) {
        if (!TextUtils.isEmpty(token)) {
            builder.header("Authorization", "Bearer " + token);
        }
        return builder;
    }

    private static MineState parseHmi(JSONObject root) {
        MineState state = new MineState();
        state.vehicleId = firstString(root, "vehicleId");
        state.deviceId = firstString(root, "deviceId");
        state.online = !root.isNull("online") && root.optBoolean("online", false);
        state.stale = root.optBoolean("stale", false);
        state.cached = root.optBoolean("cached", false);
        state.source = firstString(root, "source");
        if (state.source == null) {
            state.source = "http";
        }
        state.hmiInfoPresent = true;
        state.serverTimeMillis = parseTime(firstString(root, "serverTime", "server_time"));
        state.ttlSeconds = root.optInt("ttlSeconds", 0);
        String sampleRaw = firstString(root, "sampleTime", "sample_time");
        state.sampleTimeRaw = sampleRaw;
        state.sampleTimeMillis = parseTime(sampleRaw);

        JSONObject props = root.optJSONObject("properties");
        if (props != null) {
            state.propertiesPresent = true;
            state.temp = optInt(props, "Temp");
            state.humi = optInt(props, "Humi");
            state.lumi = optInt(props, "Lumi");
            state.speed = optInt(props, "carSpd");
            state.battery = optInt(props, "btrNum");
            state.engineSt = firstString(props, "egnSt");
            state.lampSt = firstString(props, "lampSt");
            state.acSt = firstString(props, "condiStr");
            state.tempDegree = firstString(props, "tempDegree");
            state.fanDegree = firstString(props, "fenDegree");
        }
        return state;
    }

    /** @return null when valid, otherwise "CODE|message". */
    private String validateHmi(MineState hmi) {
        if (expectedSources != null && expectedSources.length > 0) {
            boolean allowed = false;
            for (String source : expectedSources) {
                if (source != null && source.equalsIgnoreCase(hmi.source)) {
                    allowed = true;
                    break;
                }
            }
            if (!allowed) {
                return "SOURCE_MISMATCH|来源不匹配：当前模式不接受 " + hmi.source;
            }
        }
        if (!TextUtils.isEmpty(expectedVehicleId) && !expectedVehicleId.equals(hmi.vehicleId)) {
            return "VEHICLE_MISMATCH|车号不匹配：" + (hmi.vehicleId == null ? "空" : hmi.vehicleId)
                    + "，应为 " + expectedVehicleId;
        }
        if (!TextUtils.isEmpty(expectedDeviceId) && !expectedDeviceId.equals(hmi.deviceId)) {
            return "DEVICE_MISMATCH|设备别名不匹配：" + (hmi.deviceId == null ? "空" : hmi.deviceId)
                    + "，应为 " + expectedDeviceId;
        }
        return null;
    }

    private static void mergeMine(MineState hmi, JSONObject root, String fallbackVehicleId) {
        MineState mine = new MineState();
        mine.taskInfoPresent = true;
        mine.simulationOnly = root.optBoolean("simulationOnly", false);
        mine.vehicleId = firstString(root, "vehicleId");

        JSONObject task = root.optJSONObject("task");
        if (task != null) {
            mine.stage = firstString(task, "stage");
            mine.runId = firstString(task, "runId");
            mine.taskId = firstString(task, "taskId");
            mine.taskChannel = firstString(task, "channel");
            mine.loadZone = firstString(task, "loadZone");
            mine.unloadZone = firstString(task, "unloadZone");
            mine.checkId = firstString(task, "checkId");
            mine.inputSource = firstString(task, "inputSource");
            mine.driverConfirmed = task.optBoolean("driverConfirmed", false);
            mine.checkActive = task.optBoolean("checkActive", false);
            mine.revision = task.optInt("revision", 0);
        }

        JSONArray risks = root.optJSONArray("activeRisks");
        if (risks != null) {
            for (int i = 0; i < risks.length(); i++) {
                JSONObject item = risks.optJSONObject(i);
                if (item == null) {
                    continue;
                }
                MineState.Risk risk = new MineState.Risk();
                risk.eventId = firstString(item, "eventId", "event_id");
                risk.title = firstString(item, "type", "title", "name");
                risk.riskLevel = firstString(item, "riskLevel", "risk_level");
                risk.distanceM = asDouble(item.opt("estimatedDistanceM"));
                risk.source = firstString(item, "source");
                risk.capturedAt = firstString(item, "capturedAt");
                mine.activeRisks.add(risk);
            }
        }
        mine.recomputeRiskSummary();
        hmi.replaceTaskFrom(mine);
        if (TextUtils.isEmpty(hmi.vehicleId)) {
            hmi.vehicleId = TextUtils.isEmpty(mine.vehicleId) ? fallbackVehicleId : mine.vehicleId;
        }
    }

    private void postStateError(final StateCallback callback, final String code, final String message) {
        main.post(new Runnable() {
            @Override
            public void run() {
                callback.onError(code, message);
            }
        });
    }

    private void postState(final StateCallback callback, final MineState state) {
        main.post(new Runnable() {
            @Override
            public void run() {
                callback.onState(state);
            }
        });
    }

    private void postCommandError(final CommandCallback callback, final String code, final String message) {
        main.post(new Runnable() {
            @Override
            public void run() {
                callback.onError(code, message);
            }
        });
    }

    private void postRejected(final CommandCallback callback, final String reason) {
        main.post(new Runnable() {
            @Override
            public void run() {
                callback.onRejected(reason);
            }
        });
    }

    private void postTimedOut(final CommandCallback callback, final String reason) {
        main.post(new Runnable() {
            @Override
            public void run() {
                callback.onTimedOut(reason);
            }
        });
    }

    private static String errorMessage(int code, String body) {
        if (!TextUtils.isEmpty(body)) {
            try {
                JSONObject root = new JSONObject(body);
                String message = firstString(root, "message", "error");
                if (!TextUtils.isEmpty(message)) {
                    return message;
                }
            } catch (Exception ignored) {
            }
            return "HTTP " + code + " · " + shorten(body);
        }
        return "HTTP " + code;
    }

    private static long parseTime(String raw) {
        if (raw != null && !raw.trim().isEmpty()) {
            String value = raw.trim();
            try {
                return OffsetDateTime.parse(value).toInstant().toEpochMilli();
            } catch (DateTimeParseException ignored) {
            }
            try {
                return LocalDateTime.parse(value, DateTimeFormatter.ofPattern("yyyy-MM-dd HH:mm:ss"))
                        .toInstant(ZoneOffset.ofHours(8)).toEpochMilli();
            } catch (DateTimeParseException ignored) {
            }
            try {
                return LocalDateTime.parse(value, DateTimeFormatter.ISO_LOCAL_DATE_TIME)
                        .toInstant(ZoneOffset.ofHours(8)).toEpochMilli();
            } catch (DateTimeParseException ignored) {
            }
        }
        return -1L;
    }

    private static String firstString(JSONObject object, String... keys) {
        for (String key : keys) {
            if (object.has(key) && !object.isNull(key)) {
                Object value = object.opt(key);
                if (value != null && !"null".equals(String.valueOf(value))) {
                    return String.valueOf(value);
                }
            }
        }
        return null;
    }

    private static Integer optInt(JSONObject object, String key) {
        if (object == null || !object.has(key) || object.isNull(key)) {
            return null;
        }
        Object value = object.opt(key);
        if (value instanceof Number) {
            return ((Number) value).intValue();
        }
        try {
            return (int) Math.round(Double.parseDouble(String.valueOf(value)));
        } catch (Exception e) {
            return null;
        }
    }

    private static Double asDouble(Object value) {
        if (value == null || value == JSONObject.NULL) {
            return null;
        }
        if (value instanceof Number) {
            return ((Number) value).doubleValue();
        }
        try {
            return Double.parseDouble(String.valueOf(value));
        } catch (Exception e) {
            return null;
        }
    }

    private static String safeMessage(Throwable error) {
        return error == null || error.getMessage() == null ? "网络异常" : error.getMessage();
    }

    private static String shorten(String body) {
        String value = body == null ? "" : body.replace('\n', ' ').trim();
        return value.length() > 120 ? value.substring(0, 120) + "…" : value;
    }
}
