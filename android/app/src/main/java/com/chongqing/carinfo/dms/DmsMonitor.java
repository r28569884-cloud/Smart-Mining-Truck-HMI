package com.chongqing.carinfo.dms;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

/**
 * 车内安全业务判定（纯逻辑，不依赖 Android 控件，方便按 Python 逻辑逐条对照）。
 * <p>
 * 三个模块的时间常量、阈值全部对齐实训代码：
 * <ul>
 *   <li>疲劳：实验9-3 教案完整流水线 —— EAR/MAR/头姿三判据 → 迟滞+漏检保持+最短持续门控
 *       → 重叠事件并片 → 规则表定级（单类 L1 / 组合 L2 / 闭眼&gt;0.5s L2 / &gt;1.5s L3 /
 *       60s 内 3 次 L2 升 L3）。特征由 MediaPipe FaceLandmarker 提供，见 {@link FaceFeat}，
 *       门控与分级见 {@link FatigueGate}</li>
 *   <li>行为：实验9-6 的 summarize()（闭眼 / 抽烟 / 用手机 / 未见安全带）</li>
 *   <li>遗留物：实验9-4 的三条件状态机（人不在 ∧ 物品在 ∧ 持续 10 s）</li>
 * </ul>
 */
public class DmsMonitor {

    // ---------------- 参数表（对应 Python 的 CFG） ----------------
    // 疲劳判定参数已迁移至 FatigueGate（严格对照实验9-3 教案 CFG），此处保留遗留物/行为参数

    /** 遗留物：人离场持续多久报警（实验9-4 的 T_LEAVE_SEC） */
    public static final float ITEM_LEAVE_SEC = 10.0f;
    /** 物品信号保持（实验9-4 的 ITEM_HOLD_SEC） */
    public static final float ITEM_HOLD_SEC = 2.0f;

    /** 行为防抖：连续命中帧数 */
    public static final int BEHAVIOR_STREAK = 5;
    /** 行为告警保持时长 */
    public static final long BEHAVIOR_HOLD_MS = 4_000L;

    /** 遗留物 ROI（画面比例：左 上 右 下），对应实验9-4 的 ROI_RATIOS */
    public static final float[] ROI = {0.34f, 0.20f, 0.98f, 0.96f};

    public static final String TAG_FATIGUE = "疲劳";
    public static final String TAG_SMOKE = "吸烟";
    public static final String TAG_PHONE = "使用手机";
    public static final String TAG_NO_BELT = "未系安全带";
    public static final String TAG_LEFT_ITEM = "遗留物品";

    /** 一条告警 */
    public static class Alarm {
        public final String tag;
        public final String text;
        public final int level;   // 1 注意 / 2 警告 / 3 强警告
        /** 触发判据组合（疲劳用，如"闭眼+打哈欠"），供语音选档 */
        public final String kinds;

        Alarm(String tag, String text, int level) {
            this(tag, text, level, null);
        }

        Alarm(String tag, String text, int level, String kinds) {
            this.tag = tag;
            this.text = text;
            this.level = level;
            this.kinds = kinds;
        }
    }

    private final List<Alarm> alarms = new ArrayList<>();

    /** 疲劳门控状态机（实验9-3 教案流水线） */
    private final FatigueGate gate = new FatigueGate();
    private int fatigueLevel;
    private String fatigueReason = "";
    private float lastEar = -1, lastMar = -1;
    private boolean faceOk;
    /** 疲劳告警保持，避免片段收口只在单帧闪现 */
    private FatigueGate.FatigueAlarm lastFatigueAlarm;
    private long fatigueHoldUntilMs;
    public static final long FATIGUE_HOLD_MS = 4_000L;

    // 行为
    private final Map<String, Integer> streak = new HashMap<>();
    private final Map<String, Long> holdUntil = new HashMap<>();

    // 遗留物
    private long absentSinceMs = -1;
    private long itemSeenMs = -1;
    private boolean leftItemAlarm;

