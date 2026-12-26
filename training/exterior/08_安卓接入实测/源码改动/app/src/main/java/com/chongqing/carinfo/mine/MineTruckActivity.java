package com.chongqing.carinfo.mine;

import android.content.Intent;
import android.content.SharedPreferences;
import android.graphics.Color;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.text.TextUtils;
import android.view.DisplayCutout;
import android.view.LayoutInflater;
import android.view.View;
import android.view.Window;
import android.view.WindowInsets;
import android.view.WindowManager;
import android.widget.CheckBox;
import android.widget.EditText;
import android.widget.ImageView;
import android.widget.ProgressBar;
import android.widget.RadioGroup;
import android.widget.TextView;
import android.widget.Toast;

import androidx.appcompat.app.AlertDialog;
import androidx.appcompat.app.AppCompatActivity;

import com.chongqing.carinfo.R;
import com.chongqing.carinfo.dms.ExteriorReplayActivity;

import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.Locale;
import java.util.UUID;

/**
 * Member 1: truck-driver HMI (landscape).
 *
 * The lamp is deliberately a small state machine:
 * request -> accepted -> wait for a later report with the target lampSt -> success.
 * A timeout/rejection never changes the confirmed lamp.
 */
public class MineTruckActivity extends AppCompatActivity {

    public static final String PREFS_NAME = "mine_hmi_prefs";
    public static final String KEY_MODE = "data_mode";
    public static final String KEY_BASE_URL = "base_url";
    public static final String KEY_VEHICLE = "vehicle_id";
    public static final String KEY_TIMEOUT_SEC = "timeout_sec";
    public static final String KEY_DEMO_OUTCOME = "demo_outcome";
    public static final String KEY_DEMO_ONLINE = "demo_online";

    public static final String MODE_MOCK = "mock";
    public static final String MODE_HTTP = "http";

    private static final String DEFAULT_BASE_URL = "http://10.0.2.2:8088";
    private static final String[] STAGES = {"采场装载", "待确认", "重载运输", "破碎站卸料", "完成"};

    private static final int LIGHT_IDLE = 0;
    private static final int LIGHT_WAITING = 1;
    private static final int LIGHT_SUCCESS = 2;
    private static final int LIGHT_TIMEOUT = 3;
    private static final int LIGHT_REJECTED = 4;
    private static final int LIGHT_FAILED = 5;

    private final Handler handler = new Handler(Looper.getMainLooper());
    private final SimpleDateFormat timeFormat = new SimpleDateFormat("HH:mm:ss", Locale.CHINA);
    private final SimpleDateFormat dateFormat = new SimpleDateFormat("yyyy-MM-dd · EEE", Locale.CHINA);

    private String mode = MODE_MOCK;
    private String baseUrl = DEFAULT_BASE_URL;
    private String vehicleId = "MINE-01";
    private int timeoutSec = 5;
    private String demoOutcome = MockMineRepository.OUTCOME_SUCCESS;
    private boolean demoOnline = true;

    private MineRepository repo;
    private MockMineRepository mockRepo;
    private MineState state = new MineState();

    private boolean resumed;
    private boolean destroyed;
    private boolean fetchInFlight;
    private int repoGeneration;
    private int consecutiveErrors;
    private boolean networkOffline;
    private boolean hasState;

    private int phase = LIGHT_IDLE;
    private int commandSeq;
    private int activeRequestSeq;
    private String pendingTarget;
    private boolean commandAccepted;
    private boolean waitingSpinner;
    private long requestStartMs;
    private long successSampleTimeMs;
    private String rejectionReason;
    private String failureMessage;

    private boolean autoLightPending;
    private String autoTarget;
    private boolean autoRequested;

