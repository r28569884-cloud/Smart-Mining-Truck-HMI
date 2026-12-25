package com.chongqing.carinfo.dms;

import java.util.ArrayList;
import java.util.Collections;
import java.util.List;

/** Offline HMI demo. One instance per camera session, called from one worker. */
public final class ExteriorAlerts {
    private static final String[] USERS = {"pedestrian","bicycle","motorcycle","vehicle","animal"};
    private static final String[] HAZARDS = {"roadblock","pothole"};
    private static final String[] HELMET = {"helmet","head","person"};
    private static final String[] TITLES = {"行人","自行车","摩托车","车辆","动物","交通锥","坑洞"};
    private static final String[] VOICES = {"f_adas_ped","f_adas_road","f_adas_road","f_adas_road",
            "f_adas_animal","f_adas_road","f_adas_pothole"};

    public static String[] labels(String model) {
        if ("road_user11".equals(model)) return USERS.clone();
        if ("road_hazard11".equals(model)) return HAZARDS.clone();
        if ("helmet11".equals(model)) return HELMET.clone();
        throw new IllegalArgumentException("Unknown exterior model: " + model);
    }

    public static final class Box {
        public final String label;
        public final float x1, y1, x2, y2, confidence;

        public Box(String label, float x1, float y1, float x2, float y2, float confidence) {
            this.label = label;
            this.x1 = x1;
            this.y1 = y1;
            this.x2 = x2;
            this.y2 = y2;
            this.confidence = confidence;
        }

        public boolean valid(int width, int height) {
            if (width <= 0 || height <= 0 || !(confidence >= 0.30f && confidence <= 1f)
                    || !(x2 > x1 && y2 > y1 && x1 < width && y1 < height && x2 > 0 && y2 > 0)
                    || Float.isInfinite(x1) || Float.isInfinite(y1)
                    || Float.isInfinite(x2) || Float.isInfinite(y2)) return false;
            // Uniform grey frames can yield a spurious full-image motorcycle.
            return !("motorcycle".equals(label)
                    && Math.min(x2, width) - Math.max(x1, 0) >= width * 0.98
                    && Math.min(y2, height) - Math.max(y1, 0) >= height * 0.98);
        }

        /** Approximation for demo only. NaN means unavailable. */
        public float distanceM(int width, int height) {
            if (!valid(width, height) || y1 <= 0 || y2 >= height || y2 - y1 < 0.04f * width)
                return Float.NaN;
            float h = "pedestrian".equals(label) ? 1.65f : "animal".equals(label) ? 0.60f : Float.NaN;
            return h * (width * 0.8f) / (y2 - y1);
        }
    }

    public static final class Event {
        public final String eventId, label, state, title, voiceKey;
        public final int level;
        public final long timestampMs;

        private Event(Track t, String state, long ms) {
            eventId = t.id;
            label = t.label;
            this.state = state;
            level = "cleared".equals(state) ? 0 : t.peak;
            timestampMs = ms;
            title = TITLES[t.index];
            voiceKey = level == 0 ? "" : VOICES[t.index];
        }
    }

    private static final class Track {
        final int index;
        final String label;
        int hits, misses, peak;
        String id;
        Event current;

        Track(int i, String name) { index = i; label = name; }

        void reset() {
            hits = misses = peak = 0;
            id = null;
            current = null;
        }

        void accept(int severity, long ms, boolean gap, List<Event> output) {
            if (gap) hits = misses = 0;
            if (severity == 0) {
                hits = 0;
                if (current != null && ++misses >= 3) {
                    output.add(new Event(this, "cleared", ms));
                    reset();
                }
                return;
            }
            misses = 0;
            if (current == null) {
                if (++hits < 2) return;
                id = label + "-" + ms;
                peak = severity;
                current = new Event(this, "active", ms);
            } else if (severity > peak) {
                peak = severity;
                current = new Event(this, "escalated", ms);
            } else return;
            output.add(current);
        }
    }

    private final Track[] tracks = new Track[USERS.length + HAZARDS.length];
    private long lastUserMs, lastHazardMs;

    public ExteriorAlerts() {
        for (int i = 0; i < tracks.length; i++)
            tracks[i] = new Track(i, i < USERS.length ? USERS[i] : HAZARDS[i - USERS.length]);
        reset();
    }

    public void reset() {
        lastUserMs = lastHazardMs = -1;
        for (Track t : tracks) t.reset();
    }

    /** Only compare boxes from the same capture. Keep the person in a near-identical pair. */
    public static List<Box> distinctHazards(List<Box> users, List<Box> hazards,
                                             int width, int height) {
        if (users == null || hazards == null || hazards.isEmpty()) return hazards;
        List<Box> result = new ArrayList<>();
        for (Box h : hazards) {
            if (h == null || !h.valid(width, height)) continue;
            boolean duplicate = false;
            if ("roadblock".equals(h.label)) {
                for (Box p : users) {
                    if (p == null || !"pedestrian".equals(p.label) || !p.valid(width, height)) continue;
                    float w = Math.max(0, Math.min(h.x2, p.x2) - Math.max(h.x1, p.x1));
                    float d = Math.max(0, Math.min(h.y2, p.y2) - Math.max(h.y1, p.y1));
                    float union = (h.x2-h.x1)*(h.y2-h.y1) + (p.x2-p.x1)*(p.y2-p.y1) - w*d;
                    if (union > 0 && w*d/union >= 0.80f) {
                        duplicate = true;
                        break;
                    }
                }
            }
            if (!duplicate) result.add(h);
        }
        return result;
    }

    /** null = inference skipped or unavailable. Empty = model ran and saw no targets. */
    public List<Event> update(long ms, int width, int height, List<Box> users, List<Box> hazards) {
        if (ms < 0 || width <= 0 || height <= 0) return Collections.emptyList();
        List<Event> events = new ArrayList<>();
        if (users != null && ms > lastUserMs) {
            scan(users, 0, USERS.length, ms, ms - lastUserMs > 1000, width, height, events);
            lastUserMs = ms;
        }
        if (hazards != null && ms > lastHazardMs) {
            scan(distinctHazards(users, hazards, width, height), USERS.length, tracks.length,
                    ms, ms - lastHazardMs > 1000, width, height, events);
            lastHazardMs = ms;
        }
        return events;
    }

    private void scan(List<Box> boxes, int start, int end, long ms, boolean gap,
                      int width, int height, List<Event> events) {
        for (int i = start; i < end; i++) {
            Track t = tracks[i];
            int severity = 0;
            for (Box b : boxes) {
                if (b == null || !t.label.equals(b.label) || !b.valid(width, height)) continue;
                int value = "pedestrian".equals(t.label) || "animal".equals(t.label)
                        || b.y2 > height * 2f / 3f ? 3 : 2;
                severity = Math.max(severity, value);
            }
            t.accept(severity, ms, gap, events);
        }
    }

    /** UI snapshot. Only update() returns changes suitable for one-shot speech. */
    public List<Event> active() {
        List<Event> result = new ArrayList<>();
        for (Track t : tracks) if (t.current != null) result.add(t.current);
        return result;
    }
}
