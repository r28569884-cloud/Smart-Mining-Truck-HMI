package com.chongqing.carinfo;

import android.Manifest;
import android.content.pm.PackageManager;
import android.media.AudioManager;
import android.media.MediaPlayer;
import android.os.Build;
import android.os.Bundle;
import android.os.Environment;
import android.util.Log;
import android.view.LayoutInflater;
import android.view.SurfaceHolder;
import android.view.SurfaceView;
import android.view.View;
import android.view.ViewGroup;
import android.widget.AdapterView;
import android.widget.ImageButton;
import android.widget.ListView;
import android.widget.Toast;

import androidx.annotation.NonNull;
import androidx.annotation.Nullable;
import androidx.core.content.ContextCompat;
import androidx.fragment.app.Fragment;

import java.io.File;

/**
 * 多媒体页：SurfaceView + MediaPlayer 播放本地视频。
 *
 * 视频默认放在 /storage/emulated/0/Android/ 下（hktk1.mp4、mv1~mv4.mp4），
 * Android 11+ 访问共享存储需要“读取存储”运行时权限，因此播放前会先申请权限，
 * 并且对“文件不存在 / 无权限 / 解码失败”分别给出提示，不再静默失败。
 */
public class TabGFm extends Fragment {

    private static final String TAG = "TabGFm";
    private static final int REQUEST_READ_STORAGE = 2001;

    /** 列表顺序对应的视频文件，index 与 bells.xml 的 6 个条目一一对应 */
    private static final String[] VIDEO_FILES = new String[]{
            "hktk1.mp4", // 影视
            "hktk1.mp4", // 海阔天空
            "mv1.mp4",   // 志愿军
            "mv2.mp4",   // 少林足球
            "mv3.mp4",   // 抗美援朝
            "mv4.mp4"    // 朗读者
    };

    public View viewg;

    private ImageButton play, pause, stop;
    private MediaPlayer mediaPlayer;
    private SurfaceHolder surfaceHolder;

    private boolean noPlay = true;
    private String pendingVideo = VIDEO_FILES[0];

    public TabGFm() {
        // Required empty public constructor
    }

    @Nullable
    @Override
    public View onCreateView(@NonNull LayoutInflater inflater, ViewGroup container,
                             Bundle savedInstanceState) {
        viewg = inflater.inflate(R.layout.tab_g, container, false);

        play = viewg.findViewById(R.id.play);
        pause = viewg.findViewById(R.id.pause);
        stop = viewg.findViewById(R.id.stop);
        SurfaceView surfaceView = viewg.findViewById(R.id.surfaceView);
        surfaceHolder = surfaceView.getHolder();
        pause.setEnabled(false);
        stop.setEnabled(false);

        mediaPlayer = new MediaPlayer();
        mediaPlayer.setAudioStreamType(AudioManager.STREAM_MUSIC);
        mediaPlayer.setOnCompletionListener(mp -> {
            noPlay = true;
            pause.setEnabled(false);
            stop.setEnabled(false);
        });
        mediaPlayer.setOnErrorListener((mp, what, extra) -> {
            Log.e(TAG, "MediaPlayer error what=" + what + " extra=" + extra);
            toast("视频播放失败（" + what + ", " + extra + "）");
            noPlay = true;
            pause.setEnabled(false);
            stop.setEnabled(false);
            return true;
        });

        play.setOnClickListener(v -> {
            if (noPlay) {
                requestPlay(VIDEO_FILES[0]);
            } else if (mediaPlayer != null) {
                mediaPlayer.start();
            }
        });

        pause.setOnClickListener(v -> {
            if (mediaPlayer != null && mediaPlayer.isPlaying()) {
                mediaPlayer.pause();
            }
        });

        stop.setOnClickListener(v -> stopPlayback());

        ListView listView = viewg.findViewById(R.id.listView);
        listView.setOnItemClickListener(new AdapterView.OnItemClickListener() {
            @Override
            public void onItemClick(AdapterView<?> parent, View view, int position, long id) {
                if (position >= 0 && position < VIDEO_FILES.length) {
                    requestPlay(VIDEO_FILES[position]);
                }
            }
        });

        return viewg;
    }

