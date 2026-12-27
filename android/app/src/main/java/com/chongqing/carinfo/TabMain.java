package com.chongqing.carinfo;

import android.annotation.SuppressLint;
import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.os.Bundle;
import android.os.Handler;
import android.os.Message;
import android.util.Log;
import android.view.LayoutInflater;
import android.view.Menu;
import android.view.MenuInflater;
import android.view.MenuItem;
import android.view.MotionEvent;
import android.view.View;
import android.view.ViewGroup;
import android.widget.Button;
import android.widget.EditText;
import android.widget.ImageView;
import android.widget.RadioGroup;
import android.widget.TextView;

import androidx.annotation.NonNull;
import androidx.annotation.Nullable;
import androidx.core.content.ContextCompat;
import androidx.fragment.app.Fragment;

import org.json.JSONException;
import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.IOException;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.net.HttpURLConnection;
import java.net.URL;

public class TabMain extends Fragment {

    private RadioGroup tabs_shebei;
    private TextView shebeiid;
    private static Bitmap bitmap;
    private ImageView imageView;
    private int startX;
    private int currentX;
    private int scrNum;
    private static int maxNum = 52;

    /** 主页面图形化仪表与状态 */
    private BatteryGaugeView batteryGauge;
    private LinearGaugeView energyGauge;
    private TextView tvSpeed;
    private TextView tvEngine;
    private View engineCard;
    private ImageView ivEngine;

    /** 三个设备选择按钮，顺序必须与 MainActivity.DEVICE_IDS 一致 */
    private static final int[] DEVICE_RB_IDS = new int[]{
            R.id.tab_rb_shebei1, R.id.tab_rb_shebei2, R.id.tab_rb_shebei3
    };

    /** 程序代码设置选中状态时，避免再次回调 onCheckedChanged */
    private boolean suppressDeviceChanged = false;

    private int[] srcs = new int[] {
            R.drawable.p1, R.drawable.p2, R.drawable.p3, R.drawable.p4,
            R.drawable.p5, R.drawable.p6, R.drawable.p7, R.drawable.p8,
            R.drawable.p9, R.drawable.p10, R.drawable.p11, R.drawable.p12,
            R.drawable.p13, R.drawable.p14, R.drawable.p15, R.drawable.p16,
            R.drawable.p17, R.drawable.p18, R.drawable.p19, R.drawable.p20,
            R.drawable.p21, R.drawable.p22, R.drawable.p23, R.drawable.p24,
            R.drawable.p25, R.drawable.p26, R.drawable.p27, R.drawable.p28,
            R.drawable.p29, R.drawable.p30, R.drawable.p31, R.drawable.p32,
            R.drawable.p33, R.drawable.p34, R.drawable.p35, R.drawable.p36,
            R.drawable.p37, R.drawable.p38, R.drawable.p39, R.drawable.p40,
            R.drawable.p41, R.drawable.p42, R.drawable.p43, R.drawable.p44,
            R.drawable.p45, R.drawable.p46, R.drawable.p47, R.drawable.p48,
            R.drawable.p49, R.drawable.p50, R.drawable.p51, R.drawable.p52
    };

    //定义回调接口
    public interface MyListener{
           public void sendValue(String value);
           //请求 Activity 重新弹出“选择华为云设备”的对话框
           public void showDeviceDialog();
    }

    private MyListener myListener;

    @Nullable
    @Override
    public View onCreateView(@NonNull LayoutInflater inflater, @Nullable ViewGroup container, @Nullable Bundle savedInstanceState) {
        View view = inflater.inflate(R.layout.tab_main, container, false);
        imageView = view.findViewById(R.id.imageView);
        scrNum = 1;

        shebeiid=view.findViewById(R.id.shebeiid);
        tabs_shebei=(RadioGroup)view.findViewById(R.id.tabs_shebei);

        //图形化仪表：电池容量（电池图形）、百公里能耗（直线刻度）
        batteryGauge = view.findViewById(R.id.batteryGauge);
        energyGauge = view.findViewById(R.id.energyGauge);
        energyGauge.setScale(30, 1, 5);
        energyGauge.setUnit("kWh/100km");

        tvSpeed = view.findViewById(R.id.tvSpeed);
        tvEngine = view.findViewById(R.id.tvEngine);
        engineCard = view.findViewById(R.id.engineCard);
        ivEngine = view.findViewById(R.id.ivEngine);

        //先绑定监听，再设置默认选中，保证默认设备也能同步到 MainActivity
        tabs_shebei.setOnCheckedChangeListener(new RadioGroup.OnCheckedChangeListener() {

            public void onCheckedChanged(RadioGroup group, int checkedId) {
                //如果是程序代码主动同步界面，则不需要再上报一次
                if (suppressDeviceChanged) {
                    return;
                }
                int index = indexOfDevice(checkedId);
                if (index < 0) {
                    return;
                }
                if (myListener != null) {
                    myListener.sendValue(MainActivity.DEVICE_IDS[index]);
                }
                shebeiid.setText("未连接实车   " + MainActivity.DEVICE_NAMES[index]);
            }
        });

        //启动时按上次保存的选择，自动勾选对应的设备按钮（没有保存则默认第一台 SmtHMI）
        setSelectedDevice(readSavedDeviceIndex());

        //长按设备名称，可以重新打开设备选择对话框
        shebeiid.setOnLongClickListener(new View.OnLongClickListener() {
            @Override
            public boolean onLongClick(View v) {
                if (myListener != null) {
                    myListener.showDeviceDialog();
                }
                return true;
            }
        });


        // 设置菜单为可见
        setHasOptionsMenu(true);

        imageView.setOnTouchListener(new View.OnTouchListener() {
            @Override
            public boolean onTouch(View v, MotionEvent event) {
                switch (event.getAction()) {
                    case MotionEvent.ACTION_DOWN:
                        startX = (int) event.getX();
                        break;
                    case MotionEvent.ACTION_MOVE:
                        currentX = (int) event.getX();
                        if (currentX - startX > 10) {
                            modifySrcR();
                        } else if (currentX - startX < -10) {
                            modifySrcL();
                        }
                        startX = (int) event.getX();
                        break;
                }
                return true;
            }
        });

        return view;
    }

