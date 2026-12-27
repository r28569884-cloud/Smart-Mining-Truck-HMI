package com.chongqing.carinfo;

import androidx.appcompat.app.AlertDialog;
import androidx.appcompat.app.AppCompatActivity;
import androidx.collection.ArraySet;
import androidx.fragment.app.Fragment;
import androidx.fragment.app.FragmentManager;

import android.annotation.SuppressLint;
import android.app.PendingIntent;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.content.SharedPreferences;
import android.hardware.usb.UsbDevice;
import android.hardware.usb.UsbDeviceConnection;
import android.hardware.usb.UsbManager;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Message;
import android.os.Vibrator;
import android.util.Log;
import android.view.LayoutInflater;
import android.view.View;
import android.widget.Button;
import android.widget.RadioButton;
import android.widget.RadioGroup;
import android.widget.TextView;
import android.widget.Toast;

import com.alibaba.fastjson.JSON;


import java.io.IOException;
import java.lang.reflect.Array;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.Timer;
import java.util.TimerTask;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;

import okhttp3.Call;
import okhttp3.Callback;
import okhttp3.MediaType;
import okhttp3.OkHttpClient;
import okhttp3.Request;
import okhttp3.RequestBody;
import okhttp3.Response;

public class MainActivity<usbIoManager> extends AppCompatActivity implements TabMain.MyListener {
    //    定义变量及初始化
//    public  公共的
//    private  私有的
    private static final String TAG = "MainActivity";
    private OkHttpClient client;
    private String AToken;



    private RadioGroup rgs;
    private TabMain tabMain;
    private TabAFm tabCFM_a;
    private TabBFm tabCFM_b;
    private TabCFm tabCFM_c;
    private TabDFm tabCFM_d;
    private TabEFm tabCFM_e;
    private TabGFm tabCFM_g;
    private TabHFm tabCFM_h;
    private TabIFm tabCFM_i;
    private TabJFm tabCFM_j;

    public static final String[] DEVICE_IDS = {"local1", "local2", "local3"};
    public static final String[] DEVICE_NAMES = {"离线 1", "离线 2", "离线 3"};
    /** 保存当前选择的设备，下次启动时自动记住 */
    public static final String PREFS_NAME = "device_prefs";
    public static final String KEY_DEVICE_ID = "device_id";

    /** 当前正在查看/控制的设备ID */
    String deviceid = DEVICE_IDS[0];


    public List<Fragment> fragments = new ArrayList<Fragment>();
    public String hello = "hello ";

    //创建android页面
    @Override
    protected void onCreate(Bundle savedInstanceState) {
        //继承系统创建的页面程序
        super.onCreate(null); // 测试版每次重建统一回到首页，避免重复恢复 Fragment。
        //打开设计的主界面
        setContentView(R.layout.activity_main);

        //读取上次平板选择的华为云设备，没有记录则默认第一台 SmtHMI
        SharedPreferences sp = getSharedPreferences(PREFS_NAME, MODE_PRIVATE);
        deviceid = sp.getString(KEY_DEVICE_ID, DEVICE_IDS[0]);

        final Vibrator vibrator = (Vibrator)this.getSystemService(this.VIBRATOR_SERVICE);

        //顺序排放界面
        tabMain = new TabMain();
        tabCFM_a = new TabAFm();
        tabCFM_b = new TabBFm();
        tabCFM_c = new TabCFm();
        tabCFM_d = new TabDFm();
        tabCFM_e = new TabEFm();
        tabCFM_g = new TabGFm();
        tabCFM_h = new TabHFm();
        tabCFM_i = new TabIFm();
        tabCFM_j=  new TabJFm();



        fragments.add(tabMain);
        fragments.add(tabCFM_a);
        fragments.add(tabCFM_b);
        fragments.add(tabCFM_c);
        fragments.add(tabCFM_d);
        fragments.add(tabCFM_e);
        fragments.add(tabCFM_g);
        fragments.add(tabCFM_h);
        fragments.add(tabCFM_i);
        fragments.add(tabCFM_j);


        //按钮组
        rgs = (RadioGroup) findViewById(R.id.tabs_rg);
        //给左侧每个导航标签分配专属颜色与按压反馈
        NavTabsStyler.apply(rgs);
        //加载页面后默认选中的第一个fragment——tab_b_a
        rgs.check(R.id.tab_rb_main);
        //rgs.check(R.id.tab_rb_a);
//        tv_doorstate = findViewById(R.id.tvdoorSt);
//

//        btntry.setOnClickListener(new View.OnClickListener() {
//            @Override
//            public void onClick(View v) {
//                tabCFM_a.SetTheTempandHumi("0","0","0","0");
//            }
//        });
        //以上所增加的测试代码为了判断Fragment 什么时候有效  程国辉2024年10月9日

        //id为tab_content的FrameLayout,用于存放显示的Fragment。右边有一个RadioGroup,用于tab的切换
        FragmentTabAdapter tabAdapter = new FragmentTabAdapter(this, fragments, R.id.tab_content, rgs);

        tabAdapter.setOnRgsExtraCheckedChangedListener(new FragmentTabAdapter.OnRgsExtraCheckedChangedListener() {
            @Override
            public void OnRgsExtraCheckedChanged(RadioGroup radioGroup, int checkedId, int index) {
                Log.d("Rdiobutton", "Extra---- " + index + " checked!!! ");

//                switch (checkedId){
//                    case R.id.tab_rb_a:
//                        tabCFM_a.SetTheTempandHumi("22","34","1222");
//                        break;
//                } //此处调试程序的过程中，所增加的测试代码是成功的  程国辉2024年10月9日
            }
        });



        // 本地实机验证只切换界面，不发起鉴权、云端轮询或后台控制。
        showSelectDeviceDialog();

    }


