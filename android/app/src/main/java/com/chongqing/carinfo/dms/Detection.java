package com.chongqing.carinfo.dms;

/** 一个检测框结果（坐标已还原到送入画面的像素坐标） */
public class Detection {

    public final int classId;
    public final String label;
    public final float confidence;
    public final float x1, y1, x2, y2;

    public Detection(int classId, String label, float confidence,
                     float x1, float y1, float x2, float y2) {
        this.classId = classId;
        this.label = label;
        this.confidence = confidence;
        this.x1 = x1;
        this.y1 = y1;
        this.x2 = x2;
        this.y2 = y2;
    }

    public float cx() {
        return (x1 + x2) * 0.5f;
    }

    public float cy() {
        return (y1 + y2) * 0.5f;
    }

    public float w() {
        return Math.max(1f, x2 - x1);
    }

    public float h() {
        return Math.max(1f, y2 - y1);
    }

    public float area() {
        return w() * h();
    }

    @Override
    public String toString() {
        return label + " " + String.format("%.2f", confidence);
    }
}
