package com.chongqing.carinfo;

import android.Manifest;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.os.Bundle;
import android.view.LayoutInflater;
import android.view.View;
import android.view.ViewGroup;
import android.widget.TextView;

import androidx.annotation.NonNull;
import androidx.camera.view.PreviewView;
import androidx.core.content.ContextCompat;
import androidx.fragment.app.Fragment;

import com.chongqing.carinfo.dms.AdasController;
import com.chongqing.carinfo.dms.Detection;
import com.chongqing.carinfo.dms.DmsController;
import com.chongqing.carinfo.dms.DmsMonitor;
import com.chongqing.carinfo.dms.ExteriorReplayActivity;
import com.chongqing.carinfo.dms.OverlayView;

import java.util.List;

/**
 * 安全驾驶页面（对应 tab_i.xml）
 * <p>
 * 页面结构：
 * 1. 顶部两个 Tab：车内安全 / 车外安全；
 * 2. 左侧摄像头实时预览（车内=前置对内摄像头，车外=后置对外摄像头）；
 * 3. 右侧功能卡片：勾选后启用对应的 YOLO 检测。
 * <p>
 * 车内安全：疲劳/行为用实验9-6 5 类模型 + 实验9-3 教案门控，遗留物用 yolov8n。
 * 车外安全（AI_CAR_OUT 去重后 4 项，见 {@link AdasController}）：
 * 多目标风险预警 / 行人测距报警 / 头盔佩戴检测 / TTC 碰撞预警。
 * 两个 Tab 共用同一个 PreviewView，同一时刻只启动当前 Tab 的控制器。
 */
public class TabIFm extends Fragment implements DmsController.Listener, AdasController.Listener {

    private static final int REQ_CAMERA = 1001;

    private View viewi;

    private TextView tabCabin;
    private TextView tabOutside;
    private View cabinContainer;
    private View outsideContainer;

    private View camDot;
    private TextView camTitle;
    private TextView camTag;
    private TextView camModeChip;
    private TextView camHint;
    private TextView camState;
    private TextView camRecogState;
    private TextView statRes;
    private TextView statFps;
    private TextView alarmBar;
    private TextView exteriorSyncState;
    private View camPlaceholder;

    private PreviewView previewView;
    private OverlayView overlayView;

    private TextView chipFatigue;
    private TextView chipBehavior;
    private TextView chipLeftItem;
    private TextView chipFrontCam;

    private TextView chipAdas;
    private TextView chipPedDist;
    private TextView chipHelmet;
    private TextView chipTtc;

    private int colorOn;
    private int colorOff;

    private DmsController controller;
    private AdasController adasController;

    /** 是否位于车内 Tab（决定用前置还是后置相机） */
    private boolean cabinTab = true;
    /** 车内 Tab 是否选择了前向摄像头（ADAS 视角） */
    private boolean cabinUseFront = false;
    /** 相机权限通过后是否已启动过引擎（启动哪个控制器跟随当前 Tab） */
    private boolean engineStarted;

    public TabIFm() {
        // Required empty public constructor
    }

