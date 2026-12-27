package com.chongqing.carinfo.dms;

import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Set;

/**
 * 疲劳三级告警状态机 —— 逐条对照实验9-3 教案实现（流式版）。
 * <p>
 * 教案流水线：三判据（EAR/MAR/头姿）→ 门控三件套（迟滞双阈值 + 漏检保持 + 最短持续时间）
 * → 同类事件合并 → 重叠事件合成"行为片段" → 规则表定级。
 * <p>
 * 教案分级规则表（cell 18）：
 * <pre>
 *   片段内只有 1 类事件          → L1 注意
 *   片段内出现 ≥2 类事件（组合） → L2 警告
 *   闭眼持续 > 0.5s             → L2 警告
 *   闭眼持续 > 1.5s（微睡眠）    → L3 强警告
 *   60s 内出现 3 次 L2          → 升 L3
 * </pre>
 * 门控参数（教案 CFG）：EAR 迟滞 0.21/0.26；MAR 进入 0.60、退出需连续 3 帧回落；
 * 头姿偏离个人基线 5%/6%；漏检保持 6 帧；最短持续 闭眼 0.2s / 哈欠 1.0s / 低头 0.2s。
 * 教案按 30fps 写帧数，此处按教案要求换算成"秒"定义，与帧率无关。
 * <p>
 * 端上补充：人脸关键点检不到时，用 YOLO 的 Closed Eye 类做闭眼兜底信号。
 */
public class FatigueGate {

    // ---------------- 判据阈值（教案 CFG，按 MediaPipe 口径换算） ----------------
    /** EAR：教案 0.21/0.26，MediaPipe 口径实测睁眼 0.32±0.04、闭眼 0.08，可直接沿用 */
    public static final float EAR_ENTER = 0.21f;
    public static final float EAR_EXIT = 0.26f;
    /**
     * MAR：教案 dlib 口径 0.60；同一视频实测 dlib 峰值 0.23 ↔ MediaPipe 0.202（比例 0.88），
     * 故 MediaPipe 口径等价阈值取 0.50。
     */
    public static final float MAR_ENTER = 0.50f;
    public static final int MAR_EXIT_K = 3;
    /** 头姿：MediaPipe 的脸宽基准更窄，P/Y 数值比 dlib 放大约 4 倍，阈值同步放大 */
    public static final float HEAD_DP = 0.20f;
    public static final float HEAD_DY = 0.20f;

    // ---------------- 门控参数（教案 HOLD/MIN_*，换算成秒/毫秒） ----------------
    public static final long HOLD_MS = 250;
    public static final long MIN_EYE_MS = 200;
    public static final long MIN_YAWN_MS = 1000;
    /** 教案 MIN_HEAD=6 帧(0.2s)；MediaPipe 口径噪声更大，放宽到 0.6s 防误报 */
    public static final long MIN_HEAD_MS = 600;
    public static final long MERGE_GAP_MS = 1000;
    public static final long BASELINE_FRAMES = 40;

    // ---------------- 分级阈值（教案 EYE_L2/L3） ----------------
    public static final float EYE_L2_SEC = 0.5f;
    public static final float EYE_L3_SEC = 1.5f;
    public static final long L2_WINDOW_MS = 60_000;
    public static final int L2_COUNT_TO_L3 = 3;

    /** 一次行为片段全部静默多久后收口定级 */
    private static final long EPISODE_QUIET_MS = 700;

    // 判据类型
    private static final int T_EYE = 0, T_YAWN = 1, T_HEAD = 2;
    private static final String[] T_NAME = {"闭眼", "打哈欠", "低头偏头"};
    private static final long[] MIN_MS = {MIN_EYE_MS, MIN_YAWN_MS, MIN_HEAD_MS};

    /** 一条疲劳告警 */
    public static class FatigueAlarm {
        public final String text;
        public final int level;
        public final String kinds;

        FatigueAlarm(String text, int level, String kinds) {
            this.text = text;
            this.level = level;
            this.kinds = kinds;
        }
    }

    /** 每帧结果：告警（可为 null）+ 实时特征（供界面显示） */
    public static class Result {
        public FatigueAlarm alarm;
        public float ear = -1, mar = -1;
        public boolean face;
    }

    // ---------------- 运行态 ----------------
    private final boolean[] running = new boolean[3];
    private final long[] runStart = new long[3];
    private final long[] lastSeen = new long[3];

    private boolean earActive, marActive, headActive;
    private int marExitK;
    private long lastEarValidMs, lastMarValidMs, lastFaceMs;

    // 个人基线（教案：前 40 个有效帧取中位数）
    private final List<Float> pBase = new ArrayList<>();
    private final List<Float> yBase = new ArrayList<>();
    private float p0 = Float.NaN, y0 = Float.NaN;

    // 当前行为片段内已成型的事件
    private static class Ev {
        final int type;
        final long start, end;

