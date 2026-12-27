package com.chongqing.carinfo;

import android.app.AlertDialog;
import android.content.Intent;
import android.media.AudioManager;
import android.media.MediaPlayer;
import android.net.Uri;
import android.os.Bundle;

import androidx.fragment.app.Fragment;

import android.os.Environment;
import android.util.Log;
import android.view.LayoutInflater;
import android.view.SurfaceHolder;
import android.view.SurfaceView;
import android.view.View;
import android.view.ViewGroup;
import android.widget.Button;
import android.widget.CompoundButton;
import android.widget.ImageButton;
import android.widget.ImageView;
import android.widget.SeekBar;
import android.widget.TextView;
import android.widget.Toast;
import android.widget.ToggleButton;

import java.io.File;
import java.io.IOException;
import java.util.Timer;
import java.util.TimerTask;

import okhttp3.Call;
import okhttp3.Callback;
import okhttp3.MediaType;
import okhttp3.OkHttpClient;
import okhttp3.Request;
import okhttp3.RequestBody;
import okhttp3.Response;

/**
 * A simple {@link Fragment} subclass.
 * Use the {@link TabBFm#newInstance} factory method to
 * create an instance of this fragment.
 */
public class TabBFm extends Fragment {

    // TODO: Rename parameter arguments, choose names that match
    // the fragment initialization parameters, e.g. ARG_ITEM_NUMBER
    private static final String ARG_PARAM1 = "param1";
    private static final String ARG_PARAM2 = "param2";

    // TODO: Rename and change types of parameters
    private String mParam1;
    private String mParam2;
    public int flag=1,flag1=1;
    public View viewb;
    private TextView Tempb1,humib1;
    VerticalSeekBar2 verticalSeekBar2;
    VerticalSeekBar2 verticalSeekBar3;
    ToggleButton toggleButtonAC, toggleButtoninfan, toggleButtoninfan2;
    TextView tt;
    String deviceid1;

    private static final String TAG = "MainActivity";
    MediaType mediaType = MediaType.parse("application/json");//修改成这句话，在标准版里面 cgh2024/3/19
    RequestBody body;
    OkHttpClient client1;
    String AToken1;


    public TabBFm() {
        // Required empty public constructor
    }

