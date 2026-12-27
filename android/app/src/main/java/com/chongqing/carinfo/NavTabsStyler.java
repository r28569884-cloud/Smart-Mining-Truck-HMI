package com.chongqing.carinfo;

import android.content.res.ColorStateList;
import android.widget.RadioButton;
import android.widget.RadioGroup;

/**
 * 左侧导航标签的彩色样式：
 * 每个功能分配一个专属强调色，选中时底色、图标、文字一起变成该颜色；
 * 按下时底色加深，给出明确的按压反馈；未选中时保持浅灰，不抢内容区的视觉。
 */
public final class NavTabsStyler {

    /** 与 RadioGroup 内 10 个按钮一一对应的强调色 */
    private static final int[] ACCENTS = new int[]{
            0xFF62E3D8, // 主页面  青
            0xFF5FB8FF, // 温湿度  天蓝
            0xFF4DD0E1, // 空调    冰蓝
            0xFFA78BFA, // 车门    紫
            0xFFFFC46B, // 车灯    琥珀
            0xFF34D399, // 车速    绿
            0xFFF472B6, // 多媒体  粉
            0xFFFB923C, // 胎压    橙
            0xFFF87171, // 安全    红
            0xFF818CF8  // V2X     靛蓝
    };

    private NavTabsStyler() {
    }

    public static void apply(RadioGroup group) {
        if (group == null) {
            return;
        }
        int count = group.getChildCount();
        for (int i = 0; i < count; i++) {
            if (!(group.getChildAt(i) instanceof RadioButton)) {
                continue;
            }
            RadioButton item = (RadioButton) group.getChildAt(i);
            int accent = ACCENTS[i % ACCENTS.length];

            int[][] states = new int[][]{
                    new int[]{android.R.attr.state_pressed},
                    new int[]{android.R.attr.state_checked},
                    new int[]{}
            };

            // 背景：按下最深，选中次之，默认透明
            item.setBackgroundTintList(new ColorStateList(states, new int[]{
                    withAlpha(accent, 0x66),
                    withAlpha(accent, 0x30),
                    0x00000000
            }));

            // 文字：按下白色，选中强调色，默认浅灰
            item.setTextColor(new ColorStateList(states, new int[]{
                    0xFFFFFFFF,
                    accent,
                    0xFFB9CBDD
            }));

            // 图标：与文字同步
            item.setCompoundDrawableTintList(new ColorStateList(states, new int[]{
                    0xFFFFFFFF,
                    accent,
                    0xFF8FA6BD
            }));
        }
    }

    private static int withAlpha(int color, int alpha) {
        return (color & 0x00FFFFFF) | (alpha << 24);
    }
}
