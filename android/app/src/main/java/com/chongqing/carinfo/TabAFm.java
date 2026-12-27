package com.chongqing.carinfo;

import android.content.res.ColorStateList;
import android.graphics.Color;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.text.TextUtils;
import android.view.LayoutInflater;
import android.view.View;
import android.view.ViewGroup;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.TextView;

import androidx.annotation.NonNull;
import androidx.annotation.Nullable;
import androidx.core.content.ContextCompat;
import androidx.fragment.app.Fragment;

import java.text.SimpleDateFormat;
import java.util.Calendar;
import java.util.Date;
import java.util.Locale;

/**
 * 温湿度监控页。
 *
 * 左侧：车内环境（温度 / 湿度 / 光照），温度与湿度可以在“两种展示模式”间切换；
 * 右侧：室外天气（默认辽宁沈阳），通过接口盒子 apihz 天气接口按“省 + 市”直查；
 * 顶部地点是普通 TextView，可随时改字符串或调用 {@link #setCity(String)} 动态切换城市。
 */
public class TabAFm extends Fragment {

    /** 天气自动刷新间隔 */
    private static final long WEATHER_REFRESH_INTERVAL = 10 * 60 * 1000L;
    /** 回到页面时，超过这个时间就重新拉一次 */
    private static final long WEATHER_STALE_INTERVAL = 5 * 60 * 1000L;

    private static final int MODE_TEMP = 0;
    private static final int MODE_HUMI = 1;

    private View viewa;

    private TextView tvCity;
    private TextView tvHero;
    private TextView tvInState;
    private TextView tvHumiLabel;
    private TextView tvHumi;
    private TextView tvLumi;

    private TextView tvOutTemp;
    private TextView tvWeather;
    private TextView tvOutHumi;
    private TextView tvFeels;
    private TextView tvUpdated;
    private TextView tvOutTip;
    private TextView tvWindDir;
    private TextView tvWindScale;
    private TextView tvPressure;
    private TextView tvCoord;
    private ImageView ivWeather;

    private TextView tvInSuggestion;
    private TextView tvScore;
    private ProgressBar pbComfort;

    private TextView btnModeTemp;
    private TextView btnModeHumi;

    private LinearLayout forecastRow;
    private TextView[] dayLabels = new TextView[3];
    private ImageView[] dayIcons = new ImageView[3];
    private TextView[] dayRanges = new TextView[3];

    private TextView sja;
    private TextView rqa;
    private TextView yfa;

    private WeatherRepository weatherRepository;
    private Handler handler;

    private final Runnable refreshRunnable = new Runnable() {
        @Override
        public void run() {
            requestWeather(false);
            if (handler != null) {
                handler.postDelayed(this, WEATHER_REFRESH_INTERVAL);
            }
        }
    };

    private String tempValue = "--";
    private String humiValue = "--";
    private String lumiValue = "--";
    private int displayMode = MODE_TEMP;
    private boolean weatherLoading = false;
    private long lastWeatherAt = 0L;

    public TabAFm() {
        // Required empty public constructor
    }

    @Override
    public void onCreate(@Nullable Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        handler = new Handler(Looper.getMainLooper());
        weatherRepository = new WeatherRepository(
                getString(R.string.weather_city),
                getString(R.string.weather_city_label));
    }

