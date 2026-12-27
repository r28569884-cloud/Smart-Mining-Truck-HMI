package com.chongqing.carinfo.dms;

import android.content.Context;
import android.graphics.Bitmap;

import java.util.ArrayList;
import java.util.List;

/**
 * 成员 1 车机工程的 YoloDetector 适配器。每个实例绑定一个模型。
 * 首次 detect 加载 assets 中的 ONNX，后续帧复用同一会话。
 * 在相机工作线程调用，停止取帧后关闭。坐标沿用传入 Bitmap 的像素空间。
 */
public final class ExteriorDetector implements AutoCloseable {
    private static final int SIZE = 320;
    private static final float CONFIDENCE = 0.30f;
    private static final float NMS_IOU = 0.45f;

    private final Context context;
    private final String asset;
    private final String[] labels;
    private YoloDetector detector;
    private boolean closed;

    /** model 取 helmet11、road_user11 或 road_hazard11，无后缀。 */
    public ExteriorDetector(Context context, String model) {
        if (context == null) throw new IllegalArgumentException("缺少 Android Context");
        if (!"helmet11".equals(model) && !"road_user11".equals(model)
                && !"road_hazard11".equals(model)) {
            throw new IllegalArgumentException("未知车外模型 " + model);
        }
        Context app = context.getApplicationContext();
        this.context = app != null ? app : context;
        asset = model + ".onnx";
        labels = ExteriorAlerts.labels(model);
    }

    /**
     * 空列表仅表示本帧推理成功且没有检测框。
     * 捕获异常时请提示检测不可用，不能把推理失败当作空场景传给预警规则。
     */
    public synchronized List<ExteriorAlerts.Box> detect(Bitmap frame) throws Exception {
        if (closed) throw new IllegalStateException(asset + " 已关闭");
        if (frame == null || frame.isRecycled()) {
            throw new IllegalArgumentException("需要有效的 Bitmap");
        }
        if (detector == null) {
            try {
                detector = YoloDetector.create(context, asset, labels, SIZE);
            } catch (Exception e) {
                throw new IllegalStateException("模型加载失败，请核对 assets/" + asset, e);
            }
        }
        List<Detection> detections = detector.detect(frame, CONFIDENCE, NMS_IOU);
        List<ExteriorAlerts.Box> boxes = new ArrayList<>(detections.size());
        for (Detection d : detections) {
            if (d.classId < 0 || d.classId >= labels.length
                    || !labels[d.classId].equals(d.label)) {
                throw new IllegalStateException(asset + " 类别映射异常，编号 " + d.classId);
            }
            boxes.add(new ExteriorAlerts.Box(d.label, d.x1, d.y1, d.x2, d.y2, d.confidence));
        }
        return boxes;
    }

    @Override
    public synchronized void close() {
        closed = true;
        if (detector != null) {
            detector.close();
            detector = null;
        }
    }
}
