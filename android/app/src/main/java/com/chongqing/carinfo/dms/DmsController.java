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
import com.google.mediapipe.framework.image.BitmapImageBuilder;
import com.google.mediapipe.framework.image.MPImage;
import com.google.mediapipe.tasks.core.BaseOptions;
import com.google.mediapipe.tasks.vision.core.RunningMode;
import com.google.mediapipe.tasks.vision.facelandmarker.FaceLandmarker;
import com.google.mediapipe.tasks.vision.facelandmarker.FaceLandmarkerResult;

import java.nio.ByteBuffer;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * 车内安全主控：CameraX 取流 → ONNX 推理 → 状态机判定 → 文字 + Beep 报警。
 * <p>
 * 两个模型按需加载并按帧轮转：
 * <ul>
 *   <li>{@link #MODEL_DMS}：成员4 YOLO11 5 类（睁眼/闭眼/香烟/手机/安全带），
 *       同时服务"疲劳驾驶监测"和"驾驶员行为监测"</li>
 *   <li>{@link #MODEL_COCO}：实验9-4 用的 yolov8n（COCO 80 类），服务"遗留物品监测"</li>
 * </ul>
 * 轮转是因为一张 320×320 的图一次只喂一个模型，两个都勾选时按帧交替，各自仍能拿到 ~3-5 fps。
 */
public class DmsController implements ImageAnalysis.Analyzer {

    public static final String MODEL_DMS = "fatigue_yolo11_baseline_best.onnx";
    public static final String MODEL_COCO = "yolov8n.onnx";

    public static final String[] LABELS_DMS =
            {"Open Eye", "Closed Eye", "Cigarette", "Phone", "Seatbelt"};

    public static final String[] LABELS_COCO = {
            "person", "bicycle", "car", "motorcycle", "airplane", "bus", "train", "truck", "boat",
            "traffic light", "fire hydrant", "stop sign", "parking meter", "bench", "bird", "cat",
            "dog", "horse", "sheep", "cow", "elephant", "bear", "zebra", "giraffe", "backpack",
            "umbrella", "handbag", "tie", "suitcase", "frisbee", "skis", "snowboard", "sports ball",
            "kite", "baseball bat", "baseball glove", "skateboard", "surfboard", "tennis racket",
            "bottle", "wine glass", "cup", "fork", "knife", "spoon", "bowl", "banana", "apple",
            "sandwich", "orange", "broccoli", "carrot", "hot dog", "pizza", "donut", "cake",
            "chair", "couch", "potted plant", "bed", "dining table", "toilet", "tv", "laptop",
            "mouse", "remote", "keyboard", "cell phone", "microwave", "oven", "toaster", "sink",
            "refrigerator", "book", "clock", "vase", "scissors", "teddy bear", "hair drier",
            "toothbrush"
    };

    private static final int INPUT_SIZE = 320;
    /** 人脸关键点输入宽度（模型内部 192×192 检测，240 足够且省时） */
    private static final int FACE_INPUT_W = 240;
    private static final float CONF_TH = 0.35f;
    private static final float IOU_TH = 0.45f;

    /** 回调（全部在主线程） */
    public interface Listener {
        void onFrame(List<Detection> detections, int imageWidth, int imageHeight);

        void onAlarms(List<DmsMonitor.Alarm> alarms, int fps, String resolution, String diag);

        void onState(String text, boolean running);

        void onError(String message);
    }

    private final Context ctx;
    private final LifecycleOwner owner;
    private final PreviewView previewView;
    private final Listener listener;
    private final ExecutorService worker = Executors.newSingleThreadExecutor();
    private final Handler main = new Handler(Looper.getMainLooper());
    private final AlarmTone tone = new AlarmTone();
    /** 分级语音播报（TTS 预生成 WAV，语音优先、Beep 兜底），构造器中初始化 */
    private final AlarmVoice voice;
    private final DmsMonitor monitor = new DmsMonitor();

    /** "先语音 → 播完嘟嘟3声 → 仍有告警再语音" 循环状态，均在主线程访问 */
    private boolean toneBursting;
    private volatile DmsMonitor.Alarm pendingAlarm;
    private volatile int pendingLevel;
    private final Runnable speakTask = new Runnable() {
        @Override
        public void run() {
            DmsMonitor.Alarm ta = pendingAlarm;
            if (ta == null || voice.isSpeaking() || toneBursting) {
                return;
            }
            pendingAlarm = null;
            final int lv = pendingLevel;
            voice.play(ta, () -> {
                // 语音完整播完后才响嘟嘟 3 声，绝不打断说话
                toneBursting = true;
                tone.playTriple(lv, () -> toneBursting = false);
            });
        }
    };

    private YoloDetector dmsDetector;
    private YoloDetector cocoDetector;
    /** 抽帧期间沿用的上一帧 YOLO 结果（仅用于界面画框） */
    private List<Detection> lastDms;
    /** 人脸关键点（实验9-3 疲劳判据特征来源），疲劳开启时按需加载 */
    private FaceLandmarker faceLandmarker;
    private boolean faceLandmarkerFailed;
    private String faceDelegate = "-";

    private volatile boolean fatigueOn = true;
    private volatile boolean behaviorOn = true;
    private volatile boolean itemOn = false;
    private volatile boolean frontCamera = true;
    private volatile boolean bound;
    private volatile int session;
    private ProcessCameraProvider activeProvider;

    private int frameIndex;
    private long fpsWindowStart;
    private int fpsFrames;
    private float fps;

    public DmsController(Context ctx, LifecycleOwner owner, PreviewView previewView,
                         Listener listener) {
        this.ctx = ctx.getApplicationContext();
        this.owner = owner;
        this.previewView = previewView;
        this.listener = listener;
        this.voice = new AlarmVoice(this.ctx);
    }

    // ---------------- 生命周期 ----------------
    public void start() {
        bindCamera(frontCamera);
        // 后台线程预拷贝语音到 pad 存储，首次告警即可直接播放
        worker.submit(this.voice::prepare);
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
        pendingAlarm = null;
        toneBursting = false;
        listener.onState("未连接", false);
    }

    public void switchCamera(boolean front) {
        this.frontCamera = front;
        monitor.reset();
        bindCamera(front);
    }

    public void release() {
        stop();
        worker.shutdownNow();
        tone.release();
        voice.release();
        if (dmsDetector != null) {
            dmsDetector.close();
            dmsDetector = null;
        }
        if (cocoDetector != null) {
            cocoDetector.close();
            cocoDetector = null;
        }
        if (faceLandmarker != null) {
            faceLandmarker.close();
            faceLandmarker = null;
        }
    }

    // ---------------- 开关 ----------------
    public void setFatigueOn(boolean on) {
        fatigueOn = on;
    }

    public void setBehaviorOn(boolean on) {
        behaviorOn = on;
    }

    public void setItemOn(boolean on) {
        itemOn = on;
    }

    public boolean isFrontCamera() {
        return frontCamera;
    }

    public void resetMonitor() {
        monitor.reset();
    }

    // ---------------- CameraX ----------------
    private void bindCamera(boolean front) {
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
                        .setTargetAspectRatio(androidx.camera.core.AspectRatio.RATIO_4_3)
                        .setBackpressureStrategy(ImageAnalysis.STRATEGY_KEEP_ONLY_LATEST)
                        .setOutputImageFormat(ImageAnalysis.OUTPUT_IMAGE_FORMAT_RGBA_8888)
                        .build();
                analysis.setAnalyzer(worker, frame -> {
                    if (attempt != session) frame.close();
                    else analyze(frame);
                });

                CameraSelector selector = front
                        ? CameraSelector.DEFAULT_FRONT_CAMERA
                        : CameraSelector.DEFAULT_BACK_CAMERA;
                provider.unbindAll();
                provider.bindToLifecycle(owner, selector, preview, analysis);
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

            List<Detection> dms = null;
            List<Detection> coco = null;
            float[] faceFeat = null;
            boolean wantDms = fatigueOn || behaviorOn;
            boolean wantCoco = itemOn;

            // 疲劳开启时每帧跑人脸关键点（MAR/EAR 需要足够采样，不能抽帧）
            if (fatigueOn && !faceLandmarkerFailed) {
                faceFeat = runFace(bmp);
            }

            // 开着疲劳时 YOLO 抽帧（每 2 帧一次），帧预算优先给人脸关键点
            boolean dmsDue = fatigueOn ? (frameIndex % 2 == 0) : true;

            if (wantDms && wantCoco) {
                // 两个都开：按帧轮转，各自 ~一半帧率
                if ((frameIndex & 1) == 0) {
                    dms = runDms(bmp);
                } else {
                    coco = runCoco(bmp);
                }
            } else if (wantDms) {
                if (dmsDue) {
                    dms = runDms(bmp);
                }
            } else if (wantCoco) {
                coco = runCoco(bmp);
            }
            frameIndex++;

            List<Detection> shown = new ArrayList<>();
            if (dms != null) {
                lastDms = dms;
                shown.addAll(dms);
            } else if (wantDms && lastDms != null) {
                shown.addAll(lastDms); // 抽帧期间沿用上一帧检测框，避免闪烁
            }
            if (coco != null) {
                shown.addAll(coco);
            }

            long now = SystemClock.elapsedRealtime();
            // 传入图像宽高：YOLO 框是像素坐标，遗留物 ROI 用比例，需归一化
            List<DmsMonitor.Alarm> alarms = monitor.update(dms, coco, faceFeat,
                    fatigueOn, behaviorOn, itemOn, now, bmp.getWidth(), bmp.getHeight());
            updateFps(now);

            final Bitmap frame = bmp;
            final List<Detection> shownFinal = shown;
            final List<DmsMonitor.Alarm> alarmsFinal = alarms;
            final int w = frame.getWidth(), h = frame.getHeight();
            final int fpsInt = Math.round(fps);
            final String diag = buildDiag(faceFeat);

            int topLevel = 0;
            DmsMonitor.Alarm topAlarm = null;
            for (DmsMonitor.Alarm a : alarmsFinal) {
                if (a.level > topLevel) {
                    topLevel = a.level;
                    topAlarm = a;
                }
            }
            if (!bound || frameSession != session) return;
            if (topAlarm != null) {
                // 节奏：先完整播报语音 → 播完嘟嘟 3 声 → 仍有告警则再播语音，循环。
                // 说话或嘟嘟期间不再发起新语音，避免互相打断。
                pendingAlarm = topAlarm;
                pendingLevel = topLevel;
                main.removeCallbacks(speakTask);
                main.post(speakTask);
            } else {
                // 告警消失：停止嘟嘟序列并清状态
                main.removeCallbacks(speakTask);
                pendingAlarm = null;
                main.post(() -> {
                    tone.stopBurst();
                    toneBursting = false;
                });
            }

            main.post(() -> {
                if (!bound || frameSession != session) return;
                listener.onFrame(shownFinal, w, h);
                listener.onAlarms(alarmsFinal, fpsInt, w + " × " + h, diag);
            });
        } catch (Throwable t) {
            main.post(() -> { if (bound && frameSession == session) listener.onError("识别异常：" + t.getMessage()); });
        } finally {
            if (bmp != null) {
                bmp.recycle();
            }
            image.close();
        }
    }

    private List<Detection> runDms(Bitmap bmp) throws Exception {
        if (dmsDetector == null) {
            dmsDetector = YoloDetector.create(ctx, MODEL_DMS, LABELS_DMS, INPUT_SIZE);
        }
        return dmsDetector.detect(bmp, CONF_TH, IOU_TH);
    }

    private List<Detection> runCoco(Bitmap bmp) throws Exception {
        if (cocoDetector == null) {
            cocoDetector = YoloDetector.create(ctx, MODEL_COCO, LABELS_COCO, INPUT_SIZE);
        }
        return cocoDetector.detect(bmp, CONF_TH, IOU_TH);
    }

    /** 优先 GPU 后端（快 2-3 倍），机型不支持时回退 CPU */
    private FaceLandmarker createLandmarker(boolean gpu) {
        try {
            BaseOptions.Builder b = BaseOptions.builder()
                    .setModelAssetPath("face_landmarker.task");
            if (gpu) {
                b.setDelegate(com.google.mediapipe.tasks.core.Delegate.GPU);
            }
            FaceLandmarker.FaceLandmarkerOptions opts = FaceLandmarker.FaceLandmarkerOptions.builder()
                    .setBaseOptions(b.build())
                    .setRunningMode(RunningMode.IMAGE)
                    .setNumFaces(1)
                    .build();
            FaceLandmarker fl = FaceLandmarker.createFromOptions(ctx, opts);
            faceDelegate = gpu ? "GPU" : "CPU";
            return fl;
        } catch (Throwable t) {
            return null;
        }
    }

    /** 人脸关键点 → {ear, mar, P, Y}；无人脸返回 null；加载失败只报一次并停用 */
    private float[] runFace(Bitmap bmp) {
        Bitmap input = null;
        try {
            if (faceLandmarker == null) {
                faceLandmarker = createLandmarker(true);
                if (faceLandmarker == null) {
                    faceLandmarker = createLandmarker(false);
                }
                if (faceLandmarker == null) {
                    throw new IllegalStateException("face_landmarker.task 初始化失败");
                }
            }
            // 关键点模型内部只有 192×192 检测器，先把帧降到 320 宽，省掉无谓的像素搬运
            int fw = bmp.getWidth(), fh = bmp.getHeight();
            if (fw > FACE_INPUT_W) {
                int h = Math.max(1, Math.round(fh * (float) FACE_INPUT_W / fw));
                input = Bitmap.createScaledBitmap(bmp, FACE_INPUT_W, h, false);
            } else {
                input = bmp;
            }
            MPImage mpImage = new BitmapImageBuilder(input).build();
            FaceLandmarkerResult result = faceLandmarker.detect(mpImage);
            if (result.faceLandmarks() == null || result.faceLandmarks().isEmpty()) {
                return null;
            }
            List<float[]> pts = new ArrayList<>(result.faceLandmarks().get(0).size());
            for (com.google.mediapipe.tasks.components.containers.NormalizedLandmark lm
                    : result.faceLandmarks().get(0)) {
                pts.add(new float[]{lm.x(), lm.y()});
            }
            return FaceFeat.compute(pts, input.getWidth(), input.getHeight());
        } catch (Throwable t) {
            faceLandmarkerFailed = true;
            main.post(() -> listener.onError("人脸关键点加载失败，疲劳判定退化为 YOLO 闭眼兜底：" + t.getMessage()));
            return null;
        } finally {
            if (input != null && input != bmp) {
                input.recycle();
            }
        }
    }

    /** 界面诊断信息：EAR/MAR 实时值（对照教案曲线） */
    private String buildDiag(float[] feat) {
        if (!fatigueOn) {
            return "";
        }
        if (feat == null) {
            return "人脸未检出 · YOLO闭眼兜底 · " + faceDelegate;
        }
        return String.format("EAR %.2f / MAR %.2f · %s", feat[0], feat[1], faceDelegate);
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
        // 逐行拷贝，去掉行尾填充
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
