package com.chongqing.carinfo.dms;

import android.content.Context;
import android.content.SharedPreferences;
import android.os.Handler;
import android.os.Looper;
import android.text.TextUtils;

import org.json.JSONObject;

import java.io.IOException;
import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Date;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.TimeZone;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicInteger;

import okhttp3.MediaType;
import okhttp3.OkHttpClient;
import okhttp3.Request;
import okhttp3.RequestBody;
import okhttp3.Response;

/**
 * 成员 3 车外预警 / 安全帽本机联调上报器。
 *
 * <p>预警模块默认优先使用 {@code mine_hmi_prefs.exterior_base_url}（成员3原有调试覆盖）；
 * 未设置时回退到车况/灯控的 {@code base_url}，不改动车况 / 灯控地址。若 HMI 设置里已保存
 * {@code api_token}，请求以 {@code Authorization: Bearer} 头发送同一临时令牌；令牌不进入
 * 请求正文、日志或截图。未保存令牌时保持成员3本机联调的免鉴权行为。
 * 所有请求在单独的后台单线程按顺序发送；识别线程只投递事件，不阻塞相机。
 * 只上报约定字段，不上传图片 / 视频。</p>
 */
public final class ExteriorReporter implements AutoCloseable {

    public interface Listener {
        void onStatus(String status);
    }

    public static final String DEFAULT_BASE_URL = "http://127.0.0.1:5080";
    public static final String SOURCE_CAMERA = "camera";
    public static final String SOURCE_SYNTHETIC = "synthetic_view";

    private static final String PREFS_NAME = "mine_hmi_prefs";
    private static final String KEY_BASE_URL = "exterior_base_url";
    private static final String KEY_HMI_BASE_URL = "base_url";
    private static final String KEY_TOKEN = "api_token";
    private static final MediaType JSON = MediaType.parse("application/json; charset=utf-8");

    /** 只有这四类有后台枚举；vehicle / roadblock / pothole 仅在安卓本地提示。 */
    private static final Map<String, String> HAZARD_TYPES = new HashMap<>();
    static {
        HAZARD_TYPES.put("pedestrian", "行人接近");
        HAZARD_TYPES.put("bicycle", "自行车接近");
        HAZARD_TYPES.put("motorcycle", "摩托车接近");
        HAZARD_TYPES.put("animal", "野兽接近");
    }

    private static final class ActiveHazard {
        final String type;
        final String source;
        ActiveHazard(String type, String source) {
            this.type = type;
            this.source = source;
        }
    }

    private static final class Resp {
        final int code;
        final JSONObject json;
        final String raw;
        Resp(int code, JSONObject json, String raw) {
            this.code = code;
            this.json = json;
            this.raw = raw;
        }
        boolean ok() { return code >= 200 && code < 300; }
        String message() {
            if (json != null) {
                String m = json.optString("message", "");
                if (!TextUtils.isEmpty(m)) return m;
                String e = json.optString("error", "");
                if (!TextUtils.isEmpty(e)) return e;
            }
            return raw == null ? "" : shorten(raw, 80);
        }
    }

    private final String baseUrl;
    private final String token;
    private final OkHttpClient client;
    private final ExecutorService worker;
    private final Handler main = new Handler(Looper.getMainLooper());
    private final Listener listener;

    private volatile String statusLine = "待启动";
    private volatile String roundInfo = "轮次: --";
    private volatile boolean closed;

    // 以下字段只在上报线程访问
    private String source = SOURCE_CAMERA;
    private String runId, taskId, vehicleId, checkId, inputSource;
    private int revision, checkSeconds = 600;
    private boolean checkActive, sessionReady, sessionDirty = true;
    private long roundOpenedWallMs;
    private int visionSeq;
    private long lastVisionWallMs = -1;
    private final Map<String, ActiveHazard> backendActive = new LinkedHashMap<>();
    private final Map<String, Long> lastEventWall = new HashMap<>();

    public ExteriorReporter(Context ctx) {
        this(ctx, null);
    }

