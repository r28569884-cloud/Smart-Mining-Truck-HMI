package com.chongqing.carinfo;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.Rect;
import android.util.AttributeSet;
import android.util.TypedValue;
import android.view.View;

import java.text.DecimalFormat;

/**
 * 直线刻度尺：一条水平刻度线，按设定步长画刻度，每若干个刻度标数字，
 * 当前值用青色高亮并在对应位置画圆点，上方显示“数值 + 单位”。
 * 既可用于续航里程(km)，也可用于百公里能耗(kWh/100km)。
 */
public class LinearGaugeView extends View {

    private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Rect textBounds = new Rect();
    private final DecimalFormat decimalFormat = new DecimalFormat("###.#");

    private float value = 0f;
    private int max = 300;
    private int tickStep = 10;
    private int labelStep = 50;
    private String unit = "km";

    public LinearGaugeView(Context context) {
        this(context, null);
    }

    public LinearGaugeView(Context context, AttributeSet attrs) {
        this(context, attrs, 0);
    }

    public LinearGaugeView(Context context, AttributeSet attrs, int defStyleAttr) {
        super(context, attrs, defStyleAttr);
    }

    /** 设置量程、刻度步长、数字标签步长 */
    public void setScale(int max, int tickStep, int labelStep) {
        this.max = Math.max(1, max);
        this.tickStep = Math.max(1, tickStep);
        this.labelStep = Math.max(this.tickStep, labelStep);
        invalidate();
    }

    public void setUnit(String unit) {
        this.unit = unit == null ? "" : unit;
        invalidate();
    }

    public void setValue(float value) {
        this.value = Math.max(0f, Math.min(max, value));
        invalidate();
    }

    @Override
    protected void onMeasure(int widthMeasureSpec, int heightMeasureSpec) {
        int width = resolveSize(dp(320), widthMeasureSpec);
        int height = resolveSize(dp(96), heightMeasureSpec);
        setMeasuredDimension(width, height);
    }

    @Override
    protected void onDraw(Canvas canvas) {
        super.onDraw(canvas);

        float w = getWidth();
        float h = getHeight();
        float padLeft = dp(14);
        float padRight = dp(14);
        float x0 = padLeft;
        float x1 = w - padRight;
        float axisY = h * 0.60f;

        // 轴线
        paint.setStyle(Paint.Style.STROKE);
        paint.setStrokeCap(Paint.Cap.ROUND);
        paint.setStrokeWidth(dp(2));
        paint.setColor(0x33FFFFFF);
        canvas.drawLine(x0, axisY, x1, axisY, paint);

        // 刻度
        for (int i = 0; i <= max; i += tickStep) {
            float x = x0 + (x1 - x0) * i / (float) max;
            boolean major = (i % labelStep == 0);
            paint.setColor(major ? 0x99FFFFFF : 0x55FFFFFF);
            paint.setStrokeWidth(major ? dp(2) : dp(1));
            canvas.drawLine(x, axisY, x, axisY - (major ? dp(12) : dp(6)), paint);

            if (major) {
                paint.setStyle(Paint.Style.FILL);
                paint.setTextAlign(Paint.Align.CENTER);
                paint.setColor(0xFF9FB6CC);
                paint.setTextSize(sp(10));
                paint.setFakeBoldText(false);
                canvas.drawText(String.valueOf(i), x, axisY + dp(18), paint);
                paint.setStyle(Paint.Style.STROKE);
            }
        }

        // 已用刻度高亮
        float xValue = x0 + (x1 - x0) * value / (float) max;
        paint.setStyle(Paint.Style.STROKE);
        paint.setStrokeCap(Paint.Cap.ROUND);
        paint.setStrokeWidth(dp(4));
        paint.setColor(0xFF62E3D8);
        canvas.drawLine(x0, axisY, Math.max(x0, xValue), axisY, paint);

        // 当前位置圆点
        paint.setStyle(Paint.Style.FILL);
        paint.setColor(0xFF62E3D8);
        canvas.drawCircle(xValue, axisY, dp(6), paint);
        paint.setColor(0xFFFFFFFF);
        canvas.drawCircle(xValue, axisY, dp(2.5f), paint);

        // 数值 + 单位
        paint.setTextAlign(Paint.Align.CENTER);
        paint.setTextSize(sp(13));
        paint.setFakeBoldText(true);
        paint.setColor(0xFFF5FAFF);
        String text = decimalFormat.format(value) + (unit.isEmpty() ? "" : " " + unit);
        paint.getTextBounds(text, 0, text.length(), textBounds);
        float textHalf = textBounds.width() / 2f;
        float textX = Math.max(x0 + textHalf, Math.min(x1 - textHalf, xValue));
        canvas.drawText(text, textX, axisY - dp(24), paint);
    }

    private int dp(float value) {
        return (int) TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, value,
                getResources().getDisplayMetrics());
    }

    private int sp(float value) {
        return (int) TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_SP, value,
                getResources().getDisplayMetrics());
    }
}
