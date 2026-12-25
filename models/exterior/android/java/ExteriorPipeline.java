package com.chongqing.carinfo.dms;

import android.content.Context;
import android.graphics.Bitmap;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;

/**
 * One pipeline per camera worker. Feed a rotated Bitmap once per sampled frame.
 * The caller owns the Bitmap. No network, vehicle commands or UI work here.
 */
public final class ExteriorPipeline implements AutoCloseable {
    public enum Mode { ROAD, USERS, HAZARDS, HELMET }

    public static final class Frame {
        public final List<Detection> boxes = new ArrayList<>();
        public final List<DmsMonitor.Alarm> alarms = new ArrayList<>();
        public final List<ExteriorAlerts.Event> changes = new ArrayList<>();
        /** Play this once. Null means no new prompt. */
        public DmsMonitor.Alarm cue;
        public String helmetState = ExteriorHelmet.UNKNOWN;
        public float nearestM = Float.NaN;
        public String nearestLabel;
        public float ttcSeconds = Float.NaN;

        private void add(DmsMonitor.Alarm a, boolean announce) {
            alarms.add(a);
            if (announce && (cue == null || a.level > cue.level)) cue = a;
        }

        public String summary(Mode mode) {
            if (mode == Mode.HELMET) {
                if (ExteriorHelmet.WORN.equals(helmetState)) return "已佩戴（待复核）";
                if (ExteriorHelmet.SUSPECTED_NO_HELMET.equals(helmetState)) return "疑似未佩戴";
                return "无法判断";
            }
            String distance = Float.isNaN(nearestM) ? "估距 --"
                    : String.format(Locale.ROOT, "%s估距 %.1f m",
                    "pedestrian".equals(nearestLabel) ? "行人" : "动物", nearestM);
            return distance + (Float.isNaN(ttcSeconds) ? "" :
                    String.format(Locale.ROOT, "  TTC %.1f s", ttcSeconds));
        }
    }

    private final ExteriorDetector users, hazards, hats;
    private final ExteriorAlerts rules = new ExteriorAlerts();
    private final ExteriorTtc ttc = new ExteriorTtc();
    private final ExteriorHelmet helmet;
    private String previousHelmet;
    private Mode previousMode;
    private int width, height;
    private long last = -1;
    private boolean closed;

    public ExteriorPipeline(Context ctx) { this(ctx, false); }

    public ExteriorPipeline(Context ctx, boolean fixedSinglePerson) {
        users = new ExteriorDetector(ctx, "road_user11");
        hazards = new ExteriorDetector(ctx, "road_hazard11");
        hats = new ExteriorDetector(ctx, "helmet11");
        helmet = new ExteriorHelmet(fixedSinglePerson);
        reset();
    }

    public synchronized void reset() {
        previousMode = null;
        previousHelmet = ExteriorHelmet.UNKNOWN;
        last = -1;
        rules.reset();
        helmet.reset();
        ttc.reset();
    }

    /** ms must be the monotonic capture timestamp. Errors are not empty frames. */
    public synchronized Frame process(Bitmap image, long ms, Mode mode) throws Exception {
        if (closed) throw new IllegalStateException("Exterior pipeline closed");
        if (mode == null || image == null || image.isRecycled() || ms < 0)
            throw new IllegalArgumentException("Invalid camera sample");
        if (mode != previousMode || width != image.getWidth() || height != image.getHeight()) reset();
        if (ms <= last) throw new IllegalArgumentException("Duplicate or stale capture timestamp");
        width = image.getWidth();
        height = image.getHeight();
        previousMode = mode;
        Frame result = new Frame();
        if (mode == Mode.HELMET) {
            List<ExteriorAlerts.Box> boxes = hats.detect(image);
            overlay(result, boxes, "helmet11");
            result.helmetState = helmet.update(ms, width, height, boxes);
            if (ExteriorHelmet.SUSPECTED_NO_HELMET.equals(result.helmetState)) {
                result.add(new DmsMonitor.Alarm("头盔检测", "疑似未佩戴安全帽，请复核", 2, "f_helmet_no"),
                        !result.helmetState.equals(previousHelmet));
            }
            previousHelmet = result.helmetState;
        } else {
            List<ExteriorAlerts.Box> u = mode == Mode.HAZARDS ? null : users.detect(image);
            List<ExteriorAlerts.Box> h = mode == Mode.USERS ? null : hazards.detect(image);
            overlay(result, u, "road_user11");
            overlay(result, ExteriorAlerts.distinctHazards(u, h, width, height), "road_hazard11");
            road(result, ms, u, h);
        }
        last = ms;
        return result;
    }

    private void overlay(Frame frame, List<ExteriorAlerts.Box> boxes, String model) {
        if (boxes == null) return;
        String[] names = ExteriorAlerts.labels(model);
        for (ExteriorAlerts.Box b : boxes) {
            if (!b.valid(width, height)) continue;
            for (int i = 0; i < names.length; i++) {
                if (!names[i].equals(b.label)) continue;
                frame.boxes.add(new Detection(i, b.label, b.confidence, b.x1, b.y1, b.x2, b.y2));
                break;
            }
            float d = b.distanceM(width, height);
            if (d > 0 && (Float.isNaN(frame.nearestM) || d < frame.nearestM)) {
                frame.nearestM = d;
                frame.nearestLabel = b.label;
            }
        }
    }

    private void road(Frame frame, long ms, List<ExteriorAlerts.Box> u, List<ExteriorAlerts.Box> h) {
        int oldLevel = ttc.level();
        int level = ttc.update(ms, width, height, u);
        frame.ttcSeconds = ttc.seconds();
        if (level > 0) {
            frame.add(new DmsMonitor.Alarm("碰撞预警", "前车接近 · L" + level, level,
                    "f_ttc_l" + level), level > oldLevel);
        }
        frame.changes.addAll(rules.update(ms, width, height, u, h));
        for (ExteriorAlerts.Event e : rules.active()) {
            frame.add(new DmsMonitor.Alarm("车外风险", e.title + " · L" + e.level,
                    e.level, e.voiceKey), frame.changes.contains(e));
        }
    }

    @Override public synchronized void close() {
        if (closed) return;
        closed = true;
        reset();
        try { users.close(); } finally {
            try { hazards.close(); } finally { hats.close(); }
        }
    }
}