        Ev(int type, long start, long end) {
            this.type = type;
            this.start = start;
            this.end = end;
        }
    }

    private final List<Ev> episode = new ArrayList<>();
    private long lastEventEnd;
    private final List<Long> l2Times = new ArrayList<>();

    /**
     * 每帧推进一次。
     *
     * @param feat       {ear, mar, P, Y}，来自 FaceFeat；无人脸时传 null
     * @param yoloClosed 无人脸兜底：YOLO 检出闭眼（要求连续帧由调用方稳定）
     * @param now        elapsedRealtime
     */
    public Result update(float[] feat, boolean yoloClosed, long now) {
        Result r = new Result();

        boolean eyeSig, yawnSig, headSig;
        if (feat != null) {
            r.face = true;
            r.ear = feat[0];
            r.mar = feat[1];
            lastFaceMs = now;
            lastEarValidMs = now;
            lastMarValidMs = now;

            // --- 闭眼：迟滞双阈值（教案 hysteresis）---
            if (!earActive && feat[0] < EAR_ENTER) {
                earActive = true;
            } else if (earActive && feat[0] > EAR_EXIT) {
                earActive = false;
            }

            // --- 哈欠：进入超阈值，退出需连续 MAR_EXIT_K 帧回落（教案 on_off_events）---
            if (feat[1] > MAR_ENTER) {
                marActive = true;
                marExitK = 0;
            } else if (marActive) {
                marExitK++;
                if (marExitK >= MAR_EXIT_K) {
                    marActive = false;
                }
            }

            // --- 头姿：偏离个人基线 ---
            collectBaseline(feat[2], feat[3]);
            headSig = headOn(feat[2], feat[3]);
            headActive = headSig;

            eyeSig = earActive;
            yawnSig = marActive;
        } else {
            // 无人脸：漏检保持 HOLD_MS，过期后用 YOLO 闭眼兜底
            boolean hold = now - lastFaceMs <= HOLD_MS;
            eyeSig = hold ? earActive : yoloClosed;
            if (!hold && yoloClosed) {
                earActive = true;
            }
            yawnSig = hold && marActive;
            headSig = false;
            if (!hold) {
                marActive = false;
                headActive = false;
            }
        }

        // --- 每类判据 → 运行段 → 最短持续时间门控 → 事件 ---
        boolean[] sig = {eyeSig, yawnSig, headSig};
        for (int t = 0; t < 3; t++) {
            stepType(t, sig[t], now);
        }

        // --- 实时告警：某判据持续已达最短时长即刻提示 ---
        // 教案是离线逐段定级（片段结束后再判定），实时演示必须提前到"事件成立"这一刻，
        // 否则用户打哈欠 3 秒期间屏幕上什么都没发生。
        FatigueAlarm live = liveGrade(now);
        if (live != null) {
            r.alarm = live;
        }

        // --- 片段收口 → 定级（覆盖实时结果，给出最终级别） ---
        boolean anyRunning = running[0] || running[1] || running[2];
        if (!episode.isEmpty() && !anyRunning && now - lastEventEnd > EPISODE_QUIET_MS) {
            FatigueAlarm fin = gradeEpisode(now);
            if (fin != null) {
                r.alarm = fin;
            }
            episode.clear();
        }
        return r;
    }

    /** 进行中的实时定级：只看当前已成立（时长足够）的判据 */
    private FatigueAlarm liveGrade(long now) {
        Set<Integer> kinds = new HashSet<>();
        float eyeDurSec = 0;
        for (int t = 0; t < 3; t++) {
            if (!running[t]) {
                continue;
            }
            long d = now - runStart[t];
            if (d < MIN_MS[t]) {
                continue;
            }
            kinds.add(t);
            if (t == T_EYE) {
                eyeDurSec = d / 1000f;
            }
        }
        if (kinds.isEmpty()) {
            return null;
        }
        int level = 1;
        if (kinds.size() >= 2) {
            level = 2;
        }
        if (eyeDurSec > EYE_L2_SEC) {
            level = Math.max(level, 2);
        }
        if (eyeDurSec > EYE_L3_SEC) {
            level = 3;
        }
        return new FatigueAlarm(textFor(kinds, eyeDurSec), level, names(kinds));
    }

    /** 告警文案（教案没有硬性文案，这里按级别与事件组合给出可读提示） */
    private String textFor(Set<Integer> kinds, float eyeDurSec) {
        StringBuilder parts = new StringBuilder();
        if (kinds.contains(T_EYE)) {
            parts.append(String.format("闭眼 %.1fs", eyeDurSec));
        }
        if (kinds.contains(T_YAWN)) {
            if (parts.length() > 0) {
                parts.append(" + ");
            }
            parts.append("打哈欠");
        }
        if (kinds.contains(T_HEAD)) {
            if (parts.length() > 0) {
                parts.append(" + ");
            }
            parts.append("低头/偏头");
        }
        if (eyeDurSec > EYE_L3_SEC) {
            return parts + "，疑似微睡眠！";
        }
        if (kinds.size() >= 2) {
            return "检测到 " + parts + "，疑似疲劳驾驶，请休息";
        }
        if (kinds.contains(T_EYE)) {
            return parts + "，请保持清醒";
        }
        if (kinds.contains(T_YAWN)) {
            return "检测到打哈欠，请注意休息";
        }
        return "检测到低头/偏头，视线离开前方";
    }