    /**
     * 每帧调用一次。
     *
     * @param dmsDets  5 类模型结果（Open Eye / Closed Eye / Cigarette / Phone / Seatbelt），可为 null
     * @param cocoDets COCO 模型结果（person / backpack / bottle ...），可为 null
     * @param faceFeat {ear, mar, P, Y}，来自 FaceLandmarker；无人脸为 null
     * @param nowMs    当前时间（elapsedRealtime）
     */
    public List<Alarm> update(List<Detection> dmsDets, List<Detection> cocoDets,
                              float[] faceFeat,
                              boolean fatigueOn, boolean behaviorOn, boolean itemOn,
                              long nowMs) {
        return update(dmsDets, cocoDets, faceFeat, fatigueOn, behaviorOn, itemOn, nowMs, 0, 0);
    }

    /** 带图像尺寸的重载：YOLO 输出是像素坐标，需按宽高归一化后与比例 ROI 比较 */
    public List<Alarm> update(List<Detection> dmsDets, List<Detection> cocoDets,
                              float[] faceFeat,
                              boolean fatigueOn, boolean behaviorOn, boolean itemOn,
                              long nowMs, int imageWidth, int imageHeight) {
        alarms.clear();
        if (fatigueOn) {
            updateFatigue(dmsDets, faceFeat, nowMs);
        }
        if (dmsDets != null && behaviorOn) {
            updateBehavior(dmsDets, nowMs);
        }
        if (itemOn && cocoDets != null) {
            updateLeftItem(cocoDets, nowMs, imageWidth, imageHeight);
        }
        return new ArrayList<>(alarms);
    }

    // ---------------- 疲劳三级告警（实验9-3 教案流水线，见 FatigueGate） ----------------
    private void updateFatigue(List<Detection> dets, float[] faceFeat, long now) {
        // YOLO 闭眼兜底：无人脸（侧脸过偏、低头过深）时仍能感知闭眼
        boolean yoloClosed = false;
        if (dets != null) {
            for (Detection d : dets) {
                if ("Closed Eye".equals(d.label)) {
                    yoloClosed = true;
                    break;
                }
            }
        }
        FatigueGate.Result r = gate.update(faceFeat, yoloClosed, now);
        lastEar = r.ear;
        lastMar = r.mar;
        faceOk = r.face;
        if (r.alarm != null) {
            lastFatigueAlarm = r.alarm;
            fatigueHoldUntilMs = now + FATIGUE_HOLD_MS;
        }
        if (lastFatigueAlarm != null && now <= fatigueHoldUntilMs) {
            fatigueLevel = lastFatigueAlarm.level;
            fatigueReason = lastFatigueAlarm.text;
            alarms.add(new Alarm(TAG_FATIGUE, lastFatigueAlarm.text,
                    lastFatigueAlarm.level, lastFatigueAlarm.kinds));
        } else {
            lastFatigueAlarm = null;
            fatigueLevel = 0;
            fatigueReason = "";
        }
    }

    // ---------------- 驾驶员行为 ----------------
    private void updateBehavior(List<Detection> dets, long now) {
        boolean cigarette = false, phone = false, seatbelt = false, eye = false;
        for (Detection d : dets) {
            switch (d.label) {
                case "Cigarette":
                    cigarette = true;
                    break;
                case "Phone":
                    phone = true;
                    break;
                case "Seatbelt":
                    seatbelt = true;
                    break;
                case "Open Eye":
                case "Closed Eye":
                    eye = true;
                    break;
                default:
                    break;
            }
        }
        bump(TAG_SMOKE, cigarette, now);
        bump(TAG_PHONE, phone, now);
        bump(TAG_NO_BELT, eye && !seatbelt, now);

        for (Map.Entry<String, Long> e : holdUntil.entrySet()) {
            if (now <= e.getValue()) {
                String text;
                int level = 2;
                switch (e.getKey()) {
                    case TAG_SMOKE:
                        text = "请不要抽烟";
                        break;
                    case TAG_PHONE:
                        text = "请不要使用手机";
                        break;
                    case TAG_NO_BELT:
                        text = "未检测到安全带，请系好安全带";
                        level = 1;
                        break;
                    default:
                        text = e.getKey();
                        break;
                }
                alarms.add(new Alarm(e.getKey(), text, level));
            }
        }
    }