    // Views
    private TextView sourcePill;
    private TextView clockText, dateText;
    private ImageView settingsIcon;
    private View onlineDot;
    private TextView onlineText, vehicleIdView, sampleTimeView;
    private TextView stageBadge, stageName;
    private final View[] stageDots = new View[5];
    private MineStageBarView stageBar;
    private TextView speedValue, speedNote;
    private TextView riskTitle, riskLevel;
    private TextView runtimeBadge;
    private TextView tempValue, humiValue, lumiValue, batteryValue;
    private TextView lampCaption, lampState, lampReportTime, lampRequestTime;
    private MineLampView lampView;
    private TextView lightButton, lightMessage;
    private ProgressBar lightProgress;
    private TextView alertCount, alertText, alertSource;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        setContentView(R.layout.activity_mine_truck);
        applyCutoutPadding();
        bindViews();
        loadSettings();
        readIntentOverrides();
        bindEvents();
        configureRepository();
        hideSystemUi();
        updateClock();
        // 仅调试/联调用：adb ... --ez openReplay true 时直接进入成员3合成回放页。
        if (getIntent() != null && getIntent().getBooleanExtra("openReplay", false)) {
            startActivity(new Intent(this, ExteriorReplayActivity.class));
        }
    }

    /** Keep the production content clear of a notch / punch-hole in landscape. */
    private void applyCutoutPadding() {
        final View content = findViewById(android.R.id.content);
        content.setOnApplyWindowInsetsListener(new View.OnApplyWindowInsetsListener() {
            @Override
            public WindowInsets onApplyWindowInsets(View v, WindowInsets insets) {
                DisplayCutout cutout = insets.getDisplayCutout();
                if (cutout == null) {
                    return insets;
                }
                v.setPadding(cutout.getSafeInsetLeft(), cutout.getSafeInsetTop(),
                        cutout.getSafeInsetRight(), cutout.getSafeInsetBottom());
                return insets;
            }
        });
    }

    private void bindViews() {
        sourcePill = findViewById(R.id.source_pill);
        clockText = findViewById(R.id.clock_text);
        dateText = findViewById(R.id.date_text);
        settingsIcon = findViewById(R.id.settings_icon);

        onlineDot = findViewById(R.id.online_dot);
        onlineText = findViewById(R.id.online_text);
        vehicleIdView = findViewById(R.id.vehicle_id);
        sampleTimeView = findViewById(R.id.sample_time);

        stageBadge = findViewById(R.id.stage_badge);
        stageName = findViewById(R.id.stage_name);
        stageDots[0] = findViewById(R.id.stage_dot_0);
        stageDots[1] = findViewById(R.id.stage_dot_1);
        stageDots[2] = findViewById(R.id.stage_dot_2);
        stageDots[3] = findViewById(R.id.stage_dot_3);
        stageDots[4] = findViewById(R.id.stage_dot_4);
        stageBar = findViewById(R.id.stage_bar);

        speedValue = findViewById(R.id.speed_value);
        speedNote = findViewById(R.id.speed_note);
        riskTitle = findViewById(R.id.risk_title);
        riskLevel = findViewById(R.id.risk_level);
        runtimeBadge = findViewById(R.id.runtime_badge);

        tempValue = findViewById(R.id.temp_value);
        humiValue = findViewById(R.id.humi_value);
        lumiValue = findViewById(R.id.lumi_value);
        batteryValue = findViewById(R.id.battery_value);

        lampCaption = findViewById(R.id.lamp_caption);
        lampView = findViewById(R.id.lamp_view);
        lampState = findViewById(R.id.lamp_state);
        lampReportTime = findViewById(R.id.lamp_report_time);
        lampRequestTime = findViewById(R.id.lamp_request_time);
        lightButton = findViewById(R.id.light_button);
        lightMessage = findViewById(R.id.light_message);
        lightProgress = findViewById(R.id.light_progress);

        alertCount = findViewById(R.id.alert_count);
        alertText = findViewById(R.id.alert_text);
        alertSource = findViewById(R.id.alert_source);

        ((MineSparkView) findViewById(R.id.spark_temp)).setBarColor(0x995AD7EA);
        ((MineSparkView) findViewById(R.id.spark_humi)).setBarColor(0x995AD7EA);
        ((MineSparkView) findViewById(R.id.spark_lumi)).setBarColor(0x99D3A24E);
        ((MineSparkView) findViewById(R.id.spark_battery)).setBarColor(0x9942C8A4);
    }

    private void loadSettings() {
        SharedPreferences sp = getSharedPreferences(PREFS_NAME, MODE_PRIVATE);
        mode = sp.getString(KEY_MODE, MODE_MOCK);
        baseUrl = sp.getString(KEY_BASE_URL, DEFAULT_BASE_URL);
        vehicleId = sp.getString(KEY_VEHICLE, "MINE-01");
        timeoutSec = sp.getInt(KEY_TIMEOUT_SEC, 5);
        demoOutcome = sp.getString(KEY_DEMO_OUTCOME, MockMineRepository.OUTCOME_SUCCESS);
        demoOnline = sp.getBoolean(KEY_DEMO_ONLINE, true);
    }

    private void readIntentOverrides() {
        Intent intent = getIntent();
        if (intent == null) {
            return;
        }
        if (intent.hasExtra("data_mode")) {
            mode = intent.getStringExtra("data_mode");
        }
        if (intent.hasExtra("base_url")) {
            baseUrl = intent.getStringExtra("base_url");
        }
        if (intent.hasExtra("vehicle_id")) {
            vehicleId = intent.getStringExtra("vehicle_id");
        }
        if (intent.hasExtra("timeout_sec")) {
            timeoutSec = intent.getIntExtra("timeout_sec", timeoutSec);
        }
        if (intent.hasExtra("demo_outcome")) {
            demoOutcome = intent.getStringExtra("demo_outcome");
        }
        if (intent.hasExtra("demo_online")) {
            demoOnline = intent.getBooleanExtra("demo_online", true);
        }
        autoLightPending = intent.getBooleanExtra("auto_light", false);
        autoTarget = intent.getStringExtra("auto_target");
        autoRequested = false;
    }

    private void bindEvents() {
        sourcePill.setOnClickListener(v -> showSettingsDialog());
        settingsIcon.setOnClickListener(v -> showSettingsDialog());
        findViewById(R.id.demo_button).setOnClickListener(v -> showSettingsDialog());
        findViewById(R.id.alert_button).setOnClickListener(v -> showAlertsDialog());
        findViewById(R.id.nav_alerts).setOnClickListener(v -> showAlertsDialog());
        findViewById(R.id.nav_mission).setOnClickListener(v -> showMissionDialog());
        findViewById(R.id.nav_settings).setOnClickListener(v -> showSettingsDialog());
        findViewById(R.id.nav_overview).setOnClickListener(v ->
                Toast.makeText(this, "当前已在运营总览", Toast.LENGTH_SHORT).show());
        findViewById(R.id.nav_safety).setOnClickListener(v -> openSafetyPage());

        lightButton.setOnClickListener(v -> {
            if (phase == LIGHT_WAITING) {
                return;
            }
            if (!effectiveOnline()) {
                Toast.makeText(this, "车辆离线，不能发送灯控指令", Toast.LENGTH_SHORT).show();
                return;
            }
            if (TextUtils.isEmpty(state.lampSt)) {
                Toast.makeText(this, "灯态未知，暂不能控制", Toast.LENGTH_SHORT).show();
                return;
            }
            String target = "ON".equalsIgnoreCase(state.lampSt) ? "OFF" : "ON";
            beginLightRequest(target);
        });

        // In simulation the stage can be cycled by tapping the big stage text.
        stageName.setOnClickListener(v -> cycleSimulationStage());
        stageBadge.setOnClickListener(v -> {
            if (MODE_MOCK.equals(mode)) {
                cycleSimulationStage();
            }
        });
    }

    private void onRepoConfigurationChanged() {
        cancelActiveRequest();
        closeRepository();
        configureRepository();
    }

    /** Builds the selected data source and a placeholder state. */
    private void configureRepository() {
        repoGeneration++;
        fetchInFlight = false;
        consecutiveErrors = 0;
        networkOffline = false;
        hasState = false;
        activeRequestSeq = ++commandSeq;

        state = new MineState();
        state.vehicleId = vehicleId;
        state.source = mode;

        if (MODE_MOCK.equals(mode)) {
            mockRepo = new MockMineRepository(vehicleId, demoOutcome, demoOnline);
            repo = mockRepo;
            state.online = demoOnline;
            state.stage = mockRepo.getStage();
            state.lampSt = "OFF";
            state.temp = 22;
            state.humi = 45;
            state.lumi = 860;
            state.speed = 18;
            state.battery = 72;
            state.propertiesPresent = true;
            state.hasRisk = true;
            state.riskId = "PED-01";
            state.riskTitle = "行人接近";
            state.riskLevel = "中风险";
            state.riskDistance = 5.2D;
            state.sampleTimeMillis = System.currentTimeMillis();
            state.sampleTimeRaw = null;
        } else {
            repo = new HttpMineRepository(baseUrl);
            mockRepo = null;
            state.online = true;
            state.propertiesPresent = false;
        }

        phase = LIGHT_IDLE;
        pendingTarget = null;
        commandAccepted = false;
        waitingSpinner = false;
        requestStartMs = 0L;
        successSampleTimeMs = 0L;
        rejectionReason = null;
        failureMessage = null;
        renderAll();

        if (resumed) {
            schedulePoll(0);
        }
    }

    private void closeRepository() {
        handler.removeCallbacks(pollRunnable);
        if (mockRepo != null) {
            mockRepo.close();
            mockRepo = null;
        }
        repo = null;
    }

    @Override
    protected void onResume() {
        super.onResume();
        resumed = true;
        handler.post(clockRunnable);
        if (phase == LIGHT_WAITING) {
            handler.removeCallbacks(waitingUiRunnable);
            handler.post(waitingUiRunnable);
        }
        if (repo != null) {
            schedulePoll(0);
        }
    }

    @Override
    protected void onPause() {
        super.onPause();
        resumed = false;
        handler.removeCallbacks(pollRunnable);
        handler.removeCallbacks(clockRunnable);
        handler.removeCallbacks(waitingUiRunnable);
    }

    @Override
    protected void onDestroy() {
        super.onDestroy();
        destroyed = true;
        handler.removeCallbacksAndMessages(null);
        closeRepository();
    }

    @Override
    public void onWindowFocusChanged(boolean hasFocus) {
        super.onWindowFocusChanged(hasFocus);
        if (hasFocus) {
            hideSystemUi();
        }
    }

    private void hideSystemUi() {
        getWindow().getDecorView().setSystemUiVisibility(
                View.SYSTEM_UI_FLAG_LAYOUT_STABLE
                        | View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION
                        | View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN
                        | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION
                        | View.SYSTEM_UI_FLAG_FULLSCREEN
                        | View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY);
    }

    private void schedulePoll(long delayMs) {
        handler.removeCallbacks(pollRunnable);
        if (resumed && repo != null) {
            handler.postDelayed(pollRunnable, delayMs);
        }
    }

    private final Runnable pollRunnable = new Runnable() {
        @Override
        public void run() {
            if (!resumed || repo == null || destroyed) {
                return;
            }
            if (fetchInFlight) {
                handler.postDelayed(this, 300L);
                return;
            }
            final MineRepository requestRepo = repo;
            final int generation = repoGeneration;
            fetchInFlight = true;
            requestRepo.fetchState(vehicleId, new MineRepository.StateCallback() {
                @Override
                public void onState(MineState newState) {
                    if (destroyed || generation != repoGeneration) {
                        return;
                    }
                    fetchInFlight = false;
                    if (newState == null) {
                        return;
                    }
                    consecutiveErrors = 0;
                    networkOffline = false;
                    handleState(newState);
                    schedulePoll(phase == LIGHT_WAITING ? 350L : 2000L);
                }

                @Override
                public void onError(String code, String message) {
                    if (destroyed || generation != repoGeneration) {
                        return;
                    }
                    fetchInFlight = false;
                    consecutiveErrors++;
                    if (!hasState || consecutiveErrors >= 2) {
                        networkOffline = true;
                    }
                    renderAll();
                    schedulePoll(phase == LIGHT_WAITING ? 350L : 2000L);
                }
            });
        }
    };

    private void handleState(MineState incoming) {
        MineState previous = state;
        if (incoming.online) {
            state = incoming;
            if (TextUtils.isEmpty(state.vehicleId)) {
                state.vehicleId = vehicleId;
            }
        } else {
            MineState merged = previous.copy();
            merged.online = false;
            merged.vehicleId = TextUtils.isEmpty(incoming.vehicleId) ? previous.vehicleId : incoming.vehicleId;
            if (!TextUtils.isEmpty(incoming.source)) {
                merged.source = incoming.source;
            }
            if (incoming.sampleTimeMillis > 0) {
                merged.sampleTimeMillis = incoming.sampleTimeMillis;
                merged.sampleTimeRaw = incoming.sampleTimeRaw;
            }
            if (incoming.stage != null) {
                merged.stage = incoming.stage;
            }
            if (incoming.lampSt != null) {
                merged.lampSt = incoming.lampSt;
            }
            if (incoming.propertiesPresent) {
                merged.temp = incoming.temp;
                merged.humi = incoming.humi;
                merged.lumi = incoming.lumi;
                merged.speed = incoming.speed;
                merged.battery = incoming.battery;
                merged.lampSt = incoming.lampSt;
                merged.propertiesPresent = true;
            }
            if (incoming.hasRisk) {
                merged.hasRisk = true;
                merged.riskId = incoming.riskId;
                merged.riskTitle = incoming.riskTitle;
                merged.riskLevel = incoming.riskLevel;
                merged.riskDistance = incoming.riskDistance;
            }
            state = merged;
        }
        hasState = true;
        if (phase == LIGHT_WAITING) {
            maybeCompleteWaiting();
        }
        renderAll();
        maybeAutoRequest();
    }

    private void maybeCompleteWaiting() {
        if (phase != LIGHT_WAITING || pendingTarget == null) {
            return;
        }
        if (!state.online || TextUtils.isEmpty(state.lampSt)) {
            return;
        }
        if (!pendingTarget.equalsIgnoreCase(state.lampSt)) {
            return;
        }
        // The lamp must be confirmed by a report sampled after this request.
        if (state.sampleTimeMillis <= 0 || state.sampleTimeMillis <= requestStartMs) {
            return;
        }
        phase = LIGHT_SUCCESS;
        pendingTarget = null;
        commandAccepted = true;
        successSampleTimeMs = state.sampleTimeMillis;
        handler.removeCallbacks(timeoutRunnable);
        handler.removeCallbacks(waitingUiRunnable);
        renderAll();
    }

    private void beginLightRequest(String target) {
        final int seq = ++commandSeq;
        activeRequestSeq = seq;
        pendingTarget = target;
        phase = LIGHT_WAITING;
        commandAccepted = false;
        waitingSpinner = false;
        requestStartMs = System.currentTimeMillis();
        successSampleTimeMs = 0L;
        rejectionReason = null;
        failureMessage = null;

        handler.removeCallbacks(timeoutRunnable);
        handler.removeCallbacks(waitingUiRunnable);
        handler.postDelayed(timeoutRunnable, Math.max(2, timeoutSec) * 1000L);
        handler.post(waitingUiRunnable);
        renderLight();

        String requestId = "req-" + UUID.randomUUID().toString();
        final MineRepository requestRepo = repo;
        if (requestRepo == null) {
            phase = LIGHT_FAILED;
            failureMessage = "无可用数据源";
            renderAll();
            return;
        }
        requestRepo.requestLight(vehicleId, target, requestId, new MineRepository.CommandCallback() {
            @Override
            public void onAccepted(String acceptedId) {
                if (destroyed || seq != activeRequestSeq || phase != LIGHT_WAITING) {
                    return;
                }
                // Acceptance is not confirmation. Keep waiting for a later lampSt.
                commandAccepted = true;
                waitingSpinner = true;
                renderLight();
                handler.removeCallbacks(pollRunnable);
                if (resumed) {
                    handler.post(pollRunnable);
                }
            }

            @Override
            public void onRejected(String reason) {
                if (destroyed || seq != activeRequestSeq || phase != LIGHT_WAITING) {
                    return;
                }
                phase = LIGHT_REJECTED;
                rejectionReason = reason == null ? "车端拒绝本次指令" : reason;
                pendingTarget = null;
                handler.removeCallbacks(timeoutRunnable);
                handler.removeCallbacks(waitingUiRunnable);
                waitingSpinner = false;
                renderLight();
            }

            @Override
            public void onError(String code, String message) {
                if (destroyed || seq != activeRequestSeq || phase != LIGHT_WAITING) {
                    return;
                }
                phase = LIGHT_FAILED;
                failureMessage = message == null ? "灯控请求失败" : message;
                pendingTarget = null;
                handler.removeCallbacks(timeoutRunnable);
                handler.removeCallbacks(waitingUiRunnable);
                waitingSpinner = false;
                renderLight();
            }
        });
    }

    private void cancelActiveRequest() {
        activeRequestSeq = ++commandSeq;
        phase = LIGHT_IDLE;
        pendingTarget = null;
        commandAccepted = false;
        waitingSpinner = false;
        requestStartMs = 0L;
        successSampleTimeMs = 0L;
        rejectionReason = null;
        failureMessage = null;
        handler.removeCallbacks(timeoutRunnable);
        handler.removeCallbacks(waitingUiRunnable);
    }

    private final Runnable timeoutRunnable = new Runnable() {
        @Override
        public void run() {
            if (phase != LIGHT_WAITING || destroyed) {
                return;
            }
            phase = LIGHT_TIMEOUT;
            pendingTarget = null;
            waitingSpinner = false;
            commandAccepted = false;
            handler.removeCallbacks(waitingUiRunnable);
            renderLight();
        }
    };

    private final Runnable waitingUiRunnable = new Runnable() {
        @Override
        public void run() {
            if (phase != LIGHT_WAITING || destroyed) {
                return;
            }
            renderLight();
            handler.postDelayed(this, 250L);
        }
    };

    private final Runnable clockRunnable = new Runnable() {
        @Override
        public void run() {
            updateClock();
            if (resumed) {
                handler.postDelayed(this, 1000L);
            }
        }
    };

    private void updateClock() {
        Date now = new Date();
        clockText.setText(timeFormat.format(now));
        dateText.setText(dateFormat.format(now));
    }

    private boolean effectiveOnline() {
        return state != null && state.online && !networkOffline;
    }

    private boolean dataStale() {
        return state != null && state.online && state.sampleTimeMillis > 0
                && System.currentTimeMillis() - state.sampleTimeMillis > 30000L;
    }

    private String sourceLabel() {
        if ("mock".equalsIgnoreCase(state.source)) {
            return "模拟数据";
        }
        if ("http".equalsIgnoreCase(state.source)) {
            return "HTTP 服务";
        }
        return MODE_HTTP.equals(mode) ? "HTTP 服务" : "模拟数据";
    }

    private String sampleTimeText() {
        if (state == null || state.sampleTimeMillis <= 0) {
            return "未知";
        }
        return timeFormat.format(new Date(state.sampleTimeMillis));
    }

    private void renderAll() {
        renderTop();
        renderVehicle();
        renderTelemetry();
        renderLight();
        renderBottom();
    }

    private void renderTop() {
        boolean online = effectiveOnline();
        vehicleIdView.setText(TextUtils.isEmpty(vehicleId) ? "未知" : vehicleId);

        if (!online) {
            sourcePill.setText("● 离线 · 旧数据");
            sourcePill.setBackgroundResource(R.drawable.bg_mine_pill_offline);
            sourcePill.setTextColor(Color.parseColor("#FFB0B0"));
        } else if (MODE_HTTP.equals(mode)) {
            sourcePill.setText("● HTTP 服务");
            sourcePill.setBackgroundResource(R.drawable.bg_mine_pill_http);
            sourcePill.setTextColor(Color.parseColor("#B9F7FF"));
        } else {
            sourcePill.setText("● 模拟数据");
            sourcePill.setBackgroundResource(R.drawable.bg_mine_pill_sim);
            sourcePill.setTextColor(Color.parseColor("#FFD68F"));
        }
    }

    private void renderVehicle() {
        boolean online = effectiveOnline();
        onlineText.setText(online ? "在线" : "离线");
        onlineText.setTextColor(Color.parseColor(online ? "#8EF1D0" : "#FF9696"));
        onlineDot.setBackgroundResource(online
                ? R.drawable.bg_mine_dot_online : R.drawable.bg_mine_dot_offline);

        sampleTimeView.setText("上报 " + sampleTimeText()
                + (online || state.sampleTimeMillis <= 0 ? "" : "（旧）"));
        sampleTimeView.setTextColor(Color.parseColor(online ? "#9DB8C4" : "#FFABAB"));
        if (state.sampleTimeMillis <= 0) {
            sampleTimeView.setText("上报 未知");
        }

        if (!online) {
            stageBadge.setText("离线");
            stageBadge.setBackgroundResource(R.drawable.bg_mine_badge_amber);
        } else if (MODE_HTTP.equals(mode)) {
            stageBadge.setText("HTTP");
            stageBadge.setBackgroundResource(R.drawable.bg_mine_badge_cyan);
        } else {
            stageBadge.setText("模拟");
            stageBadge.setBackgroundResource(R.drawable.bg_mine_badge_amber);
        }

        String stage = TextUtils.isEmpty(state.stage) ? "未知" : state.stage;
        stageName.setText(stage);
        int stageIndex = -1;
        for (int i = 0; i < STAGES.length; i++) {
            if (STAGES[i].equals(state.stage)) {
                stageIndex = i;
                break;
            }
        }
        for (int i = 0; i < stageDots.length; i++) {
            if (stageIndex < 0) {
                stageDots[i].setBackgroundResource(R.drawable.bg_mine_dot_off);
            } else if (i < stageIndex) {
                stageDots[i].setBackgroundResource(R.drawable.bg_mine_dot_done);
            } else if (i == stageIndex) {
                stageDots[i].setBackgroundResource(R.drawable.bg_mine_dot_current);
            } else {
                stageDots[i].setBackgroundResource(R.drawable.bg_mine_dot_off);
            }
        }
        float[] progress = {20f, 35f, 60f, 80f, 100f};
        stageBar.setProgress(stageIndex < 0 ? 0f : progress[stageIndex]);

        if (state.speed == null) {
            speedValue.setText("未知");
            speedNote.setText("车速缺值");
            speedNote.setTextColor(Color.parseColor("#FF9D9D"));
        } else {
            speedValue.setText(String.valueOf(state.speed));
            if (state.speed > 30) {
                speedNote.setText("超过限速");
                speedNote.setTextColor(Color.parseColor("#FF9D9D"));
            } else {
                speedNote.setText("当前车速正常");
                speedNote.setTextColor(Color.parseColor("#668897"));
            }
        }

        if (state.hasRisk && !TextUtils.isEmpty(state.riskTitle)) {
            StringBuilder risk = new StringBuilder(state.riskTitle);
            if (state.riskDistance != null) {
                risk.append(" · 估算 ")
                        .append(String.format(Locale.US, "%.1f", state.riskDistance))
                        .append(" m");
            }
            riskTitle.setText(risk.toString());
            riskLevel.setText(TextUtils.isEmpty(state.riskLevel) ? "—" : state.riskLevel);
        } else {
            riskTitle.setText("当前无活动告警");
            riskLevel.setText("—");
        }
    }

    private void renderTelemetry() {
        boolean online = effectiveOnline();
        boolean missing = false;
        if (state.temp == null) {
            tempValue.setText("未知");
            missing = true;
        } else {
            tempValue.setText(String.valueOf(state.temp));
        }
        if (state.humi == null) {
            humiValue.setText("未知");
            missing = true;
        } else {
            humiValue.setText(String.valueOf(state.humi));
        }
        if (state.lumi == null) {
            lumiValue.setText("未知");
            missing = true;
        } else {
            lumiValue.setText(String.valueOf(state.lumi));
        }
        if (state.battery == null) {
            batteryValue.setText("未知");
            missing = true;
        } else {
            batteryValue.setText(String.valueOf(state.battery));
        }

        if (!online) {
            runtimeBadge.setText("离线");
            runtimeBadge.setTextColor(Color.parseColor("#FFB0B0"));
        } else if (missing) {
            runtimeBadge.setText("缺值");
            runtimeBadge.setTextColor(Color.parseColor("#FFD391"));
        } else {
            runtimeBadge.setText("实时");
            runtimeBadge.setTextColor(Color.parseColor("#8DB3C1"));
        }
    }

    private void renderLight() {
        boolean online = effectiveOnline();
        String lamp = state.lampSt;
        boolean waiting = phase == LIGHT_WAITING;

        if (waiting) {
            lampView.setMode(MineLampView.MODE_WAITING);
        } else if ("ON".equalsIgnoreCase(lamp)) {
            lampView.setMode(MineLampView.MODE_ON);
        } else {
            lampView.setMode(MineLampView.MODE_OFF);
        }

        if (TextUtils.isEmpty(lamp)) {
            lampState.setText("未知");
            lampState.setTextColor(Color.parseColor("#607C89"));
        } else {
            lampState.setText(lamp.toUpperCase(Locale.ROOT));
            lampState.setTextColor(Color.parseColor("ON".equalsIgnoreCase(lamp) ? "#FFBE4D" : "#90AAB6"));
        }

        if (!online && !waiting) {
            lampCaption.setText("离线 · 保留最后有效灯态");
        } else if (waiting) {
            lampCaption.setText("等待本次请求后的新回报");
        } else {
            lampCaption.setText("车端当前回报");
        }

        lampReportTime.setText("本次回报时间 " + sampleTimeText());
        lampRequestTime.setText(requestStartMs > 0
                ? "请求于 " + timeFormat.format(new Date(requestStartMs)) : "未发送请求");

        boolean canPress = online && !waiting && !TextUtils.isEmpty(lamp);
        lightButton.setEnabled(canPress);

        if (!online && !waiting) {
            lightButton.setText("车辆离线，无法控制");
        } else if (waiting) {
            lightButton.setText("等待车端确认…");
        } else if (phase == LIGHT_TIMEOUT || phase == LIGHT_REJECTED || phase == LIGHT_FAILED) {
            lightButton.setText("重试请求");
        } else if ("ON".equalsIgnoreCase(lamp)) {
            lightButton.setText("请求关灯");
        } else if ("OFF".equalsIgnoreCase(lamp)) {
            lightButton.setText("请求开灯");
        } else {
            lightButton.setText("灯态未知");
        }

        String hold = TextUtils.isEmpty(lamp) ? "未知" : lamp;
        if (waiting) {
            waitingSpinner = true;
            lightProgress.setVisibility(View.VISIBLE);
            lightMessage.setTextColor(Color.parseColor("#FFD18A"));
            float elapsed = Math.max(0f, (System.currentTimeMillis() - requestStartMs) / 1000f);
            String elapsedText = String.format(Locale.US, "%.1f", elapsed);
            if (online) {
                lightMessage.setText((commandAccepted
                        ? "已受理 · 等待本次请求之后的 lampSt 新回报… "
                        : "已发送请求，等待车端受理… ") + elapsedText + " s");
            } else {
                lightMessage.setText("连接中断 · 仍等待本次请求后的新回报… " + elapsedText + " s");
            }
        } else if (phase == LIGHT_SUCCESS) {
            lightProgress.setVisibility(View.GONE);
            waitingSpinner = false;
            lightMessage.setTextColor(Color.parseColor("#8EEBCA"));
            String confirmedAt = successSampleTimeMs > 0
                    ? timeFormat.format(new Date(successSampleTimeMs)) : sampleTimeText();
            lightMessage.setText("已确认 " + hold + " · 收到本次请求后的新 lampSt 回报 " + confirmedAt);
        } else if (phase == LIGHT_TIMEOUT) {
            lightProgress.setVisibility(View.GONE);
            waitingSpinner = false;
            lightMessage.setTextColor(Color.parseColor("#FF9D9D"));
            lightMessage.setText("超时 " + timeoutSec + " s · 未收到请求后的目标 lampSt，车灯保持 " + hold);
        } else if (phase == LIGHT_REJECTED) {
            lightProgress.setVisibility(View.GONE);
            waitingSpinner = false;
            lightMessage.setTextColor(Color.parseColor("#FF9D9D"));
            lightMessage.setText("请求被拒绝 · " + (TextUtils.isEmpty(rejectionReason) ? "车端未执行" : rejectionReason)
                    + " · 车灯保持 " + hold);
        } else if (phase == LIGHT_FAILED) {
            lightProgress.setVisibility(View.GONE);
            waitingSpinner = false;
            lightMessage.setTextColor(Color.parseColor("#FF9D9D"));
            lightMessage.setText("发送失败 · " + (TextUtils.isEmpty(failureMessage) ? "网络异常" : failureMessage)
                    + " · 车灯保持 " + hold);
        } else if (!online) {
            lightProgress.setVisibility(View.GONE);
            waitingSpinner = false;
            lightMessage.setTextColor(Color.parseColor("#648392"));
            lightMessage.setText("车辆离线 · 保留最后有效灯态 " + hold + "，不发送控制命令");
        } else {
            lightProgress.setVisibility(View.GONE);
            waitingSpinner = false;
            lightMessage.setTextColor(Color.parseColor("#648392"));
            lightMessage.setText("就绪 · 收到本次请求之后的新 lampSt 才确认");
        }
    }

    private void renderBottom() {
        boolean online = effectiveOnline();
        int active = state.hasRisk ? 1 : 0;
        alertCount.setText("当前告警 " + active);

        if (state.hasRisk && !TextUtils.isEmpty(state.riskTitle)) {
            StringBuilder alert = new StringBuilder();
            if (!TextUtils.isEmpty(state.riskId)) {
                alert.append(state.riskId).append(" ");
            }
            alert.append(state.riskTitle);
            if (state.riskDistance != null) {
                alert.append(" · 估算 ")
                        .append(String.format(Locale.US, "%.1f", state.riskDistance))
                        .append(" m");
            }
            alertText.setText(alert.toString());
        } else {
            alertText.setText(online ? "暂无活动告警" : "离线 · 保留最后有效车况");
        }

        if (networkOffline) {
            alertSource.setText("连接中断 · 最后有效 " + sampleTimeText());
        } else if (!state.online) {
            alertSource.setText("离线 · 最后有效 " + sampleTimeText());
        } else {
            alertSource.setText("来源：" + sourceLabel()
                    + (dataStale() ? " · 数据过期" : ""));
        }
    }

    private void maybeAutoRequest() {
        if (!autoLightPending || autoRequested || !hasState) {
            return;
        }
        autoRequested = true;
        autoLightPending = false;
        handler.postDelayed(new Runnable() {
            @Override
            public void run() {
                if (destroyed || !effectiveOnline() || phase != LIGHT_IDLE) {
                    return;
                }
                String target = autoTarget;
                if (TextUtils.isEmpty(target)) {
                    target = "ON".equalsIgnoreCase(state.lampSt) ? "OFF" : "ON";
                }
                if (TextUtils.isEmpty(state.lampSt)) {
                    return;
                }
                if (!"ON".equalsIgnoreCase(target) && !"OFF".equalsIgnoreCase(target)) {
                    return;
                }
                beginLightRequest(target.toUpperCase(Locale.ROOT));
            }
        }, 700L);
    }

    private void cycleSimulationStage() {
        if (!MODE_MOCK.equals(mode)) {
            Toast.makeText(this, "作业阶段由成员 3 / 大屏接口提供", Toast.LENGTH_SHORT).show();
            return;
        }
        if (!effectiveOnline()) {
            Toast.makeText(this, "车辆离线，保留最后有效阶段", Toast.LENGTH_SHORT).show();
            return;
        }
        int index = -1;
        for (int i = 0; i < STAGES.length; i++) {
            if (STAGES[i].equals(state.stage)) {
                index = i;
                break;
            }
        }
        String next = STAGES[(index + 1) % STAGES.length];
        if (mockRepo != null) {
            mockRepo.setStage(next);
        }
        state.stage = next;
        state.sampleTimeMillis = System.currentTimeMillis();
        renderAll();
        Toast.makeText(this, "模拟作业阶段：" + next, Toast.LENGTH_SHORT).show();
    }

    private void openSafetyPage() {
        startActivity(new Intent(this, SafetyActivity.class));
    }

    private void showMissionDialog() {
        String current = TextUtils.isEmpty(state.stage) ? "未知" : state.stage;
        String message = "流程：采场装载 → 待确认 → 重载运输 → 破碎站卸料 → 完成\n\n"
                + "当前阶段：" + current + "\n"
                + "当前来源：" + (MODE_MOCK.equals(mode) ? "模拟" : "HTTP 服务") + "\n\n"
                + "与第三组联调时，通道占用或未知应禁用前置仿真与司机确认；"
                + "本机收到后台确认后才更新阶段。";
        AlertDialog dialog = new AlertDialog.Builder(this, R.style.Theme_CarInfo_Mine_Dialog)
                .setTitle("运输任务")
                .setMessage(message)
                .setPositiveButton("知道了", null)
                .create();
        dialog.show();
        applyDialogImmersive(dialog.getWindow());
    }

    private void showAlertsDialog() {
        StringBuilder message = new StringBuilder();
        if (state.hasRisk && !TextUtils.isEmpty(state.riskTitle)) {
            message.append("活动告警\n");
            message.append("• ").append(state.riskId == null ? "EVENT" : state.riskId)
                    .append(" ").append(state.riskTitle).append("\n");
            if (state.riskDistance != null) {
                message.append("  估算距离 ")
                        .append(String.format(Locale.US, "%.1f", state.riskDistance)).append(" m\n");
            }
            if (!TextUtils.isEmpty(state.riskLevel)) {
                message.append("  等级 ").append(state.riskLevel).append("\n");
            }
        } else {
            message.append("当前无活动告警\n");
        }
        message.append("\n已解除样例\n");
        message.append("• FAT-01 疲劳驾驶 · 08:31:00 触发 / 08:31:10 解除\n");
        message.append("• PED-01 行人接近 · 08:07:00 触发 / 08:07:08 解除\n\n");
        message.append("同车事件由大屏与成员 3 / 4 共享；车内画面与原始帧留在本地，界面只显示事件和距离。");

        AlertDialog dialog = new AlertDialog.Builder(this, R.style.Theme_CarInfo_Mine_Dialog)
                .setTitle("告警中心 · " + sourceLabel())
                .setMessage(message.toString())
                .setPositiveButton("知道了", null)
                .create();
        dialog.show();
        applyDialogImmersive(dialog.getWindow());
    }

    private void showSettingsDialog() {
        View view = LayoutInflater.from(this).inflate(R.layout.dialog_mine_settings, null);
        final RadioGroup modeGroup = view.findViewById(R.id.settings_mode);
        final EditText baseUrlEdit = view.findViewById(R.id.settings_base_url);
        final EditText vehicleEdit = view.findViewById(R.id.settings_vehicle);
        final EditText timeoutEdit = view.findViewById(R.id.settings_timeout);
        final RadioGroup outcomeGroup = view.findViewById(R.id.settings_outcome);
        final CheckBox onlineCheck = view.findViewById(R.id.settings_online);

        if (MODE_HTTP.equals(mode)) {
            modeGroup.check(R.id.mode_http);
        } else {
            modeGroup.check(R.id.mode_mock);
        }
        baseUrlEdit.setText(baseUrl);
        vehicleEdit.setText(vehicleId);
        timeoutEdit.setText(String.valueOf(timeoutSec));
        if (MockMineRepository.OUTCOME_TIMEOUT.equals(demoOutcome)) {
            outcomeGroup.check(R.id.outcome_timeout);
        } else if (MockMineRepository.OUTCOME_REJECT.equals(demoOutcome)) {
            outcomeGroup.check(R.id.outcome_reject);
        } else {
            outcomeGroup.check(R.id.outcome_success);
        }
        onlineCheck.setChecked(demoOnline);

        final AlertDialog dialog = new AlertDialog.Builder(this, R.style.Theme_CarInfo_Mine_Dialog)
                .setView(view)
                .setPositiveButton("应用", null)
                .setNegativeButton("取消", null)
                .setNeutralButton("重置模拟", null)
                .create();

        dialog.setOnShowListener(d -> {
            dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(v -> {
                String newMode = modeGroup.getCheckedRadioButtonId() == R.id.mode_http
                        ? MODE_HTTP : MODE_MOCK;
                String newBase = baseUrlEdit.getText().toString().trim();
                String newVehicle = vehicleEdit.getText().toString().trim();
                String timeoutRaw = timeoutEdit.getText().toString().trim();
                if (TextUtils.isEmpty(newVehicle)) {
                    Toast.makeText(this, "车辆编号不能为空", Toast.LENGTH_SHORT).show();
                    return;
                }
                if (MODE_HTTP.equals(newMode)
                        && (!newBase.startsWith("http://") && !newBase.startsWith("https://"))) {
                    Toast.makeText(this, "HTTP 地址需要以 http:// 或 https:// 开头", Toast.LENGTH_SHORT).show();
                    return;
                }
                int newTimeout;
                try {
                    newTimeout = Integer.parseInt(timeoutRaw);
                } catch (Exception e) {
                    Toast.makeText(this, "确认超时需为 3–30 秒", Toast.LENGTH_SHORT).show();
                    return;
                }
                if (newTimeout < 3 || newTimeout > 30) {
                    Toast.makeText(this, "确认超时需为 3–30 秒", Toast.LENGTH_SHORT).show();
                    return;
                }

                mode = newMode;
                baseUrl = newBase;
                vehicleId = newVehicle.toUpperCase(Locale.ROOT);
                timeoutSec = newTimeout;
                demoOutcome = outcomeGroup.getCheckedRadioButtonId() == R.id.outcome_timeout
                        ? MockMineRepository.OUTCOME_TIMEOUT
                        : outcomeGroup.getCheckedRadioButtonId() == R.id.outcome_reject
                        ? MockMineRepository.OUTCOME_REJECT
                        : MockMineRepository.OUTCOME_SUCCESS;
                demoOnline = onlineCheck.isChecked();
                saveSettings();
                dialog.dismiss();
                onRepoConfigurationChanged();
                Toast.makeText(this, "设置已应用", Toast.LENGTH_SHORT).show();
            });

            dialog.getButton(AlertDialog.BUTTON_NEUTRAL).setOnClickListener(v -> {
                mode = MODE_MOCK;
                vehicleId = "MINE-01";
                demoOutcome = MockMineRepository.OUTCOME_SUCCESS;
                demoOnline = true;
                saveSettings();
                dialog.dismiss();
                onRepoConfigurationChanged();
                Toast.makeText(this, "已重置为模拟首页", Toast.LENGTH_SHORT).show();
            });
        });
        dialog.show();

        Window window = dialog.getWindow();
        if (window != null) {
            window.setLayout((int) (getResources().getDisplayMetrics().density * 430f),
                    WindowManager.LayoutParams.WRAP_CONTENT);
            applyDialogImmersive(window);
        }
    }

    /**
     * Dialogs are separate windows, so the Activity's immersive flags do not
     * automatically apply. Keep the system bars hidden while a dialog is open.
     */
    private void applyDialogImmersive(Window window) {
        if (window == null) {
            return;
        }
        window.addFlags(WindowManager.LayoutParams.FLAG_FULLSCREEN);
        window.setStatusBarColor(Color.TRANSPARENT);
        window.setNavigationBarColor(Color.TRANSPARENT);
        window.getDecorView().setSystemUiVisibility(
                View.SYSTEM_UI_FLAG_LAYOUT_STABLE
                        | View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION
                        | View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN
                        | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION
                        | View.SYSTEM_UI_FLAG_FULLSCREEN
                        | View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY);
    }

    private void saveSettings() {
        getSharedPreferences(PREFS_NAME, MODE_PRIVATE).edit()
                .putString(KEY_MODE, mode)
                .putString(KEY_BASE_URL, baseUrl)
                .putString(KEY_VEHICLE, vehicleId)
                .putInt(KEY_TIMEOUT_SEC, timeoutSec)
                .putString(KEY_DEMO_OUTCOME, demoOutcome)
                .putBoolean(KEY_DEMO_ONLINE, demoOnline)
                .apply();
    }
}