    private static String names(Set<Integer> kinds) {
        StringBuilder ks = new StringBuilder();
        for (int t : new int[]{T_EYE, T_YAWN, T_HEAD}) {
            if (kinds.contains(t)) {
                if (ks.length() > 0) {
                    ks.append("+");
                }
                ks.append(T_NAME[t]);
            }
        }
        return ks.toString();
    }

    private void stepType(int t, boolean sig, long now) {
        if (sig) {
            if (!running[t]) {
                running[t] = true;
                runStart[t] = now;
            }
            lastSeen[t] = now;
            return;
        }
        if (!running[t]) {
            return;
        }
        // 漏检保持：短暂丢帧不算结束
        if (now - lastSeen[t] <= HOLD_MS) {
            return;
        }
        running[t] = false;
        // 事件结束时间取"最后一个真信号帧"，不含 250ms 漏检保持，
        // 否则 0.1s 的眨眼会被算成 0.35s，绕过 MIN_EYE 门控（合成测试已复现）
        long end = lastSeen[t];
        long dur = end - runStart[t];
        if (dur < MIN_MS[t]) {
            return; // 最短持续时间门控：不足不成为事件（教案 runs(mask, min_len)）
        }
        // 同类事件合并（教案 merge_same）：间隙 <= 1s 视为同一事件
        if (!episode.isEmpty()) {
            Ev last = episode.get(episode.size() - 1);
            if (last.type == t && runStart[t] - last.end <= MERGE_GAP_MS) {
                episode.set(episode.size() - 1, new Ev(t, last.start, end));
                lastEventEnd = end;
                return;
            }
        }
        episode.add(new Ev(t, runStart[t], end));
        lastEventEnd = end;
    }

    /** 教案 cell 18 的定级规则表 */
    private FatigueAlarm gradeEpisode(long now) {
        Set<Integer> kinds = new HashSet<>();
        float eyeDurSec = 0;
        for (Ev e : episode) {
            kinds.add(e.type);
            if (e.type == T_EYE) {
                eyeDurSec = Math.max(eyeDurSec, (e.end - e.start) / 1000f);
            }
        }

        int level = 1;
        if (kinds.size() >= 2) {
            level = 2;
        }
        if (eyeDurSec > EYE_L2_SEC) {
            level = Math.max(level, 2);
        }
        if (eyeDurSec > EYE_L3_SEC) {
            level = 3;
        }
        if (level == 2) {
            l2Times.add(now);
            while (!l2Times.isEmpty() && now - l2Times.get(0) > L2_WINDOW_MS) {
                l2Times.remove(0);
            }
            if (l2Times.size() >= L2_COUNT_TO_L3) {
                level = 3;
            }
        }
        return new FatigueAlarm(textFor(kinds, eyeDurSec), level, names(kinds));
    }

    // ---------------- 个人基线（教案 cell 10：前 40 有效帧取中位数） ----------------
    private void collectBaseline(float p, float y) {
        if (!Float.isNaN(p0)) {
            return;
        }
        pBase.add(p);
        yBase.add(y);
        if (pBase.size() >= BASELINE_FRAMES) {
            p0 = median(pBase);
            y0 = median(yBase);
        }
    }

    private boolean headOn(float p, float y) {
        if (Float.isNaN(p0)) {
            return false; // 基线未标定完不判头姿
        }
        // MediaPipe 口径下低头表现为 P 增大（与 dlib 相反），故两方向都算偏离
        return Math.abs(p - p0) > HEAD_DP || Math.abs(y - y0) > HEAD_DY;
    }

    private static float median(List<Float> vals) {
        List<Float> s = new ArrayList<>(vals);
        java.util.Collections.sort(s);
        int n = s.size();
        return n % 2 == 1 ? s.get(n / 2) : (s.get(n / 2 - 1) + s.get(n / 2)) / 2f;
    }

    public boolean baselineReady() {
        return !Float.isNaN(p0);
    }

    public void reset() {
        for (int i = 0; i < 3; i++) {
            running[i] = false;
        }
        earActive = false;
        marActive = false;
        headActive = false;
        marExitK = 0;
        lastEarValidMs = lastMarValidMs = lastFaceMs = 0;
        pBase.clear();
        yBase.clear();
        p0 = y0 = Float.NaN;
        episode.clear();
        lastEventEnd = 0;
        l2Times.clear();
    }
}
