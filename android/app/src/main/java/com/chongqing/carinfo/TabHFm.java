package com.chongqing.carinfo;

import android.content.Intent;
import android.graphics.Color;
import android.media.AudioManager;
import android.media.MediaPlayer;
import android.net.Uri;
import android.os.Bundle;

import androidx.fragment.app.Fragment;

import android.os.Environment;
import android.util.Log;
import android.view.LayoutInflater;
import android.view.View;
import android.view.ViewGroup;
import android.widget.ImageButton;
import android.widget.ImageView;
import android.widget.SeekBar;
import android.widget.TextView;
import android.widget.Toast;

import java.io.File;
import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.Timer;
import java.util.TimerTask;

/**
 * A simple {@link Fragment} subclass.
 * Use the {@link TabHFm#newInstance} factory method to
 * create an instance of this fragment.
 */
public class TabHFm extends Fragment {
    private View viewh;
    private MediaPlayer player; //定义MediaPlayer对象
    private boolean isPause = false; //定义是否暂停
    private File file; //定义要播放的音频文件
    private ImageButton btn_play; //播放、暂停按钮
    private ImageButton jiantou2; //停止按钮
    private ImageButton jiantou1; //停止按钮
    private SeekBar seek; //定义进度条组件
    private Timer timer; //播放计时器对象
    private TimerTask task; //时间任务对象
    private boolean state=true;

    private ImageButton imagh1;
    private TextView timeh;
    String a="/storage/emulated/0/Android/b.mp3";
    private TextView km;

//    具体的数据
    private TextView h_carSpeed;
    private TextView h_btrNum;
    private TextView h_temp;
    private TextView h_humi;
    private TextView h_lumi;

//    胎压控件
    private ImageView taiya1;
    private ImageView taiya2;
    private TextView taiyashuju1;
    private TextView taiyashuju2;
    private TextView state1;
    private TextView state2;
    String deviceid1;


    // TODO: Rename parameter arguments, choose names that match
    // the fragment initialization parameters, e.g. ARG_ITEM_NUMBER
    private static final String ARG_PARAM1 = "param1";
    private static final String ARG_PARAM2 = "param2";

    // TODO: Rename and change types of parameters
    private String mParam1;
    private String mParam2;

    public TabHFm() {
        // Required empty public constructor
    }

    /**
     * Use this factory method to create a new instance of
     * this fragment using the provided parameters.
     *
     * @param param1 Parameter 1.
     * @param param2 Parameter 2.
     * @return A new instance of fragment TabHFm.
     */
    // TODO: Rename and change types and number of parameters
    public static TabHFm newInstance(String param1, String param2) {
        TabHFm fragment = new TabHFm();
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
        viewh=inflater.inflate(R.layout.tab_h, container, false);
//设置我们的音乐有关的控件
        btn_play = viewh.findViewById(R.id.btn_play); //获取播放、暂停按钮
        seek = viewh.findViewById(R.id.seekBar);//Seekbar: 进度条组件
        player = new MediaPlayer(); //创建MediaPlayer对象
        player.setAudioStreamType(AudioManager.STREAM_MUSIC); //设置多媒体的类型
        km=viewh.findViewById(R.id.km);

//设置我们获取的数据控件
        h_carSpeed=viewh.findViewById(R.id.h_carSpeed);
        h_btrNum=viewh.findViewById(R.id.h_btrNum);
        h_temp=viewh.findViewById(R.id.h_temp);
        h_humi=viewh.findViewById(R.id.h_humi);
        h_lumi=viewh.findViewById(R.id.h_lumi);

//        设置胎压数据的控件
        taiya1=viewh.findViewById(R.id.taiya1);
        taiya2=viewh.findViewById(R.id.taiya2);
        taiyashuju1=viewh.findViewById(R.id.taiyashuju1);
        taiyashuju2=viewh.findViewById(R.id.taiyashuju2);
        state1=viewh.findViewById(R.id.state1);
        state2=viewh.findViewById(R.id.state2);

        imagh1=viewh.findViewById(R.id.imgh1);
        imagh1.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                android.widget.Toast.makeText(v.getContext(), "离线体验，不打开外部网页", android.widget.Toast.LENGTH_SHORT).show();
            }
        });
//设置时间
        timeh=viewh.findViewById(R.id.timeH);
        SimpleDateFormat sdf = new SimpleDateFormat("HH:mm");
        String time = sdf.format(new Date());
        timeh.setText(time);

