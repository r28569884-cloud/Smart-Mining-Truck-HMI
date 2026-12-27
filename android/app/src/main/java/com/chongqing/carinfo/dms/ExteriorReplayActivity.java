package com.chongqing.carinfo.dms;

import android.content.res.AssetManager;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Color;
import android.os.Bundle;
import android.os.Handler;
import android.os.HandlerThread;
import android.os.Looper;
import android.view.View;
import android.widget.ImageView;
import android.widget.TextView;

import androidx.appcompat.app.AppCompatActivity;

import com.chongqing.carinfo.R;

import java.io.IOException;
import java.io.InputStream;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

/**
 * 成员 3 合成画面回放联调页（非真机/非现场实拍）。
 *
 * <p>用 v3.1 交接包的 13 张合成样本图，按 500 ms 虚拟采样节拍依次送入与相机路径相同的
 * {@link ExteriorPipeline}，并调用同一个 {@link ExteriorReporter} 上报
 * {@code /api/mine/vision-events} 与 {@code /api/mine/hazard-events}。
 * 后台轮次来源为 {@code synthetic_view}，每次开始回放会新开一轮检查。
 * 固定单人模式仅用于安全帽单帧样例演示 WORN；真实相机路径默认保守模式。</p>
 */
public class ExteriorReplayActivity extends AppCompatActivity {

    private static final long STEP_DELAY_MS = 450L;
    private static final long VIRTUAL_STEP_MS = 500L;

    private static final class Step {
        final String image;
        final int repeats;
        final String label;
        Step(String image, int repeats, String label) {
            this.image = image;
            this.repeats = repeats;
            this.label = label;
        }
    }

    private ImageView imageView;
    private OverlayView overlayView;
    private TextView alarmBar, segmentView, diagView, helmetView, riskView, syncView, errorView;

    private ExteriorPipeline pipeline;
    private ExteriorReporter reporter;
    private HandlerThread replayThread;
    private Handler replayHandler;
    private final Handler main = new Handler(Looper.getMainLooper());
    private final Map<String, Bitmap> bitmapCache = new HashMap<>();

    private volatile int runToken = 0;
    private volatile boolean running = false;
    private volatile String lastSync = "待启动";