    private void bump(String tag, boolean hit, long now) {
        int n = hit ? streak.getOrDefault(tag, 0) + 1 : 0;
        streak.put(tag, n);
        if (n >= BEHAVIOR_STREAK) {
            holdUntil.put(tag, now + BEHAVIOR_HOLD_MS);
            streak.put(tag, 0);
        }
    }

    // ---------------- 遗留物品 ----------------
    private void updateLeftItem(List<Detection> dets, long now, int imageWidth, int imageHeight) {
        boolean personIn = false, itemIn = false;
        // 矿泉水瓶：COCO 的 bottle(39)，界面显示为"水瓶"，命中后用专属语音提醒
        boolean waterBottleIn = false;
        for (Detection d : dets) {
            // 矿泉水瓶不受 ROI 限制：全画面检出即提示（d.classId 39 / label "bottle"）
            if (d.classId == 39 || "bottle".equals(d.label)) {
                waterBottleIn = true;
            }
            // YOLO 输出为像素坐标，ROI 是画面比例，先归一化再比较
            float cx = d.cx(), cy = d.cy();
            if (imageWidth > 0 && imageHeight > 0) {
                cx /= imageWidth;
                cy /= imageHeight;
            }
            boolean inRoi = cx >= ROI[0] && cx <= ROI[2] && cy >= ROI[1] && cy <= ROI[3];
            if (!inRoi) {
                continue;
            }
            if ("person".equals(d.label)) {
                personIn = true;
            } else if (isItemClass(d.classId)) {
                itemIn = true;
            }
        }
        // 矿泉水瓶（bottle/水瓶）：检出即提示，不要求驾驶员离场、不要求持续10秒。
        // 每帧都产出告警，重复间隔由 AlarmVoice 对 f_item_water 的 2s 冷却控制。
        if (waterBottleIn) {
            alarms.add(new Alarm(TAG_LEFT_ITEM,
                    "检测到遗留矿泉水瓶（水瓶），请注意拿走，避免滚落影响驾驶",
                    3, "f_item_water"));
        }

        if (itemIn) {
            itemSeenMs = now;
        }
        boolean itemHold = itemSeenMs > 0 && now - itemSeenMs <= ITEM_HOLD_SEC * 1000;

        if (personIn || !itemHold) {
            absentSinceMs = -1;
            leftItemAlarm = false;
            return;
        }
        if (absentSinceMs < 0) {
            absentSinceMs = now;
        }
        float wait = (now - absentSinceMs) / 1000f;
        if (wait >= ITEM_LEAVE_SEC) {
            leftItemAlarm = true;
            // 水瓶已改为检出即提示（见上），此处只处理其它遗留物，避免重复告警
            if (!waterBottleIn) {
                alarms.add(new Alarm(TAG_LEFT_ITEM,
                        String.format("检测到遗留物品，驾驶员已离车 %.0fs", wait), 3));
            }
        }
    }

    /** COCO 中与"遗留物"相关的类别，对齐实验9-4 的 ITEM_IDS */
    private static boolean isItemClass(int id) {
        switch (id) {
            case 24:  // backpack
            case 25:  // umbrella
            case 26:  // handbag
            case 28:  // suitcase
            case 39:  // bottle
            case 41:  // cup
            case 63:  // laptop
            case 67:  // cell phone
            case 73:  // book
                return true;
            default:
                return false;
        }
    }

    public void reset() {
        gate.reset();
        fatigueLevel = 0;
        fatigueReason = "";
        lastEar = lastMar = -1;
        faceOk = false;
        lastFatigueAlarm = null;
        fatigueHoldUntilMs = 0;
        streak.clear();
        holdUntil.clear();
        absentSinceMs = -1;
        itemSeenMs = -1;
        leftItemAlarm = false;
        alarms.clear();
    }

    public int getFatigueLevel() {
        return fatigueLevel;
    }

    public String getFatigueReason() {
        return fatigueReason;
    }

    /** 实时 EAR/MAR，供界面诊断显示 */
    public float getLastEar() {
        return lastEar;
    }

    public float getLastMar() {
        return lastMar;
    }

    /** 上一帧是否检出人脸 */
    public boolean isFaceOk() {
        return faceOk;
    }

    public boolean isLeftItemAlarm() {
        return leftItemAlarm;
    }
}
