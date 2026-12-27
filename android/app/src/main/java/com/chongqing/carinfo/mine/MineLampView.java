package com.chongqing.carinfo.mine;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.DashPathEffect;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.RadialGradient;
import android.graphics.Shader;
import android.util.AttributeSet;
import android.view.View;

/** Hand-drawn headlight disc for the lamp control card. */
public class MineLampView extends View {

    public static final int MODE_OFF = 0;
    public static final int MODE_ON = 1;
    public static final int MODE_WAITING = 2;

    private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint glow = new Paint(Paint.ANTI_ALIAS_FLAG);
    private float dp;
    private int mode = MODE_OFF;

    public MineLampView(Context context) {
        this(context, null);
    }

    public MineLampView(Context context, AttributeSet attrs) {
        super(context, attrs);
        dp = context.getResources().getDisplayMetrics().density;
        paint.setStrokeCap(Paint.Cap.ROUND);
        paint.setStrokeJoin(Paint.Join.ROUND);
    }

    public void setMode(int mode) {
        if (this.mode != mode) {
            this.mode = mode;
            invalidate();
        }
    }

    @Override
    protected void onDraw(Canvas canvas) {
        super.onDraw(canvas);
        float w = getWidth();
        float h = getHeight();
        float cx = w / 2f;
        float cy = h / 2f;
        float radius = Math.min(w, h) / 2f - dp * 4f;

        int ringColor;
        int iconColor;
        int glowColor;
        int innerStart;
        int innerEnd;
        if (mode == MODE_ON) {
            ringColor = 0x99FFBE4D;
            iconColor = 0xFFFFE39F;
            glowColor = 0x40FFBE4D;
            innerStart = 0xFF5A4220;
            innerEnd = 0xFF1B1B15;
        } else if (mode == MODE_WAITING) {
            ringColor = 0xCCFFBE4D;
            iconColor = 0xFFFFD58A;
            glowColor = 0x28FFBE4D;
            innerStart = 0xFF3C3320;
            innerEnd = 0xFF141A1B;
        } else {
            ringColor = 0xFF1A4151;
            iconColor = 0xFF627C89;
            glowColor = 0x00000000;
            innerStart = 0xFF14333F;
            innerEnd = 0xFF07171F;
        }

        if (glowColor != 0) {
            glow.setShader(new RadialGradient(cx, cy, radius * 1.5f,
                    new int[]{glowColor, 0x00000000}, new float[]{0f, 1f}, Shader.TileMode.CLAMP));
            canvas.drawCircle(cx, cy, radius * 1.5f, glow);
        }

        // dashed orbit
        paint.setStyle(Paint.Style.STROKE);
        paint.setStrokeWidth(dp * 1.1f);
        paint.setColor(ringColor);
        paint.setPathEffect(new DashPathEffect(new float[]{dp * 3f, dp * 3f}, 0));
        canvas.drawCircle(cx, cy, radius, paint);
        paint.setPathEffect(null);

        // inner rings
        paint.setStrokeWidth(dp * 0.8f);
        paint.setColor(0x2231D7F2);
        canvas.drawCircle(cx, cy, radius * 0.78f, paint);
        paint.setColor(0x2231D7F2);
        canvas.drawCircle(cx, cy, radius * 0.58f, paint);

        // lamp housing
        float iconRadius = radius * 0.44f;
        paint.setStyle(Paint.Style.FILL);
        paint.setShader(new RadialGradient(cx - iconRadius * 0.3f, cy - iconRadius * 0.4f,
                iconRadius * 2.2f, innerStart, innerEnd, Shader.TileMode.CLAMP));
        canvas.drawCircle(cx, cy, iconRadius * 1.18f, paint);
        paint.setShader(null);
        paint.setColor(0xFF1C4250);
        paint.setStyle(Paint.Style.STROKE);
        paint.setStrokeWidth(dp * 0.9f);
        canvas.drawCircle(cx, cy, iconRadius * 1.18f, paint);

        // stylised headlight + beams
        float s = radius * 0.44f;
        Path housing = new Path();
        housing.moveTo(cx - s * 0.50f, cy - s * 0.58f);
        housing.lineTo(cx - s * 0.02f, cy - s * 0.58f);
        housing.cubicTo(cx + s * 0.70f, cy - s * 0.58f,
                cx + s * 0.70f, cy + s * 0.58f,
                cx - s * 0.02f, cy + s * 0.58f);
        housing.lineTo(cx - s * 0.50f, cy + s * 0.58f);
        housing.close();

        paint.setStyle(Paint.Style.STROKE);
        paint.setColor(iconColor);
        paint.setStrokeWidth(dp * 1.9f);
        canvas.drawPath(housing, paint);

        paint.setStrokeWidth(dp * 1.3f);
        paint.setAlpha(mode == MODE_OFF ? 80 : 160);
        Path inner = new Path();
        inner.moveTo(cx - s * 0.58f, cy - s * 0.35f);
        inner.lineTo(cx - s * 0.18f, cy - s * 0.35f);
        inner.cubicTo(cx + s * 0.22f, cy - s * 0.35f,
                cx + s * 0.22f, cy + s * 0.35f,
                cx - s * 0.18f, cy + s * 0.35f);
        inner.lineTo(cx - s * 0.58f, cy + s * 0.35f);
        canvas.drawPath(inner, paint);

        paint.setAlpha(255);
        paint.setStrokeWidth(dp * 1.6f);
        paint.setColor(iconColor);
        canvas.drawLine(cx + s * 0.78f, cy, cx + s * 1.30f, cy, paint);
        canvas.drawLine(cx + s * 0.66f, cy - s * 0.40f, cx + s * 1.15f, cy - s * 0.68f, paint);
        canvas.drawLine(cx + s * 0.66f, cy + s * 0.40f, cx + s * 1.15f, cy + s * 0.68f, paint);
    }
}
