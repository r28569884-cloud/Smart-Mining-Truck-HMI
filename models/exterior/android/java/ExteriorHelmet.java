package com.chongqing.carinfo.dms;

import com.chongqing.carinfo.dms.ExteriorAlerts.Box;
import java.util.List;

/**
 * 安全帽复核提示。每个摄像头和任务各用一个实例，在同一线程调用。
 * 切镜头、换人或切换检查轮次时调用 reset()。结果不控制车辆放行。
 */
public final class ExteriorHelmet {
    public static final String WORN = "WORN";
    public static final String SUSPECTED_NO_HELMET = "SUSPECTED_NO_HELMET";
    public static final String UNKNOWN = "UNKNOWN";

    private static final int REQUIRED_FRAMES = 3;
    private static final long MAX_GAP_MS = 1000;
    private final boolean fixedSinglePerson;
    private long lastFrameMs = -1, lastSampleMs = -1;
    private int sampleWidth, sampleHeight, streak;
    private String candidate = UNKNOWN;

    public ExteriorHelmet() {
        this(false);
    }

    /** 仅在固定取景、保证单人入位时传 true，允许上半画面单帽框作为证据。 */
    public ExteriorHelmet(boolean fixedSinglePerson) {
        this.fixedSinglePerson = fixedSinglePerson;
    }

    public void reset() {
        lastFrameMs = lastSampleMs = -1;
        sampleWidth = sampleHeight = streak = 0;
        candidate = UNKNOWN;
    }

    /**
     * frameMs 为单调递增的原始采样毫秒。boxes 为 helmet11 经 NMS 后的原图像素框。
     * null 代表本帧未执行推理，不累加证据。空列表代表推理未检出，立即回到未知。
     * 间隔超过一秒、分辨率改变或证据冲突后，需重新取得连续三帧一致结论。
     */
    public String update(long frameMs, int width, int height, List<Box> boxes) {
        if (frameMs < 0 || width <= 0 || height <= 0) {
            reset();
            return UNKNOWN;
        }
        if (frameMs <= lastFrameMs) return result();
        if (lastSampleMs >= 0 && (frameMs - lastSampleMs > MAX_GAP_MS
                || width != sampleWidth || height != sampleHeight)) {
            reset();
        }
        lastFrameMs = frameMs;
        if (boxes == null) return result();
        lastSampleMs = frameMs;
        sampleWidth = width;
        sampleHeight = height;
        String next = decide(width, height, boxes);
        streak = next.equals(candidate) ? Math.min(streak + 1, REQUIRED_FRAMES) : 1;
        candidate = next;
        return result();
    }

    private String result() {
        return streak >= REQUIRED_FRAMES ? candidate : UNKNOWN;
    }

    private String decide(int width, int height, List<Box> boxes) {
        Box person = null, head = null, helmet = null;
        for (Box box : boxes) {
            if (box == null || box.label == null) return UNKNOWN;
            if (box.confidence < 0.30f) continue;
            if (!("person".equals(box.label) || "head".equals(box.label)
                    || "helmet".equals(box.label))) continue;
            // 边缘截断、无效坐标或同类多个目标均无法可靠配对。
            if (!(box.confidence <= 1f && box.x1 > 2 && box.y1 > 2
                    && box.x2 < width - 2 && box.y2 < height - 2
                    && box.x1 < box.x2 && box.y1 < box.y2)) return UNKNOWN;
            switch (box.label) {
                case "person":
                    if (person != null) return UNKNOWN;
                    person = box;
                    break;
                case "head":
                    if (head != null) return UNKNOWN;
                    head = box;
                    break;
                case "helmet":
                    if (helmet != null) return UNKNOWN;
                    helmet = box;
                    break;
            }
        }
        if (helmet == null) {
            if (head == null || (person == null && head.y2 - head.y1 < 12)) return UNKNOWN;
            return SUSPECTED_NO_HELMET;
        }
        if (head != null && coversHead(helmet, head)) return WORN;
        if (person == null) {
            if (head != null) return SUSPECTED_NO_HELMET;
            return fixedSinglePerson && centerY(helmet) <= height * 0.5f ? WORN : UNKNOWN;
        }
        float margin = (person.x2 - person.x1) * 0.10f;
        boolean onTop = centerX(helmet) >= person.x1 - margin
                && centerX(helmet) <= person.x2 + margin
                && centerY(helmet) <= person.y1 + (person.y2 - person.y1) * 0.35f;
        if (onTop) return head == null ? WORN : UNKNOWN;
        return head == null ? UNKNOWN : SUSPECTED_NO_HELMET;
    }

    private static float centerX(Box b) { return (b.x1 + b.x2) * 0.5f; }
    private static float centerY(Box b) { return (b.y1 + b.y2) * 0.5f; }

    private static boolean coversHead(Box hat, Box head) {
        float w = head.x2 - head.x1, h = head.y2 - head.y1;
        float overlap = Math.max(0f, Math.min(head.x2, hat.x2) - Math.max(head.x1, hat.x1))
                * Math.max(0f, Math.min(head.y2, hat.y2) - Math.max(head.y1, hat.y1));
        float union = w * h + (hat.x2 - hat.x1) * (hat.y2 - hat.y1) - overlap;
        if (overlap / union > 0.40f) return true;
        return centerX(hat) >= head.x1 - w * 0.25f && centerX(hat) <= head.x2 + w * 0.25f
                && centerY(hat) >= head.y1 - h * 0.25f && centerY(hat) <= head.y2 + h * 0.25f;
    }
}
