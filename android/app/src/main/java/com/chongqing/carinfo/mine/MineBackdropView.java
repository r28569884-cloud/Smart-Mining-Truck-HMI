package com.chongqing.carinfo.mine;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.LinearGradient;
import android.graphics.Paint;
import android.graphics.RadialGradient;
import android.graphics.Shader;
import android.util.AttributeSet;
import android.view.View;

/** Dark industrial backdrop with soft teal light and a faint instrumentation grid. */
public class MineBackdropView extends View {

    private final Paint basePaint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint glowPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint gridPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final float dp;

    public MineBackdropView(Context context) {
        this(context, null);
    }

    public MineBackdropView(Context context, AttributeSet attrs) {
        super(context, attrs);
        dp = context.getResources().getDisplayMetrics().density;
        gridPaint.setStrokeWidth(Math.max(1f, dp * 0.45f));
        gridPaint.setColor(0x0D5C92A2);
    }

    @Override
    protected void onSizeChanged(int w, int h, int oldw, int oldh) {
        super.onSizeChanged(w, h, oldw, oldh);
        basePaint.setShader(new LinearGradient(0, 0, 0, h, 0xFF08161F, 0xFF050D14, Shader.TileMode.CLAMP));
    }

    @Override
    protected void onDraw(Canvas canvas) {
        super.onDraw(canvas);
        int w = getWidth();
        int h = getHeight();
        canvas.drawRect(0, 0, w, h, basePaint);

        float radius = w * 0.62f;
        glowPaint.setShader(new RadialGradient(w * 0.84f, h * 0.16f, radius,
                new int[]{0x1827B7CE, 0x0718A8C0, 0x00000000},
                new float[]{0f, 0.45f, 1f}, Shader.TileMode.CLAMP));
        canvas.drawCircle(w * 0.84f, h * 0.16f, radius, glowPaint);

        float radius2 = w * 0.54f;
        glowPaint.setShader(new RadialGradient(w * 0.14f, h * 0.96f, radius2,
                new int[]{0x141C746A, 0x06155F58, 0x00000000},
                new float[]{0f, 0.55f, 1f}, Shader.TileMode.CLAMP));
        canvas.drawCircle(w * 0.14f, h * 0.96f, radius2, glowPaint);

        float step = dp * 38f;
        for (float x = step; x < w; x += step) {
            canvas.drawLine(x, 0, x, h, gridPaint);
        }
        for (float y = step; y < h; y += step) {
            canvas.drawLine(0, y, w, y, gridPaint);
        }
    }
}
