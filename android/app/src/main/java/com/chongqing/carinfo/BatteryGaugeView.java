package com.chongqing.carinfo;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import android.graphics.RectF;
import android.util.AttributeSet;
import android.util.TypedValue;
import android.view.View;

/**
 * 电池容量图形：画一个带正极的电池外框，内部按电量百分比填充，
 * 电量低时变黄/变红，中间直接显示百分比。
 */
public class BatteryGaugeView extends View {

    private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final RectF bodyRect = new RectF();
    private final RectF capRect = new RectF();
    private final RectF fillRect = new RectF();
    private int value = 0;

    public BatteryGaugeView(Context context) {
        this(context, null);
    }

    public BatteryGaugeView(Context context, AttributeSet attrs) {
        this(context, attrs, 0);
    }

    public BatteryGaugeView(Context context, AttributeSet attrs, int defStyleAttr) {
        super(context, attrs, defStyleAttr);
    }

    public void setValue(int value) {
        this.value = Math.max(0, Math.min(100, value));
        invalidate();
    }

    @Override
    protected void onMeasure(int widthMeasureSpec, int heightMeasureSpec) {
        int width = resolveSize(dp(280), widthMeasureSpec);
        int height = resolveSize(dp(110), heightMeasureSpec);
        setMeasuredDimension(width, height);
    }

    @Override
    protected void onDraw(Canvas canvas) {
        super.onDraw(canvas);

        float w = getWidth();
        float h = getHeight();
        float bodyH = h * 0.60f;
        float bodyW = Math.min(w * 0.80f, bodyH * 2.4f);
        float capW = dp(10);
        float gap = dp(6);
        float totalW = bodyW + gap + capW;
        float left = (w - totalW) / 2f;
        float top = (h - bodyH) / 2f;
        float right = left + bodyW;
        float bottom = top + bodyH;

        // 正极
        float capH = bodyH * 0.36f;
        float capTop = top + (bodyH - capH) / 2f;
        capRect.set(right + gap, capTop, right + gap + capW, capTop + capH);
        paint.setStyle(Paint.Style.FILL);
        paint.setColor(0x66FFFFFF);
        canvas.drawRoundRect(capRect, dp(3), dp(3), paint);

        // 电池外框
        bodyRect.set(left, top, right, bottom);
        paint.setStyle(Paint.Style.STROKE);
        paint.setStrokeWidth(dp(3));
        paint.setColor(0x66FFFFFF);
        canvas.drawRoundRect(bodyRect, dp(12), dp(12), paint);

        // 空电量轨道，让 0% 时也能看出电池形状
        float inset = dp(8);
        paint.setStyle(Paint.Style.FILL);
        paint.setColor(0x11FFFFFF);
        fillRect.set(left + inset, top + inset, right - inset, bottom - inset);
        canvas.drawRoundRect(fillRect, dp(6), dp(6), paint);

        // 电量填充
        float innerW = bodyW - inset * 2;
        float fillW = innerW * value / 100f;
        if (fillW > 0) {
            paint.setColor(fillColor());
            fillRect.set(left + inset, top + inset, left + inset + fillW, bottom - inset);
            canvas.drawRoundRect(fillRect, dp(6), dp(6), paint);
        }

        // 百分比的竖线刻度，像电池电量格
        paint.setStyle(Paint.Style.STROKE);
        paint.setStrokeWidth(dp(1));
        paint.setColor(0x22FFFFFF);
        for (int i = 1; i < 4; i++) {
            float x = left + inset + innerW * i / 4f;
            canvas.drawLine(x, top + inset + dp(2), x, bottom - inset - dp(2), paint);
        }

        // 百分比
        paint.setStyle(Paint.Style.FILL);
        paint.setTextAlign(Paint.Align.CENTER);
        paint.setFakeBoldText(true);
        paint.setTextSize(bodyH * 0.40f);
        paint.setColor(value >= 55 ? 0xFF06222A : 0xFFF5FAFF);
        Paint.FontMetrics fm = paint.getFontMetrics();
        float textY = (top + bottom) / 2f - (fm.ascent + fm.descent) / 2f;
        canvas.drawText(value + "%", (left + right) / 2f, textY, paint);
    }

    private int fillColor() {
        if (value <= 20) {
            return Color.parseColor("#F87171");
        }
        if (value <= 50) {
            return Color.parseColor("#FFC46B");
        }
        return Color.parseColor("#62E3D8");
    }

    private int dp(float value) {
        return (int) TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, value,
                getResources().getDisplayMetrics());
    }
}
