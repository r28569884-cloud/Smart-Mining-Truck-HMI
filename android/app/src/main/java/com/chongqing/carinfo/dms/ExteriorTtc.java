package com.chongqing.carinfo.dms;

import java.util.List;

/** Camera demo: fit inverse vehicle height over a short window. No control output. */
public final class ExteriorTtc {
    private final long[] times = new long[9];
    private final float[] heights = new float[9];
    private static final float[] UP = {2.4f, 1.4f, 0.7f};
    private static final float[] DOWN = {2.9f, 1.9f, 1.2f};
    private int count, receding, level;
    private long lastMs = -1;
    private float seconds = Float.NaN;

    public float seconds() { return seconds; }
    public int level() { return level; }

    public void reset() {
        lastMs = -1;
        count = receding = level = 0;
        seconds = Float.NaN;
    }

    /** Uses only complete vehicle boxes, never a pedestrian or a road obstacle. */
    public int update(long ms, int width, int height, List<ExteriorAlerts.Box> users) {
        if (ms <= lastMs || users == null) return level;
        float h = 0;
        for (ExteriorAlerts.Box b : users) {
            if (b != null && "vehicle".equals(b.label) && b.valid(width, height)
                    && b.y1 > 0 && b.y2 < height) h = Math.max(h, b.y2 - b.y1);
        }
        // Do not carry a TTC from a previous target into the next scene.
        if (h < 5 || (lastMs >= 0 && ms - lastMs > 1000) || (count > 0
                && (h > 1.8f * heights[count-1] || h < 0.55f * heights[count-1]))) reset();
        lastMs = ms;
        if (h < 5) return 0;
        if (count == heights.length) {
            count--;
            System.arraycopy(times, 1, times, 0, count);
            System.arraycopy(heights, 1, heights, 0, count);
        }
        times[count] = ms;
        heights[count++] = h;
        if (count < 4) return 0;
        double x = 0, y = 0, xx = 0, xy = 0;
        for (int i = 0; i < count; i++) {
            double t = (times[i] - ms) / 1000.0;
            double inv = 1.0 / heights[i];
            x += t;
            y += inv;
            xx += t * t;
            xy += t * inv;
        }
        double slope = (count * xy - x * y) / (count * xx - x * x);
        if (!(slope < -1e-12)) {
            seconds = Float.NaN;
            if (++receding >= 12) level = 0;
            return level;
        }
        receding = 0;
        seconds = (float) (-1.0 / (h * slope));
        while (level < 3 && seconds < UP[level]) level++;
        while (level > 0 && seconds > DOWN[level - 1]) level--;
        return level;
    }
}
