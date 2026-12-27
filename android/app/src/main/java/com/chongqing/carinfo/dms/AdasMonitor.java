package com.chongqing.carinfo.dms;

import java.util.ArrayList;
import java.util.List;

/**
 * 车外安全业务判定（纯逻辑，不依赖 Android 控件）。
 * <p>
 * 对 AI_CAR_OUT 六个实验去重后的四项功能：
 * <ul>
 *   <li>多目标风险预警（实验10-4/10-5 车外多目标 ADAS）：9 类模型一次前向，
 *       "类别风险 + 画面位置（下 1/3 近距升级）"融合出一条告警等级 —— adas_detect.py 的 detect()/fuse()</li>
 *   <li>行人测距报警（实验10-3 单目测距）：框高法 d = f·H/h，
 *       person/animal 先验高度见 CLASS_HEIGHT_M，行人/动物按距离分三级</li>
 *   <li>头盔佩戴检测（实验10-5 安全帽）：helmet/head/person + IoU 去重，
 *       head 未被 helmet 覆盖(IoU&lt;0.4) 即违规</li>
 *   <li>TTC 碰撞预警（实验10-4 TTC 分级）：TTC = (1/h)/(-d(1/h)/dt)，尺度不变；
 *       窗口 9 帧线性拟合 + 迟滞，阈值 2.5/1.5/0.8s</li>
 * </ul>
 * 去重说明：实验10-1 行人检测与 10-2 目标跟踪的功能已并入上面四项
 * （行人由 ADAS 模型直接检出，跟踪由 TTC 的时序拟合承担），不再单列。
 */
public class AdasMonitor {

    // ---------------- ADAS 9 类（与 train.py 完全一致，顺序不能改） ----------------
    public static final String[] ADAS_NAMES = {
            "pedestrian", "pothole", "vehicle", "animal",
            "speed_breaker", "left_hand_curve", "right_hand_curve", "bridge_ahead", "name_board"};
    public static final String[] ADAS_CN = {
            "行人", "坑洞", "车辆", "动物", "减速带", "左弯道", "右弯道", "桥梁", "店招"};
    /** 类别风险：3 危险 / 2 注意 / 1 提示 / 0 无 */
    public static final int[] ADAS_RISK = {3, 2, 2, 3, 1, 1, 1, 1, 0};

    // ---------------- 头盔 3 类 ----------------
    public static final String[] HELMET_NAMES = {"helmet", "head", "person"};
    /** head 与 helmet 的 IoU 去重阈值（helmet_detect.py 的 IOU_DEDUP） */
    public static final float IOU_DEDUP = 0.4f;

    // ---------------- 单目测距（实验10-3 框高法） ----------------
    /** 焦距近似：f ≈ 0.8 × 图像宽（普通手机/平板 FOV≈64°，误差进入距离比例，可标定替换） */
    public static final float F_RATIO = 0.8f;
    /** 真实高度先验（实验10-3 CLASS_HEIGHT_M 摘录 + 动物经验值） */
    private static final float H_PERSON = 1.65f;
    private static final float H_VEHICLE = 1.50f;
    private static final float H_ANIMAL = 0.60f;
    /** 行人/动物距离分级（米）：<5 强警告 / <10 警告 / <20 注意 */
    public static final float D_L3 = 5f, D_L2 = 10f, D_L1 = 20f;

    // ---------------- TTC（实验10-4） ----------------
    public static final float TTC_L1 = 2.5f, TTC_L2 = 1.5f, TTC_L3 = 0.8f;
    private static final int TTC_WIN = 9;
    private static final float TTC_DL_UP = 0.1f, TTC_DL_DN = 0.3f;

    // ---------------- 语音档位（对应 assets/voice 文件名） ----------------
    public static final String VK_ADAS_PED = "f_adas_ped";
    public static final String VK_ADAS_ANIMAL = "f_adas_animal";
    public static final String VK_ADAS_POTHOLE = "f_adas_pothole";
    public static final String VK_ADAS_ROAD = "f_adas_road";
    public static final String VK_PED_CLOSE = "f_ped_close";
    public static final String VK_HELMET_NO = "f_helmet_no";
    public static final String VK_TTC_1 = "f_ttc_l1";
    public static final String VK_TTC_2 = "f_ttc_l2";
    public static final String VK_TTC_3 = "f_ttc_l3";

    // TTC 运行态
    private final List<Float> ttcTs = new ArrayList<>();
    private final List<Float> ttcHs = new ArrayList<>();
    private int ttcLevel;

    public void reset() {
        ttcTs.clear();
        ttcHs.clear();
        ttcLevel = 0;
    }