    @Override
    public View onCreateView(@NonNull LayoutInflater inflater, ViewGroup container,
                             Bundle savedInstanceState) {
        viewa = inflater.inflate(R.layout.tab_a, container, false);

        tvCity = viewa.findViewById(R.id.tvCity);
        tvHero = viewa.findViewById(R.id.tempa1);
        tvInState = viewa.findViewById(R.id.tvInState);
        tvHumiLabel = viewa.findViewById(R.id.tvHumiLabel);
        tvHumi = viewa.findViewById(R.id.tvHumi);
        tvLumi = viewa.findViewById(R.id.tvLumi);

        tvOutTemp = viewa.findViewById(R.id.tvOutTemp);
        tvWeather = viewa.findViewById(R.id.tvWeather);
        tvOutHumi = viewa.findViewById(R.id.tvOutHumi);
        tvFeels = viewa.findViewById(R.id.tvFeels);
        tvUpdated = viewa.findViewById(R.id.tvUpdated);
        tvOutTip = viewa.findViewById(R.id.tvOutTip);
        tvWindDir = viewa.findViewById(R.id.tvWindDir);
        tvWindScale = viewa.findViewById(R.id.tvWindScale);
        tvPressure = viewa.findViewById(R.id.tvPressure);
        tvCoord = viewa.findViewById(R.id.tvCoord);
        ivWeather = viewa.findViewById(R.id.ivWeather);
        tvInSuggestion = viewa.findViewById(R.id.tvInSuggestion);
        tvScore = viewa.findViewById(R.id.tvScore);
        pbComfort = viewa.findViewById(R.id.pbComfort);

        btnModeTemp = viewa.findViewById(R.id.btnModeTemp);
        btnModeHumi = viewa.findViewById(R.id.btnModeHumi);

        forecastRow = viewa.findViewById(R.id.forecastRow);
        int[] labelIds = {R.id.tvDay1, R.id.tvDay2, R.id.tvDay3};
        int[] iconIds = {R.id.ivDay1, R.id.ivDay2, R.id.ivDay3};
        int[] rangeIds = {R.id.tvRange1, R.id.tvRange2, R.id.tvRange3};
        for (int i = 0; i < 3; i++) {
            dayLabels[i] = viewa.findViewById(labelIds[i]);
            dayIcons[i] = viewa.findViewById(iconIds[i]);
            dayRanges[i] = viewa.findViewById(rangeIds[i]);
        }

        sja = viewa.findViewById(R.id.sja);
        rqa = viewa.findViewById(R.id.rqa);
        yfa = viewa.findViewById(R.id.yfa);

        tvCity.setText(getString(R.string.weather_city_label));

        btnModeTemp.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                setDisplayMode(MODE_TEMP);
            }
        });
        btnModeHumi.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                setDisplayMode(MODE_HUMI);
            }
        });
        viewa.findViewById(R.id.btnRefresh).setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                requestWeather(true);
            }
        });

        renderInCar();
        setDisplayMode(displayMode);
        updateClock();

        return viewa;
    }

    @Override
    public void onResume() {
        super.onResume();
        updateClock();
        if (System.currentTimeMillis() - lastWeatherAt > WEATHER_STALE_INTERVAL) {
            requestWeather(true);
        }
        if (handler != null) {
            handler.removeCallbacks(refreshRunnable);
            handler.postDelayed(refreshRunnable, WEATHER_REFRESH_INTERVAL);
        }
    }

    @Override
    public void onPause() {
        super.onPause();
        if (handler != null) {
            handler.removeCallbacks(refreshRunnable);
        }
    }

    @Override
    public void onDestroyView() {
        super.onDestroyView();
        if (handler != null) {
            handler.removeCallbacksAndMessages(null);
        }
        viewa = null;
    }

    // ======================= 对外接口 =======================

    /**
     * 车内温湿度、光照数据（MainActivity 每秒回调一次）。
     */
    public void SetTheTempandHumi(String temp, String humi, String lumi, String deviceid) {
        tempValue = cleanValue(temp);
        humiValue = cleanValue(humi);
        lumiValue = cleanValue(lumi);
        if (viewa == null) {
            return;
        }
        renderInCar();
        updateClock();
    }

    /**
     * 动态修改地点：改城市名后会自动重新解析坐标并刷新天气。
     * 例如外层想切到“大连”，调用 setCity("大连") 即可。
     */
    public void setCity(String city) {
        if (weatherRepository == null || city == null || city.trim().isEmpty()) {
            return;
        }
        String value = city.trim();
        weatherRepository.setCity(value);
        if (tvCity != null) {
            tvCity.setText(value);
        }
        requestWeather(true);
    }

    /**
     * 直接指定地点与坐标，不依赖地理编码接口，离线也能切换城市。
     * 例如：setCity("辽宁省大连市", 38.9140, 121.6147)
     */
    public void setCity(String city, double latitude, double longitude) {
        if (weatherRepository == null || city == null || city.trim().isEmpty()) {
            return;
        }
        String value = city.trim();
        weatherRepository.setCity(value, latitude, longitude);
        if (tvCity != null) {
            tvCity.setText(value);
        }
        requestWeather(true);
    }

    // ======================= 车内数据展示 =======================

    private void setDisplayMode(int mode) {
        displayMode = mode;
        if (viewa == null) {
            return;
        }
        renderInCar();
    }

    /**
     * 两种展示模式：
     * 温度模式 -> 大数字显示温度，下面的数据块显示湿度；
     * 湿度模式 -> 大数字显示湿度，下面的数据块显示温度。
     */
    private void renderInCar() {
        if (viewa == null) {
            return;
        }
        String hero;
        String tileLabel;
        String tileValue;
        if (displayMode == MODE_TEMP) {
            hero = withUnit(tempValue, "℃");
            tileLabel = "湿度";
            tileValue = withUnit(humiValue, "%");
        } else {
            hero = withUnit(humiValue, "%");
            tileLabel = "温度";
            tileValue = withUnit(tempValue, "℃");
        }

        tvHero.setText(hero);
        tvHumiLabel.setText(tileLabel);
        tvHumi.setText(tileValue);
        tvLumi.setText(withUnit(lumiValue, "%"));

        updateModeChips();
        updateComfort();
    }

    private void updateModeChips() {
        boolean tempMode = displayMode == MODE_TEMP;
        int teal = ContextCompat.getColor(requireContext(), R.color.env_accent_teal);
        int dark = 0xFF06222A;
        int idle = ContextCompat.getColor(requireContext(), R.color.env_text_secondary);

        btnModeTemp.setBackgroundTintList(ColorStateList.valueOf(tempMode ? teal : Color.TRANSPARENT));
        btnModeHumi.setBackgroundTintList(ColorStateList.valueOf(tempMode ? Color.TRANSPARENT : teal));
        btnModeTemp.setTextColor(tempMode ? dark : idle);
        btnModeHumi.setTextColor(tempMode ? idle : dark);
    }

    private void updateComfort() {
        double t = parse(tempValue);
        double h = parse(humiValue);
        String state;
        if (Double.isNaN(t) && Double.isNaN(h)) {
            state = "--";
        } else if (!Double.isNaN(t) && t < 16) {
            state = "偏冷";
        } else if (!Double.isNaN(t) && t > 28) {
            state = "偏热";
        } else if (!Double.isNaN(h) && h > 70) {
            state = "潮湿";
        } else if (!Double.isNaN(h) && h < 30) {
            state = "干燥";
        } else {
            state = "舒适";
        }
        tvInState.setText(state);
        tvInState.setTextColor(ContextCompat.getColor(requireContext(),
                "舒适".equals(state) ? R.color.env_accent_teal : R.color.env_accent_amber));

        String suggestion;
        if ("--".equals(state)) {
            suggestion = "等待车内传感器数据…";
        } else if ("偏冷".equals(state)) {
            suggestion = "车内偏冷，建议调高空调温度";
        } else if ("偏热".equals(state)) {
            suggestion = "车内偏热，建议开启制冷";
        } else if ("潮湿".equals(state)) {
            suggestion = "湿度偏高，建议开启除湿或通风";
        } else if ("干燥".equals(state)) {
            suggestion = "空气偏干，建议适当加湿";
        } else {
            suggestion = "座舱温湿度适宜，保持通风即可";
        }
        if (tvInSuggestion != null) {
            tvInSuggestion.setText(suggestion);
        }

        int score = comfortScore(t, h);
        if (tvScore != null && pbComfort != null) {
            if (score < 0) {
                tvScore.setText("--");
                pbComfort.setProgress(0);
            } else {
                tvScore.setText(String.format(Locale.CHINA, "%d 分", score));
                tvScore.setTextColor(ContextCompat.getColor(requireContext(),
                        score >= 80 ? R.color.env_accent_teal : R.color.env_accent_amber));
                pbComfort.setProgress(score);
            }
        }
    }

    /** 温度 24℃、湿度 50% 视为最舒适，偏离越多分数越低 */
    private static int comfortScore(double temperature, double humidity) {
        if (Double.isNaN(temperature) && Double.isNaN(humidity)) {
            return -1;
        }
        double penalty = 0;
        if (!Double.isNaN(temperature)) {
            penalty += Math.abs(temperature - 24) * 6;
        }
        if (!Double.isNaN(humidity)) {
            penalty += Math.abs(humidity - 50) * 0.8;
        }
        int score = (int) Math.round(100 - penalty);
        return Math.max(20, Math.min(100, score));
    }

    // ======================= 室外天气 =======================

    private void requestWeather(boolean force) {
        if (weatherRepository == null || handler == null || weatherLoading) {
            return;
        }
        long now = System.currentTimeMillis();
        if (!force && now - lastWeatherAt < WEATHER_STALE_INTERVAL) {
            return;
        }
        weatherLoading = true;
        if (tvUpdated != null) {
            tvUpdated.setText("正在获取实时天气…");
        }
        weatherRepository.fetch(new WeatherRepository.Callback() {
            @Override
            public void onSuccess(final WeatherRepository.WeatherInfo info) {
                if (handler == null) {
                    return;
                }
                handler.post(new Runnable() {
                    @Override
                    public void run() {
                        weatherLoading = false;
                        lastWeatherAt = System.currentTimeMillis();
                        if (viewa == null) {
                            return;
                        }
                        bindWeather(info);
                    }
                });
            }

            @Override
            public void onError(final String message) {
                if (handler == null) {
                    return;
                }
                handler.post(new Runnable() {
                    @Override
                    public void run() {
                        weatherLoading = false;
                        if (viewa == null) {
                            return;
                        }
                        showWeatherError(message);
                    }
                });
            }
        });
    }

    private void bindWeather(WeatherRepository.WeatherInfo info) {
        tvCity.setText(info.cityLabel);
        tvOutTemp.setText(formatTemperature(info.temperature));
        tvOutHumi.setText(String.format(Locale.CHINA, "%d%%", info.humidity));
        tvFeels.setText(formatTemperature(info.apparentTemperature));
        String weatherText = (info.weatherText == null || info.weatherText.trim().isEmpty())
                ? WeatherRepository.describe(info.weatherCode) : info.weatherText;
        tvWeather.setText(weatherText);

        ivWeather.setImageResource(WeatherRepository.iconRes(info.weatherCode, info.day));
        ivWeather.setColorFilter(weatherTint(info.weatherCode, info.day));

        String update = TextUtils.isEmpty(info.updatedAt) ? "刚刚更新" : info.updatedAt + " 更新";
        tvUpdated.setText(String.format(Locale.CHINA, "%s · 风速 %d km/h", update, Math.round(info.windSpeed)));
        tvWindDir.setText(TextUtils.isEmpty(info.windDirection) ? "--" : info.windDirection);
        tvWindScale.setText(TextUtils.isEmpty(info.windScale) ? "--" : info.windScale);
        tvPressure.setText(info.pressure > 0 ? info.pressure + " hPa" : "--");
        tvCoord.setText(formatCoord(info.latitude, info.longitude));
        tvOutTip.setText(buildOutdoorTip(info.temperature, info.weatherCode));
        bindForecast(info.daily);
    }

    /** 未来三天预报：今天 / 明天 / 后天 */
    private void bindForecast(java.util.List<WeatherRepository.Daily> daily) {
        if (forecastRow == null) {
            return;
        }
        if (daily == null || daily.isEmpty()) {
            forecastRow.setVisibility(View.GONE);
            return;
        }
        forecastRow.setVisibility(View.VISIBLE);
        String[] names = {"今天", "明天", "后天"};
        for (int i = 0; i < 3; i++) {
            if (i >= daily.size()) {
                dayLabels[i].setVisibility(View.GONE);
                dayIcons[i].setVisibility(View.GONE);
                dayRanges[i].setVisibility(View.GONE);
                continue;
            }
            WeatherRepository.Daily d = daily.get(i);
            dayLabels[i].setText(names[i]);
            dayIcons[i].setImageResource(WeatherRepository.iconRes(d.code, true));
            dayIcons[i].setColorFilter(ContextCompat.getColor(requireContext(), R.color.env_accent_amber));
            dayRanges[i].setText(String.format(Locale.CHINA, "%d° / %d°",
                    Math.round(d.max), Math.round(d.min)));
        }
    }

    /** 按室外温度/天气给一句出行建议 */
    private static String buildOutdoorTip(double temperature, int code) {
        String tip;
        if (temperature <= 0) {
            tip = "室外严寒，出行注意防寒保暖";
        } else if (temperature <= 8) {
            tip = "室外较冷，出门记得添衣";
        } else if (temperature <= 18) {
            tip = "室外凉爽，适合出行";
        } else if (temperature <= 26) {
            tip = "室外温度舒适，适合出行";
        } else {
            tip = "室外炎热，注意防暑补水";
        }
        boolean rain = (code >= 51 && code <= 67) || (code >= 80 && code <= 82) || code >= 95;
        boolean snow = (code >= 71 && code <= 77) || code == 85 || code == 86;
        if (rain) {
            tip = tip + "，出门记得带伞";
        } else if (snow) {
            tip = tip + "，路面湿滑注意安全";
        }
        return tip;
    }

    private void showWeatherError(String message) {
        tvWeather.setText("离线");
        tvOutTemp.setText("--");
        tvOutHumi.setText("--");
        tvFeels.setText("--");
        if (tvWindDir != null) {
            tvWindDir.setText("--");
            tvWindScale.setText("--");
            tvPressure.setText("--");
            tvCoord.setText("--");
        }
        ivWeather.setImageResource(R.drawable.ic_weather_cloud);
        ivWeather.setColorFilter(ContextCompat.getColor(requireContext(), R.color.env_text_muted));
        String reason = TextUtils.isEmpty(message) ? "网络异常" : message;
        tvUpdated.setText("离线体验");
        if (tvOutTip != null) {
            tvOutTip.setText("未连接车辆或天气服务");
        }
        if (forecastRow != null) {
            forecastRow.setVisibility(View.GONE);
        }
    }

    private int weatherTint(int code, boolean day) {
        if (code <= 1) {
            return ContextCompat.getColor(requireContext(),
                    day ? R.color.env_accent_amber : R.color.env_text_secondary);
        }
        if (code >= 95) {
            return ContextCompat.getColor(requireContext(), R.color.env_accent_amber);
        }
        if (code == 2 || code == 3 || code == 45 || code == 48) {
            return ContextCompat.getColor(requireContext(), R.color.env_text_secondary);
        }
        return ContextCompat.getColor(requireContext(), R.color.env_accent_teal);
    }

    // ======================= 工具方法 =======================

    private void updateClock() {
        if (viewa == null) {
            return;
        }
        Calendar calendar = Calendar.getInstance();
        sja.setText(new SimpleDateFormat("HH:mm", Locale.getDefault()).format(new Date()));
        rqa.setText(new SimpleDateFormat("EEEE", Locale.getDefault()).format(calendar.getTime()));
        yfa.setText((calendar.get(Calendar.MONTH) + 1) + "月" + calendar.get(Calendar.DAY_OF_MONTH) + "日");
    }

    private static String cleanValue(String value) {
        if (value == null) {
            return "--";
        }
        String v = value.trim();
        if (v.isEmpty() || "null".equalsIgnoreCase(v) || "无".equals(v)) {
            return "--";
        }
        return v;
    }

    private static String withUnit(String value, String unit) {
        if ("--".equals(value) || value.endsWith(unit) || "℃".equals(unit) && value.endsWith("°C")) {
            return value;
        }
        return value + unit;
    }

    private static double parse(String value) {
        if (value == null || "--".equals(value)) {
            return Double.NaN;
        }
        try {
            String cleaned = value.replace("℃", "").replace("°C", "").replace("%", "").trim();
            return Double.parseDouble(cleaned);
        } catch (NumberFormatException e) {
            return Double.NaN;
        }
    }

    private static String formatTemperature(double value) {
        return String.format(Locale.CHINA, "%.1f℃", value);
    }

    /** 经度/纬度，例如 123.510°E 41.730°N */
    private static String formatCoord(double latitude, double longitude) {
        if (Double.isNaN(latitude) || Double.isNaN(longitude)) {
            return "--";
        }
        return String.format(Locale.CHINA, "%.3f°E %.3f°N", longitude, latitude);
    }
}
