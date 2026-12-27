package com.chongqing.carinfo.dms;

import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.Matrix;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;

import androidx.annotation.NonNull;
import androidx.camera.core.CameraSelector;
import androidx.camera.core.ImageAnalysis;
import androidx.camera.core.ImageProxy;
import androidx.camera.core.Preview;
import androidx.camera.lifecycle.ProcessCameraProvider;
import androidx.camera.view.PreviewView;
import androidx.core.content.ContextCompat;
import androidx.lifecycle.LifecycleOwner;

import com.google.common.util.concurrent.ListenableFuture;

import java.nio.ByteBuffer;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * 车外安全主控（ADAS / HELMET）：CameraX 后置相机取流 → 成员 3 三个自训 ONNX 模型
 * （road_user11 / road_hazard11 / helmet11）→ {@link ExteriorPipeline} 规则 →
 * 屏幕框/告警/语音，并通过 {@link ExteriorReporter} 把车外风险与安全帽结果上报到本机后台。
 *
 * <p>模式互斥：ROAD = 道路目标 + 路障/坑洞 + 测距 + TTC；HELMET = 安全帽三态。
 * 切换模式会清空本地会话，并先向后台补发仍活动风险的 cleared，避免后台残留。
 * 上报失败只影响上报状态显示，不会覆盖本地预警，也不会伪造解除。</p>
 */
public class AdasController implements ImageAnalysis.Analyzer {

    /** 回调（全部在主线程），方法签名与 DmsController.Listener 保持一致 */
    public interface Listener {
        void onFrame(List<Detection> detections, int imageWidth, int imageHeight);

        void onAlarms(List<DmsMonitor.Alarm> alarms, int fps, String resolution, String diag);

        void onState(String text, boolean running);

        void onError(String message);

        /** 成员 3 本机后台联调状态，例如“安全帽 WORN 已上报 seq 3”“已解除: 摩托车接近”。 */
        void onSyncState(String status);
    }

    private final Context ctx;
    private final LifecycleOwner owner;
    private final PreviewView previewView;
    private final Listener listener;
    private final ExecutorService worker = Executors.newSingleThreadExecutor();
    private final Handler main = new Handler(Looper.getMainLooper());
    private final AlarmTone tone = new AlarmTone();
    private final AlarmVoice voice;
    private final ExteriorPipeline exterior;
    private final ExteriorReporter reporter;

    private volatile boolean adasOn = true;
    private volatile boolean pedDistOn = true;
    private volatile boolean helmetOn = false;
    private volatile boolean ttcOn = false;
    private volatile boolean bound;
    private volatile int session;
    private ProcessCameraProvider activeProvider;

    // 仅相机工作线程访问
    private ExteriorPipeline.Mode activeMode;
    private int lastWidth, lastHeight;
    private long lastMonoMs = -1L;

    private long fpsWindowStart;
    private int fpsFrames;
    private float fps;

    public AdasController(Context ctx, LifecycleOwner owner, PreviewView previewView,
                          Listener listener) {
        this.ctx = ctx.getApplicationContext();
        this.owner = owner;
        this.previewView = previewView;
        this.listener = listener;
        this.voice = new AlarmVoice(this.ctx);
        this.exterior = new ExteriorPipeline(this.ctx);
        this.reporter = new ExteriorReporter(this.ctx,
                status -> main.post(() -> listener.onSyncState(status)));
    }

    public void start() {
        reporter.startRound(ExteriorReporter.SOURCE_CAMERA, false);
        bindCamera();
        worker.submit(voice::prepare);
    }

    public void stop() {
        ++session;
        bound = false;
        if (activeProvider != null) {
            activeProvider.unbindAll();
            activeProvider = null;
        }
        main.removeCallbacksAndMessages(null);
        voice.stop();
        tone.stopBurst();
        resetExterior(System.currentTimeMillis());
        listener.onState("未连接", false);
    }

    public void release() {
        stop();
        worker.shutdownNow();
        tone.release();
        voice.release();
        exterior.close();
        reporter.close();
    }