    public ExteriorReporter(Context ctx, Listener listener) {
        Context app = ctx == null ? null : ctx.getApplicationContext();
        String base = DEFAULT_BASE_URL;
        String tokenValue = "";
        if (app != null) {
            SharedPreferences sp = app.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE);
            // 保留成员3原有的 exterior_base_url 调试覆盖；未覆盖时与 HMI 共用后台地址。
            String custom = sp.getString(KEY_BASE_URL, null);
            if (TextUtils.isEmpty(custom)) custom = sp.getString(KEY_HMI_BASE_URL, null);
            if (!TextUtils.isEmpty(custom)) base = custom.trim();
            String storedToken = sp.getString(KEY_TOKEN, "");
            if (storedToken != null) tokenValue = storedToken;
        }
        while (base.endsWith("/")) base = base.substring(0, base.length() - 1);
        this.baseUrl = base;
        this.token = tokenValue.trim();
        this.listener = listener;
        final AtomicInteger no = new AtomicInteger(1);
        this.worker = Executors.newSingleThreadExecutor(r -> {
            Thread t = new Thread(r, "m3-exterior-report-" + no.getAndIncrement());
            t.setDaemon(true);
            return t;
        });
        this.client = new OkHttpClient.Builder()
                .connectTimeout(5, TimeUnit.SECONDS)
                .readTimeout(5, TimeUnit.SECONDS)
                .writeTimeout(5, TimeUnit.SECONDS)
                .retryOnConnectionFailure(false)
                .build();
    }

    public String statusLine() {
        return statusLine;
    }

    public String roundInfo() {
        return roundInfo;
    }

    /**
     * 启动/恢复一轮上报。
     *
     * @param desiredSource camera（真实摄像头）或 synthetic_view（合成回放）
     * @param freshRound   true = 无论如何新开一轮检查（合成回放开始）；false = 复用仍有效的同来源轮次
     */
    public void startRound(final String desiredSource, final boolean freshRound) {
        if (closed) return;
        final String src = normalizeSource(desiredSource);
        worker.submit(() -> {
            source = src;
            try {
                ensureSession(freshRound);
            } catch (Exception e) {
                sessionReady = false;
                sessionDirty = true;
                setStatus("等待后台（" + brief(e) + "）");
            }
        });
    }

    /** 上报一帧安全帽三态结果（UNKNOWN / SUSPECTED_NO_HELMET / WORN 原样上报）。 */
    public void reportVision(final String result, final long capturedWallMs) {
        if (closed || TextUtils.isEmpty(result)) return;
        worker.submit(() -> {
            if (!ensureForReport()) {
                setStatus("安全帽 " + result + " 待同步（未连后台）");
                return;
            }
            int seq = ++visionSeq;
            long wall = Math.max(Math.max(capturedWallMs, roundOpenedWallMs + 1), lastVisionWallMs + 1);
            lastVisionWallMs = wall;
            try {
                JSONObject body = baseBody();
                body.put("checkId", checkId);
                body.put("sampleSeq", seq);
                body.put("source", source);
                body.put("capturedAt", iso(wall));
                body.put("result", result);
                Resp r = post("/api/mine/vision-events", body);
                if (r.ok()) {
                    boolean replayed = r.json != null && r.json.optBoolean("replayed", false);
                    setStatus("安全帽 " + result + " " + (replayed ? "已受理(重放)" : "已上报")
                            + " seq " + seq);
                } else {
                    handleFailure("安全帽上报", r);
                }
            } catch (Exception e) {
                setStatus("安全帽上报失败: " + brief(e));
            }
        });
    }

    /**
     * 上报一个道路事件变化（ExteriorAlerts.Event）。
     * 仅 pedestrian / bicycle / motorcycle / animal 映射到后台枚举；
     * vehicle / roadblock / pothole 只保留安卓本地告警，不上报。
     */
    public void reportHazard(final String eventId, final String label, final String state,
                             final int level, final long capturedWallMs, final Float distanceM) {
        final String type = HAZARD_TYPES.get(label);
        if (closed || TextUtils.isEmpty(eventId) || type == null) return;
        worker.submit(() -> {
            // 车外道路事件不依赖安全帽检查轮次是否仍有效：只要持有当前任务标识即可直接上报。
            // 轮次到期时不再为新开检查而阻塞/丢失解除事件（检查轮次只影响 vision-events）。
            if (!ensureTaskForHazard()) {
                setStatus(type + " 待同步（未连后台）");
                return;
            }
            try {
                boolean cleared = "cleared".equals(state);
                Resp r = sendHazard(eventId, type, source, state, level, capturedWallMs, distanceM);
                if (r.ok()) {
                    if (cleared) {
                        ActiveHazard old = backendActive.remove(eventId);
                        setStatus("已解除: " + (old != null ? old.type : type));
                    } else {
                        boolean escalated = backendActive.containsKey(eventId);
                        backendActive.put(eventId, new ActiveHazard(type, source));
                        setStatus((escalated ? "已升级: " : "已上报: ") + type + " L" + level);
                    }
                } else {
                    handleFailure(type + (cleared ? "解除" : "上报"), r);
                }
            } catch (Exception e) {
                setStatus(type + " 上报失败: " + brief(e));
            }
        });
    }

    /** 停止/切换模式时，把仍处于 active 的后台事件补发 cleared，避免后台残留。 */
    public void clearActiveHazards(final long capturedWallMs) {
        if (closed) return;
        worker.submit(() -> {
            List<Map.Entry<String, ActiveHazard>> snapshot = new ArrayList<>(backendActive.entrySet());
            for (Map.Entry<String, ActiveHazard> e : snapshot) {
                String eid = e.getKey();
                ActiveHazard h = e.getValue();
                try {
                    Resp r = sendHazard(eid, h.type, h.source, "cleared", 0, capturedWallMs, null);
                    if (r.ok()) {
                        backendActive.remove(eid);
                        setStatus("已解除(停止): " + h.type);
                    } else {
                        handleFailure(h.type + "解除", r);
                        if (TextUtils.isEmpty(taskId)) break;
                    }
                } catch (Exception ex) {
                    setStatus(h.type + "解除失败: " + brief(ex));
                }
            }
        });
    }

    private Resp sendHazard(String eventId, String type, String src, String state,
                            int level, long capturedWallMs, Float distanceM) throws Exception {
        long wall = Math.max(capturedWallMs, lastEventWall.containsKey(eventId)
                ? lastEventWall.get(eventId) + 1 : 0L);
        lastEventWall.put(eventId, wall);
        boolean cleared = "cleared".equals(state);
        JSONObject body = baseBody();
        body.put("eventId", eventId);
        body.put("source", src);
        body.put("capturedAt", iso(wall));
        body.put("type", type);
        body.put("status", cleared ? "cleared" : "active");
        body.put("riskLevel", cleared ? "none" : (level >= 3 ? "danger" : "warning"));
        if (cleared || distanceM == null || !Float.isFinite(distanceM) || distanceM <= 0f) {
            body.put("estimatedDistanceM", JSONObject.NULL);
        } else {
            body.put("estimatedDistanceM", Math.round(distanceM * 100.0) / 100.0);
        }
        return post("/api/mine/hazard-events", body);
    }

    private JSONObject baseBody() throws Exception {
        JSONObject body = new JSONObject();
        body.put("runId", runId);
        body.put("taskId", taskId);
        body.put("vehicleId", vehicleId);
        return body;
    }

    /** 下次上报前确保当前 task/runId/checkId 有效；失效时刷新并（必要时）新开轮次。 */
    private boolean ensureForReport() {
        if (sessionReady && !sessionDirty && checkActive && checkId != null
                && source.equals(inputSource) && !expired()) {
            return true;
        }
        try {
            return ensureSession(false);
        } catch (Exception e) {
            sessionReady = false;
            setStatus("上报失败: " + brief(e));
            return false;
        }
    }

    /**
     * 仅保证当前任务标识存在，供 hazard-events 使用。
     * 不要求检查轮次处于 active，也不主动 POST /checks；避免轮次到期时解除事件被拖慢或丢失。
     */
    private boolean ensureTaskForHazard() {
        if (!TextUtils.isEmpty(runId) && !TextUtils.isEmpty(taskId) && !TextUtils.isEmpty(vehicleId)) {
            return true;
        }
        try {
            applyTaskIdentity(fetchTask());
            return true;
        } catch (Exception e) {
            setStatus("任务同步失败: " + brief(e));
            return false;
        }
    }

    private void applyTaskIdentity(JSONObject task) throws IOException {
        String nRun = task.optString("runId", "");
        String nTask = task.optString("taskId", "");
        String nVeh = task.optString("vehicleId", "");
        if (TextUtils.isEmpty(nRun) || TextUtils.isEmpty(nTask) || TextUtils.isEmpty(nVeh)) {
            throw new IOException("task 标识为空");
        }
        boolean taskChanged = !nRun.equals(runId) || !nTask.equals(taskId) || !nVeh.equals(vehicleId);
        if (taskChanged) {
            backendActive.clear();
            lastEventWall.clear();
            visionSeq = 0;
            lastVisionWallMs = -1;
            checkId = null;
            inputSource = null;
            checkActive = false;
            sessionReady = false;
            sessionDirty = true;
            roundOpenedWallMs = 0;
        }
        runId = nRun;
        taskId = nTask;
        vehicleId = nVeh;
        revision = task.optInt("revision", 0);
        checkSeconds = Math.max(5, task.optInt("checkSeconds", 600));
    }

    private boolean expired() {
        return roundOpenedWallMs > 0 && checkSeconds > 0
                && System.currentTimeMillis() - roundOpenedWallMs > (checkSeconds - 5L) * 1000L;
    }

    private boolean ensureSession(boolean freshRound) throws Exception {
        JSONObject task = fetchTask();
        applyTaskIdentity(task);
        String nCheck = optStr(task, "checkId");
        String nSrc = optStr(task, "inputSource");
        boolean nActive = task.optBoolean("checkActive", false);
        String oldCheck = checkId;
        boolean reuse = !freshRound && nActive && !TextUtils.isEmpty(nCheck)
                && source.equals(nSrc) && !expired();
        if (!reuse) {
            // 新开一轮检查：需要当前 revision；POST /api/mine/tasks/<taskId>/checks。
            JSONObject body = new JSONObject();
            body.put("runId", runId);
            body.put("taskId", taskId);
            body.put("vehicleId", vehicleId);
            body.put("revision", revision);
            body.put("source", source);
            Resp cr = post("/api/mine/tasks/" + taskId + "/checks", body);
            if (!cr.ok()) {
                throw new IOException("新开轮次 HTTP " + cr.code + " " + cr.message());
            }
            // POST 返回的 task 不含 checkActive，重新读 state 获取权威状态。
            task = fetchTask();
            revision = task.optInt("revision", revision);
            checkSeconds = Math.max(5, task.optInt("checkSeconds", checkSeconds));
            nCheck = optStr(task, "checkId");
            nSrc = optStr(task, "inputSource");
            nActive = task.optBoolean("checkActive", false);
            if (TextUtils.isEmpty(nCheck) || !nActive) throw new IOException("新轮次未激活");
            if (!source.equals(nSrc)) throw new IOException("轮次来源为 " + nSrc + "，期望 " + source);
        }
        checkId = nCheck;
        inputSource = nSrc;
        checkActive = nActive;
        if (!checkId.equals(oldCheck)) {
            visionSeq = 0;
            lastVisionWallMs = -1;
        }
        roundOpenedWallMs = System.currentTimeMillis();
        sessionReady = true;
        sessionDirty = false;
        roundInfo = checkId;
        updateStatusOnly((reuse ? "已连接 " : "已开轮次 ") + checkId + " (" + source + ")");
        return true;
    }

    private JSONObject fetchTask() throws Exception {
        Resp sr = get("/api/mine/state");
        if (!sr.ok() || sr.json == null) throw new IOException("state HTTP " + sr.code + " " + sr.message());
        JSONObject task = sr.json.optJSONObject("task");
        if (task == null) throw new IOException("state 缺少 task");
        return task;
    }

    private static String optStr(JSONObject o, String k) {
        return (o == null || o.isNull(k)) ? null : o.optString(k, null);
    }

    private void handleFailure(String what, Resp r) {
        String msg = r.message();
        setStatus(what + " 失败 HTTP " + r.code + (TextUtils.isEmpty(msg) ? "" : " · " + msg));
        if (r.code == 409 || r.code == 403) {
            // 轮次过期/任务变化/来源不一致：下一次上报前重新读取 state 并新开轮次。
            sessionDirty = true;
            sessionReady = false;
        }
        if (r.code == 409 && r.json != null && "wrong_task".equals(r.json.optString("error"))) {
            // 后台重启或切换了任务：清空任务缓存与旧任务的 active 记录，下一次上报重新读取。
            runId = null;
            taskId = null;
            vehicleId = null;
            backendActive.clear();
            lastEventWall.clear();
        }
    }

    /** 与车况/灯控共用成员2的临时 Bearer 令牌；令牌为空时保持成员3本机联调的免鉴权行为。 */
    private Request.Builder addAuth(Request.Builder builder) {
        if (!TextUtils.isEmpty(token)) {
            builder.header("Authorization", "Bearer " + token);
        }
        return builder;
    }

    private Resp get(String path) throws IOException {
        return execute(addAuth(new Request.Builder().url(baseUrl + path).get()).build());
    }

    private Resp post(String path, JSONObject body) throws IOException {
        RequestBody rb = RequestBody.create(JSON, body.toString());
        return execute(addAuth(new Request.Builder().url(baseUrl + path).post(rb)).build());
    }

    private Resp execute(Request request) throws IOException {
        try (Response response = client.newCall(request).execute()) {
            String raw = response.body() == null ? "" : response.body().string();
            JSONObject json = null;
            if (!TextUtils.isEmpty(raw)) {
                try {
                    json = new JSONObject(raw);
                } catch (Exception ignored) {
                }
            }
            return new Resp(response.code(), json, raw);
        }
    }

    private void updateStatusOnly(String s) {
        if (!s.equals(statusLine)) setStatus(s);
    }

    private void setStatus(String s) {
        statusLine = s;
        if (listener != null) {
            main.post(() -> {
                if (!closed) listener.onStatus(statusLine);
            });
        }
    }

    private static String normalizeSource(String s) {
        return SOURCE_SYNTHETIC.equals(s) ? SOURCE_SYNTHETIC : SOURCE_CAMERA;
    }

    private static String iso(long wallMs) {
        SimpleDateFormat f = new SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss.SSS'Z'", Locale.US);
        f.setTimeZone(TimeZone.getTimeZone("UTC"));
        return f.format(new Date(wallMs));
    }

    private static String brief(Exception e) {
        String m = e == null ? "" : e.getMessage();
        if (TextUtils.isEmpty(m)) m = e == null ? "未知错误" : e.getClass().getSimpleName();
        return shorten(m, 70);
    }

    private static String shorten(String s, int max) {
        if (s == null) return "";
        String v = s.replace('\n', ' ').trim();
        return v.length() > max ? v.substring(0, max) + "…" : v;
    }

    @Override
    public void close() {
        if (closed) return;
        closed = true;
        worker.shutdown();
        try {
            if (!worker.awaitTermination(1200, TimeUnit.MILLISECONDS)) worker.shutdownNow();
        } catch (InterruptedException e) {
            worker.shutdownNow();
            Thread.currentThread().interrupt();
        }
        try {
            client.dispatcher().executorService().shutdown();
            client.connectionPool().evictAll();
        } catch (Exception ignored) {
        }
    }
}