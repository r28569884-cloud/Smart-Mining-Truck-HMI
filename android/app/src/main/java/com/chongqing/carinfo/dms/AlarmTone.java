package com.chongqing.carinfo.dms;

import android.media.AudioManager;
import android.media.ToneGenerator;
import android.os.Handler;
import android.os.Looper;

/**
 * 蜂鸣报警（本阶段只做 Beep + 文字；语音留给后续通过华为云下发到 STM32 语音板）。
 * <p>
 * 按告警级别区分节奏：L1 单短鸣、L2 双鸣、L3 连续警报音；并做节流，避免每帧响。
 */
public class AlarmTone {

    private static final int STREAM = AudioManager.STREAM_MUSIC;
    private static final int VOLUME = 95;

    private final Handler main = new Handler(Looper.getMainLooper());
    private ToneGenerator tone;
    private long lastPlayMs;
    private int lastLevel;

    /** 连续 3 声"嘟嘟嘟"序列（绕过常规节流，播完回调） */
    private static final int BURST_TONE_MS = 300;
    private static final int BURST_GAP_MS = 450;
    private Runnable burstTask;
    private int burstLeft;
    private Runnable burstDone;

    private final Runnable stopTask = new Runnable() {
        @Override
        public void run() {
            try {
                if (tone != null) {
                    tone.stopTone();
                }
            } catch (Exception ignored) {
            }
        }
    };

    /** @return true = 本次确实发声（节流窗口内返回 false） */
    public boolean play(int level) {
        if (level <= 0) {
            return false;
        }
        long now = android.os.SystemClock.elapsedRealtime();
        long gap = level >= 3 ? 1200 : (level == 2 ? 1600 : 2400);
        if (now - lastPlayMs < gap) {
            return false;
        }
        lastPlayMs = now;

        try {
            if (tone == null) {
                tone = new ToneGenerator(STREAM, VOLUME);
            }
            main.removeCallbacks(stopTask);
            switch (level) {
                case 3:
                    tone.startTone(ToneGenerator.TONE_CDMA_ALERT_CALL_GUARD, 700);
                    break;
                case 2:
                    tone.startTone(ToneGenerator.TONE_PROP_BEEP2, 300);
                    break;
                default:
                    tone.startTone(ToneGenerator.TONE_PROP_BEEP, 150);
                    break;
            }
            lastLevel = level;
            main.postDelayed(stopTask, 800);
            return true;
        } catch (Exception ignored) {
            return false;
        }
    }

    /** 连续响 3 声（不受常规节流限制），全部播完后在主线程回调 */
    public void playTriple(int level, Runnable onDone) {
        main.removeCallbacks(burstTask);
        burstLeft = 3;
        burstDone = onDone;
        burstTask = new Runnable() {
            @Override
            public void run() {
                if (burstLeft <= 0) {
                    Runnable done = burstDone;
                    burstDone = null;
                    burstTask = null;
                    if (done != null) {
                        done.run();
                    }
                    return;
                }
                startOnce(level);
                burstLeft--;
                main.postDelayed(this, BURST_GAP_MS);
            }
        };
        burstTask.run();
    }

    private void startOnce(int level) {
        try {
            if (tone == null) {
                tone = new ToneGenerator(STREAM, VOLUME);
            }
            int type = level >= 3 ? ToneGenerator.TONE_CDMA_ALERT_CALL_GUARD
                    : (level == 2 ? ToneGenerator.TONE_PROP_BEEP2 : ToneGenerator.TONE_PROP_BEEP);
            tone.startTone(type, BURST_TONE_MS);
        } catch (Exception ignored) {
        }
    }

    /** 停止正在进行的嘟嘟序列（告警消失或释放时） */
    public void stopBurst() {
        main.removeCallbacks(burstTask);
        burstTask = null;
        burstLeft = 0;
        burstDone = null;
    }

    public int lastLevel() {
        return lastLevel;
    }

    public void release() {
        stopBurst();
        main.removeCallbacks(stopTask);
        try {
            if (tone != null) {
                tone.release();
                tone = null;
            }
        } catch (Exception ignored) {
        }
    }
}
