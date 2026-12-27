package com.chongqing.carinfo.mine;

import java.util.ArrayList;
import java.util.List;

/**
 * One vehicle snapshot used by the HMI.
 *
 * Field names mirror the SmartCockpit property table:
 * Temp / Humi / Lumi / carSpd / btrNum / egnSt / lampSt.
 * Null means the field was not present in the payload and must be rendered as 未知.
 *
 * The task / risk fields come from /api/mine/state; the telemetry fields come
 * from /api/hmi/latest. The HTTP adapter combines both into one snapshot.
 */
public class MineState {
    public String vehicleId = "TRUCK-01";
    public String deviceId;
    public boolean online = true;
    public boolean stale;
    public boolean cached;
    public boolean hmiInfoPresent;
    public long sampleTimeMillis = -1L;
    public long serverTimeMillis = -1L;
    public int ttlSeconds;
    public String sampleTimeRaw;
    public String stage;
    public String lampSt;
    public String source = "mock";

    public Integer temp;
    public Integer humi;
    public Integer lumi;
    public Integer speed;
    public Integer battery;
    public String engineSt;
    public String acSt;
    public String tempDegree;
    public String fanDegree;

    /** True when the payload carried a properties object (even if fields were missing). */
    public boolean propertiesPresent;

    /** True when /api/mine/state was read and task null means "no task", not "unknown". */
    public boolean taskInfoPresent;
    public boolean simulationOnly;

    public String runId;
    public String taskId;
    public String taskChannel;
    public String loadZone;
    public String unloadZone;
    public String checkId;
    public String inputSource;
    public boolean driverConfirmed;
    public boolean checkActive;
    public int revision;

    public boolean hasRisk;
    public String riskId;
    public String riskTitle;
    public String riskLevel;
    public Double riskDistance;
    public int activeRiskCount;
    public List<Risk> activeRisks = new ArrayList<>();

    /** One active risk item from /api/mine/state activeRisks. */
    public static class Risk {
        public String eventId;
        public String title;
        public String riskLevel;
        public Double distanceM;
        public String source;
        public String capturedAt;

        public Risk copy() {
            Risk r = new Risk();
            r.eventId = eventId;
            r.title = title;
            r.riskLevel = riskLevel;
            r.distanceM = distanceM;
            r.source = source;
            r.capturedAt = capturedAt;
            return r;
        }
    }

    /**
     * Pick the most severe active risk for the compact risk box.
     * All active risks remain available for the full alert dialog.
     */
    public void recomputeRiskSummary() {
        activeRisks = activeRisks == null ? new ArrayList<Risk>() : activeRisks;
        activeRiskCount = activeRisks.size();
        hasRisk = false;
        riskId = null;
        riskTitle = null;
        riskLevel = null;
        riskDistance = null;
        int bestRank = -1;
        for (Risk r : activeRisks) {
            if (r == null || (r.title == null && r.eventId == null)) {
                continue;
            }
            int rank = riskRank(r.riskLevel);
            if (!hasRisk || rank > bestRank) {
                hasRisk = true;
                bestRank = rank;
                riskId = r.eventId;
                riskTitle = r.title;
                riskLevel = r.riskLevel;
                riskDistance = r.distanceM;
            }
        }
    }

    private static int riskRank(String level) {
        if ("danger".equalsIgnoreCase(level)) {
            return 2;
        }
        if ("warning".equalsIgnoreCase(level)) {
            return 1;
        }
        return 0;
    }

    /** Replace the scene/task half of the snapshot while keeping telemetry. */
    public void replaceTaskFrom(MineState other) {
        if (other == null) {
            return;
        }
        taskInfoPresent = other.taskInfoPresent;
        simulationOnly = other.simulationOnly;
        stage = other.stage;
        runId = other.runId;
        taskId = other.taskId;
        taskChannel = other.taskChannel;
        loadZone = other.loadZone;
        unloadZone = other.unloadZone;
        checkId = other.checkId;
        inputSource = other.inputSource;
        driverConfirmed = other.driverConfirmed;
        checkActive = other.checkActive;
        revision = other.revision;
        activeRisks = new ArrayList<>();
        if (other.activeRisks != null) {
            for (Risk r : other.activeRisks) {
                if (r != null) {
                    activeRisks.add(r.copy());
                }
            }
        }
        recomputeRiskSummary();
    }

    public MineState copy() {
        MineState s = new MineState();
        s.vehicleId = vehicleId;
        s.deviceId = deviceId;
        s.online = online;
        s.stale = stale;
        s.cached = cached;
        s.hmiInfoPresent = hmiInfoPresent;
        s.sampleTimeMillis = sampleTimeMillis;
        s.serverTimeMillis = serverTimeMillis;
        s.ttlSeconds = ttlSeconds;
        s.sampleTimeRaw = sampleTimeRaw;
        s.stage = stage;
        s.lampSt = lampSt;
        s.source = source;
        s.temp = temp;
        s.humi = humi;
        s.lumi = lumi;
        s.speed = speed;
        s.battery = battery;
        s.engineSt = engineSt;
        s.acSt = acSt;
        s.tempDegree = tempDegree;
        s.fanDegree = fanDegree;
        s.propertiesPresent = propertiesPresent;
        s.taskInfoPresent = taskInfoPresent;
        s.simulationOnly = simulationOnly;
        s.runId = runId;
        s.taskId = taskId;
        s.taskChannel = taskChannel;
        s.loadZone = loadZone;
        s.unloadZone = unloadZone;
        s.checkId = checkId;
        s.inputSource = inputSource;
        s.driverConfirmed = driverConfirmed;
        s.checkActive = checkActive;
        s.revision = revision;
        s.hasRisk = hasRisk;
        s.riskId = riskId;
        s.riskTitle = riskTitle;
        s.riskLevel = riskLevel;
        s.riskDistance = riskDistance;
        s.activeRiskCount = activeRiskCount;
        s.activeRisks = new ArrayList<>();
        if (activeRisks != null) {
            for (Risk r : activeRisks) {
                if (r != null) {
                    s.activeRisks.add(r.copy());
                }
            }
        }
        return s;
    }
}
