package com.chongqing.carinfo.dms;

import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.nio.FloatBuffer;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.List;

import ai.onnxruntime.OnnxTensor;
import ai.onnxruntime.OrtEnvironment;
import ai.onnxruntime.OrtSession;

/**
 * YOLOv8 ONNX 推理封装（CPU，单模型实例非线程安全，调用方需串行）。
 * <p>
 * 预处理与 ultralytics 一致：letterbox 到正方形（灰边 114）+ /255 + RGB + CHW。
 * 输出张量为 [1, 4+nc, N]，无需 Objectness（v8 与 v5 的区别）。
 */
public class YoloDetector implements AutoCloseable {

    /** letterbox 填充色，与 ultralytics 默认一致 */
    private static final int PAD_COLOR = 114;

    private final OrtEnvironment env;
    private final OrtSession session;
    private final String inputName;
    private final int size;
    private final String[] labels;

    private final Bitmap letterboxBmp;
    private final int[] pixels;
    private final float[] inputBuf;

    // 最近一次预处理的几何参数，用于把输出框还原到原图坐标
    private float scale = 1f;
    private float padX = 0f;
    private float padY = 0f;

    public static YoloDetector create(Context ctx, String assetName, String[] labels, int size)
            throws Exception {
        byte[] model = readAsset(ctx, assetName);
        OrtEnvironment env = OrtEnvironment.getEnvironment();
        OrtSession.SessionOptions opts = new OrtSession.SessionOptions();
        opts.setIntraOpNumThreads(Math.max(2, Math.min(4, Runtime.getRuntime().availableProcessors())));
        opts.setOptimizationLevel(OrtSession.SessionOptions.OptLevel.ALL_OPT);
        OrtSession session = env.createSession(model, opts);
        return new YoloDetector(env, session, labels, size);
    }

    private YoloDetector(OrtEnvironment env, OrtSession session, String[] labels, int size) {
        this.env = env;
        this.session = session;
        this.labels = labels;
        this.size = size;
        this.inputName = session.getInputNames().iterator().next();
        this.letterboxBmp = Bitmap.createBitmap(size, size, Bitmap.Config.ARGB_8888);
        this.pixels = new int[size * size];
        this.inputBuf = new float[3 * size * size];
    }

    private static byte[] readAsset(Context ctx, String name) throws Exception {
        try (InputStream is = ctx.getAssets().open(name);
             ByteArrayOutputStream bos = new ByteArrayOutputStream()) {
            byte[] buf = new byte[64 * 1024];
            int n;
            while ((n = is.read(buf)) > 0) {
                bos.write(buf, 0, n);
            }
            return bos.toByteArray();
        }
    }

    /** 预处理：letterbox 到 size×size，输出 CHW 归一化浮点 */
    private void preprocess(Bitmap src) {
        int w = src.getWidth();
        int h = src.getHeight();
        scale = Math.min(size / (float) w, size / (float) h);
        int nw = Math.max(1, Math.round(w * scale));
        int nh = Math.max(1, Math.round(h * scale));
        padX = (size - nw) * 0.5f;
        padY = (size - nh) * 0.5f;

        Canvas canvas = new Canvas(letterboxBmp);
        canvas.drawColor(Color.rgb(PAD_COLOR, PAD_COLOR, PAD_COLOR));
        Paint paint = new Paint(Paint.FILTER_BITMAP_FLAG);
        canvas.drawBitmap(src, null,
                new android.graphics.RectF(padX, padY, padX + nw, padY + nh), paint);

        letterboxBmp.getPixels(pixels, 0, size, 0, 0, size, size);

        final int plane = size * size;
        final float inv = 1f / 255f;
        Arrays.fill(inputBuf, PAD_COLOR * inv);
        for (int i = 0; i < pixels.length; i++) {
            int c = pixels[i];
            inputBuf[i] = ((c >> 16) & 0xFF) * inv;          // R
            inputBuf[plane + i] = ((c >> 8) & 0xFF) * inv;   // G
            inputBuf[2 * plane + i] = (c & 0xFF) * inv;      // B
        }
    }

    /**
     * 同步推理一张图。
     *
     * @param src     原始帧（相机预览帧，通常 640×480 或 1280×720）
     * @param confTh  置信度阈值
     * @param iouTh   NMS IoU 阈值
     */
    public List<Detection> detect(Bitmap src, float confTh, float iouTh) throws Exception {
        preprocess(src);

        long[] shape = new long[]{1, 3, size, size};
        OnnxTensor input = OnnxTensor.createTensor(env, FloatBuffer.wrap(inputBuf), shape);
        List<Detection> raw = new ArrayList<>();
        try (OrtSession.Result result =
                     session.run(Collections.singletonMap(inputName, input))) {
            float[][][] out = (float[][][]) result.get(0).getValue();
            raw.addAll(postprocess(out[0], confTh));
        } finally {
            input.close();
        }
        return nms(raw, iouTh);
    }

    /** out 形状 [4+nc, N]，前 4 行是 cx,cy,w,h（已按 size 尺度） */
    private List<Detection> postprocess(float[][] out, float confTh) {
        int channels = out.length;
        int num = out[0].length;
        int nc = channels - 4;
        List<Detection> list = new ArrayList<>();
        float invScale = 1f / scale;

        for (int i = 0; i < num; i++) {
            int best = -1;
            float bestScore = 0f;
            for (int c = 0; c < nc; c++) {
                float v = out[4 + c][i];
                if (v > bestScore) {
                    bestScore = v;
                    best = c;
                }
            }
            if (best < 0 || bestScore < confTh) {
                continue;
            }
            float cx = out[0][i];
            float cy = out[1][i];
            float w = out[2][i];
            float h = out[3][i];
            float x1 = (cx - w * 0.5f - padX) * invScale;
            float y1 = (cy - h * 0.5f - padY) * invScale;
            float x2 = (cx + w * 0.5f - padX) * invScale;
            float y2 = (cy + h * 0.5f - padY) * invScale;
            String label = best < labels.length ? labels[best] : ("cls" + best);
            list.add(new Detection(best, label, bestScore, x1, y1, x2, y2));
        }
        return list;
    }

    /** 逐类 NMS */
    private List<Detection> nms(List<Detection> dets, float iouTh) {
        List<Detection> keep = new ArrayList<>();
        List<Detection> sorted = new ArrayList<>(dets);
        sorted.sort((a, b) -> Float.compare(b.confidence, a.confidence));
        boolean[] removed = new boolean[sorted.size()];
        for (int i = 0; i < sorted.size(); i++) {
            if (removed[i]) {
                continue;
            }
            Detection a = sorted.get(i);
            keep.add(a);
            for (int j = i + 1; j < sorted.size(); j++) {
                if (removed[j]) {
                    continue;
                }
                Detection b = sorted.get(j);
                if (a.classId == b.classId && iou(a, b) > iouTh) {
                    removed[j] = true;
                }
            }
        }
        return keep;
    }

    private static float iou(Detection a, Detection b) {
        float x1 = Math.max(a.x1, b.x1);
        float y1 = Math.max(a.y1, b.y1);
        float x2 = Math.min(a.x2, b.x2);
        float y2 = Math.min(a.y2, b.y2);
        float iw = Math.max(0f, x2 - x1);
        float ih = Math.max(0f, y2 - y1);
        float inter = iw * ih;
        float union = a.area() + b.area() - inter;
        return union <= 0f ? 0f : inter / union;
    }

    public int inputSize() {
        return size;
    }

    @Override
    public void close() {
        try {
            session.close();
        } catch (Exception ignored) {
        }
    }
}