    /**
     * 主页面实时数据：引擎开关、电量百分比、续航里程、车速。
     * 由 MainActivity 在轮询到设备影子后回调（每秒一次）。
     */
    public void SetTheMainData(String egnSt, String btrNum, String elecST, String carSpd) {
        if (getView() == null) {
            return;
        }
        updateEngine(isOn(egnSt));

        int battery = Math.max(0, Math.min(100, parseInt(btrNum, 0)));
        batteryGauge.setValue(battery);

        float energy = Math.max(0f, Math.min(30f, parseFloat(elecST, 0f)));
        energyGauge.setValue(energy);

        if (carSpd != null && !carSpd.trim().isEmpty()) {
            tvSpeed.setText(carSpd.trim());
        }
    }

    /** 引擎状态用绿色/灰色状态块 + 图标颜色区分 */
    private void updateEngine(boolean on) {
        tvEngine.setText(on ? "运行中" : "已熄火");
        engineCard.setBackgroundResource(on ? R.drawable.bg_main_engine_on : R.drawable.bg_main_engine_off);
        ivEngine.setColorFilter(ContextCompat.getColor(requireContext(),
                on ? R.color.sd_accent_green : R.color.env_text_muted));
        tvEngine.setTextColor(ContextCompat.getColor(requireContext(),
                on ? R.color.env_text_primary : R.color.env_text_secondary));
    }

    private static boolean isOn(String value) {
        if (value == null) {
            return false;
        }
        String v = value.trim();
        return "ON".equalsIgnoreCase(v) || "1".equals(v)
                || "TRUE".equalsIgnoreCase(v) || "RUN".equalsIgnoreCase(v);
    }

    private static int parseInt(String value, int fallback) {
        if (value == null) {
            return fallback;
        }
        try {
            return Integer.parseInt(value.trim());
        } catch (NumberFormatException e) {
            return fallback;
        }
    }

    private static float parseFloat(String value, float fallback) {
        if (value == null) {
            return fallback;
        }
        try {
            return Float.parseFloat(value.trim());
        } catch (NumberFormatException e) {
            return fallback;
        }
    }

    /**
     * 根据设备序号同步界面上的选择状态（由 MainActivity 在对话框选择后调用）
     */
    public void setSelectedDevice(int index) {
        if (index < 0 || index >= DEVICE_RB_IDS.length) {
            return;
        }
        //页面还没有创建完成时不用处理，onCreateView 中会自动按保存的设备同步
        if (tabs_shebei == null) {
            return;
        }
        suppressDeviceChanged = true;
        tabs_shebei.check(DEVICE_RB_IDS[index]);
        suppressDeviceChanged = false;
        if (shebeiid != null) {
            shebeiid.setText("未连接实车   " + MainActivity.DEVICE_NAMES[index]);
        }
    }

    /**
     * 根据按钮 id 得到设备序号
     */
    private int indexOfDevice(int checkedId) {
        for (int i = 0; i < DEVICE_RB_IDS.length; i++) {
            if (DEVICE_RB_IDS[i] == checkedId) {
                return i;
            }
        }
        return -1;
    }

    /**
     * 读取上次选择的设备序号
     */
    private int readSavedDeviceIndex() {
        Context context = getContext();
        if (context == null) {
            return 0;
        }
        String saved = context.getSharedPreferences(MainActivity.PREFS_NAME, Context.MODE_PRIVATE)
                .getString(MainActivity.KEY_DEVICE_ID, MainActivity.DEVICE_IDS[0]);
        for (int i = 0; i < MainActivity.DEVICE_IDS.length; i++) {
            if (MainActivity.DEVICE_IDS[i].equals(saved)) {
                return i;
            }
        }
        return 0;
    }

    public void onAttach(Context context) {

        super.onAttach(context);
        myListener=(MyListener)getActivity();
    }

    @Override
    public void onCreateOptionsMenu(Menu menu, MenuInflater inflater) {
        super.onCreateOptionsMenu(menu, inflater);
        // 加载菜单资源
        inflater.inflate(R.menu.main, menu);
    }

    @Override
    public boolean onOptionsItemSelected(MenuItem item) {
        switch (item.getItemId()) {
            case R.id.action_settings:
                // 处理菜单点击事件
                // TODO: 在这里添加你的设置菜单处理逻辑
                return true;
            default:
                return super.onOptionsItemSelected(item);
        }
    }

    private void modifySrcR() {
        if (scrNum > maxNum) {
            scrNum = 1;
        }
        if (scrNum > 0) {
            bitmap = BitmapFactory.decodeResource(getResources(), srcs[scrNum - 1]);
            imageView.setImageBitmap(bitmap);
            scrNum++;
        }
    }

    private void modifySrcL() {
        if (scrNum <= 0) {
            scrNum = maxNum;
        }
        if (scrNum <= maxNum) {
            bitmap = BitmapFactory.decodeResource(getResources(), srcs[scrNum - 1]);
            imageView.setImageBitmap(bitmap);
            scrNum--;
        }
    }
}