    // ---------------- 开关 ----------------
    public void setAdasOn(boolean on) {
        adasOn = on;
    }

    public void setPedDistOn(boolean on) {
        pedDistOn = on;
    }

    public void setHelmetOn(boolean on) {
        helmetOn = on;
    }

    public void setTtcOn(boolean on) {
        ttcOn = on;
    }

    public void resetMonitor() {
        worker.submit(() -> resetExterior(System.currentTimeMillis()));
    }

    /** 必须在工作线程调用：清本地规则，并把仍 active 的后台风险补发 cleared。 */
    private void resetExterior(long capturedWallMs) {
        if (activeMode != null) {
            reporter.clearActiveHazards(capturedWallMs);
        }
        exterior.reset();
        activeMode = null;
        lastWidth = 0;
        lastHeight = 0;
        lastMonoMs = -1L;
    }

    // ---------------- CameraX ----------------
    private void bindCamera() {
        final int attempt = ++session;
        bound = false;
        ListenableFuture<ProcessCameraProvider> future = ProcessCameraProvider.getInstance(ctx);
        future.addListener(() -> {
            if (attempt != session) return;
            try {
                ProcessCameraProvider provider = future.get();
                Preview preview = new Preview.Builder()
                        .setTargetAspectRatio(androidx.camera.core.AspectRatio.RATIO_4_3)
                        .build();
                preview.setSurfaceProvider(previewView.getSurfaceProvider());
                previewView.setScaleType(PreviewView.ScaleType.FIT_CENTER);

                ImageAnalysis analysis = new ImageAnalysis.Builder()
                        // 车外用 1280×960：远处行人/坑洞的框更准，测距误差更小
                        .setTargetResolution(new android.util.Size(1280, 960))
                        .setBackpressureStrategy(ImageAnalysis.STRATEGY_KEEP_ONLY_LATEST)
                        .setOutputImageFormat(ImageAnalysis.OUTPUT_IMAGE_FORMAT_RGBA_8888)
                        .build();
                analysis.setAnalyzer(worker, frame -> {
                    if (attempt != session) frame.close();
                    else analyze(frame);
                });

                // 车外固定用后置（对外 ADAS 视角）
                provider.unbindAll();
                provider.bindToLifecycle(owner, CameraSelector.DEFAULT_BACK_CAMERA, preview, analysis);
                activeProvider = provider;
                bound = true;
                listener.onState("已连接", true);
            } catch (Exception e) {
                listener.onError("摄像头启动失败：" + e.getMessage());
            }
        }, ContextCompat.getMainExecutor(ctx));
    }

