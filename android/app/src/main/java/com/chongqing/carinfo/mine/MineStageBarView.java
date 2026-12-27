package com.chongqing.carinfo.mine;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.LinearGradient;
import android.graphics.Paint;
import android.graphics.RectF;
import android.graphics.Shader;
import android.util.AttributeSet;
import android.view.View;

/** Thin mission progress track used under the stage dots. */
public class MineStageBarView extends View {

    private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private float progress;
    private float dp;

    public MineStageBarView(Context context) {
        this(context, null);
    }

    public MineStageBarView(Context context, AttributeSet attrs) {
        super(context, attrs);
        dp = context.getResources().getDisplayMetrics().density;
        paint.setColor(0xFF112E3A);
    }

    public void setProgress(float progress) {
        this.progress = Math.max(0f, Math.min(100f, progress)) / 100f;
        invalidate();
    }

    @Override
    protected void onDraw(Canvas canvas) {
        super.onDraw(canvas);
        float r = dp * 1.2f;
        RectF track = new RectF(0, (getHeight() - r * 2f) / 2f, getWidth(), (getHeight() + r * 2f) / 2f);
        paint.setShader(null);
        paint.setColor(0xFF112E3A);
        canvas.drawRoundRect(track, r, r, paint);

        float width = getWidth() * progress;
        if (width <= 0) {
            return;
        }
        paint.setShader(new LinearGradient(0, 0, Math.max(width, 1f), 0,
                0xFF1589A3, 0xFF31D7F2, Shader.TileMode.CLAMP));
        RectF fill = new RectF(0, track.top, width, track.bottom);
        canvas.drawRoundRect(fill, r, r, paint);
    }
}