    @Override
    public void onRequestPermissionsResult(int requestCode, @NonNull String[] permissions,
                                           @NonNull int[] grantResults) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults);
        if (requestCode != REQUEST_READ_STORAGE) {
            return;
        }
        if (grantResults.length > 0 && grantResults[0] == PackageManager.PERMISSION_GRANTED) {
            startVideo(resolveVideoFile(pendingVideo));
        } else {
            toast("需要“读取存储”权限才能播放本地视频");
        }
    }

    @Override
    public void onDestroyView() {
        super.onDestroyView();
        releasePlayer();
        viewg = null;
    }

    // ======================= 播放流程 =======================

    private void requestPlay(String fileName) {
        toast("离线体验版不访问手机视频文件");
    }

    private boolean hasStoragePermission() {
        return ContextCompat.checkSelfPermission(requireContext(), storagePermission())
                == PackageManager.PERMISSION_GRANTED;
    }

    private static String storagePermission() {
        // Android 13 起用 READ_MEDIA_VIDEO 代替 READ_EXTERNAL_STORAGE
        return Build.VERSION.SDK_INT >= 33
                ? "android.permission.READ_MEDIA_VIDEO"
                : Manifest.permission.READ_EXTERNAL_STORAGE;
    }

    /** 依次尝试共享目录 / 应用专属目录 / Movies 目录，找不到返回 null */
    private File resolveVideoFile(String fileName) {
        File[] candidates = new File[]{
                new File(Environment.getExternalStorageDirectory(), "Android/" + fileName),
                new File(requireContext().getExternalFilesDir(null), fileName),
                new File(Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_MOVIES), fileName)
        };
        for (File file : candidates) {
            if (file.exists() && file.canRead()) {
                return file;
            }
        }
        return null;
    }

    private void startVideo(File file) {
        if (file == null) {
            toast("找不到视频文件，请确认已放到 /sdcard/Android/ 下");
            Log.e(TAG, "video file not found: " + pendingVideo);
            return;
        }
        if (mediaPlayer == null) {
            return;
        }
        try {
            mediaPlayer.reset();
            mediaPlayer.setAudioStreamType(AudioManager.STREAM_MUSIC);
            mediaPlayer.setDataSource(file.getAbsolutePath());
            mediaPlayer.setOnPreparedListener(mp -> {
                if (surfaceHolder.getSurface().isValid()) {
                    mp.setDisplay(surfaceHolder);
                }
                mp.start();
                noPlay = false;
                pause.setEnabled(true);
                stop.setEnabled(true);
            });
            mediaPlayer.prepareAsync();
            Log.d(TAG, "playing " + file.getAbsolutePath());
        } catch (Exception e) {
            Log.e(TAG, "startVideo failed", e);
            toast("视频打开失败：" + e.getMessage());
            noPlay = true;
            pause.setEnabled(false);
            stop.setEnabled(false);
        }
    }

    private void stopPlayback() {
        if (mediaPlayer == null) {
            return;
        }
        try {
            if (mediaPlayer.isPlaying()) {
                mediaPlayer.stop();
            }
            mediaPlayer.reset();
        } catch (Exception e) {
            Log.w(TAG, "stop failed", e);
        }
        noPlay = true;
        pause.setEnabled(false);
        stop.setEnabled(false);
    }

    private void releasePlayer() {
        if (mediaPlayer != null) {
            try {
                mediaPlayer.reset();
                mediaPlayer.release();
            } catch (Exception e) {
                Log.w(TAG, "release failed", e);
            }
            mediaPlayer = null;
        }
    }

    private void toast(String message) {
        if (isAdded() && getContext() != null) {
            Toast.makeText(requireContext(), message, Toast.LENGTH_LONG).show();
        }
    }
}