    /**
     * 每帧推进一次。
     *
     * @param adasDets   9 类模型结果，可为 null（未跑该帧）
     * @param helmetDets 头盔模型结果，可为 null
     * @param imgW/imgH  送入画面尺寸（测距用）
     */
    public List<DmsMonitor.Alarm> update(List<Detection> adasDets, List<Detection> helmetDets,
                                         int imgW, int imgH,
                                         boolean adasOn, boolean pedDistOn,
                                         boolean helmetOn, boolean ttcOn,
                                         long nowMs) {
        List<DmsMonitor.Alarm> out = new ArrayList<>();

        if (adasDets != null && (adasOn || pedDistOn)) {
            Detection top = fuseTop(adasDets, imgH);

            // ---- 多目标风险预警（adas_detect.py fuse）----
            if (adasOn && top != null) {
                int risk = riskOf(top, imgH);
                String vk = voiceKeyOf(top.label);
                String cn = cnOf(top.label);
                String text;
                if (risk >= 3) {
                    text = cn + " · 危险，请减速避让";
                } else if (risk == 2) {
                    text = cn + " · 注意，请减速";
                } else {
                    text = cn + " · 前方提示";
                }
                out.add(new DmsMonitor.Alarm("车外风险", text, risk, vk));
            }

            // ---- 行人测距报警（实验10-3 框高法）----
            if (pedDistOn) {
                Detection near = nearestPersonOrAnimal(adasDets, imgW);
                if (near != null) {
                    float dist = rangeByHeight(near, imgW);
                    if (dist > 0) {
                        int lv;
                        String vk;
                        if (dist < D_L3) {
                            lv = 3;
                            vk = VK_PED_CLOSE;
                        } else if (dist < D_L2) {
                            lv = 2;
                            vk = VK_ADAS_PED;
                        } else if (dist < D_L1) {
                            lv = 1;
                            vk = VK_ADAS_PED;
                        } else {
                            lv = 0;
                            vk = null;
                        }
                        if (lv > 0) {
                            boolean animal = "animal".equals(near.label);
                            String cn = animal ? "动物" : "行人";
                            out.add(new DmsMonitor.Alarm(animal ? "动物测距" : "行人测距",
                                    String.format("%s 约 %.0fm，%s", cn, dist,
                                            lv >= 3 ? "请立即减速" : "请减速避让"),
                                    lv, vk));
                        }
                    }
                }
            }
        }

        // ---- 头盔佩戴检测（helmet_detect.py 判定）----
        if (helmetDets != null && helmetOn) {
            int violation = countNoHelmet(helmetDets);
            if (violation > 0) {
                out.add(new DmsMonitor.Alarm("头盔检测",
                        "检测到 " + violation + " 人未佩戴头盔，请注意",
                        2, VK_HELMET_NO));
            }
        }

        // ---- TTC 碰撞预警（实验10-4，取画面中最大的车辆框）----
        if (adasDets != null && ttcOn) {
            Detection best = largestVehicle(adasDets);
            if (best != null) {
                float ttc = ttcUpdate(best.h(), nowMs / 1000f);
                int lv = ttcStep(ttc);
                if (lv > 0) {
                    String[] names = {"注意车距", "前方车辆接近，请制动", "紧急制动！"};
                    String[] vks = {VK_TTC_1, VK_TTC_2, VK_TTC_3};
                    String ttcTxt = Float.isNaN(ttc) ? "" : String.format("（TTC %.1fs）", ttc);
                    out.add(new DmsMonitor.Alarm("碰撞预警", names[lv - 1] + ttcTxt, lv, vks[lv - 1]));
                }
            }
        }
        return out;
    }

    // ---------------- 融合：取最高风险（近处低风险升一级） ----------------
    private Detection fuseTop(List<Detection> dets, int imgH) {
        Detection top = null;
        int topRisk = 0;
        for (Detection d : dets) {
            int r = riskOf(d, imgH);
            if (r > topRisk) {
                topRisk = r;
                top = d;
            }
        }
        return topRisk > 0 ? top : null;
    }

    private int riskOf(Detection d, int imgH) {
        int idx = indexOf(ADAS_NAMES, d.label);
        if (idx < 0) {
            return 0;
        }
        int r = ADAS_RISK[idx];
        // adas_detect.py：框底边落在画面下 1/3（近处）且风险 ≤2 时升一级
        if (d.y2 > imgH * 2f / 3f && r <= 2) {
            r++;
        }
        return Math.min(r, 3);
    }

    private static String voiceKeyOf(String label) {
        switch (label) {
            case "pedestrian":
                return VK_ADAS_PED;
            case "animal":
                return VK_ADAS_ANIMAL;
            case "pothole":
                return VK_ADAS_POTHOLE;
            default:
                return VK_ADAS_ROAD;
        }
    }

    private static String cnOf(String label) {
        int i = indexOf(ADAS_NAMES, label);
        return i >= 0 ? ADAS_CN[i] : label;
    }

