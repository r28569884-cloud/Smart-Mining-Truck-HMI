package com.chongqing.carinfo;

import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.os.Bundle;

import androidx.fragment.app.Fragment;

import android.os.Handler;
import android.util.Log;
import android.view.LayoutInflater;
import android.view.MotionEvent;
import android.view.View;
import android.view.ViewGroup;
import android.widget.Button;
import android.widget.CompoundButton;
import android.widget.ImageView;
import android.widget.ProgressBar;
import android.widget.TextView;
import android.widget.ToggleButton;

import java.io.IOException;
import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.concurrent.TimeUnit;

import okhttp3.Call;
import okhttp3.Callback;
import okhttp3.MediaType;
import okhttp3.OkHttpClient;
import okhttp3.Request;
import okhttp3.RequestBody;
import okhttp3.Response;

/**
 * A simple {@link Fragment} subclass.
 * Use the {@link TabDFm#newInstance} factory method to
 * create an instance of this fragment.
 */
public class TabDFm extends Fragment {

    // TODO: Rename parameter arguments, choose names that match
    // the fragment initialization parameters, e.g. ARG_ITEM_NUMBER
    private static final String ARG_PARAM1 = "param1";
    private static final String ARG_PARAM2 = "param2";
    public View viewd;
    ToggleButton control;
    private ImageView lampDeng;          // 车灯亮灭图标（deng）
    private ImageView carLightImg;       // 车辆俯视图车灯（carlight_on/off）
    private long lastCmdMs = 0;          // 最近一次下发车灯命令的时间，防止云端旧 lampSt 回冲
    private boolean localLampOn = false; // 下发命令后的本地乐观灯状态

    private static final String TAG = "MainActivity";
//        private OkHttpClient client;
////    private String AToken;

    public int flag = 1;
    // TODO: Rename and change types of parameters
    private String mParam1;
    private String mParam2;
    private int msg_presh = 0;
    private static Bitmap bitmap;
    private ImageView imageView;
    private int startX;
    private int currentX;
    private int scrNum;
    private static int maxNum = 52;
    private int[] srcs = new int[]{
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


    MediaType mediaType = MediaType.parse("application/json");//修改成这句话，在标准版里面 cgh2024/3/19
    RequestBody body;
    String deviceid1;

    public TabDFm() {
        // Required empty public constructor
    }

    /**
     * Use this factory method to create a new instance of
     * this fragment using the provided parameters.
     *
     * @param param1 Parameter 1.
     * @param param2 Parameter 2.
     * @return A new instance of fragment TabDFm.
     */
    // TODO: Rename and change types and number of parameters
    public static TabDFm newInstance(String param1, String param2) {
        TabDFm fragment = new TabDFm();
        Bundle args = new Bundle();
        args.putString(ARG_PARAM1, param1);
        args.putString(ARG_PARAM2, param2);
        fragment.setArguments(args);
        return fragment;
    }

    @Override
    public void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        if (getArguments() != null) {
            mParam1 = getArguments().getString(ARG_PARAM1);
            mParam2 = getArguments().getString(ARG_PARAM2);
        }
    }

    @Override
    public View onCreateView(LayoutInflater inflater, ViewGroup container,
                             Bundle savedInstanceState) {
        // Inflate the layout for this fragment
        viewd = inflater.inflate(R.layout.tab_d, container, false);




        imageView = viewd.findViewById(R.id.imageViewd);
        scrNum = 1;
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




        return viewd;
    }

    // lampSt: 车灯开关状态（华为云属性 lampSt，取值 "ON"/"OFF"），用于驱动车灯显示；不再使用引擎状态
    public void SetTheCarLamp(String carSpeed, String tempd, String lampSt, String btrNum,OkHttpClient client,String AToken,String deviceid) {

        TextView sj = viewd.findViewById(R.id.sjd);
        deviceid1=deviceid;

        SimpleDateFormat sdf = new SimpleDateFormat("HH:mm");
        String time = sdf.format(new Date());
        sj.setText(time);
//
        TextView temp = viewd.findViewById(R.id.tempd);
        temp.setText(tempd + '℃');
//
//
        TextView d_btrNum = viewd.findViewById(R.id.d_tvbtrNum);
        d_btrNum.setText(btrNum + "%");
//
//
        TextView d_btrNum2 = viewd.findViewById(R.id.d_btrNum);
        d_btrNum2.setText(btrNum + "%");
//
        TextView d_carSpeed = viewd.findViewById(R.id.d_carSpeed);
        d_carSpeed.setText(carSpeed);
//
//
        ProgressBar progressBar=viewd.findViewById(R.id.d_progressBar);
        progressBar.setProgress(Integer.parseInt(btrNum));

        carLightImg = viewd.findViewById(R.id.car_d);
        lampDeng = viewd.findViewById(R.id.deng);

        control = viewd.findViewById(R.id.control_d);
        control.setOnCheckedChangeListener(new CompoundButton.OnCheckedChangeListener() {
            @Override
            public void onCheckedChanged(CompoundButton buttonView, boolean a) {
                // 只有用户点击才下发命令；程序 setChecked 引起的回调不重复下发
                if (buttonView.isPressed()) {
                    boolean turnOn = !buttonView.isChecked();
                    String light = turnOn ? "ON" : "OFF";
                    body = RequestBody.create(mediaType, "{\n" +
                            " \"service_id\": \"SmartCockpit\",\n" +
                            " \"command_name\": \"Light\",\n" +
                            " \"paras\": {\n" +
                            "  \"Light\": \"" + light + "\"\n" +
                            " }\n" +
                            "}");
                    // 下发后立即在本地更新界面，不必等待云端 lampSt 回传
                    lastCmdMs = System.currentTimeMillis();
                    localLampOn = turnOn;
                    applyLampState(turnOn);
                    sendMessage(client, AToken, body);
                }
            }
        });

        // 命令刚下发的两秒内用本地乐观状态，避免云端尚未更新的旧 lampSt 把界面冲回去
        boolean on = isOn(lampSt);
        if (System.currentTimeMillis() - lastCmdMs < 2000) {
            on = localLampOn;
        }
        applyLampState(on);







    }

    private void applyLampState(boolean on) {
        if (lampDeng != null) lampDeng.setVisibility(on ? View.VISIBLE : View.GONE);
        if (carLightImg != null) carLightImg.setImageResource(on ? R.drawable.carlight_on : R.drawable.carlight_off);
        if (control != null) {
            boolean wantChecked = !on;
            if (control.isChecked() != wantChecked) {
                control.setChecked(wantChecked);
            }
        }
    }

    // 华为云属性 lampSt（车灯状态（cgh)）："ON" = 灯亮，其余（含 "OFF"）= 灯灭
    private static boolean isOn(String value) {
        return value != null && "ON".equalsIgnoreCase(value.trim());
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

    public void sendMessage(OkHttpClient client,String AToken,RequestBody body)
    {
        if (isAdded()) android.widget.Toast.makeText(requireContext(), "离线体验，未发送指令", android.widget.Toast.LENGTH_SHORT).show();
    }
}
