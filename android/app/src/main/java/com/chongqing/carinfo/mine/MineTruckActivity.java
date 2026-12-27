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
import android.widget.SeekBar;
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
    public static final String KEY_DEVICE_ID = "device_id";
    public static final String KEY_TOKEN = "api_token";
    public static final String KEY_TIMEOUT_SEC = "timeout_sec";
    public static final String KEY_DEMO_OUTCOME = "demo_outcome";
    public static final String KEY_DEMO_ONLINE = "demo_online";

    public static final String MODE_MOCK = "mock";
    public static final String MODE_HTTP = "http";
    public static final String MODE_CLOUD = "cloud";

    private static final String DEFAULT_BASE_URL = "http://127.0.0.1:5080";
    private static final String DEFAULT_VEHICLE_ID = "TRUCK-01";
    private static final String DEFAULT_DEVICE_ID = "DEMO-DEVICE-01";
    private static final String[] HTTP_SOURCES = {"test_fixture"};
    private static final String[] CLOUD_SOURCES = {"iotda", "cloud_simulator"};
    private static final String[] STAGES = {"装载", "待确认", "运输", "卸料", "完成"};
    private static final int TEMP_MIN_C = 16;
    private static final int TEMP_MAX_C = 30;
    private static final int FAN_MAX = 8;
    private static final long CONTROL_TIMEOUT_MS = 20000L;

    private static final int LIGHT_IDLE = 0;
    private static final int LIGHT_WAITING = 1;
    private static final int LIGHT_SUCCESS = 2;
    private static final int LIGHT_TIMEOUT = 3;
    private static final int LIGHT_REJECTED = 4;
    private static final int LIGHT_FAILED = 5;

    private final Handler handler = new Handler(Looper.getMainLooper());
    private final SimpleDateFormat timeFormat = new SimpleDateFormat("HH:mm:ss", Locale.CHINA);
    private final SimpleDateFormat dateFormat = new SimpleDateFormat("yyyy-MM-dd · EEE", Locale.CHINA);
    private String appVersionName = "";

    private String mode = MODE_MOCK;
    private String baseUrl = DEFAULT_BASE_URL;
    private String vehicleId = DEFAULT_VEHICLE_ID;
    private String deviceIdAlias = DEFAULT_DEVICE_ID;
    private String apiToken = "";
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
    private String fetchErrorCode;
    private String fetchErrorMessage;

    private int phase = LIGHT_IDLE;
    private int commandSeq;
    private int activeRequestSeq;
    private String pendingTarget;
    private String pendingRequestId;
    private String lastRequestId;
    private boolean pendingRequestReusable;
    private boolean commandAccepted;
    private boolean waitingSpinner;
    private long requestStartMs;
    private long successSampleTimeMs;
    private boolean timeoutFromServer;
    private String timeoutDetail;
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
    private TextView vehicleSubline;
    private TextView versionLabel;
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
    private TextView hvacSummary, controlButton;
    private AlertDialog controlDialog;
    private TextView controlEngineState, controlAcState, controlTempValue, controlFanValue;
    private TextView controlEngineButton, controlAcButton, controlStatus, controlReadOnly;
    private SeekBar controlTempSeek, controlFanSeek;
    private boolean controlBusy;
    private int controlSeq;
    private String controlStatusText = "操作后需收到新的回读才确认。";
    private boolean controlTempTouching;
    private boolean controlFanTouching;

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
        vehicleSubline = findViewById(R.id.device_label);
        sampleTimeView = findViewById(R.id.sample_time);
        versionLabel = findViewById(R.id.version_label);
        try {
            appVersionName = getPackageManager().getPackageInfo(getPackageName(), 0).versionName;
        } catch (Exception ignored) {
            appVersionName = "3.2-final";
        }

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
        hvacSummary = findViewById(R.id.hvac_summary);
        controlButton = findViewById(R.id.control_button);

        ((MineSparkView) findViewById(R.id.spark_temp)).setBarColor(0x995AD7EA);
        ((MineSparkView) findViewById(R.id.spark_humi)).setBarColor(0x995AD7EA);
        ((MineSparkView) findViewById(R.id.spark_lumi)).setBarColor(0x99D3A24E);
        ((MineSparkView) findViewById(R.id.spark_battery)).setBarColor(0x9942C8A4);
    }

    private void loadSettings() {
        SharedPreferences sp = getSharedPreferences(PREFS_NAME, MODE_PRIVATE);
        mode = sp.getString(KEY_MODE, MODE_MOCK);
        baseUrl = sp.getString(KEY_BASE_URL, DEFAULT_BASE_URL);
        vehicleId = sp.getString(KEY_VEHICLE, DEFAULT_VEHICLE_ID);
        deviceIdAlias = sp.getString(KEY_DEVICE_ID, DEFAULT_DEVICE_ID);
        apiToken = sp.getString(KEY_TOKEN, "");
        timeoutSec = sp.getInt(KEY_TIMEOUT_SEC, 5);
        if ("MINE-01".equalsIgnoreCase(vehicleId)) {
            vehicleId = DEFAULT_VEHICLE_ID;
        }
        if (TextUtils.isEmpty(deviceIdAlias)) {
            deviceIdAlias = DEFAULT_DEVICE_ID;
        }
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
        if (intent.hasExtra("device_id")) {
            deviceIdAlias = intent.getStringExtra("device_id");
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

        lightButton.setOnClickListener(v -> onLightButtonClicked());
        controlButton.setOnClickListener(v -> showControlDialog());

        // In simulation the stage can be cycled by tapping the big stage text.
        stageName.setOnClickListener(v -> cycleSimulationStage());
        stageBadge.setOnClickListener(v -> {
            if (MODE_MOCK.equals(mode)) {
                cycleSimulationStage();
            }
        });
    }

    private void onRepoConfigurationChanged() {
        dismissControlDialog();
        cancelControlRequest();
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
        fetchErrorCode = null;
        fetchErrorMessage = null;
        activeRequestSeq = ++commandSeq;

        state = new MineState();
        state.vehicleId = vehicleId;
        state.deviceId = deviceIdAlias;
        state.source = mode;

        if (MODE_MOCK.equals(mode)) {
            mockRepo = new MockMineRepository(vehicleId, demoOutcome, demoOnline);
            repo = mockRepo;
            state.online = demoOnline;
            state.stale = !demoOnline;
            state.stage = "运输";
            state.lampSt = "OFF";
            state.engineSt = "OFF";
            state.acSt = "OFF";
            state.tempDegree = "24";
            state.fanDegree = "1";
            state.temp = 22;
            state.humi = 45;
            state.lumi = 860;
            state.speed = 18;
            state.battery = 72;
            state.propertiesPresent = true;
            state.taskInfoPresent = true;
            state.simulationOnly = true;
            state.runId = "RUN-MOCK-01";
            state.taskId = "HAUL-MOCK-01";
            state.taskChannel = "清空";
            state.loadZone = "采场";
            state.unloadZone = "破碎站";
            state.driverConfirmed = true;
            state.checkActive = false;
            state.revision = 3;
            state.activeRisks = new java.util.ArrayList<>();
            MineState.Risk risk = new MineState.Risk();
            risk.eventId = "PED-01";
            risk.title = "行人接近";
            risk.riskLevel = "warning";
            risk.distanceM = 5.2D;
            risk.source = "test_fixture";
            state.activeRisks.add(risk);
            state.recomputeRiskSummary();
            state.sampleTimeMillis = System.currentTimeMillis();
            state.sampleTimeRaw = null;
        } else if (MODE_CLOUD.equals(mode)) {
            repo = new HttpMineRepository(baseUrl, apiToken, CLOUD_SOURCES,
                    vehicleId, deviceIdAlias, true);
            mockRepo = null;
            state.online = false;
            state.propertiesPresent = false;
            state.taskInfoPresent = false;
        } else {
            repo = new HttpMineRepository(baseUrl, apiToken, HTTP_SOURCES,
                    vehicleId, deviceIdAlias, false);
            mockRepo = null;
            state.online = true;
            state.propertiesPresent = false;
            state.taskInfoPresent = false;
        }

        phase = LIGHT_IDLE;
        pendingTarget = null;
        pendingRequestId = null;
        lastRequestId = null;
        pendingRequestReusable = false;
        commandAccepted = false;
        waitingSpinner = false;
        requestStartMs = 0L;
        successSampleTimeMs = 0L;
        timeoutFromServer = false;
        timeoutDetail = null;
        rejectionReason = null;
        failureMessage = null;
        controlBusy = false;
        controlSeq++;
        controlStatusText = "操作后需收到新的回读才确认。";
        controlTempTouching = false;
        controlFanTouching = false;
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
        dismissControlDialog();
        destroyed = true;
        controlSeq++;
        controlBusy = false;
        handler.removeCallbacksAndMessages(null);
        closeRepository();
        super.onDestroy();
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
                    fetchErrorCode = null;
                    fetchErrorMessage = null;
                    handleState(newState);
                    schedulePoll(phase == LIGHT_WAITING ? 800L : 3000L);
                }

                @Override
                public void onError(String code, String message) {
                    if (destroyed || generation != repoGeneration) {
                        return;
                    }
                    fetchInFlight = false;
                    consecutiveErrors++;
                    fetchErrorCode = code;
                    fetchErrorMessage = message;
                    boolean hardError = "SOURCE_MISMATCH".equals(code)
                            || "VEHICLE_MISMATCH".equals(code)
                            || "DEVICE_MISMATCH".equals(code)
                            || "HTTP_401".equals(code)
                            || "HTTP_403".equals(code);
                    if (!hasState || consecutiveErrors >= 2 || hardError) {
                        networkOffline = true;
                    }
                    renderAll();
                    schedulePoll(phase == LIGHT_WAITING ? 800L : 3000L);
                }
            });
        }
    };

    private void handleState(MineState incoming) {
        if (incoming == null) {
            return;
        }
        MineState merged = state.copy();
        if (!TextUtils.isEmpty(incoming.vehicleId)) {
            merged.vehicleId = incoming.vehicleId;
        }
        if (!TextUtils.isEmpty(incoming.deviceId)) {
            merged.deviceId = incoming.deviceId;
        }
        merged.online = incoming.online;
        merged.stale = incoming.stale;
        merged.cached = incoming.cached;
        merged.hmiInfoPresent = incoming.hmiInfoPresent;
        merged.simulationOnly = incoming.simulationOnly;
        if (!TextUtils.isEmpty(incoming.source)) {
            merged.source = incoming.source;
        }
        if (incoming.serverTimeMillis > 0) {
            merged.serverTimeMillis = incoming.serverTimeMillis;
        }
        if (incoming.ttlSeconds > 0) {
            merged.ttlSeconds = incoming.ttlSeconds;
        }
        if (incoming.hmiInfoPresent && !incoming.cached && !incoming.propertiesPresent) {
            // Offline and no cached telemetry: show 未知/暂无数据, never 0.
            merged.sampleTimeMillis = -1L;
            merged.sampleTimeRaw = null;
            merged.propertiesPresent = false;
            merged.temp = null;
            merged.humi = null;
            merged.lumi = null;
            merged.speed = null;
            merged.battery = null;
            merged.engineSt = null;
            merged.lampSt = null;
            merged.acSt = null;
            merged.tempDegree = null;
            merged.fanDegree = null;
        } else if (incoming.sampleTimeMillis > 0) {
            merged.sampleTimeMillis = incoming.sampleTimeMillis;
            merged.sampleTimeRaw = incoming.sampleTimeRaw;
        }
        if (incoming.propertiesPresent) {
            merged.propertiesPresent = true;
            merged.temp = incoming.temp;
            merged.humi = incoming.humi;
            merged.lumi = incoming.lumi;
            merged.speed = incoming.speed;
            merged.battery = incoming.battery;
            merged.engineSt = incoming.engineSt;
            merged.lampSt = incoming.lampSt;
            merged.acSt = incoming.acSt;
            merged.tempDegree = incoming.tempDegree;
            merged.fanDegree = incoming.fanDegree;
        } else if (incoming.lampSt != null) {
            merged.lampSt = incoming.lampSt;
        }
        if (incoming.taskInfoPresent) {
            merged.replaceTaskFrom(incoming);
        } else if (incoming.stage != null) {
            merged.stage = incoming.stage;
        }
        if (TextUtils.isEmpty(merged.vehicleId)) {
            merged.vehicleId = vehicleId;
        }
        state = merged;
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
        if (!state.online || state.stale || TextUtils.isEmpty(state.lampSt)) {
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
        pendingRequestId = null;
        pendingRequestReusable = false;
        commandAccepted = true;
        successSampleTimeMs = state.sampleTimeMillis;
        handler.removeCallbacks(timeoutRunnable);
        handler.removeCallbacks(waitingUiRunnable);
        renderAll();
    }

    private void showControlDialog() {
        if (controlDialog != null && controlDialog.isShowing()) {
            renderControlDialog();
            return;
        }
        View view = LayoutInflater.from(this).inflate(R.layout.dialog_mine_control, null);
        controlEngineState = view.findViewById(R.id.control_engine_state);
        controlAcState = view.findViewById(R.id.control_ac_state);
        controlEngineButton = view.findViewById(R.id.control_engine_button);
        controlAcButton = view.findViewById(R.id.control_ac_button);
        controlTempSeek = view.findViewById(R.id.control_temp_seek);
        controlFanSeek = view.findViewById(R.id.control_fan_seek);
        controlTempValue = view.findViewById(R.id.control_temp_value);
        controlFanValue = view.findViewById(R.id.control_fan_value);
        controlStatus = view.findViewById(R.id.control_status);
        controlReadOnly = view.findViewById(R.id.control_readonly);
        controlTempSeek.setProgress(24);
        controlFanSeek.setMax(FAN_MAX);
        controlFanSeek.setProgress(1);

        controlDialog = new AlertDialog.Builder(this, R.style.Theme_CarInfo_Mine_Dialog)
                .setView(view)
                .create();
        controlDialog.setOnDismissListener(d -> {
            controlDialog = null;
            controlTempTouching = false;
            controlFanTouching = false;
        });
        View close = view.findViewById(R.id.control_close);
        close.setOnClickListener(v -> dismissControlDialog());
        controlEngineButton.setOnClickListener(v -> onEngineControlClicked());
        controlAcButton.setOnClickListener(v -> onAcControlClicked());
        controlTempSeek.setOnSeekBarChangeListener(new SeekBar.OnSeekBarChangeListener() {
            @Override
            public void onProgressChanged(SeekBar seekBar, int progress, boolean fromUser) {
                if (controlTempValue != null) {
                    controlTempValue.setText(progress + "℃");
                }
            }

            @Override
            public void onStartTrackingTouch(SeekBar seekBar) {
                controlTempTouching = true;
            }

            @Override
            public void onStopTrackingTouch(SeekBar seekBar) {
                controlTempTouching = false;
                sendControlCommand("Temp", String.valueOf(seekBar.getProgress()), "温度");
            }
        });
        controlFanSeek.setOnSeekBarChangeListener(new SeekBar.OnSeekBarChangeListener() {
            @Override
            public void onProgressChanged(SeekBar seekBar, int progress, boolean fromUser) {
                if (controlFanValue != null) {
                    controlFanValue.setText(progress + "档");
                }
            }

            @Override
            public void onStartTrackingTouch(SeekBar seekBar) {
                controlFanTouching = true;
            }

            @Override
            public void onStopTrackingTouch(SeekBar seekBar) {
                controlFanTouching = false;
                sendControlCommand("Fen", String.valueOf(seekBar.getProgress()), "风量");
            }
        });

        controlDialog.show();
        Window window = controlDialog.getWindow();
        if (window != null) {
            window.setLayout((int) (getResources().getDisplayMetrics().density * 430f),
                    WindowManager.LayoutParams.WRAP_CONTENT);
            applyDialogImmersive(window);
        }
        renderControlDialog();
    }

    private void dismissControlDialog() {
        if (controlDialog != null) {
            controlDialog.dismiss();
            controlDialog = null;
        }
    }

    private void cancelControlRequest() {
        controlSeq++;
        controlBusy = false;
        controlStatusText = "操作后需收到新的回读才确认。";
    }

    private void onEngineControlClicked() {
        if (TextUtils.isEmpty(state.engineSt)) {
            return;
        }
        String target = "ON".equalsIgnoreCase(state.engineSt) ? "OFF" : "ON";
        sendControlCommand("enGin", target, "引擎");
    }

    private void onAcControlClicked() {
        if (TextUtils.isEmpty(state.acSt)) {
            return;
        }
        String target = "ON".equalsIgnoreCase(state.acSt) ? "OFF" : "ON";
        sendControlCommand("ACon", target, "空调");
    }

    private void sendControlCommand(final String commandName, final String target, final String label) {
        if (MODE_CLOUD.equals(mode)) {
            Toast.makeText(this, "云端车况模式本轮只读，不能控制引擎或空调", Toast.LENGTH_SHORT).show();
            return;
        }
        if (controlBusy) {
            Toast.makeText(this, "上一条车辆控制指令尚未确认", Toast.LENGTH_SHORT).show();
            return;
        }
        if (!effectiveOnline() || dataStale() || state.sampleTimeMillis <= 0) {
            Toast.makeText(this, "车辆离线或车况过期，暂不能下发控制", Toast.LENGTH_SHORT).show();
            return;
        }
        final MineRepository requestRepo = repo;
        if (requestRepo == null) {
            Toast.makeText(this, "无可用数据源", Toast.LENGTH_SHORT).show();
            return;
        }
        final int seq = ++controlSeq;
        final String requestId = "CTL-" + UUID.randomUUID().toString();
        controlBusy = true;
        controlStatusText = "确认中：" + label + " " + target;
        renderControlDialog();
        handler.postDelayed(new Runnable() {
            @Override
            public void run() {
                if (destroyed || seq != controlSeq || !controlBusy) {
                    return;
                }
                controlBusy = false;
                controlStatusText = "等待回读超时：" + label + " " + target + " 未确认";
                renderControlDialog();
            }
        }, CONTROL_TIMEOUT_MS);

        requestRepo.sendControl(vehicleId, commandName, target, requestId,
                new MineRepository.ControlCallback() {
                    @Override
                    public void onConfirmed(String confirmedId, String confirmedName,
                                            String confirmedTarget, String observed) {
                        if (destroyed || seq != controlSeq) {
                            return;
                        }
                        controlBusy = false;
                        String value = TextUtils.isEmpty(observed) ? confirmedTarget : observed;
                        if ("enGin".equals(confirmedName)) {
                            state.engineSt = value;
                        } else if ("ACon".equals(confirmedName)) {
                            state.acSt = value;
                        } else if ("Temp".equals(confirmedName)) {
                            state.tempDegree = value;
                        } else if ("Fen".equals(confirmedName)) {
                            state.fanDegree = value;
                        }
                        controlStatusText = "已确认：" + label + " " + value;
                        renderAll();
                        if (resumed) {
                            handler.removeCallbacks(pollRunnable);
                            handler.post(pollRunnable);
                        }
                    }

                    @Override
                    public void onRejected(String reason) {
                        if (destroyed || seq != controlSeq) {
                            return;
                        }
                        controlBusy = false;
                        controlStatusText = "被拒绝：" + label + " " + target
                                + (TextUtils.isEmpty(reason) ? "" : " · " + reason);
                        renderControlDialog();
                    }

                    @Override
                    public void onTimedOut(String reason) {
                        if (destroyed || seq != controlSeq) {
                            return;
                        }
                        controlBusy = false;
                        controlStatusText = "未确认：" + label + " " + target
                                + (TextUtils.isEmpty(reason) ? "" : " · " + reason);
                        renderControlDialog();
                    }

                    @Override
                    public void onError(String code, String message) {
                        if (destroyed || seq != controlSeq) {
                            return;
                        }
                        controlBusy = false;
                        controlStatusText = "控制失败：" + (TextUtils.isEmpty(message) ? code : message);
                        renderControlDialog();
                    }
                });
    }

    private void renderControlDialog() {
        if (controlDialog == null || !controlDialog.isShowing() || controlEngineState == null) {
            return;
        }
        boolean cloud = MODE_CLOUD.equals(mode);
        boolean offline = !effectiveOnline() || dataStale();
        boolean baseEnabled = !cloud && !controlBusy && !offline;
        controlReadOnly.setVisibility(cloud ? View.VISIBLE : View.GONE);

        String engine = TextUtils.isEmpty(state.engineSt) ? "未知" : state.engineSt;
        String ac = TextUtils.isEmpty(state.acSt) ? "未知" : state.acSt;
        controlEngineState.setText(engine);
        controlAcState.setText(ac);
        boolean engineKnown = !TextUtils.isEmpty(state.engineSt);
        boolean acKnown = !TextUtils.isEmpty(state.acSt);
        boolean tempKnown = !TextUtils.isEmpty(state.tempDegree);
        boolean fanKnown = !TextUtils.isEmpty(state.fanDegree);

        controlEngineButton.setEnabled(baseEnabled && engineKnown);
        controlEngineButton.setAlpha(baseEnabled && engineKnown ? 1f : 0.45f);
        if (controlBusy) {
            controlEngineButton.setText("确认中…");
        } else if (cloud) {
            controlEngineButton.setText("云端只读");
        } else if (!engineKnown) {
            controlEngineButton.setText("等待状态");
        } else {
            controlEngineButton.setText("ON".equalsIgnoreCase(state.engineSt) ? "关闭引擎" : "启动引擎");
        }

        controlAcButton.setEnabled(baseEnabled && acKnown);
        controlAcButton.setAlpha(baseEnabled && acKnown ? 1f : 0.45f);
        if (controlBusy) {
            controlAcButton.setText("确认中…");
        } else if (cloud) {
            controlAcButton.setText("云端只读");
        } else if (!acKnown) {
            controlAcButton.setText("等待状态");
        } else {
            controlAcButton.setText("ON".equalsIgnoreCase(state.acSt) ? "关闭空调" : "开启空调");
        }

        int temp = 24;
        if (tempKnown) {
            try {
                temp = Integer.parseInt(state.tempDegree);
            } catch (Exception ignored) {
            }
        }
        temp = Math.max(TEMP_MIN_C, Math.min(TEMP_MAX_C, temp));
        if (!controlBusy && !controlTempTouching) {
            controlTempSeek.setProgress(temp);
        }
        controlTempValue.setText(tempKnown ? state.tempDegree + "℃" : "--℃");

        int fan = 1;
        if (fanKnown) {
            try {
                fan = Integer.parseInt(state.fanDegree);
            } catch (Exception ignored) {
            }
        }
        fan = Math.max(0, Math.min(FAN_MAX, fan));
        if (!controlBusy && !controlFanTouching) {
            controlFanSeek.setProgress(fan);
        }
        controlFanValue.setText(fanKnown ? state.fanDegree + "档" : "--档");

        boolean tempEnabled = baseEnabled && tempKnown;
        boolean fanEnabled = baseEnabled && fanKnown;
        controlTempSeek.setEnabled(tempEnabled);
        controlFanSeek.setEnabled(fanEnabled);
        controlTempSeek.setAlpha(tempEnabled ? 1f : 0.45f);
        controlFanSeek.setAlpha(fanEnabled ? 1f : 0.45f);

        if (cloud) {
            controlStatus.setText("云端车况模式本轮只读：只能查看，不能发送引擎或空调控制。");
        } else if (controlBusy) {
            controlStatus.setText(controlStatusText);
        } else if (offline) {
            controlStatus.setText("车辆离线或车况过期，暂不能下发控制。");
        } else if (!acKnown || !tempKnown || !fanKnown) {
            controlStatus.setText("后台尚未返回 condiStr/tempDegree/fenDegree，空调控制暂不可用；"
                    + "请确认成员2后台已应用引擎/空调补丁。");
        } else {
            controlStatus.setText(controlStatusText);
        }
    }

    private void onLightButtonClicked() {
        if (MODE_CLOUD.equals(mode)) {
            Toast.makeText(this, "云端车况模式本轮仅读取车况，未启用灯控", Toast.LENGTH_SHORT).show();
            return;
        }
        if (phase == LIGHT_WAITING) {
            return;
        }
        if (!effectiveOnline()) {
            Toast.makeText(this, "车辆离线或后台连接中断，不能发送灯控指令", Toast.LENGTH_SHORT).show();
            return;
        }
        if (dataStale() || state.sampleTimeMillis <= 0) {
            Toast.makeText(this, "车况已过期，先等待新的有效采样", Toast.LENGTH_SHORT).show();
            return;
        }
        if (TextUtils.isEmpty(state.lampSt)) {
            Toast.makeText(this, "灯态未知，暂不能控制", Toast.LENGTH_SHORT).show();
            return;
        }
        boolean reuse = (phase == LIGHT_TIMEOUT || phase == LIGHT_FAILED)
                && pendingRequestReusable
                && !TextUtils.isEmpty(pendingRequestId)
                && !TextUtils.isEmpty(pendingTarget);
        String target = reuse ? pendingTarget
                : ("ON".equalsIgnoreCase(state.lampSt) ? "OFF" : "ON");
        if (!"ON".equalsIgnoreCase(target) && !"OFF".equalsIgnoreCase(target)) {
            Toast.makeText(this, "目标灯态无效", Toast.LENGTH_SHORT).show();
            return;
        }
        beginLightRequest(target.toUpperCase(Locale.ROOT), reuse);
    }

    private void beginLightRequest(String target, boolean reuseRequestId) {
        final int seq = ++commandSeq;
        activeRequestSeq = seq;
        final String requestId;
        if (reuseRequestId && !TextUtils.isEmpty(pendingRequestId)) {
            // Same logical operation retried: keep the original requestId and
            // original request timestamp. The server deduplicates on requestId.
            pendingTarget = target;
            requestId = pendingRequestId;
        } else {
            pendingTarget = target;
            requestId = "A-" + UUID.randomUUID().toString();
            pendingRequestId = requestId;
            requestStartMs = System.currentTimeMillis();
        }
        lastRequestId = requestId;
        pendingRequestReusable = true;
        phase = LIGHT_WAITING;
        commandAccepted = false;
        waitingSpinner = false;
        successSampleTimeMs = 0L;
        timeoutFromServer = false;
        timeoutDetail = null;
        rejectionReason = null;
        failureMessage = null;

        handler.removeCallbacks(timeoutRunnable);
        handler.removeCallbacks(waitingUiRunnable);
        handler.postDelayed(timeoutRunnable, Math.max(2, timeoutSec) * 1000L);
        handler.post(waitingUiRunnable);
        renderLight();

        final MineRepository requestRepo = repo;
        if (requestRepo == null) {
            phase = LIGHT_FAILED;
            failureMessage = "无可用数据源";
            handler.removeCallbacks(timeoutRunnable);
            handler.removeCallbacks(waitingUiRunnable);
            waitingSpinner = false;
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
                handler.removeCallbacks(waitingUiRunnable);
                handler.post(waitingUiRunnable);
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
                pendingRequestId = null;
                pendingRequestReusable = false;
                handler.removeCallbacks(timeoutRunnable);
                handler.removeCallbacks(waitingUiRunnable);
                waitingSpinner = false;
                renderLight();
            }

            @Override
            public void onTimedOut(String reason) {
                if (destroyed || seq != activeRequestSeq || phase != LIGHT_WAITING) {
                    return;
                }
                phase = LIGHT_TIMEOUT;
                timeoutFromServer = true;
                timeoutDetail = reason;
                // The server closed this requestId with a definitive timeout.
                // A fresh retry must be a new request, otherwise the server
                // would just replay the stored timeout instead of sending again.
                pendingRequestReusable = false;
                handler.removeCallbacks(timeoutRunnable);
                handler.removeCallbacks(waitingUiRunnable);
                waitingSpinner = false;
                commandAccepted = false;
                renderLight();
            }

            @Override
            public void onError(String code, String message) {
                if (destroyed || seq != activeRequestSeq || phase != LIGHT_WAITING) {
                    return;
                }
                phase = LIGHT_FAILED;
                failureMessage = message == null ? "灯控请求失败" : message;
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
        pendingRequestId = null;
        lastRequestId = null;
        pendingRequestReusable = false;
        commandAccepted = false;
        waitingSpinner = false;
        requestStartMs = 0L;
        successSampleTimeMs = 0L;
        timeoutFromServer = false;
        timeoutDetail = null;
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
            timeoutFromServer = false;
            timeoutDetail = null;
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
        if (state == null) {
            return false;
        }
        // The backend's stale flag is authoritative. For replayable offline
        // samples compare sampleTime with the same payload's serverTime, not
        // with the phone clock.
        if (state.stale) {
            return true;
        }
        if (state.sampleTimeMillis > 0) {
            long reference = state.serverTimeMillis > 0
                    ? state.serverTimeMillis : System.currentTimeMillis();
            long ttl = state.ttlSeconds > 0 ? state.ttlSeconds : 60L;
            return reference - state.sampleTimeMillis > ttl * 1000L;
        }
        return false;
    }

    private String sourceLabel() {
        if ("mock".equalsIgnoreCase(state.source)) {
            return "模拟数据";
        }
        if ("test_fixture".equalsIgnoreCase(state.source)) {
            return "测试桩（模拟）";
        }
        if ("cloud_simulator".equalsIgnoreCase(state.source)) {
            return "云端模拟";
        }
        if ("simulation".equalsIgnoreCase(state.source)) {
            return "模拟服务";
        }
        if ("iotda".equalsIgnoreCase(state.source)) {
            return "云端 IoTDA";
        }
        if ("http".equalsIgnoreCase(state.source)) {
            return "HTTP 服务";
        }
        if (MODE_CLOUD.equals(mode)) {
            return "云端只读";
        }
        return MODE_HTTP.equals(mode) ? "HTTP 服务" : "模拟数据";
    }

    private boolean sourceIsSimulated() {
        return "mock".equalsIgnoreCase(state.source)
                || "test_fixture".equalsIgnoreCase(state.source)
                || "cloud_simulator".equalsIgnoreCase(state.source)
                || "simulation".equalsIgnoreCase(state.source);
    }

    private String displayRiskLevel(String raw) {
        if ("danger".equalsIgnoreCase(raw)) {
            return "高风险";
        }
        if ("warning".equalsIgnoreCase(raw)) {
            return "中风险";
        }
        if ("none".equalsIgnoreCase(raw)) {
            return "已解除";
        }
        return TextUtils.isEmpty(raw) ? "—" : raw;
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
        renderControlDialog();
    }

    private void renderTop() {
        vehicleIdView.setText(TextUtils.isEmpty(vehicleId) ? "未知" : vehicleId);
        if (versionLabel != null) {
            versionLabel.setText("v" + appVersionName
                    + (MODE_CLOUD.equals(mode) ? " · 云端只读" : ""));
        }

        if (networkOffline) {
            String text = "● 离线 · 连接失败";
            if ("HTTP_401".equals(fetchErrorCode)) {
                text = "● 鉴权失败 · 检查令牌";
            } else if ("HTTP_403".equals(fetchErrorCode)) {
                text = "● 无访问权限";
            } else if ("CONFIG".equals(fetchErrorCode)) {
                text = "● 后台配置错误";
            } else if ("SOURCE_MISMATCH".equals(fetchErrorCode)) {
                text = "● 来源不匹配";
            } else if ("VEHICLE_MISMATCH".equals(fetchErrorCode)) {
                text = "● 车号不匹配";
            } else if ("DEVICE_MISMATCH".equals(fetchErrorCode)) {
                text = "● 设备别名不匹配";
            }
            sourcePill.setText(text);
            sourcePill.setBackgroundResource(R.drawable.bg_mine_pill_offline);
            sourcePill.setTextColor(Color.parseColor("#FFB0B0"));
        } else if (!state.online) {
            sourcePill.setText(state.cached ? "● 离线 · 旧数据" : "● 离线 · 无数据");
            sourcePill.setBackgroundResource(R.drawable.bg_mine_pill_offline);
            sourcePill.setTextColor(Color.parseColor("#FFB0B0"));
        } else if (dataStale()) {
            sourcePill.setText("● " + sourceLabel() + " · 过期");
            sourcePill.setBackgroundResource(R.drawable.bg_mine_pill_offline);
            sourcePill.setTextColor(Color.parseColor("#FFB0B0"));
        } else if (sourceIsSimulated()) {
            sourcePill.setText("● " + sourceLabel());
            sourcePill.setBackgroundResource(R.drawable.bg_mine_pill_sim);
            sourcePill.setTextColor(Color.parseColor("#FFD68F"));
        } else {
            sourcePill.setText("● " + sourceLabel());
            sourcePill.setBackgroundResource(R.drawable.bg_mine_pill_http);
            sourcePill.setTextColor(Color.parseColor("#B9F7FF"));
        }
    }

    private void renderVehicle() {
        boolean online = effectiveOnline();
        boolean stale = dataStale();
        onlineText.setText(!online ? "离线" : (stale ? "在线 · 过期" : "在线"));
        onlineText.setTextColor(Color.parseColor(!online ? "#FF9696"
                : (stale ? "#FFD391" : "#8EF1D0")));
        onlineDot.setBackgroundResource(online
                ? R.drawable.bg_mine_dot_online : R.drawable.bg_mine_dot_offline);
        String shownDevice = TextUtils.isEmpty(state.deviceId) ? deviceIdAlias : state.deviceId;
        vehicleSubline.setText("设备 " + (TextUtils.isEmpty(shownDevice) ? "未知" : shownDevice));

        String reportText = "上报 " + sampleTimeText()
                + ((online && !stale) || state.sampleTimeMillis <= 0 ? "" : "（旧）");
        if (state.sampleTimeMillis <= 0) {
            reportText = "上报 未知";
        }
        if (MODE_CLOUD.equals(mode) && state.serverTimeMillis > 0) {
            reportText += " · 服务 " + timeFormat.format(new Date(state.serverTimeMillis));
        }
        sampleTimeView.setText(reportText);
        sampleTimeView.setTextColor(Color.parseColor(online && !stale ? "#9DB8C4" : "#FFABAB"));

        if (!online) {
            stageBadge.setText("离线");
            stageBadge.setBackgroundResource(R.drawable.bg_mine_badge_amber);
        } else if (stale) {
            stageBadge.setText("过期");
            stageBadge.setBackgroundResource(R.drawable.bg_mine_badge_amber);
        } else if (MODE_MOCK.equals(mode)) {
            stageBadge.setText("模拟");
            stageBadge.setBackgroundResource(R.drawable.bg_mine_badge_amber);
        } else if ("test_fixture".equalsIgnoreCase(state.source)) {
            stageBadge.setText("联调");
            stageBadge.setBackgroundResource(R.drawable.bg_mine_badge_cyan);
        } else if ("cloud_simulator".equalsIgnoreCase(state.source)) {
            stageBadge.setText("云模拟");
            stageBadge.setBackgroundResource(R.drawable.bg_mine_badge_cyan);
        } else if ("iotda".equalsIgnoreCase(state.source)) {
            stageBadge.setText("云端");
            stageBadge.setBackgroundResource(R.drawable.bg_mine_badge_cyan);
        } else {
            stageBadge.setText("HTTP");
            stageBadge.setBackgroundResource(R.drawable.bg_mine_badge_cyan);
        }

        String stage;
        if (!TextUtils.isEmpty(state.stage)) {
            stage = state.stage;
        } else {
            stage = state.taskInfoPresent ? "暂无任务"
                    : (MODE_CLOUD.equals(mode) ? "仅车况" : "未知");
        }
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

        String engine = TextUtils.isEmpty(state.engineSt) ? "" : " · 引擎 " + state.engineSt;
        if (state.speed == null) {
            speedValue.setText("未知");
            speedNote.setText("车速缺值" + engine);
            speedNote.setTextColor(Color.parseColor("#FF9D9D"));
        } else {
            speedValue.setText(String.valueOf(state.speed));
            if (state.speed > 30) {
                speedNote.setText("超过限速" + engine);
                speedNote.setTextColor(Color.parseColor("#FF9D9D"));
            } else {
                speedNote.setText("当前车速正常" + engine);
                speedNote.setTextColor(Color.parseColor("#668897"));
            }
        }

        String ac = TextUtils.isEmpty(state.acSt) ? "未知" : state.acSt;
        String tempSet = TextUtils.isEmpty(state.tempDegree) ? "--" : state.tempDegree;
        String fanSet = TextUtils.isEmpty(state.fanDegree) ? "--" : state.fanDegree;
        hvacSummary.setText("空调 " + ac + " · 设定 " + tempSet + "℃ · 风量 " + fanSet + "档");

        if (!state.taskInfoPresent) {
            riskTitle.setText("本轮未读取告警");
            riskLevel.setText("—");
        } else if (state.hasRisk && !TextUtils.isEmpty(state.riskTitle)) {
            StringBuilder risk = new StringBuilder(state.riskTitle);
            if (state.riskDistance != null) {
                risk.append(" · 估算 ")
                        .append(String.format(Locale.US, "%.1f", state.riskDistance))
                        .append(" m");
            }
            riskTitle.setText(risk.toString());
            riskLevel.setText(displayRiskLevel(state.riskLevel));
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
        } else if (dataStale()) {
            runtimeBadge.setText("过期");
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
        boolean stale = dataStale();
        boolean readOnly = MODE_CLOUD.equals(mode);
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
            lampCaption.setText(networkOffline ? "读取失败 · 保留最后有效灯态"
                    : (state.cached ? "离线 · 保留最后有效灯态" : "离线 · 无缓存灯态"));
        } else if (stale && !waiting) {
            lampCaption.setText("数据过期 · 保留最后有效灯态");
        } else if (readOnly) {
            lampCaption.setText("云端只读 · 当前灯态");
        } else if (waiting) {
            lampCaption.setText("等待本次请求后的新回报");
        } else {
            lampCaption.setText("车端当前回报");
        }

        lampReportTime.setText("本次回报时间 " + sampleTimeText());
        if (!TextUtils.isEmpty(lastRequestId)) {
            String at = requestStartMs > 0
                    ? timeFormat.format(new Date(requestStartMs)) : "—";
            lampRequestTime.setText("请求 " + at + "\n编号 " + lastRequestId);
        } else if (requestStartMs > 0) {
            lampRequestTime.setText("请求于 " + timeFormat.format(new Date(requestStartMs)));
        } else {
            lampRequestTime.setText("未发送请求");
        }

        boolean canPress = online && !stale && !waiting && !readOnly && !TextUtils.isEmpty(lamp)
                && state.sampleTimeMillis > 0;
        lightButton.setEnabled(canPress);

        if (waiting) {
            lightButton.setText("等待车端确认…");
        } else if (readOnly) {
            lightButton.setText("云端只读 · 本轮仅车况");
        } else if (!online) {
            lightButton.setText("车辆离线，无法控制");
        } else if (stale) {
            lightButton.setText("数据过期，暂不能控制");
        } else if (phase == LIGHT_TIMEOUT || phase == LIGHT_FAILED) {
            lightButton.setText(pendingRequestReusable && !TextUtils.isEmpty(pendingRequestId)
                    ? "重试请求" : "重新请求");
        } else if (phase == LIGHT_REJECTED) {
            lightButton.setText("重新请求");
        } else if ("ON".equalsIgnoreCase(lamp)) {
            lightButton.setText("请求关灯");
        } else if ("OFF".equalsIgnoreCase(lamp)) {
            lightButton.setText("请求开灯");
        } else {
            lightButton.setText("灯态未知");
        }

        String hold = TextUtils.isEmpty(lamp) ? "未知" : lamp;
        if (readOnly) {
            lightProgress.setVisibility(View.GONE);
            waitingSpinner = false;
            lightMessage.setTextColor(Color.parseColor("#648392"));
            if (networkOffline) {
                lightMessage.setText("云端只读 · 读取失败，保留最后有效灯态 " + hold);
            } else if (!online) {
                lightMessage.setText("云端只读 · 车辆离线，"
                        + (state.cached ? "保留最后有效灯态 " : "暂无缓存灯态 ")
                        + hold + "，不发送控制命令");
            } else if (stale) {
                lightMessage.setText("云端只读 · 数据过期，保留最后有效灯态 " + hold);
            } else {
                lightMessage.setText("云端只读 · 本轮仅读取车况，不发送灯控命令");
            }
        } else if (waiting) {
            waitingSpinner = true;
            lightProgress.setVisibility(View.VISIBLE);
            lightMessage.setTextColor(Color.parseColor("#FFD18A"));
            float elapsed = Math.max(0f, (System.currentTimeMillis() - requestStartMs) / 1000f);
            String elapsedText = String.format(Locale.US, "%.1f", elapsed);
            if (!online) {
                lightMessage.setText("连接中断 · 仍等待本次请求后的新回报… " + elapsedText + " s");
            } else if (stale) {
                lightMessage.setText("数据过期 · 仍等待本次请求后的新回报… " + elapsedText + " s");
            } else {
                lightMessage.setText((commandAccepted
                        ? "已受理 · 等待本次请求之后的 lampSt 新回报… "
                        : "已发送请求，等待车端受理… ") + elapsedText + " s");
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
            if (timeoutFromServer) {
                lightMessage.setText("后台回读超时 · 车灯保持 " + hold);
            } else {
                lightMessage.setText("超时 " + timeoutSec + " s · 未收到请求后的目标 lampSt，车灯保持 " + hold);
            }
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
        } else if (stale) {
            lightProgress.setVisibility(View.GONE);
            waitingSpinner = false;
            lightMessage.setTextColor(Color.parseColor("#FF9D9D"));
            lightMessage.setText("数据过期 · 保留最后有效灯态 " + hold + "，不发送控制命令");
        } else {
            lightProgress.setVisibility(View.GONE);
            waitingSpinner = false;
            lightMessage.setTextColor(Color.parseColor("#648392"));
            lightMessage.setText("就绪 · 收到本次请求之后的新 lampSt 才确认");
        }
    }

    private void renderBottom() {
        boolean online = effectiveOnline();
        int active = state.activeRiskCount;
        alertCount.setText(state.taskInfoPresent ? "当前告警 " + active : "告警未读取");

        if (!state.taskInfoPresent) {
            alertText.setText("云端只读 · 本轮未读取任务 / 告警");
        } else if (state.hasRisk && !TextUtils.isEmpty(state.riskTitle)) {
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
            alertText.setText(online ? "暂无活动告警"
                    : (state.cached ? "离线 · 保留最后有效车况" : "离线 · 暂无缓存数据"));
        }

        if (networkOffline) {
            if ("HTTP_401".equals(fetchErrorCode)) {
                alertSource.setText("连接失败 · 检查后台令牌");
            } else if ("HTTP_403".equals(fetchErrorCode)) {
                alertSource.setText("连接失败 · 无访问权限");
            } else if ("SOURCE_MISMATCH".equals(fetchErrorCode)) {
                alertSource.setText("连接失败 · 数据来源不匹配");
            } else if ("VEHICLE_MISMATCH".equals(fetchErrorCode)) {
                alertSource.setText("连接失败 · 车号不匹配");
            } else if ("DEVICE_MISMATCH".equals(fetchErrorCode)) {
                alertSource.setText("连接失败 · 设备别名不匹配");
            } else {
                alertSource.setText("连接中断 · 最后有效 " + sampleTimeText());
            }
        } else if (!state.online) {
            alertSource.setText("来源：" + sourceLabel() + " · 离线"
                    + (state.cached ? "旧值 " + sampleTimeText() : "无缓存"));
        } else {
            alertSource.setText("来源：" + sourceLabel()
                    + (dataStale() ? " · 数据过期" : ""));
        }
        controlButton.setAlpha(MODE_CLOUD.equals(mode) ? 0.55f : 1f);
    }

    private void maybeAutoRequest() {
        if (!autoLightPending || autoRequested || !hasState || MODE_CLOUD.equals(mode)) {
            return;
        }
        autoRequested = true;
        autoLightPending = false;
        handler.postDelayed(new Runnable() {
            @Override
            public void run() {
                if (destroyed || !effectiveOnline() || dataStale() || phase != LIGHT_IDLE) {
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
                beginLightRequest(target.toUpperCase(Locale.ROOT), false);
            }
        }, 700L);
    }

    private void cycleSimulationStage() {
        if (MODE_CLOUD.equals(mode)) {
            Toast.makeText(this, "云端车况模式本轮仅读取车况，不读取作业阶段", Toast.LENGTH_SHORT).show();
            return;
        }
        if (!MODE_MOCK.equals(mode)) {
            Toast.makeText(this, "作业阶段由成员 2 联调后台提供", Toast.LENGTH_SHORT).show();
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
        String title = "运输任务";
        String message;
        if (MODE_CLOUD.equals(mode)) {
            title = "云端车况（只读）";
            String server = state.serverTimeMillis > 0
                    ? timeFormat.format(new Date(state.serverTimeMillis)) : "未知";
            message = "本轮仅查询 GET /api/hmi/latest，不读取任务/告警，不发送灯控命令。\n\n"
                    + "车辆编号：" + vehicleId + "\n"
                    + "设备别名：" + (TextUtils.isEmpty(state.deviceId) ? deviceIdAlias : state.deviceId) + "\n"
                    + "原始 source：" + (TextUtils.isEmpty(state.source) ? "未知" : state.source) + "\n"
                    + "采样时间：" + sampleTimeText() + "\n"
                    + "服务端时间：" + server + "\n"
                    + "数据有效期：" + (state.ttlSeconds > 0 ? state.ttlSeconds + " s" : "未知")
                    + " · 缓存：" + (state.cached ? "有" : "无") + "\n"
                    + "在线：" + (state.online ? "是" : "否") + " · stale：" + (state.stale ? "是" : "否");
        } else {
            String current = !TextUtils.isEmpty(state.stage) ? state.stage
                    : (state.taskInfoPresent ? "暂无任务" : "未读取");
            String taskId = !state.taskInfoPresent ? "未读取"
                    : (TextUtils.isEmpty(state.taskId) ? "无" : state.taskId);
            String runId = TextUtils.isEmpty(state.runId) ? "—" : state.runId;
            String channel = TextUtils.isEmpty(state.taskChannel) ? "—" : state.taskChannel;
            String zones = (TextUtils.isEmpty(state.loadZone) ? "—" : state.loadZone)
                    + " → " + (TextUtils.isEmpty(state.unloadZone) ? "—" : state.unloadZone);
            message = "流程：装载 → 待确认 → 运输 → 卸料 → 完成\n\n"
                    + "当前阶段：" + current + "\n"
                    + "任务编号：" + taskId + "\n"
                    + "运行批次：" + runId + "\n"
                    + "通道：" + channel + " · 司机确认：" + (state.driverConfirmed ? "已确认" : "未确认") + "\n"
                    + "检查：" + (state.checkActive ? "进行中" + (TextUtils.isEmpty(state.checkId) ? "" : " " + state.checkId) : "无")
                    + " · 场景版本：" + state.revision + "\n"
                    + "区域：" + zones + "\n"
                    + "当前来源：" + sourceLabel() + "\n\n"
                    + "任务/通道/告警由成员 2 联调后台维护；本 App 只读展示。";
        }
        AlertDialog dialog = new AlertDialog.Builder(this, R.style.Theme_CarInfo_Mine_Dialog)
                .setTitle(title)
                .setMessage(message)
                .setPositiveButton("知道了", null)
                .create();
        dialog.show();
        applyDialogImmersive(dialog.getWindow());
    }

    private void showAlertsDialog() {
        StringBuilder message = new StringBuilder();
        if (!state.taskInfoPresent) {
            message.append("云端车况模式本轮仅读取车况，未查询任务/告警列表。\n");
        } else if (state.activeRisks != null && !state.activeRisks.isEmpty()) {
            message.append("活动告警（").append(state.activeRisks.size()).append("）\n");
            for (MineState.Risk risk : state.activeRisks) {
                if (risk == null) {
                    continue;
                }
                message.append("• ")
                        .append(TextUtils.isEmpty(risk.eventId) ? "EVENT" : risk.eventId)
                        .append(" ")
                        .append(TextUtils.isEmpty(risk.title) ? "未命名事件" : risk.title)
                        .append("\n");
                if (risk.distanceM != null) {
                    message.append("  估算距离 ")
                            .append(String.format(Locale.US, "%.1f", risk.distanceM)).append(" m\n");
                }
                message.append("  等级 ").append(displayRiskLevel(risk.riskLevel)).append("\n");
            }
        } else {
            message.append("当前无活动告警\n");
        }
        if (state.taskInfoPresent) {
            message.append("\n活动告警来自 /api/mine/state activeRisks；解除由成员 3 / 4 后台更新。");
        }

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
        final EditText tokenEdit = view.findViewById(R.id.settings_token);
        final EditText vehicleEdit = view.findViewById(R.id.settings_vehicle);
        final EditText deviceEdit = view.findViewById(R.id.settings_device);
        final EditText timeoutEdit = view.findViewById(R.id.settings_timeout);
        final RadioGroup outcomeGroup = view.findViewById(R.id.settings_outcome);
        final CheckBox onlineCheck = view.findViewById(R.id.settings_online);

        if (MODE_CLOUD.equals(mode)) {
            modeGroup.check(R.id.mode_cloud);
        } else if (MODE_HTTP.equals(mode)) {
            modeGroup.check(R.id.mode_http);
        } else {
            modeGroup.check(R.id.mode_mock);
        }
        baseUrlEdit.setText(baseUrl);
        tokenEdit.setText(apiToken);
        vehicleEdit.setText(vehicleId);
        deviceEdit.setText(deviceIdAlias);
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
                int checkedMode = modeGroup.getCheckedRadioButtonId();
                String newMode = checkedMode == R.id.mode_cloud
                        ? MODE_CLOUD
                        : (checkedMode == R.id.mode_http ? MODE_HTTP : MODE_MOCK);
                String newBase = baseUrlEdit.getText().toString().trim();
                String newToken = tokenEdit.getText().toString().trim();
                String newVehicle = vehicleEdit.getText().toString().trim();
                String newDevice = deviceEdit.getText().toString().trim();
                String timeoutRaw = timeoutEdit.getText().toString().trim();
                if (TextUtils.isEmpty(newVehicle)) {
                    Toast.makeText(this, "车辆编号不能为空", Toast.LENGTH_SHORT).show();
                    return;
                }
                if (TextUtils.isEmpty(newDevice)) {
                    Toast.makeText(this, "设备别名不能为空", Toast.LENGTH_SHORT).show();
                    return;
                }
                if (!MODE_MOCK.equals(newMode)
                        && (!newBase.startsWith("http://") && !newBase.startsWith("https://"))) {
                    Toast.makeText(this, "后台地址需要以 http:// 或 https:// 开头", Toast.LENGTH_SHORT).show();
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
                apiToken = newToken;
                vehicleId = newVehicle.toUpperCase(Locale.ROOT);
                deviceIdAlias = newDevice.toUpperCase(Locale.ROOT);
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
                vehicleId = DEFAULT_VEHICLE_ID;
                deviceIdAlias = DEFAULT_DEVICE_ID;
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
                .putString(KEY_DEVICE_ID, deviceIdAlias)
                .putString(KEY_TOKEN, apiToken)
                .putInt(KEY_TIMEOUT_SEC, timeoutSec)
                .putString(KEY_DEMO_OUTCOME, demoOutcome)
                .putBoolean(KEY_DEMO_ONLINE, demoOnline)
                .apply();
    }
}
