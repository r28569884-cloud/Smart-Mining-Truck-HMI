package com.chongqing.carinfo;

import android.media.SoundPool;
import android.os.Bundle;

import androidx.fragment.app.Fragment;

import android.util.Log;
import android.view.LayoutInflater;
import android.view.View;
import android.view.ViewGroup;
import android.widget.ImageButton;
import android.widget.TextView;

import java.io.IOException;
import java.util.HashMap;

import okhttp3.Call;
import okhttp3.Callback;
import okhttp3.MediaType;
import okhttp3.OkHttpClient;
import okhttp3.Request;
import okhttp3.RequestBody;
import okhttp3.Response;

/**
 * A simple {@link Fragment} subclass.
 * Use the {@link TabJFm#newInstance} factory method to
 * create an instance of this fragment.
 */
    public class TabJFm extends Fragment implements View.OnClickListener {



    private View viewj;
    ImageButton imaga;
    ImageButton imagb;
    ImageButton imagc;
    ImageButton imagd;
    OkHttpClient client1;
    String AToken1;
    private static final String TAG = "MainActivity";
    MediaType mediaType = MediaType.parse("application/json");//修改成这句话，在标准版里面 cgh2024/3/19
    RequestBody body;
    private TextView v2x;

    private SoundPool soundpool;
    private HashMap<Integer, Integer> soundmap;
   int playcount=0;
   String deviceid1;




    // TODO: Rename parameter arguments, choose names that match
    // the fragment initialization parameters, e.g. ARG_ITEM_NUMBER
    private static final String ARG_PARAM1 = "param1";
    private static final String ARG_PARAM2 = "param2";

    // TODO: Rename and change types of parameters
    private String mParam1;
    private String mParam2;

    public TabJFm() {
        // Required empty public constructor
    }

    /**
     * Use this factory method to create a new instance of
     * this fragment using the provided parameters.
     *
     * @param param1 Parameter 1.
     * @param param2 Parameter 2.
     * @return A new instance of fragment TabJFm.
     */
    // TODO: Rename and change types and number of parameters
    public static TabJFm newInstance(String param1, String param2) {
        TabJFm fragment = new TabJFm();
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
        viewj=inflater.inflate(R.layout.tab_j, container, false);

        viewj.findViewById(R.id.imge1).setOnClickListener(this);
        viewj.findViewById(R.id.imge2).setOnClickListener(this);
        viewj.findViewById(R.id.imge3).setOnClickListener(this);
        viewj.findViewById(R.id.imge4).setOnClickListener(this);
        v2x=viewj.findViewById(R.id.v2x);

        soundpool = new SoundPool.Builder() // 创建SoundPool对象,音效播放库
                .setMaxStreams(10) // 设置最多可容纳10个音频流
                .build();

        //创建一个HashMap对象,将要播放的音频流保存到HashMap对象中,第3个参数暂时没有效果，建议设置为1
        soundmap = new HashMap<Integer, Integer>();
        soundmap.put(0, soundpool.load(viewj.getContext(), R.raw.build, 1));
        soundmap.put(1, soundpool.load(viewj.getContext(), R.raw.accid, 1));
        soundmap.put(2, soundpool.load(viewj.getContext(), R.raw.block, 1));
        soundmap.put(3, soundpool.load(viewj.getContext(), R.raw.manag, 1));


        return viewj;
    }



    public void setThetab_j(OkHttpClient client, String AToken,String deviceid)
    {
        client1=client;
        AToken1=AToken;
        deviceid1=deviceid;
    }

    public void setV2X(String finalBuild, String finalAccid, String finalBlock, String finalManag) {



        if (finalBuild.equals("ON")) {
            v2x.setText("注意,注意,前方有道路施工");
            if(playcount == 0) {
                playcount=1;
                soundpool.play(soundmap.get(0), 1, 1, 0, 0, 1); //播放所选音频
            }
        }
        else if(finalAccid.equals("ON"))
        {
            v2x.setText("注意,注意,前方有事故发生");
            if(playcount == 0) {
                playcount=1;
                soundpool.play(soundmap.get(1), 1, 1, 0, 0, 1); //播放所选音频
            }
        }
        else if(finalBlock.equals("ON"))
        {
            v2x.setText("注意,注意,前方有拥堵状况");
            if(playcount == 0) {
                playcount=1;
                soundpool.play(soundmap.get(2), 1, 1, 0, 0, 1); //播放所选音频
            }
        }
        else if(finalManag.equals("ON"))
        {
            v2x.setText("注意,注意,前方有道路管制");
            if(playcount == 0) {
                playcount=1;
                soundpool.play(soundmap.get(3), 1, 1, 0, 0, 1); //播放所选音频
            }
        }
        else
            {
            v2x.setText("无");
            playcount=0;
        }

    }

    public void onClick(View view)
    {
        switch (view.getId())
        {
            case R.id.imge1:
                body = RequestBody.create(mediaType, "{\n" +
                        " \"service_id\": \"V2Xinfo\",\n" +
                        " \"command_name\": \"Build\",\n" +
                        " \"paras\": {\n" +
                        "  \"state\": \"ON\"\n" +
                        " }\n" +
                        "}");
                sendMessage(client1,AToken1,body);
                break;
            case R.id.imge2:
                body = RequestBody.create(mediaType, "{\n" +
                        " \"service_id\": \"V2Xinfo\",\n" +
                        " \"command_name\": \"Accid\",\n" +
                        " \"paras\": {\n" +
                        "  \"state\": \"ON\"\n" +
                        " }\n" +
                        "}");
                sendMessage(client1,AToken1,body);
                break;
            case R.id.imge3:
                body = RequestBody.create(mediaType, "{\n" +
                        " \"service_id\": \"V2Xinfo\",\n" +
                        " \"command_name\": \"Manag\",\n" +
                        " \"paras\": {\n" +
                        "  \"state\": \"ON\"\n" +
                        " }\n" +
                        "}");
                sendMessage(client1,AToken1,body);
                break;
            case R.id.imge4:
                body = RequestBody.create(mediaType, "{\n" +
                        " \"service_id\": \"V2Xinfo\",\n" +
                        " \"command_name\": \"Block\",\n" +
                        " \"paras\": {\n" +
                        "  \"state\": \"ON\"\n" +
                        " }\n" +
                        "}");
                sendMessage(client1,AToken1,body);
                break;
        }
    }


    public void sendMessage(OkHttpClient client, String AToken, RequestBody body)
    {
        if (isAdded()) android.widget.Toast.makeText(requireContext(), "离线体验，未发送指令", android.widget.Toast.LENGTH_SHORT).show();
    }
}
