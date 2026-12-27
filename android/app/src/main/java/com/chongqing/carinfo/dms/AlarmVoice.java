package com.chongqing.carinfo.dms;

import android.content.Context;
import android.media.AudioAttributes;
import android.media.AudioManager;
import android.media.MediaPlayer;
import android.os.Environment;

import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;

/**
 * 分级语音播报（TTS 预生成的 WAV，见 assets/voice/，与实验9-3 教案三级对应）：
 * <ul>
 *   <li>L1 注意：打哈欠 / 闭眼 / 低头 各自提示，语速慢、单次提醒</li>
 *   <li>L2 警告：多判据组合或闭眼 &gt; 0.5s</li>
 *   <li>L3 强警告：闭眼 &gt; 1.5s（微睡眠）或 60s 内 3 次 L2</li>
 * </ul>
 * 首次使用时把 assets 里的 WAV 拷贝到 pad 外部存储
 * /sdcard/Android/data/com.chongqing.carinfo/files/voice/，
 * 之后直接从文件路径播放 —— 文件"存放在 pad 中"，也便于后期替换成真人录音或云端下发语音。
 */
public class AlarmVoice {

    /** 同一条语音的最小重播间隔（毫秒） */
    private static final long COOLDOWN_MS = 8_000L;
    /** 矿泉水瓶（f_item_water）检出即提示，重复间隔 2s */
    private static final long COOLDOWN_WATER_MS = 2_000L;
    private static final String DIR = "voice";

    private final Context ctx;
    private final android.os.Handler main = new android.os.Handler(android.os.Looper.getMainLooper());
    private MediaPlayer player;
    private String playingKey;
    private int playingPriority;
    private Runnable onPlayDone;
    private final Map<String, Long> lastPlayMs = new ConcurrentHashMap<>();
    private final Map<String, String> paths = new ConcurrentHashMap<>();
    private boolean copied;

    public AlarmVoice(Context context) {
        this.ctx = context.getApplicationContext();
    }

    // ---------------- 文案 -> 语音文件 ----------------

    /** 根据告警挑选语音文件名（不含扩展名）；车外告警直接用 kinds 携带的 f_ 档位 */
    private static String keyFor(DmsMonitor.Alarm a) {
        if (a.kinds != null && a.kinds.startsWith("f_")) {
            return a.kinds;
        }
        if (DmsMonitor.TAG_FATIGUE.equals(a.tag)) {
            if (a.level >= 3) {
                return "f_l3";
            }
            if (a.level == 2) {
                return "f_l2";
            }
            String kinds = a.kinds == null ? "" : a.kinds;
            if (kinds.contains("哈欠")) {
                return "f_yawn_l1";
            }
            if (kinds.contains("闭眼")) {
                return "f_eye_l1";
            }
            if (kinds.contains("头")) {
                return "f_head_l1";
            }
            return "f_eye_l1";
        }
        switch (a.tag) {
            case DmsMonitor.TAG_SMOKE:
                return "f_smoke";
            case DmsMonitor.TAG_PHONE:
                return "f_phone";
            case DmsMonitor.TAG_NO_BELT:
                return "f_belt";
            case DmsMonitor.TAG_LEFT_ITEM:
                return "f_item";
            default:
                return null;
        }
    }

    /**
     * 播放一条告警语音。
     *
     * @return true = 本帧确实发声了（调用方可据此不重复响 Beep）
     */
    public boolean play(DmsMonitor.Alarm a) {
        return play(a, null);
    }

