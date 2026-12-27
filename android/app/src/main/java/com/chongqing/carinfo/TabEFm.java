package com.chongqing.carinfo;

import android.os.Bundle;

import androidx.fragment.app.Fragment;

import android.view.LayoutInflater;
import android.view.View;
import android.view.ViewGroup;
import android.widget.Button;
import android.widget.ProgressBar;
import android.widget.TextView;

import java.text.SimpleDateFormat;
import java.util.Calendar;
import java.util.Date;

/**
 * A simple {@link Fragment} subclass.
 * Use the {@link TabEFm#newInstance} factory method to
 * create an instance of this fragment.
 */
public class TabEFm extends Fragment {

    // TODO: Rename parameter arguments, choose names that match
    // the fragment initialization parameters, e.g. ARG_ITEM_NUMBER
    private static final String ARG_PARAM1 = "param1";
    private static final String ARG_PARAM2 = "param2";
    public View viewe;
    public int text;
    public int year,month,day;
    String deviceid1;
    // TODO: Rename and change types of parameters
    private String mParam1;
    private String mParam2;

    public TabEFm() {
        // Required empty public constructor
    }

    /**
     * Use this factory method to create a new instance of
     * this fragment using the provided parameters.
     *
     * @param param1 Parameter 1.
     * @param param2 Parameter 2.
     * @return A new instance of fragment TabEFm.
     */
    // TODO: Rename and change types and number of parameters
    public static TabEFm newInstance(String param1, String param2) {
        TabEFm fragment = new TabEFm();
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
    private com.chongqing.carinfo.DashboardView dashView;
    @Override
    public View onCreateView(LayoutInflater inflater, ViewGroup container,
                             Bundle savedInstanceState) {
        // Inflate the layout for this fragment
      viewe=inflater.inflate(R.layout.tab_e, container, false);
      return viewe;
    }

    public void SetTheCarSpd(int CarSpd,String electST,String btrNumST,String tempStr,String deviceid) {
//        TextView tvCarSpd = viewe.findViewById(R.id.tvCarSpd);

//
//        tvCarSpd.setText(CarSpd);
        deviceid1=deviceid;
        TextView tvelecST = viewe.findViewById(R.id.tvelecST);
        tvelecST.setText(electST);
        TextView tvbtrNum = viewe.findViewById(R.id.tvbtrNum);
        tvbtrNum.setText(btrNumST);
        TextView wd = viewe.findViewById(R.id.wd);
        wd.setText(tempStr+"℃");

        DashboardView dashView=viewe.findViewById(R.id.dash);
        dashView.setClockValueArea(0,300,"KM/H");
        dashView.setClockPointNum(150);
        dashView.setCompleteDegree(CarSpd);



        //获取时间
        TextView sj=viewe.findViewById(R.id.sj);

        SimpleDateFormat sdf=new SimpleDateFormat("HH:mm");
        String time= sdf.format(new Date());

        sj.setText(time);

        ProgressBar progressBar1=viewe.findViewById(R.id.e_progressBar1);
        progressBar1.setProgress(Integer.parseInt(btrNumST));

        ProgressBar progressBar2=viewe.findViewById(R.id.e_progressBar2);
        progressBar2.setProgress(Integer.parseInt(electST));








    }
}