    private static final List<Step> ROAD_SCRIPT = new ArrayList<>();
    private static final List<Step> HELMET_SCRIPT = new ArrayList<>();
    static {
        // 覆盖：空场景 → 摩托车 L2 触发 → 摩托车 L3 升级 → 空路解除 → 行人 L3 → 空路解除。
        ROAD_SCRIPT.add(new Step("09-empty.png", 1, "空场景"));
        ROAD_SCRIPT.add(new Step("12-motorcycle-far.png", 2, "远处摩托车 L2"));
        ROAD_SCRIPT.add(new Step("03-motorcycle.png", 1, "近景摩托车 L3（升级）"));
        ROAD_SCRIPT.add(new Step("09-empty.png", 3, "空路 → 解除摩托车"));
        ROAD_SCRIPT.add(new Step("01-pedestrian.png", 2, "行人 L3"));
        ROAD_SCRIPT.add(new Step("09-empty.png", 3, "空路 → 解除行人"));

        // 覆盖：UNKNOWN → WORN → SUSPECTED_NO_HELMET → UNKNOWN（固定单人模式）。
        HELMET_SCRIPT.add(new Step("09-empty.png", 1, "空场景 → UNKNOWN"));
        HELMET_SCRIPT.add(new Step("07-helmet.png", 3, "单人安全帽 → WORN（固定单人模式）"));
        HELMET_SCRIPT.add(new Step("10-worker.png", 3, "裸头工人 → SUSPECTED_NO_HELMET"));
        HELMET_SCRIPT.add(new Step("09-empty.png", 1, "空场景 → UNKNOWN"));
    }

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.activity_exterior_replay);

        imageView = findViewById(R.id.replay_image);
        overlayView = findViewById(R.id.replay_overlay);
        alarmBar = findViewById(R.id.replay_alarm_bar);
        segmentView = findViewById(R.id.replay_segment);
        diagView = findViewById(R.id.replay_diag);
        helmetView = findViewById(R.id.replay_helmet);
        riskView = findViewById(R.id.replay_risk);
        syncView = findViewById(R.id.replay_sync);
        errorView = findViewById(R.id.replay_error);

        // 合成回放使用固定单人模式以验证 WORN；真实相机 AdasController 使用默认保守模式。
        pipeline = new ExteriorPipeline(this, true);
        reporter = new ExteriorReporter(this, status -> {
            lastSync = status;
            runOnUiThread(() -> {
                if (syncView != null) syncView.setText("联调上报：" + status);
            });
        });
        replayThread = new HandlerThread("exterior-replay");
        replayThread.start();
        replayHandler = new Handler(replayThread.getLooper());

        findViewById(R.id.btn_replay_road).setOnClickListener(v -> startScript(ExteriorPipeline.Mode.ROAD, ROAD_SCRIPT));
        findViewById(R.id.btn_replay_helmet).setOnClickListener(v -> startScript(ExteriorPipeline.Mode.HELMET, HELMET_SCRIPT));
        findViewById(R.id.btn_replay_stop).setOnClickListener(v -> stopAndReset());
        syncView.setText("联调上报：待启动（本机 127.0.0.1:5080）");
    }

    private void startScript(final ExteriorPipeline.Mode mode, final List<Step> steps) {
        final int token = ++runToken;
        running = false;
        replayHandler.removeCallbacksAndMessages(null);
        final long now = System.currentTimeMillis();
        replayHandler.post(() -> {
            if (token != runToken) return;
            try {
                pipeline.reset();
                reporter.clearActiveHazards(now);
                reporter.startRound(ExteriorReporter.SOURCE_SYNTHETIC, true);
                running = true;
                main.post(() -> {
                    if (token != runToken) return;
                    errorView.setText("");
                    segmentView.setText(mode + " · 准备回放（" + steps.size() + " 段）");
                    diagView.setText("识别状态：模型加载中…");
                    helmetView.setText("安全帽三态：--");
                    riskView.setText("活动风险：--");
                    overlayView.clear();
                    alarmBar.setText("回放准备中…");
                    alarmBar.setBackgroundResource(R.drawable.sd_alarm_bar_ok);
                    alarmBar.setTextColor(Color.parseColor("#D6E7FF"));
                });
                replayHandler.postDelayed(() -> processStep(token, mode, steps, 0, 0, VIRTUAL_STEP_MS), 600L);
            } catch (Exception e) {
                running = false;
                main.post(() -> {
                    if (token != runToken) return;
                    errorView.setText("启动失败：" + e.getMessage());
                });
            }
        });
    }

    private void processStep(final int token, final ExteriorPipeline.Mode mode, final List<Step> steps,
                             final int index, final int repeat, final long monoMs) {
        if (token != runToken || !running) return;
        if (index >= steps.size()) {
            running = false;
            main.post(() -> {
                if (token != runToken) return;
                segmentView.setText(mode + " · 回放结束");
                syncView.setText("联调上报：" + reporter.statusLine());
            });
            return;
        }
        final Step step = steps.get(index);
        try {
            final Bitmap bmp = loadBitmap(step.image);
            final int w = bmp.getWidth(), h = bmp.getHeight();
            final ExteriorPipeline.Frame frame = pipeline.process(bmp, monoMs, mode);
            // 合成回放帧以“处理完成并准备展示/上报”的墙钟时间作为采集时间；
            // 避免软件模拟器推理很慢时服务器按 60 秒窗口拒绝。
            final long capturedWall = System.currentTimeMillis();

            if (mode == ExteriorPipeline.Mode.HELMET) {
                reporter.reportVision(frame.helmetState, capturedWall);
            } else {
                for (ExteriorAlerts.Event e : frame.changes) {
                    Float dist = "cleared".equals(e.state) ? null : nearestDistanceFor(frame, e.label, w, h);
                    reporter.reportHazard(e.eventId, e.label, e.state, e.level, capturedWall, dist);
                }
            }
            final String syncText = reporter.statusLine();
            main.post(() -> {
                if (token != runToken) return;
                imageView.setImageBitmap(bmp);
                overlayView.setResults(frame.boxes, w, h);
                alarmBar.setText(alarmText(frame));
                boolean bad = frame.alarms != null && !frame.alarms.isEmpty();
                alarmBar.setBackgroundResource(R.drawable.sd_alarm_bar);
                alarmBar.setTextColor(bad ? Color.parseColor("#FFD3D3") : Color.parseColor("#B6F0D2"));
                segmentView.setText(mode + " · " + step.label + " [" + (index + 1) + "/" + steps.size() + " 段]");
                diagView.setText("识别状态：" + frame.summary(mode));
                helmetView.setText("安全帽三态：" + frame.helmetState);
                riskView.setText(activeRiskText(frame, mode));
                syncView.setText("联调上报：" + syncText);
                errorView.setText("");
            });

            int nextIndex = index;
            int nextRepeat = repeat + 1;
            if (nextRepeat >= step.repeats) {
                nextIndex++;
                nextRepeat = 0;
            }
            final int ni = nextIndex, nr = nextRepeat;
            replayHandler.postDelayed(() -> processStep(token, mode, steps, ni, nr, monoMs + VIRTUAL_STEP_MS),
                    STEP_DELAY_MS);
        } catch (Throwable t) {
            running = false;
            main.post(() -> {
                if (token != runToken) return;
                errorView.setText("推理失败：" + t.getMessage());
                alarmBar.setText("检测不可用：" + t.getMessage());
                alarmBar.setBackgroundResource(R.drawable.sd_alarm_bar);
                alarmBar.setTextColor(Color.parseColor("#FFD3D3"));
            });
        }
    }

    private void stopAndReset() {
        final int token = ++runToken;
        running = false;
        replayHandler.removeCallbacksAndMessages(null);
        replayHandler.post(() -> {
            if (token != runToken) return;
            pipeline.reset();
            reporter.clearActiveHazards(System.currentTimeMillis());
        });
        overlayView.clear();
        imageView.setImageDrawable(null);
        segmentView.setText("当前片段：已停止");
        diagView.setText("识别状态：--");
        helmetView.setText("安全帽三态：--");
        riskView.setText("活动风险：--");
        alarmBar.setText("已停止合成回放");
        alarmBar.setBackgroundResource(R.drawable.sd_alarm_bar_ok);
        alarmBar.setTextColor(Color.parseColor("#D6E7FF"));
    }

    private Bitmap loadBitmap(String name) throws IOException {
        Bitmap cached = bitmapCache.get(name);
        if (cached != null) return cached;
        AssetManager am = getAssets();
        try (InputStream is = am.open("exterior_samples/" + name)) {
            Bitmap bmp = BitmapFactory.decodeStream(is);
            if (bmp == null) throw new IOException("无法解码 " + name);
            // 统一缩放为 418×418（与回放视频帧一致），避免不同样例图尺寸不同触发 ExteriorPipeline reset。
            if (bmp.getWidth() != 418 || bmp.getHeight() != 418) {
                Bitmap scaled = Bitmap.createScaledBitmap(bmp, 418, 418, true);
                if (scaled != bmp) bmp.recycle();
                bmp = scaled;
            }
            bitmapCache.put(name, bmp);
            return bmp;
        }
    }

    private static Float nearestDistanceFor(ExteriorPipeline.Frame frame, String label, int w, int h) {
        float best = Float.NaN;
        for (Detection d : frame.boxes) {
            if (!label.equals(d.label)) continue;
            ExteriorAlerts.Box b = new ExteriorAlerts.Box(d.label, d.x1, d.y1, d.x2, d.y2, d.confidence);
            float dm = b.distanceM(w, h);
            if (!Float.isNaN(dm) && (Float.isNaN(best) || dm < best)) best = dm;
        }
        return Float.isNaN(best) ? null : best;
    }

    private static String alarmText(ExteriorPipeline.Frame frame) {
        if (frame.alarms == null || frame.alarms.isEmpty()) return "合成回放 · 未发现异常";
        StringBuilder sb = new StringBuilder();
        for (DmsMonitor.Alarm a : frame.alarms) {
            if (sb.length() > 0) sb.append("　|　");
            sb.append(levelTag(a.level)).append("  ").append(a.text);
        }
        return sb.toString();
    }

    private static String activeRiskText(ExteriorPipeline.Frame frame, ExteriorPipeline.Mode mode) {
        if (mode == ExteriorPipeline.Mode.HELMET) return "活动风险：本模式仅检查安全帽";
        StringBuilder sb = new StringBuilder();
        for (DmsMonitor.Alarm a : frame.alarms) {
            if (!"车外风险".equals(a.tag)) continue;
            if (sb.length() > 0) sb.append("；");
            sb.append(a.text);
        }
        return sb.length() == 0 ? "活动风险：无" : "活动风险：" + sb;
    }

    private static String levelTag(int level) {
        if (level >= 3) return "【强警告】";
        if (level == 2) return "【警告】";
        return "【注意】";
    }

    @Override
    protected void onDestroy() {
        runToken++;
        running = false;
        if (replayHandler != null) {
            replayHandler.removeCallbacksAndMessages(null);
            replayHandler.post(() -> {
                try { pipeline.close(); } catch (Exception ignored) {}
            });
            replayThread.quitSafely();
        }
        if (reporter != null) reporter.close();
        super.onDestroy();
    }
}