    // ---------------- 帧处理 ----------------
    @Override
    public void analyze(@NonNull ImageProxy image) {
        final int frameSession = session;
        Bitmap bmp = null;
        try {
            if (!bound) return;
            bmp = toBitmap(image);
            if (bmp == null) {
                return;
            }
            int rotation = image.getImageInfo().getRotationDegrees();
            if (rotation != 0) {
                Matrix m = new Matrix();
                m.postRotate(rotation);
                Bitmap rotated = Bitmap.createBitmap(bmp, 0, 0, bmp.getWidth(), bmp.getHeight(), m, true);
                if (rotated != bmp) {
                    bmp.recycle();
                    bmp = rotated;
                }
            }

            final long monoNow = SystemClock.elapsedRealtime();
            final long capturedWallMs = System.currentTimeMillis();
            final int w = bmp.getWidth(), h = bmp.getHeight();
            final boolean wantRoad = adasOn || pedDistOn || ttcOn;
            final ExteriorPipeline.Mode mode = helmetOn ? ExteriorPipeline.Mode.HELMET
                    : (wantRoad ? ExteriorPipeline.Mode.ROAD : null);

            if (mode == null) {
                if (activeMode != null) resetExterior(capturedWallMs);
                updateFps(monoNow);
                final Bitmap frame = bmp;
                main.post(() -> {
                    if (!bound || frameSession != session) return;
                    listener.onFrame(new ArrayList<>(), w, h);
                    listener.onAlarms(new ArrayList<>(), Math.round(fps), w + " × " + h, "监测未开启");
                });
                return;
            }

            if (activeMode != mode || lastWidth != w || lastHeight != h) {
                if (activeMode != null) reporter.clearActiveHazards(capturedWallMs);
                exterior.reset();
                activeMode = mode;
                lastWidth = w;
                lastHeight = h;
                lastMonoMs = -1L;
            }
            lastMonoMs = Math.max(monoNow, lastMonoMs + 1L);
            final ExteriorPipeline.Frame result = exterior.process(bmp, lastMonoMs, mode);

            // 1) 上报：安全帽每帧原样上报三态；道路只上报有后台枚举的事件变化（本地其他告警保留）。
            if (mode == ExteriorPipeline.Mode.HELMET) {
                reporter.reportVision(result.helmetState, capturedWallMs);
            } else {
                for (ExteriorAlerts.Event e : result.changes) {
                    Float distanceM = "cleared".equals(e.state) ? null
                            : nearestDistanceFor(result, e.label, w, h);
                    reporter.reportHazard(e.eventId, e.label, e.state, e.level, capturedWallMs, distanceM);
                }
            }

            updateFps(monoNow);
            final List<Detection> shown = new ArrayList<>(result.boxes);
            final List<DmsMonitor.Alarm> alarms = new ArrayList<>(result.alarms);
            final String diag = result.summary(mode);
            final int fpsInt = Math.round(fps);
            final Bitmap frame = bmp;
            final DmsMonitor.Alarm cue = result.cue;
            if (cue != null) {
                // 节奏：先滴滴，停 0.7s 再播语音（与车内一致）；只有新告警/升级才有 cue。
                if (tone.play(cue.level)) {
                    main.postDelayed(() -> voice.play(cue), 700);
                } else {
                    voice.play(cue);
                }
            }
            main.post(() -> {
                if (!bound || frameSession != session) return;
                listener.onFrame(shown, w, h);
                listener.onAlarms(alarms, fpsInt, w + " × " + h, diag);
            });
        } catch (Throwable t) {
            // 推理失败：显示检测不可用，不把失败当空场景，不伪造解除。
            main.post(() -> {
                if (bound && frameSession == session) listener.onError("识别异常：" + t.getMessage());
            });
        } finally {
            if (bmp != null) {
                bmp.recycle();
            }
            image.close();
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

    private void updateFps(long now) {
        if (fpsWindowStart == 0) {
            fpsWindowStart = now;
        }
        fpsFrames++;
        long dt = now - fpsWindowStart;
        if (dt >= 1000) {
            fps = fpsFrames * 1000f / dt;
            fpsFrames = 0;
            fpsWindowStart = now;
        }
    }

    /** ImageProxy(RGBA_8888) → Bitmap，处理 rowStride 不等于宽×4 的情况 */
    private Bitmap toBitmap(ImageProxy image) {
        if (image.getFormat() != android.graphics.PixelFormat.RGBA_8888) {
            return null;
        }
        ImageProxy.PlaneProxy plane = image.getPlanes()[0];
        ByteBuffer buffer = plane.getBuffer();
        int w = image.getWidth();
        int h = image.getHeight();
        int rowStride = plane.getRowStride();
        int pixelStride = plane.getPixelStride();
        int expected = w * 4;
        Bitmap bmp = Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888);

        if (rowStride == expected && pixelStride == 4) {
            buffer.rewind();
            bmp.copyPixelsFromBuffer(buffer);
            return bmp;
        }
        byte[] row = new byte[expected];
        byte[] all = new byte[w * h * 4];
        for (int y = 0; y < h; y++) {
            buffer.position(y * rowStride);
            buffer.get(row, 0, Math.min(expected, buffer.remaining()));
            System.arraycopy(row, 0, all, y * expected, expected);
        }
        bmp.copyPixelsFromBuffer(ByteBuffer.wrap(all));
        return bmp;
    }
}