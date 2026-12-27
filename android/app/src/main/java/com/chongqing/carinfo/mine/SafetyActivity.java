package com.chongqing.carinfo.mine;

import android.graphics.Color;
import android.os.Bundle;

import androidx.appcompat.app.AppCompatActivity;
import androidx.fragment.app.FragmentTransaction;

import com.chongqing.carinfo.R;
import com.chongqing.carinfo.TabIFm;

/**
 * Hosts the existing offline camera / ADAS / DMS page without going through
 * the old ten-tab radio-group shell. The page itself is unchanged.
 */
public class SafetyActivity extends AppCompatActivity {

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.activity_safety_host);
        getWindow().setStatusBarColor(Color.parseColor("#08111F"));
        getWindow().setNavigationBarColor(Color.parseColor("#08111F"));

        if (savedInstanceState == null) {
            FragmentTransaction transaction = getSupportFragmentManager().beginTransaction();
            transaction.replace(R.id.safety_host, new TabIFm());
            transaction.commit();
        }
    }
}