    @Override
    public View onCreateView(LayoutInflater inflater, ViewGroup container,
                             Bundle savedInstanceState) {
        viewi = inflater.inflate(R.layout.tab_i, container, false);

        colorOn = ContextCompat.getColor(viewi.getContext(), R.color.sd_text_dark);
        colorOff = ContextCompat.getColor(viewi.getContext(), R.color.sd_text_secondary);

        tabCabin = viewi.findViewById(R.id.tab_cabin);
        tabOutside = viewi.findViewById(R.id.tab_outside);
        cabinContainer = viewi.findViewById(R.id.cabin_container);
        outsideContainer = viewi.findViewById(R.id.outside_container);

        camDot = viewi.findViewById(R.id.cam_dot);
        camTitle = viewi.findViewById(R.id.cam_title);
        camTag = viewi.findViewById(R.id.cam_tag);
        camModeChip = viewi.findViewById(R.id.cam_mode_chip);
        camHint = viewi.findViewById(R.id.cam_hint);
        camState = viewi.findViewById(R.id.cam_state);
        camRecogState = viewi.findViewById(R.id.cam_recog_state);
        statRes = viewi.findViewById(R.id.stat_res);
        statFps = viewi.findViewById(R.id.stat_fps);
        alarmBar = viewi.findViewById(R.id.alarm_bar);
        exteriorSyncState = viewi.findViewById(R.id.exterior_sync_state);
        camPlaceholder = viewi.findViewById(R.id.cam_placeholder);

        previewView = viewi.findViewById(R.id.preview_view);
        // TextureView keeps the preview and its overlay together across tab animations.
        previewView.setImplementationMode(PreviewView.ImplementationMode.COMPATIBLE);
        previewView.setScaleType(PreviewView.ScaleType.FIT_CENTER);
        overlayView = viewi.findViewById(R.id.overlay_view);

        chipFatigue = viewi.findViewById(R.id.chip_fatigue);
        chipBehavior = viewi.findViewById(R.id.chip_behavior);
        chipLeftItem = viewi.findViewById(R.id.chip_left_item);
        chipFrontCam = viewi.findViewById(R.id.chip_front_cam);

        chipAdas = viewi.findViewById(R.id.chip_adas);
        chipPedDist = viewi.findViewById(R.id.chip_ped_dist);
        chipHelmet = viewi.findViewById(R.id.chip_helmet);
        chipTtc = viewi.findViewById(R.id.chip_ttc);

        // Tab 切换
        View.OnClickListener tabListener = new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                showCabin(v.getId() == R.id.tab_cabin);
            }
        };
        tabCabin.setOnClickListener(tabListener);
        tabOutside.setOnClickListener(tabListener);

        // 车内三张卡片：勾选即启用/关闭对应 AI 检测
        viewi.findViewById(R.id.card_fatigue).setSelected(true);
        viewi.findViewById(R.id.card_behavior).setSelected(true);
        viewi.findViewById(R.id.card_left_item).setSelected(false);
        chipFatigue.setText("已开启");
        chipBehavior.setText("已开启");
        chipLeftItem.setText("已关闭");

        viewi.findViewById(R.id.card_fatigue).setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                boolean on = !v.isSelected();
                v.setSelected(on);
                chipFatigue.setText(on ? "已开启" : "已关闭");
                controller().setFatigueOn(on);
                if (!on) {
                    controller().resetMonitor();
                }
                refreshAlarmIdle();
            }
        });
        viewi.findViewById(R.id.card_behavior).setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                boolean on = !v.isSelected();
                v.setSelected(on);
                chipBehavior.setText(on ? "已开启" : "已关闭");
                controller().setBehaviorOn(on);
                if (!on) {
                    controller().resetMonitor();
                }
                refreshAlarmIdle();
            }
        });
        viewi.findViewById(R.id.card_left_item).setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                boolean on = !v.isSelected();
                v.setSelected(on);
                chipLeftItem.setText(on ? "已开启" : "已关闭");
                controller().setItemOn(on);
                if (!on) {
                    controller().resetMonitor();
                }
                refreshAlarmIdle();
            }
        });

        // 使用前向摄像头：在座舱视角 / 前向 ADAS 视角之间切换
        viewi.findViewById(R.id.card_front_cam).setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                cabinUseFront = !cabinUseFront;
                chipFrontCam.setText(cabinUseFront ? "切回座舱" : "切换视角");
                applyCameraTitles();
                if (engineStarted) controller().switchCamera(!cabinUseFront);
            }
        });

        // 车外四张卡片：ROAD（多目标/测距/TTC）与 HELMET（安全帽）互斥，避免同一会话里反复切换模式被复位。
        viewi.findViewById(R.id.card_adas).setSelected(true);
        viewi.findViewById(R.id.card_ped_dist).setSelected(true);
        viewi.findViewById(R.id.card_helmet).setSelected(false);
        viewi.findViewById(R.id.card_ttc).setSelected(false);
        View.OnClickListener outsideCardClick = v -> {
            int id = v.getId();
            boolean on = !v.isSelected();
            if (id == R.id.card_helmet) {
                if (on) {
                    setOutsideSelected(R.id.card_adas, false);
                    setOutsideSelected(R.id.card_ped_dist, false);
                    setOutsideSelected(R.id.card_ttc, false);
                }
                v.setSelected(on);
            } else {
                if (on) setOutsideSelected(R.id.card_helmet, false);
                v.setSelected(on);
            }
            updateOutsideChips();
            applyOutsideSwitches();
            refreshAlarmIdle();
        };
        viewi.findViewById(R.id.card_adas).setOnClickListener(outsideCardClick);
        viewi.findViewById(R.id.card_ped_dist).setOnClickListener(outsideCardClick);
        viewi.findViewById(R.id.card_helmet).setOnClickListener(outsideCardClick);
        viewi.findViewById(R.id.card_ttc).setOnClickListener(outsideCardClick);
        updateOutsideChips();
        viewi.findViewById(R.id.btn_exterior_replay).setOnClickListener(
                v -> startActivity(new android.content.Intent(requireContext(), ExteriorReplayActivity.class)));

        showCabin(true);
        refreshAlarmIdle();
        return viewi;
    }

    private void setOutsideSelected(int cardId, boolean on) {
        viewi.findViewById(cardId).setSelected(on);
    }

    /** 刷新四张车外卡片右侧状态文案 */
    private void updateOutsideChips() {
        chipAdas.setText(viewi.findViewById(R.id.card_adas).isSelected() ? "已开启" : "已关闭");
        chipPedDist.setText(viewi.findViewById(R.id.card_ped_dist).isSelected() ? "已开启" : "已关闭");
        chipHelmet.setText(viewi.findViewById(R.id.card_helmet).isSelected() ? "已开启" : "已关闭");
        chipTtc.setText(viewi.findViewById(R.id.card_ttc).isSelected() ? "已开启" : "已关闭");
    }

    /** 把四张卡片的选中状态同步给 AdasController（HELMET 优先且与 ROAD 互斥） */
    private void applyOutsideSwitches() {
        AdasController c = adas();
        c.setAdasOn(viewi.findViewById(R.id.card_adas).isSelected());
        c.setPedDistOn(viewi.findViewById(R.id.card_ped_dist).isSelected());
        c.setHelmetOn(viewi.findViewById(R.id.card_helmet).isSelected());
        c.setTtcOn(viewi.findViewById(R.id.card_ttc).isSelected());
    }

    private AdasController adas() {
        if (adasController == null) {
            adasController = new AdasController(requireContext(), this, previewView, this);
        }
        return adasController;
    }

    private DmsController controller() {
        if (controller == null) {
            controller = new DmsController(requireContext(), this, previewView, this);
        }
        return controller;
    }

    // ---------------- 生命周期 ----------------
    @Override
    public void onResume() {
        super.onResume();
        if (!isHidden()) checkCamera();
    }

    @Override
    public void onHiddenChanged(boolean hidden) {
        super.onHiddenChanged(hidden);
        if (hidden) stopCameras();
        else if (isResumed() && getView() != null) checkCamera();
    }

    private void checkCamera() {
        if (engineStarted) return;
        if (ContextCompat.checkSelfPermission(requireContext(), Manifest.permission.CAMERA)
                == PackageManager.PERMISSION_GRANTED) {
            startEngine();
        } else {
            requestPermissions(new String[]{Manifest.permission.CAMERA}, REQ_CAMERA);
        }
    }

    @Override
    public void onPause() {
        super.onPause();
        stopCameras();
    }

    private void stopCameras() {
        engineStarted = false;
        if (overlayView != null) overlayView.clear();
        if (controller != null) {
            controller.stop();
        }
        if (adasController != null) {
            adasController.stop();
        }
    }

    @Override
    public void onDestroyView() {
        if (controller != null) {
            controller.release();
            controller = null;
        }
        if (adasController != null) {
            adasController.release();
            adasController = null;
        }
        super.onDestroyView();
    }

    @Override
    public void onRequestPermissionsResult(int requestCode, @NonNull String[] permissions,
                                           @NonNull int[] grantResults) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults);
        if (requestCode == REQ_CAMERA) {
            boolean ok = grantResults.length > 0
                    && grantResults[0] == PackageManager.PERMISSION_GRANTED;
            if (ok) {
                if (isResumed()) startEngine();
            } else if (getView() != null) {
                camState.setText("未授权");
                onError("请在系统设置中允许使用相机，再返回安全驾驶页");
            }
        }
    }

    private void startEngine() {
        if (engineStarted || !isResumed() || isHidden() || getView() == null) return;
        engineStarted = true;
        camPlaceholder.setVisibility(View.GONE);
        camState.setText("连接中");
        camRecogState.setText("加载模型…");
        if (cabinTab) {
            startCabinEngine();
        } else {
            startAdasEngine();
        }
    }

    /** 启动车车内引擎（DMS） */
    private void startCabinEngine() {
        DmsController c = controller();
        c.setFatigueOn(viewi.findViewById(R.id.card_fatigue).isSelected());
        c.setBehaviorOn(viewi.findViewById(R.id.card_behavior).isSelected());
        c.setItemOn(viewi.findViewById(R.id.card_left_item).isSelected());
        c.start();
    }

    /** 启动车车外引擎（ADAS / HELMET） */
    private void startAdasEngine() {
        AdasController c = adas();
        applyOutsideSwitches();
        c.start();
    }

    // ---------------- DmsController.Listener ----------------
    @Override
    public void onFrame(List<Detection> detections, int imageWidth, int imageHeight) {
        overlayView.setResults(detections, imageWidth, imageHeight);
        int n = detections == null ? 0 : detections.size();
        camRecogState.setText(n > 0 ? ("运行中 · " + n + " 目标") : "运行中 · 未检出");
    }

    @Override
    public void onAlarms(List<DmsMonitor.Alarm> alarms, int fps, String resolution, String diag) {
        statRes.setText(resolution);
        statFps.setText(fps + " FPS");

        // 诊断行：显示实时 EAR/MAR（对照实验9-3 的特征曲线）或人脸状态
        if (diag != null && !diag.isEmpty()) {
            camRecogState.setText("运行中 · " + diag);
        }

        if (alarms == null || alarms.isEmpty()) {
            refreshAlarmIdle();
            return;
        }
        StringBuilder sb = new StringBuilder();
        int top = 0;
        for (DmsMonitor.Alarm a : alarms) {
            if (sb.length() > 0) {
                sb.append("　|　");
            }
            sb.append(levelTag(a.level)).append("  ").append(a.text);
            top = Math.max(top, a.level);
        }
        alarmBar.setText(sb.toString());
        alarmBar.setBackgroundResource(R.drawable.sd_alarm_bar);
        alarmBar.setTextColor(top >= 2 ? Color.parseColor("#FFD3D3") : Color.parseColor("#FFE7C2"));
    }

    @Override
    public void onState(String text, boolean running) {
        camState.setText(text);
        camState.setTextColor(running
                ? Color.parseColor("#8CF0C4") : Color.parseColor("#F7A3A3"));
        camRecogState.setText(running ? "运行中" : "待连接");
    }

    @Override
    public void onError(String message) {
        alarmBar.setText(message);
        alarmBar.setBackgroundResource(R.drawable.sd_alarm_bar);
        alarmBar.setTextColor(Color.parseColor("#FFD3D3"));
    }

    @Override
    public void onSyncState(String status) {
        if (exteriorSyncState != null) {
            exteriorSyncState.setText("车外联调上报：" + status);
        }
    }

    /** 无告警时的常态文案 */
    private void refreshAlarmIdle() {
        boolean cabinOn = viewi.findViewById(R.id.card_fatigue).isSelected()
                || viewi.findViewById(R.id.card_behavior).isSelected()
                || viewi.findViewById(R.id.card_left_item).isSelected();
        boolean outsideOn = viewi.findViewById(R.id.card_adas).isSelected()
                || viewi.findViewById(R.id.card_ped_dist).isSelected()
                || viewi.findViewById(R.id.card_helmet).isSelected()
                || viewi.findViewById(R.id.card_ttc).isSelected();
        boolean anyOn = cabinTab ? cabinOn : outsideOn;
        if (!anyOn) {
            alarmBar.setText("监测未开启，勾选右侧选项开始识别");
            alarmBar.setBackgroundResource(R.drawable.sd_alarm_bar_ok);
            alarmBar.setTextColor(Color.parseColor("#9FB6D2"));
            camRecogState.setText("未启用");
            return;
        }
        alarmBar.setText(engineStarted ? "监测中 · 未发现异常" : "正在准备相机");
        alarmBar.setBackgroundResource(R.drawable.sd_alarm_bar_ok);
        alarmBar.setTextColor(Color.parseColor("#B6F0D2"));
    }

    private static String levelTag(int level) {
        switch (level) {
            case 3:
                return "【强警告】";
            case 2:
                return "【警告】";
            default:
                return "【注意】";
        }
    }

    /**
     * 切换车内安全 / 车外安全
     *
     * @param cabin true 车内安全，false 车外安全
     */
    private void showCabin(boolean cabin) {
        if (engineStarted && cabinTab == cabin) return;
        cabinTab = cabin;
        cabinContainer.setVisibility(cabin ? View.VISIBLE : View.GONE);
        outsideContainer.setVisibility(cabin ? View.GONE : View.VISIBLE);

        tabCabin.setBackgroundResource(cabin ? R.drawable.sd_seg_selected : R.drawable.sd_seg_normal);
        tabOutside.setBackgroundResource(cabin ? R.drawable.sd_seg_normal : R.drawable.sd_seg_selected);
        tabCabin.setTextColor(cabin ? colorOn : colorOff);
        tabOutside.setTextColor(cabin ? colorOff : colorOn);

        applyCameraTitles();
        if (!engineStarted) {
            return;
        }
        // 同一时刻只跑当前 Tab 的控制器（一个 PreviewView 一个相机绑定）
        if (cabin) {
            if (adasController != null) {
                adasController.stop();
            }
            startCabinEngine();
        } else {
            if (controller != null) {
                controller.stop();
            }
            startAdasEngine();
        }
    }

    /** 摄像头标题按当前 Tab 与视角刷新 */
    private void applyCameraTitles() {
        overlayView.setMirrored(cabinTab && !cabinUseFront);
        overlayView.clear();
        statRes.setText("-- × --");
        statFps.setText("-- FPS");
        if (cabinTab && !cabinUseFront) {
            camDot.setBackgroundResource(R.drawable.sd_dot);
            camTitle.setText(R.string.sd_cam_in);
            camTag.setText(R.string.sd_tag_in);
            camModeChip.setText(R.string.sd_mode_in);
            camHint.setText(R.string.sd_hint_in);
        } else {
            camDot.setBackgroundResource(R.drawable.sd_dot_amber);
            camTitle.setText(R.string.sd_cam_out);
            camTag.setText(R.string.sd_tag_out);
            camModeChip.setText(R.string.sd_mode_out);
            camHint.setText(R.string.sd_hint_out);
        }
        camHint.setVisibility(View.GONE);
        camPlaceholder.setVisibility(View.GONE);
    }
}
