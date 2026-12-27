package com.chongqing.carinfo.mine;

import android.os.Handler;
import android.os.Looper;

import java.time.OffsetDateTime;
import java.time.format.DateTimeFormatter;

/**
 * Deterministic local simulation for the first HMI hand-off.
 *
 * It deliberately keeps "accepted" and "confirmed" separate:
 * requestLight() accepts immediately, but the lamp only changes after the mock
 * produces a later report. A timeout leaves the lamp untouched.
 */
public class MockMineRepository implements MineRepository {

    public static final String OUTCOME_SUCCESS = "success";
    public static final String OUTCOME_TIMEOUT = "timeout";
    public static final String OUTCOME_REJECT = "reject";

    private static final long REPORT_DELAY_MS = 3000L;
    private static final long SENSOR_PERIOD_MS = 4000L;

    private final Handler main = new Handler(Looper.getMainLooper());
    private MineState state = new MineState();
    private String outcome = OUTCOME_SUCCESS;
    private long lastSensorUpdate;
    private int tick;
    private Runnable pendingReport;

    public MockMineRepository(String vehicleId, String outcome, boolean online) {
        this.state.vehicleId = vehicleId;
        this.outcome = normalizeOutcome(outcome);
        this.state.online = online;
        this.state.stale = !online;
        this.state.source = "mock";
        this.state.stage = "运输";
        this.state.lampSt = "OFF";
        this.state.engineSt = "OFF";
        this.state.acSt = "OFF";
        this.state.tempDegree = "24";
        this.state.fanDegree = "1";
        this.state.temp = 22;
        this.state.humi = 45;
        this.state.lumi = 860;
        this.state.speed = 18;
        this.state.battery = 72;
        this.state.propertiesPresent = true;
        this.state.taskInfoPresent = true;
        this.state.simulationOnly = true;
        this.state.runId = "RUN-MOCK-01";
        this.state.taskId = "HAUL-MOCK-01";
        this.state.taskChannel = "清空";
        this.state.loadZone = "采场";
        this.state.unloadZone = "破碎站";
        this.state.driverConfirmed = true;
        this.state.checkActive = false;
        this.state.revision = 3;
        this.state.activeRisks = new java.util.ArrayList<>();
        MineState.Risk risk = new MineState.Risk();
        risk.eventId = "PED-01";
        risk.title = "行人接近";
        risk.riskLevel = "warning";
        risk.distanceM = 5.2D;
        risk.source = "test_fixture";
        this.state.activeRisks.add(risk);
        this.state.recomputeRiskSummary();
        if (online) {
            stampNow();
        } else {
            // Starting offline should still show a credible last-valid timestamp.
            OffsetDateTime old = OffsetDateTime.now().minusMinutes(12);
            this.state.sampleTimeMillis = old.toInstant().toEpochMilli();
            this.state.sampleTimeRaw = old.format(DateTimeFormatter.ISO_OFFSET_DATE_TIME);
        }
        this.lastSensorUpdate = System.currentTimeMillis();
    }

    public static String normalizeOutcome(String raw) {
        if (OUTCOME_TIMEOUT.equals(raw) || OUTCOME_REJECT.equals(raw)) {
            return raw;
        }
        return OUTCOME_SUCCESS;
    }

    public void setOutcome(String value) {
        this.outcome = normalizeOutcome(value);
    }

    public void setOnline(boolean online) {
        this.state.online = online;
        this.state.stale = !online;
        if (online) {
            this.lastSensorUpdate = 0L;
        }
    }

    public void setLampForDemo(String lamp) {
        this.state.lampSt = lamp;
        stampNow();
    }

    public void setStage(String stage) {
        if (stage == null || stage.isEmpty()) {
            return;
        }
        this.state.stage = stage;
        stampNow();
    }

    public String getStage() {
        return state.stage;
    }

    public void resetHome() {
        cancelPendingReport();
        this.outcome = OUTCOME_SUCCESS;
        this.state = new MineState();
        this.state.vehicleId = "TRUCK-01";
        this.state.source = "mock";
        this.state.online = true;
        this.state.stale = false;
        this.state.stage = "运输";
        this.state.lampSt = "OFF";
        this.state.engineSt = "OFF";
        this.state.acSt = "OFF";
        this.state.tempDegree = "24";
        this.state.fanDegree = "1";
        this.state.temp = 22;
        this.state.humi = 45;
        this.state.lumi = 860;
        this.state.speed = 18;
        this.state.battery = 72;
        this.state.propertiesPresent = true;
        this.state.taskInfoPresent = true;
        this.state.simulationOnly = true;
        this.state.runId = "RUN-MOCK-01";
        this.state.taskId = "HAUL-MOCK-01";
        this.state.taskChannel = "清空";
        this.state.loadZone = "采场";
        this.state.unloadZone = "破碎站";
        this.state.driverConfirmed = true;
        this.state.checkActive = false;
        this.state.revision = 3;
        this.state.activeRisks = new java.util.ArrayList<>();
        MineState.Risk risk = new MineState.Risk();
        risk.eventId = "PED-01";
        risk.title = "行人接近";
        risk.riskLevel = "warning";
        risk.distanceM = 5.2D;
        risk.source = "test_fixture";
        this.state.activeRisks.add(risk);
        this.state.recomputeRiskSummary();
        stampNow();
        this.lastSensorUpdate = System.currentTimeMillis();
    }