    /**
     * 播放一条告警语音。
     *
     * @param onDone 语音完整播完后在主线程回调，用于"先说话、后嘟嘟"的节奏
     * @return true = 本帧确实开始播语音
     */
    public boolean play(DmsMonitor.Alarm a, Runnable onDone) {
        if (a == null || a.level <= 0) {
            return false;
        }
        final String key = keyFor(a);
        if (key == null) {
            return false;
        }
        long now = android.os.SystemClock.elapsedRealtime();

        // 用自己维护的状态判断是否正在播，绝不调用 MediaPlayer.isPlaying()：
        // 播放完成回调与主线程并发，已 release 的 MediaPlayer 调 isPlaying() 会抛
        // IllegalStateException（实测导致 App 崩溃）。
        boolean speaking = player != null && playingKey != null;
        if (!speaking) {
            playingKey = null;
            playingPriority = 0;
        }
        // 同一条语音正在播：不打断、不重播，让它完整播完。
        // 否则长语音（如 f_item_water 约6s）会被短冷却反复掐断，只听到开头几个字。
        if (speaking && key.equals(playingKey)) {
            return false;
        }
        boolean isWater = "f_item_water".equals(key);
        if (speaking) {
            // 正在播更高级别语音时不打断；同级别也不重复（水瓶可抢播）
            if (!isWater && a.level <= playingPriority) {
                return false;
            }
            stop();
        }
        Long last = lastPlayMs.get(key);
        long cooldown = isWater ? COOLDOWN_WATER_MS : COOLDOWN_MS;
        if (last != null && now - last < cooldown) {
            return false;
        }

        ensureCopied();
        String path = paths.get(key);
        if (path == null) {
            return false;
        }
        try {
            // 用局部 mp，全部就绪后再赋给 player，避免半初始化状态被并发读到
            MediaPlayer mp = new MediaPlayer();
            mp.setAudioAttributes(new AudioAttributes.Builder()
                    .setUsage(AudioAttributes.USAGE_MEDIA)
                    .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH)
                    .build());
            mp.setDataSource(path);
            mp.setOnCompletionListener(released -> {
                try {
                    released.release();
                } catch (Exception ignored) {
                }
                // 只有当前 player 播完才收尾，防止旧语音的回调误清新播放状态
                if (player == released) {
                    player = null;
                    playingKey = null;
                    playingPriority = 0;
                    // 水瓶按"播完后"开始计 2s 冷却，保证整句完整播放后再复播
                    if (isWater) {
                        lastPlayMs.put(key, android.os.SystemClock.elapsedRealtime());
                    }
                    Runnable done = onPlayDone;
                    onPlayDone = null;
                    if (done != null) {
                        main.post(done);
                    }
                }
            });
            mp.prepare();
            mp.start();
            player = mp;
            playingKey = key;
            playingPriority = a.level;
            onPlayDone = onDone;
            lastPlayMs.put(key, now);
            return true;
        } catch (Exception e) {
            stop();
            return false;
        }
    }

    /** 仅准备本地音频，不修改机主音量。 */
    public void prepare() {
        ensureCopied();
    }

    /** assets/voice/*.wav -> 外部存储 files/voice/（按大小比对覆盖） */
    private synchronized void ensureCopied() {
        if (copied) {
            return;
        }
        copied = true;
        File dir = ctx.getExternalFilesDir(DIR);
        if (dir == null) {
            dir = new File(ctx.getFilesDir(), DIR);
        }
        //noinspection ResultOfMethodCallIgnored
        dir.mkdirs();
        String[] names = {
                "f_yawn_l1", "f_eye_l1", "f_head_l1", "f_l2", "f_l3",
                "f_smoke", "f_phone", "f_belt", "f_item", "f_item_water",
                "f_adas_ped", "f_adas_animal", "f_adas_pothole", "f_adas_road",
                "f_ped_close", "f_helmet_no", "f_ttc_l1", "f_ttc_l2", "f_ttc_l3"};
        for (String name : names) {
            File dst = new File(dir, name + ".wav");
            paths.put(name, dst.getAbsolutePath());
            // 按 APK 内资源大小比对，不一致（升级换语音）则覆盖
            long assetLen = -1;
            try {
                assetLen = ctx.getAssets().openFd(DIR + "/" + name + ".wav").getLength();
            } catch (IOException ignored) {
            }
            if (dst.exists() && assetLen > 0 && dst.length() == assetLen) {
                continue;
            }
            InputStream in = null;
            FileOutputStream out = null;
            try {
                in = ctx.getAssets().open(DIR + "/" + name + ".wav");
                out = new FileOutputStream(dst);
                byte[] buf = new byte[8192];
                int n;
                while ((n = in.read(buf)) > 0) {
                    out.write(buf, 0, n);
                }
            } catch (IOException e) {
                paths.remove(name);
            } finally {
                try {
                    if (in != null) {
                        in.close();
                    }
                    if (out != null) {
                        out.close();
                    }
                } catch (IOException ignored) {
                }
            }
        }
    }

    /** 是否有语音正在播放（供调度器在说话期间抑制嘟嘟，避免盖住话音） */
    public boolean isSpeaking() {
        return player != null && playingKey != null;
    }

    /** 当前正在播的语音 key（供界面调试显示），未播时 null */
    public String playingKey() {
        return playingKey;
    }

    public void stop() {
        try {
            if (player != null) {
                player.stop();
                player.release();
            }
        } catch (Exception ignored) {
        }
        player = null;
        playingKey = null;
        playingPriority = 0;
        onPlayDone = null;
    }

    public void release() {
        stop();
        lastPlayMs.clear();
    }
}
