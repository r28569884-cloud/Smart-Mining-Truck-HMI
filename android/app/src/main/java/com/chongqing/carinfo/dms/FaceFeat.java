package com.chongqing.carinfo.dms;

import java.util.List;

/**
 * 人脸关键点 → 疲劳三判据特征（对照实验9-3 教案 cell 6）：
 * <ul>
 *   <li>EAR 眼睛开合度 = (上下两点对距离和) / (2 × 眼宽)，教案 eye_aspect_ratio()</li>
 *   <li>MAR 嘴巴开合度 = 内唇上下距 / (2 × 嘴角距)，教案 mouth_aspect_ratio()</li>
 *   <li>P 低头量 = (下巴y - 眼线y) / 脸宽；Y 偏头量 = (鼻尖x - 脸中心x) / 脸宽，
 *       教案 head_pose_proxies()，都除以脸宽与远近无关</li>
 * </ul>
 * Python 用 dlib 68 点，端上用 MediaPipe FaceLandmarker 478 点，索引不同但几何定义一致，
 * 因此教案阈值（EAR 0.21/0.26、MAR 0.60、P±0.05、Y±0.06）可直接沿用。
 */
public final class FaceFeat {

    // MediaPipe FaceMesh 关键点索引
    private static final int R_OUT = 33, R_IN = 133, R_UP1 = 159, R_UP2 = 158, R_DN1 = 145, R_DN2 = 153;
    private static final int L_IN = 362, L_OUT = 263, L_UP1 = 386, L_UP2 = 385, L_DN1 = 374, L_DN2 = 380;
    private static final int LIP_UP = 13, LIP_DN = 14, MOUTH_L = 61, MOUTH_R = 291;
    private static final int CHIN = 152, NOSE = 4, FACE_L = 234, FACE_R = 454;
    private static final int[] EYE_RING = {33, 133, 159, 145, 362, 263, 386, 374};

    private FaceFeat() {
    }

    /**
     * @param pts 归一化关键点 {x, y}（0~1），来自 FaceLandmarkerResult.faceLandmarks().get(0)
     * @return {ear, mar, P, Y}，像素口径计算；无脸调用方直接传 null
     */
    public static float[] compute(List<float[]> pts, int w, int h) {
        if (pts == null || pts.isEmpty() || pts.size() <= FACE_R) {
            return null;
        }
        float fw = w, fh = h;
        float xRout = pts.get(R_OUT)[0] * fw, yRout = pts.get(R_OUT)[1] * fh;
        float xRin = pts.get(R_IN)[0] * fw, yRin = pts.get(R_IN)[1] * fh;
        float xLin = pts.get(L_IN)[0] * fw, yLin = pts.get(L_IN)[1] * fh;
        float xLout = pts.get(L_OUT)[0] * fw, yLout = pts.get(L_OUT)[1] * fh;

        // ---- EAR（教案：两眼取平均）----
        float earR = (dist(pts, R_UP1, R_DN1, fw, fh) + dist(pts, R_UP2, R_DN2, fw, fh))
                / (2f * dist(pts, R_OUT, R_IN, fw, fh) + 1e-6f);
        float earL = (dist(pts, L_UP1, L_DN1, fw, fh) + dist(pts, L_UP2, L_DN2, fw, fh))
                / (2f * dist(pts, L_IN, L_OUT, fw, fh) + 1e-6f);
        float ear = (earR + earL) / 2f;

        // ---- MAR（内唇中心上下距 / 嘴角距；与 dlib 教案口径实测比例 ≈0.88）----
        float mouthW = dist(pts, MOUTH_L, MOUTH_R, fw, fh) + 1e-6f;
        float mar = dist(pts, LIP_UP, LIP_DN, fw, fh) / mouthW;

        // ---- 头姿 P / Y（教案：除以脸宽）----
        float faceW = Math.abs(pts.get(FACE_L)[0] * fw - pts.get(FACE_R)[0] * fw) + 1e-6f;
        float eyeMidY = 0;
        for (int idx : EYE_RING) {
            eyeMidY += pts.get(idx)[1] * fh;
        }
        eyeMidY /= EYE_RING.length;
        float p = (pts.get(CHIN)[1] * fh - eyeMidY) / faceW;
        float y = (pts.get(NOSE)[0] * fw - (pts.get(FACE_L)[0] * fw + pts.get(FACE_R)[0] * fw) / 2f) / faceW;

        return new float[]{ear, mar, p, y};
    }

    private static float dist(List<float[]> pts, int a, int b, float fw, float fh) {
        float dx = (pts.get(a)[0] - pts.get(b)[0]) * fw;
        float dy = (pts.get(a)[1] - pts.get(b)[1]) * fh;
        return (float) Math.sqrt(dx * dx + dy * dy);
    }
}