    @Override
    public void fetchState(String vehicleId, final StateCallback callback) {
        if (vehicleId != null && !vehicleId.isEmpty()) {
            state.vehicleId = vehicleId;
        }
        if (state.online) {
            long now = System.currentTimeMillis();
            if (now - lastSensorUpdate >= SENSOR_PERIOD_MS) {
                tickSensors();
                lastSensorUpdate = now;
                stampNow();
            }
        }
        final MineState snapshot = state.copy();
        main.post(new Runnable() {
            @Override
            public void run() {
                callback.onState(snapshot);
            }
        });
    }

    @Override
    public void requestLight(final String vehicleId, final String target, final String requestId,
                             final CommandCallback callback) {
        if (!state.online) {
            main.post(new Runnable() {
                @Override
                public void run() {
                    callback.onError("OFFLINE", "车辆离线，未发送灯控指令");
                }
            });
            return;
        }
        final String outcomeAtRequest = outcome;
        if (OUTCOME_REJECT.equals(outcomeAtRequest)) {
            main.post(new Runnable() {
                @Override
                public void run() {
                    callback.onRejected("车端拒绝本次灯控指令（模拟）");
                }
            });
            return;
        }

        main.post(new Runnable() {
            @Override
            public void run() {
                callback.onAccepted(requestId);
            }
        });

        if (OUTCOME_SUCCESS.equals(outcomeAtRequest)) {
            cancelPendingReport();
            pendingReport = new Runnable() {
                @Override
                public void run() {
                    state.vehicleId = vehicleId;
                    state.lampSt = target;
                    stampNow();
                    pendingReport = null;
                }
            };
            main.postDelayed(pendingReport, REPORT_DELAY_MS);
        }
        // OUTCOME_TIMEOUT: accepted, but no later lampSt report is generated.
    }

    @Override
    public void sendControl(final String vehicleId, final String commandName, final String target,
                            final String requestId, final ControlCallback callback) {
        if (!state.online) {
            main.post(new Runnable() {
                @Override
                public void run() {
                    callback.onError("OFFLINE", "车辆离线，未发送车辆控制指令");
                }
            });
            return;
        }
        final String outcomeAtRequest = outcome;
        if (OUTCOME_REJECT.equals(outcomeAtRequest)) {
            main.post(new Runnable() {
                @Override
                public void run() {
                    callback.onRejected("车端拒绝本次车辆控制指令（模拟）");
                }
            });
            return;
        }
        if (OUTCOME_TIMEOUT.equals(outcomeAtRequest)) {
            main.post(new Runnable() {
                @Override
                public void run() {
                    callback.onTimedOut("等待新回读超时（模拟）");
                }
            });
            return;
        }
        main.post(new Runnable() {
            @Override
            public void run() {
                if ("enGin".equals(commandName)) {
                    state.engineSt = target;
                } else if ("ACon".equals(commandName)) {
                    state.acSt = target;
                } else if ("Temp".equals(commandName)) {
                    state.tempDegree = target;
                } else if ("Fen".equals(commandName)) {
                    state.fanDegree = target;
                }
                state.vehicleId = vehicleId;
                stampNow();
                callback.onConfirmed(requestId, commandName, target, target);
            }
        });
    }

    private void tickSensors() {
        tick++;
        int dt = (tick % 3) - 1;
        int dh = ((tick + 1) % 3) - 1;
        state.temp = 22 + dt;
        state.humi = 45 + dh;
        state.lumi = 860 + ((tick * 37) % 51) - 25;
        state.speed = 18 + ((tick * 7) % 5) - 2;
        if (tick % 5 == 0) {
            state.battery = Math.max(60, state.battery - 1);
        }
    }

    private void stampNow() {
        OffsetDateTime now = OffsetDateTime.now();
        state.sampleTimeMillis = now.toInstant().toEpochMilli();
        state.sampleTimeRaw = now.format(DateTimeFormatter.ISO_OFFSET_DATE_TIME);
    }

    private void cancelPendingReport() {
        if (pendingReport != null) {
            main.removeCallbacks(pendingReport);
            pendingReport = null;
        }
    }

    public void close() {
        cancelPendingReport();
        main.removeCallbacksAndMessages(null);
    }
}
