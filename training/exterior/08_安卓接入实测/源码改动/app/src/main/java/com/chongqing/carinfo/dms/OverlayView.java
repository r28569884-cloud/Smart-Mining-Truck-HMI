package com.chongqing.carinfo.dms;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import android.graphics.RectF;
import android.util.AttributeSet;
import android.view.View;

import java.util.Collections;
import java.util.List;

/**
 * 检测框叠加层：与 PreviewView 的 FIT_CENTER 显示方式保持一致，
 * 把原图坐标等比映射到控件坐标后绘制。
 */
public class OverlayView extends View {

    private List<Detection> detections = Collections.emptyList();
    private boolean mirrored;

    public void setMirrored(boolean mirrored) {
        this.mirrored = mirrored;
        invalidate();
    }

    private int imageWidth = 1;
    private int imageHeight = 1;

    private final Paint boxPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint textPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint labelBg = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final RectF rect = new RectF();

    public OverlayView(Context context) {
        this(context, null);
    }

    public OverlayView(Context context, AttributeSet attrs) {
        super(context, attrs);
        boxPaint.setStyle(Paint.Style.STROKE);
        boxPaint.setStrokeWidth(dp(2));
        textPaint.setTextSize(dp(11));
        textPaint.setFakeBoldText(true);
        labelBg.setStyle(Paint.Style.FILL);
    }

    private float dp(float v) {
        return v * getResources().getDisplayMetrics().density;
    }

    public void setResults(List<Detection> list, int imgW, int imgH) {
        this.detections = list == null ? Collections.<Detection>emptyList() : list;
        this.imageWidth = Math.max(1, imgW);
        this.imageHeight = Math.max(1, imgH);
        invalidate();
    }

    public void clear() {
        detections = Collections.emptyList();
        invalidate();
    }

    @Override
    protected void onDraw(Canvas canvas) {
        super.onDraw(canvas);
        if (detections.isEmpty()) {
            return;
        }
        // 按 FIT_CENTER 缩放，前置摄像头只镜像方框位置，文字仍从左向右绘制。
        float scale = Math.min(getWidth() / (float) imageWidth, getHeight() / (float) imageHeight);
        float offX = (getWidth() - imageWidth * scale) * 0.5f;
        float offY = (getHeight() - imageHeight * scale) * 0.5f;

        for (Detection d : detections) {
            int color = colorOf(d.label);
            rect.set(offX + (mirrored ? imageWidth - d.x2 : d.x1) * scale, offY + d.y1 * scale,
                    offX + (mirrored ? imageWidth - d.x1 : d.x2) * scale, offY + d.y2 * scale);
            if (rect.width() < 6 || rect.height() < 6) {
                continue;
            }
            boxPaint.setColor(color);
            canvas.drawRoundRect(rect, dp(3), dp(3), boxPaint);

            String text = cnLabel(d.label) + " " + Math.round(d.confidence * 100) + "%";
            float tw = textPaint.measureText(text);
            float th = textPaint.getTextSize() + dp(4);
            float tx = Math.max(0, Math.min(rect.left, getWidth() - tw - dp(8)));
            float ty = Math.max(0, rect.top - th);
            labelBg.setColor(withAlpha(color, 220));
            canvas.drawRoundRect(tx, ty, tx + tw + dp(8), ty + th, dp(3), dp(3), labelBg);
            textPaint.setColor(Color.WHITE);
            canvas.drawText(text, tx + dp(4), ty + th - dp(4), textPaint);
        }
    }

    private static int withAlpha(int color, int alpha) {
        return Color.argb(alpha, Color.red(color), Color.green(color), Color.blue(color));
    }

    private static int colorOf(String label) {
        switch (label) {
            case "Open Eye":
                return Color.rgb(120, 220, 120);
            case "Closed Eye":
                return Color.rgb(255, 90, 90);
            case "Cigarette":
                return Color.rgb(255, 160, 60);
            case "Phone":
                return Color.rgb(255, 100, 200);
            case "Seatbelt":
                return Color.rgb(80, 200, 160);
            case "person":
                return Color.rgb(90, 200, 255);
            // ---- 车外 ADAS（AI_CAR_OUT）----
            case "pedestrian":
                return Color.rgb(255, 90, 90);
            case "animal":
                return Color.rgb(200, 120, 255);
            case "pothole":
                return Color.rgb(255, 150, 60);
            case "vehicle":
                return Color.rgb(90, 200, 255);
            case "speed_breaker":
            case "left_hand_curve":
            case "right_hand_curve":
            case "bridge_ahead":
                return Color.rgb(120, 220, 120);
            case "name_board":
                return Color.rgb(180, 180, 180);
            case "helmet":
                return Color.rgb(120, 220, 120);
            case "head":
                return Color.rgb(255, 90, 90);
            case "bicycle":
                return Color.rgb(70, 220, 180);
            case "motorcycle":
                return Color.rgb(255, 170, 70);
            case "roadblock":
                return Color.rgb(255, 130, 80);
            default:
                return Color.rgb(255, 200, 80);
        }
    }

    private static String cnLabel(String label) {
        switch (label) {
            case "Open Eye":
                return "睁眼";
            case "Closed Eye":
                return "闭眼";
            case "Cigarette":
                return "香烟";
            case "Phone":
                return "手机";
            case "Seatbelt":
                return "安全带";
            case "person":
                return "人";
            case "backpack":
                return "背包";
            case "handbag":
                return "手提包";
            case "suitcase":
                return "行李箱";
            case "umbrella":
                return "雨伞";
            case "bottle":
                return "水瓶";
            case "cup":
                return "杯子";
            case "laptop":
                return "笔记本";
            case "cell phone":
                return "手机";
            case "book":
                return "书本";
            // ---- 车外 ADAS（AI_CAR_OUT）----
            case "pedestrian":
                return "行人";
            case "pothole":
                return "坑洞";
            case "vehicle":
                return "车辆";
            case "animal":
                return "动物";
            case "speed_breaker":
                return "减速带";
            case "left_hand_curve":
                return "左弯道";
            case "right_hand_curve":
                return "右弯道";
            case "bridge_ahead":
                return "桥梁";
            case "name_board":
                return "店招";
            case "helmet":
                return "已戴头盔";
            case "head":
                return "未戴头盔";
            case "bicycle":
                return "自行车";
            case "motorcycle":
                return "摩托车";
            case "roadblock":
                return "交通锥";
            default:
                return label;
        }
    }
}