    /**
     * 弹出“选择华为云设备”对话框（启动时自动弹出，也可在主页面长按设备名称再次打开）
     */
    public void showSelectDeviceDialog() {
        View dialogView = LayoutInflater.from(this).inflate(R.layout.dialog_select_device, null);

        final RadioGroup rgDevice = (RadioGroup) dialogView.findViewById(R.id.rg_device_select);
        RadioButton rb1 = (RadioButton) dialogView.findViewById(R.id.rb_device1);
        RadioButton rb2 = (RadioButton) dialogView.findViewById(R.id.rb_device2);
        RadioButton rb3 = (RadioButton) dialogView.findViewById(R.id.rb_device3);

        //对话框里的名称与设备ID一一对应
        rb1.setText(DEVICE_NAMES[0]);
        rb2.setText(DEVICE_NAMES[1]);
        rb3.setText(DEVICE_NAMES[2]);

        //默认勾选当前正在使用的设备
        switch (getCurrentDeviceIndex()) {
            case 1:
                rgDevice.check(R.id.rb_device2);
                break;
            case 2:
                rgDevice.check(R.id.rb_device3);
                break;
            default:
                rgDevice.check(R.id.rb_device1);
                break;
        }

        final AlertDialog dialog = new AlertDialog.Builder(this, R.style.Theme_CarInfo_DeviceDialog)
                .setView(dialogView)
                .setCancelable(true)
                .create();

        dialogView.findViewById(R.id.btn_device_cancel).setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                dialog.dismiss();
            }
        });

        dialogView.findViewById(R.id.btn_device_ok).setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                int checkedId = rgDevice.getCheckedRadioButtonId();
                int index = 0;
                if (checkedId == R.id.rb_device2) {
                    index = 1;
                } else if (checkedId == R.id.rb_device3) {
                    index = 2;
                }
                selectDevice(index);
                dialog.dismiss();
            }
        });

        dialog.show();
    }

    /**
     * 切换到指定序号的设备，并同步主页面上的选择按钮
     */
    private void selectDevice(int index) {
        if (index < 0 || index >= DEVICE_IDS.length) {
            return;
        }
        deviceid = DEVICE_IDS[index];
        getSharedPreferences(PREFS_NAME, MODE_PRIVATE).edit().putString(KEY_DEVICE_ID, deviceid).apply();

        if (tabMain != null) {
            tabMain.setSelectedDevice(index);
        }
        Toast.makeText(MainActivity.this, "本地预览  " + DEVICE_NAMES[index], Toast.LENGTH_SHORT).show();
    }

    /**
     * 得到当前设备在 DEVICE_IDS 中的序号
     */
    private int getCurrentDeviceIndex() {
        for (int i = 0; i < DEVICE_IDS.length; i++) {
            if (DEVICE_IDS[i].equals(deviceid)) {
                return i;
            }
        }
        return 0;
    }


    @Override
    public void sendValue(String value) {
        //主页面上的设备按钮被点击时，同步当前设备并保存
        deviceid = value;
        getSharedPreferences(PREFS_NAME, MODE_PRIVATE).edit().putString(KEY_DEVICE_ID, deviceid).apply();
    }

    @Override
    public void showDeviceDialog() {
        runOnUiThread(new Runnable() {
            @Override
            public void run() {
                showSelectDeviceDialog();
            }
        });
    }
}

