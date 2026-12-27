package com.chongqing.carinfo;

import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.os.Bundle;

import androidx.fragment.app.Fragment;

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

import okhttp3.Call;
import okhttp3.Callback;
import okhttp3.MediaType;
import okhttp3.OkHttpClient;
import okhttp3.Request;
import okhttp3.RequestBody;
import okhttp3.Response;

/**
 * A simple {@link Fragment} subclass.
 * Use the {@link TabCFm#newInstance} factory method to
 * create an instance of this fragment.
 */
public class TabCFm extends Fragment {

    // TODO: Rename parameter arguments, choose names that match
    // the fragment initialization parameters, e.g. ARG_ITEM_NUMBER
    private static final String ARG_PARAM1 = "param1";
    private static final String ARG_PARAM2 = "param2";
    public View viewc;
    public int flag = 1;

    private static final String TAG = "MainActivity";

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


    // TODO: Rename and change types of parameters
    private String mParam1;
    private String mParam2;

    private int msg_presh = 0;
    ToggleButton control_c;

    public TabCFm() {
        // Required empty public constructor
    }

    /**
     * Use this factory method to create a new instance of
     * this fragment using the provided parameters.
     *
     * @param param1 Parameter 1.
     * @param param2 Parameter 2.
     * @return A new instance of fragment TabCFm.
     */
    // TODO: Rename and change types and number of parameters
    public static TabCFm newInstance(String param1, String param2) {
        TabCFm fragment = new TabCFm();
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
        viewc = inflater.inflate(R.layout.tab_c, container, false);


        imageView = viewc.findViewById(R.id.imageViewc);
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

        return viewc;
    }

    public void SetTheCarSpd(String doorSt, String tempc, String btrNum, String carSpeed, OkHttpClient client, String AToken,String deviceid) {

        TextView sj = viewc.findViewById(R.id.sjc);
        deviceid1=deviceid;

        SimpleDateFormat sdf = new SimpleDateFormat("HH:mm");
        String time = sdf.format(new Date());
        sj.setText(time);

        TextView temp = viewc.findViewById(R.id.tempc);
        temp.setText(tempc + '℃');

        TextView c_btrNum = viewc.findViewById(R.id.c_tvbtrNum);
        c_btrNum.setText(btrNum + "%");

        TextView c_btrNum2 = viewc.findViewById(R.id.c_btrNum);
        c_btrNum2.setText(btrNum + "%");

        TextView c_carSpeed = viewc.findViewById(R.id.c_carSpeed);
        c_carSpeed.setText(carSpeed);

        ProgressBar progressBar = viewc.findViewById(R.id.c_progressBar);
        progressBar.setProgress(Integer.parseInt(btrNum));

        ImageView imageView = viewc.findViewById(R.id.car_c);


        control_c = viewc.findViewById(R.id.control_c);
        control_c.setOnCheckedChangeListener(new CompoundButton.OnCheckedChangeListener() {
            @Override
            public void onCheckedChanged(CompoundButton buttonView, boolean a) {

                if (buttonView.isPressed()) {
                    if (!buttonView.isChecked()) {
                        //下发开灯
                        body = RequestBody.create(mediaType, "{\n" +
                                " \"service_id\": \"SmartCockpit\",\n" +
                                " \"command_name\": \"door\",\n" +
                                " \"paras\": {\n" +
                                "  \"door\": \"ON\"\n" +
                                " }\n" +
                                "}");
                        msg_presh = 1;
                        sendMessage(client,AToken,body);

                    } else {
                        //下发关灯

                        body = RequestBody.create(mediaType, "{\n" +
                                " \"service_id\": \"SmartCockpit\",\n" +
                                " \"command_name\": \"door\",\n" +
                                " \"paras\": {\n" +
                                "  \"door\": \"OFF\"\n" +
                                " }\n" +
                                "}");
                        msg_presh = 1;
                        sendMessage(client,AToken,body);


                    }
                }
            }
        });


        if (msg_presh != 1) {
            if (doorSt.compareTo("OFF") == 0) {

                imageView.setImageResource(R.drawable.bjccar2);
                control_c.setChecked(true);


            } else {


                imageView.setImageResource(R.drawable.bjccar1);
                control_c.setChecked(false);
            }
        } else
            msg_presh = 0;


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


    public void sendMessage(OkHttpClient client, String AToken, RequestBody body) {
        if (isAdded()) android.widget.Toast.makeText(requireContext(), "离线体验，未发送指令", android.widget.Toast.LENGTH_SHORT).show();
    }
}