//设置我们滚动条
        seek.setOnSeekBarChangeListener(new SeekBar.OnSeekBarChangeListener() {
            //拖动停止时调用
            @Override public void onProgressChanged(SeekBar seekBar, int i, boolean b) {
                player.seekTo(seek.getProgress());
            }
            //开始拖动时调用
            @Override public void onStartTrackingTouch(SeekBar seekBar) {
            }
            //进度改变时调用
            public void onStopTrackingTouch(SeekBar seekBar) {
            }
        });





//实现继续播放与暂停播放
        btn_play.setOnClickListener(new View.OnClickListener() {
            @Override public void onClick(View v) {
                if(player.isPlaying()==false) {

                    Video();
                    

                    btn_play.setImageDrawable(getResources().getDrawable(R.drawable.playks, null));


                }else if(player.isPlaying())
                {

                    player.stop(); //停止播放
                    btn_play.setImageDrawable(getResources().getDrawable(R.drawable.playstart, null));
                }

            }
        });

//设置右箭头
   jiantou1=viewh.findViewById(R.id.btn_you);
   jiantou1.setOnClickListener(new View.OnClickListener() {
    @Override
    public void onClick(View v) {
        a="/storage/emulated/0/Android/b.mp3";
        km.setText("好久不见");
        Video();
    }
});
//设置左箭头
        jiantou2=viewh.findViewById(R.id.btn_zuo);
        jiantou2.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                a="/storage/emulated/0/Android/hktk1.mp4";
                km.setText("海阔天空");
                Video();




            }
        });


        return viewh;
    }







    public void Video()
    {

        try {


            player.reset(); //重置MediaPlayer对象
            player.setDataSource(a); //重新设置要播放的音频
            player.prepare(); //预加载音频
            player.start();


        } catch (Exception e) {
            e.printStackTrace(); //输出异常信息
        }
    }



    //控制进度条
    private void setSeekBar() {
//更新进度条
        int duration = player.getDuration();
        task = new TimerTask() {
            @Override public void run() {
//每隔1秒获取一次当前进度
                int currentPositionon=player.getCurrentPosition();
                seek.setMax(duration);
                seek.setProgress(currentPositionon);
            }
        };
//100毫秒后,每隔1秒,执行一次run方法
        timer = new Timer();
        timer.schedule(task, 100, 3000);
    }

    public void setThetab_h(String finalcarSpd, String finalbtrNum, String finaltemperatue, String finalhumity, String finalLumi,String finalWheel,String deviceid)
    {
        deviceid1=deviceid;

        h_carSpeed.setText(finalcarSpd+"km/h");
        h_btrNum.setText(finalbtrNum+"C");
        h_temp.setText(finaltemperatue+"℃");
        h_humi.setText(finalhumity+"%");
        h_lumi.setText(finalLumi+"nits");

        taiyashuju1.setText("胎压"+finalWheel);
        taiyashuju2.setText("胎压"+finalWheel);

        if(Integer.parseInt(finalWheel)<=34000)
        {
           taiya1.setImageResource(R.drawable.warn);
           taiya2.setImageResource(R.drawable.warn);
           state1.setText("胎压过低");
           state2.setText("胎压过低");
           taiyashuju1.setTextColor(Color.parseColor("#FF4500"));
           taiyashuju2.setTextColor(Color.parseColor("#FF4500"));
           state1.setTextColor(Color.parseColor("#FF4500"));
           state2.setTextColor(Color.parseColor("#FF4500"));
        }else if(Integer.parseInt(finalWheel)>=40000)
        {
            taiya1.setImageResource(R.drawable.warn);
            taiya2.setImageResource(R.drawable.warn);
            state1.setText("胎压过高");
            state2.setText("胎压过高");
            taiyashuju1.setTextColor(Color.parseColor("#FF4500"));
            taiyashuju2.setTextColor(Color.parseColor("#FF4500"));
            state1.setTextColor(Color.parseColor("#FF4500"));
            state2.setTextColor(Color.parseColor("#FF4500"));
        }else
        {
            taiya1.setImageResource(R.drawable.normal);
            taiya2.setImageResource(R.drawable.normal);
            state1.setText("正常");
            state2.setText("正常");
            taiyashuju1.setTextColor(Color.parseColor("#AEEA00"));
            taiyashuju2.setTextColor(Color.parseColor("#AEEA00"));
            state1.setTextColor(Color.parseColor("#AEEA00"));
            state2.setTextColor(Color.parseColor("#AEEA00"));
        }


    }
}