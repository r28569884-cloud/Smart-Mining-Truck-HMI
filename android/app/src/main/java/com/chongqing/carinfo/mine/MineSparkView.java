package com.chongqing.carinfo.mine;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.util.AttributeSet;
import android.view.View;

/** Small decorative trend bars used by the telemetry tiles. */
public class MineSparkView extends View {

    private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final float[] values = {0.48f, 0.72f, 0.56f, 0.90f, 0.64f};
    private float dp;

    public MineSparkView(Context context) {
        this(context, null);
    }

    public MineSparkView(Context context, AttributeSet attrs) {
        super(context, attrs);
        dp = context.getResources().getDisplayMetrics().density;
        paint.setColor(0x992A8DA3);
    }

    public void setBarColor(int color) {
        paint.setColor(color);
    }

    @Override
    protected void onDraw(Canvas canvas) {
        super.onDraw(canvas);
        float gap = dp * 2f;
        float barWidth = dp * 2.2f;
        float totalWidth = barWidth * values.length + gap * (values.length - 1);
        float startX = getWidth() - totalWidth;
        float bottom = getHeight();
        for (int i = 0; i < values.length; i++) {
            float h = values[i] * getHeight();
            float left = startX + i * (barWidth + gap);
            canvas.drawRoundRect(left, bottom - h, left + barWidth, bottom,
                    barWidth / 2f, barWidth / 2f, paint);
        }
    }
}