    /**
     * Use this factory method to create a new instance of
     * this fragment using the provided parameters.
     *
     * @param param1 Parameter 1.
     * @param param2 Parameter 2.
     * @return A new instance of fragment TabBFm.
     */
    // TODO: Rename and change types and number of parameters
    public static TabBFm newInstance(String param1, String param2) {
        TabBFm fragment = new TabBFm();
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
//        return inflater.inflate(R.layout.tab_b, container, false);
        viewb = inflater.inflate(R.layout.tab_b, container, false);
        //风扇拖动条
        verticalSeekBar2= viewb.findViewById(R.id.vpb_speedFAN);
        verticalSeekBar2.setOnSeekBarChangeListener(verticalSeekBarChangeListener);
       //温度拖动条
        verticalSeekBar3= viewb.findViewById(R.id.vpb_speedTEMP);
        verticalSeekBar3.setOnSeekBarChangeListener(verticalSeekBarChangeListener1);
        Tempb1 = viewb.findViewById(R.id.tvTempb1);
        humib1 = viewb.findViewById(R.id.tvHumib1);

       ImageButton imgb=viewb.findViewById(R.id.imgb);
       imgb.setOnClickListener(new View.OnClickListener() {
           @Override
           public void onClick(View v) {
               if (flag==1)
               {
                   //
                   verticalSeekBar2.setVisibility(View.GONE);
                   flag=0;
               }else
               {
                   verticalSeekBar2.setVisibility(View.VISIBLE);
                   flag=1;
               }
           }
       });

        ImageButton imgb2=viewb.findViewById(R.id.imgb2);
        imgb2.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                if (flag1==1)
                {
                    verticalSeekBar3.setVisibility(View.GONE);
                    flag1=0;
                }else
                {
                    verticalSeekBar3.setVisibility(View.VISIBLE);
                    flag1=1;
                }
            }
        });




        return viewb;

            }


        public void SetThetab_b(String tempStr, String humiStr, OkHttpClient client, String AToken,String deviceid) {

            client1=client;
            AToken1=AToken;
            deviceid1=deviceid;
        //温度

                Tempb1.setText(tempStr + "℃");

//湿度
                humib1.setText(humiStr + "%");




  ImageButton bb=viewb.findViewById(R.id.bb);
  bb.setOnClickListener(new View.OnClickListener() {
      @Override
      public void onClick(View v) {
          android.widget.Toast.makeText(v.getContext(), "离线体验，不打开外部网页", android.widget.Toast.LENGTH_SHORT).show();
      }
  });


            toggleButtonAC =viewb.findViewById(R.id.toggle_ac);
            toggleButtonAC.setOnCheckedChangeListener(new CompoundButton.OnCheckedChangeListener() {
                @Override
                public void onCheckedChanged(CompoundButton compoundButton, boolean b) {
                    if(b) {
                        //下发开AC
                        body = RequestBody.create(mediaType, "{\n" +
                                " \"service_id\": \"SmartCockpit\",\n" +
                                " \"command_name\": \"ACon\",\n" +
                                " \"paras\": {\n" +
                                "  \"AC\": \"ON\"\n" +
                                " }\n" +
                                "}");
                        toggleButtonAC.setBackgroundResource(R.drawable.ac_on);
                        sendMessage(client,AToken);
                    }
                    else{
                        //下发关AC
                        body = RequestBody.create(mediaType, "{\n" +
                                " \"service_id\": \"SmartCockpit\",\n" +
                                " \"command_name\": \"ACon\",\n" +
                                " \"paras\": {\n" +
                                "  \"AC\": \"OFF\"\n" +
                                " }\n" +
                                "}");
                        toggleButtonAC.setBackgroundResource(R.drawable.b1);
                        sendMessage(client,AToken);
                    }
                }
            });
            toggleButtoninfan=viewb.findViewById(R.id.toggle_front_frog);
            toggleButtoninfan.setOnCheckedChangeListener(new CompoundButton.OnCheckedChangeListener() {
                @Override
                public void onCheckedChanged(CompoundButton compoundButton, boolean c) {
                    if(c) {
                        //下发开前雾
                        body = RequestBody.create(mediaType, "{\n" +
                                " \"service_id\": \"SmartCockpit\",\n" +
                                " \"command_name\": \"CycleIn\",\n" +
                                " \"paras\": {\n" +
                                "  \"CycleIn\": \"ON\"\n" +
                                " }\n" +
                                "}");

                        toggleButtoninfan.setBackgroundResource(R.drawable.frog_on);
                        sendMessage(client,AToken);
                    }
                    else{
                        //下发关前雾
                        body = RequestBody.create(mediaType, "{\n" +
                                " \"service_id\": \"SmartCockpit\",\n" +
                                " \"command_name\": \"CycleIn\",\n" +
                                " \"paras\": {\n" +
                                "  \"CycleIn\": \"OFF\"\n" +
                                " }\n" +
                                "}");

                        toggleButtoninfan.setBackgroundResource(R.drawable.b3);
                        sendMessage(client,AToken);
                    }
                }
            });

            toggleButtoninfan2=viewb.findViewById(R.id.toggle_back_frog);
            toggleButtoninfan2.setOnCheckedChangeListener(new CompoundButton.OnCheckedChangeListener() {
                @Override
                public void onCheckedChanged(CompoundButton compoundButton, boolean d) {
                    if(d) {
                        //下发开吹面吹足
                        body = RequestBody.create(mediaType, "{\n" +
                                " \"service_id\": \"SmartCockpit\",\n" +
                                " \"command_name\": \"backn\",\n" +
                                " \"paras\": {\n" +
                                "  \"backn\": \"ON\"\n" +
                                " }\n" +
                                "}");

                        toggleButtoninfan2.setBackgroundResource(R.drawable.face_foot);
                        sendMessage(client,AToken);

                    }
                    else{
                        //下发关吹面吹足
                        body = RequestBody.create(mediaType, "{\n" +
                                " \"service_id\": \"SmartCockpit\",\n" +
                                " \"command_name\": \"backn\",\n" +
                                " \"paras\": {\n" +
                                "  \"backn\": \"OFF\"\n" +
                                " }\n" +
                                "}");
                        toggleButtoninfan2.setBackgroundResource(R.drawable.b2);
                        sendMessage(client,AToken);

                    }
                }
            });


        }

            //调风扇
        private SeekBar.OnSeekBarChangeListener verticalSeekBarChangeListener = new SeekBar.OnSeekBarChangeListener() {

                @Override
                public void onStopTrackingTouch(SeekBar seekBar) {

                }

                @Override
                public void onStartTrackingTouch(SeekBar seekBar) {

                }

                @Override
                public void onProgressChanged(SeekBar seekBar, int progress,
                                              boolean fromUser) {

                    int degree=progress;
                    body = RequestBody.create(mediaType, "{\n" +
                            " \"service_id\": \"SmartCockpit\",\n" +
                            " \"command_name\": \"Fen\",\n" +
                            " \"paras\": {\n" +
                            "  \"degree\":"+degree+"\n" +
                            " }\n" +
                            "}");
                    sendMessage(client1,AToken1);


                    //  verticalText.setText(Integer.toString(progress));
                }
            };
            //调温度
            private SeekBar.OnSeekBarChangeListener verticalSeekBarChangeListener1 = new SeekBar.OnSeekBarChangeListener() {

                @Override
                public void onStopTrackingTouch(SeekBar seekBar) {

                }

                @Override
                public void onStartTrackingTouch(SeekBar seekBar) {

                }

                @Override
                public void onProgressChanged(SeekBar seekBar, int progress,
                                              boolean fromUser) {

                    int degree=progress;
                    body = RequestBody.create(mediaType, "{\n" +
                            " \"service_id\": \"SmartCockpit\",\n" +
                            " \"command_name\": \"Temp\",\n" +
                            " \"paras\": {\n" +
                            "  \"degree\":"+degree+"\n" +
                            " }\n" +
                            "}");
                    sendMessage(client1,AToken1);
                    Log.d("挡位","HERE IS "+degree);


                    //  verticalText.setText(Integer.toString(progress));
                }
            };



    public void sendMessage(OkHttpClient client, String AToken) {
        if (isAdded()) android.widget.Toast.makeText(requireContext(), "离线体验，未发送指令", android.widget.Toast.LENGTH_SHORT).show();
    }
}