    // ---------------- 测距：框高法 d = f·H/h ----------------
    private Detection nearestPersonOrAnimal(List<Detection> dets, int imgW) {
        Detection best = null;
        float bestDist = Float.MAX_VALUE;
        for (Detection d : dets) {
            float h = d.h();
            if (h < imgW * 0.04f) {
                continue; // 框太小的远处目标跳过（噪声大）
            }
            float dist = rangeByHeight(d, imgW);
            if (dist > 0 && dist < bestDist) {
                bestDist = dist;
                best = d;
            }
        }
        return best;
    }

    private float rangeByHeight(Detection d, int imgW) {
        Float hReal = heightOf(d.label);
        if (hReal == null) {
            return -1;
        }
        float f = F_RATIO * imgW;
        return f * hReal / d.h();
    }

    private static Float heightOf(String label) {
        switch (label) {
            case "pedestrian":
                return H_PERSON;
            case "vehicle":
                return H_VEHICLE;
            case "animal":
                return H_ANIMAL;
            default:
                return null;
        }
    }

    // ---------------- 头盔：head 未被 helmet 覆盖即违规 ----------------
    private int countNoHelmet(List<Detection> dets) {
        List<Detection> heads = new ArrayList<>();
        List<Detection> helmets = new ArrayList<>();
        for (Detection d : dets) {
            if ("head".equals(d.label)) {
                heads.add(d);
            } else if ("helmet".equals(d.label)) {
                helmets.add(d);
            }
        }
        int violation = 0;
        for (Detection head : heads) {
            boolean dup = false;
            for (Detection helmet : helmets) {
                if (iou(head, helmet) > IOU_DEDUP) {
                    dup = true;
                    break;
                }
            }
            if (!dup) {
                violation++;
            }
        }
        return violation;
    }

    private static float iou(Detection a, Detection b) {
        float x1 = Math.max(a.x1, b.x1), y1 = Math.max(a.y1, b.y1);
        float x2 = Math.min(a.x2, b.x2), y2 = Math.min(a.y2, b.y2);
        float inter = Math.max(0f, x2 - x1) * Math.max(0f, y2 - y1);
        float ua = a.area() + b.area() - inter;
        return ua > 0 ? inter / ua : 0f;
    }

    // ---------------- TTC：1/h 线性拟合 + 迟滞 ----------------
    /** 教案只对"会撞上的车辆类"算 TTC（car/truck/bus/motorcycle…），数据集里统一标成 vehicle */
    private Detection largestVehicle(List<Detection> dets) {
        Detection best = null;
        for (Detection d : dets) {
            if ("vehicle".equals(d.label)) {
                if (best == null || d.h() > best.h()) {
                    best = d;
                }
            }
        }
        return best;
    }

    /** 教案 TTCEstimator：1/h 对时间做窗口线性拟合，斜率反推 TTC（尺度不变） */
    private float ttcUpdate(float h, float tSec) {
        if (h < 5) {
            return Float.NaN;
        }
        ttcTs.add(tSec);
        ttcHs.add(h);
        if (ttcTs.size() > TTC_WIN) {
            ttcTs.remove(0);
            ttcHs.remove(0);
        }
        int n = ttcTs.size();
        if (n < 4) {
            return Float.NaN;
        }
        float t0 = ttcTs.get(n - 1);
        float sx = 0, sy = 0, sxx = 0, sxy = 0;
        for (int i = 0; i < n; i++) {
            float x = ttcTs.get(i) - t0;
            float y = 1000f / ttcHs.get(i); // 放大 1e3 改善数值条件（教案同款）
            sx += x;
            sy += y;
            sxx += x * x;
            sxy += x * y;
        }
        float denom = n * sxx - sx * sx;
        if (Math.abs(denom) < 1e-6f) {
            return Float.NaN;
        }
        float k = (n * sxy - sx * sy) / denom / 1000f; // d(1/h)/dt，单位 1/s
        if (k >= -1e-12f) {
            return Float.NaN; // 在远离，不算接近
        }
        return (1f / ttcHs.get(n - 1)) / (-k);
    }

    /** 教案 Hysteresis：升档要多快 0.1s，降档要多慢 0.4s，防阈值抖动 */
    private int ttcStep(float ttc) {
        if (Float.isNaN(ttc)) {
            return ttcLevel;
        }
        float[] ups = {TTC_L1, TTC_L2, TTC_L3};
        float[] dns = {TTC_L1 + TTC_DL_DN + 0.1f, TTC_L2 + TTC_DL_DN + 0.1f, TTC_L3 + TTC_DL_DN + 0.1f};
        while (ttcLevel < 3 && ttc < ups[ttcLevel] - TTC_DL_UP) {
            ttcLevel++;
        }
        while (ttcLevel > 0 && ttc > dns[ttcLevel - 1]) {
            ttcLevel--;
        }
        return ttcLevel;
    }

    private static int indexOf(String[] arr, String s) {
        for (int i = 0; i < arr.length; i++) {
            if (arr[i].equals(s)) {
                return i;
            }
        }
        return -1;
    }
}
