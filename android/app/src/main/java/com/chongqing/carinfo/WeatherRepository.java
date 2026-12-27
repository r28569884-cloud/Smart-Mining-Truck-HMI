package com.chongqing.carinfo;

import android.util.Log;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.IOException;
import java.util.Locale;
import java.util.concurrent.TimeUnit;

import okhttp3.HttpUrl;
import okhttp3.OkHttpClient;
import okhttp3.Request;
import okhttp3.Response;

/**
 * 室外天气数据源。
 *
 * 主接口：接口盒子（apihz）中国气象局天气接口
 *   https://cn.apihz.cn/api/tianqi/tqyb.php?id=...&key=...&sheng=辽宁&place=沈阳
 * 该接口按“省 + 市”直接查询，不需要先做地理编码，国内访问比 Open-Meteo 稳定。
 *
 * 兜底：Open-Meteo（原实现保留），当 apihz 因网络/频次问题不可用时自动回退，
 * 保证室外天气卡片仍然有数据。
 *
 * 只要修改 cityName（默认取 strings.xml 里的 weather_city），
 * 就能换到任意城市，不需要改布局或图片。
 */
public class WeatherRepository {

    private static final String TAG = "WeatherRepository";

    // ===== 接口盒子配置（学校/项目专用 ID、KEY，独享频次） =====
    public static final String APIHZ_HOST = "https://cn.apihz.cn";
    public static final String APIHZ_PATH = "/api/tianqi/tqyb.php";
    public static String APIHZ_ID = "";
    public static String APIHZ_KEY = "";

    // ===== Open-Meteo 兜底接口 =====
    private static final String GEO_HOST = "https://geocoding-api.open-meteo.com";
    private static final String GEO_PATH = "/v1/search";
    private static final String WEATHER_HOST = "https://api.open-meteo.com";
    private static final String WEATHER_PATH = "/v1/forecast";

    /** 兜底坐标：辽宁沈阳 */
    private static final double DEFAULT_LATITUDE = 41.7922;
    private static final double DEFAULT_LONGITUDE = 123.4328;

    /** 未来一天的预报（仅 Open-Meteo 兜底时可用） */
    public static class Daily {
        public String date;
        public double max;
        public double min;
        public int code;
    }

    /** 一次天气查询的结果 */
    public static class WeatherInfo {
        public String cityLabel;
        public String weatherText;
        public double temperature;
        public double apparentTemperature;
        public int humidity;
        public double windSpeed;
        public String windDirection;
        public String windScale;
        public int pressure;
        public double latitude = Double.NaN;
        public double longitude = Double.NaN;
        public int weatherCode;
        public boolean day;
        public String updatedAt;
        public java.util.List<Daily> daily = new java.util.ArrayList<>();
    }

    /** 查询回调，注意回调运行在子线程 */
    public interface Callback {
        void onSuccess(WeatherInfo info);

        void onError(String message);
    }

    private static class ApiException extends Exception {
        final int code;

        ApiException(int code, String message) {
            super(message);
            this.code = code;
        }
    }

    private final OkHttpClient client;
    private final OkHttpClient quickClient;
    private String cityName;
    private final String fallbackLabel;
    private String province;
    private String place;
    private double latitude = Double.NaN;
    private double longitude = Double.NaN;
    private String resolvedLabel;
    /** 当前网络下地理编码接口不可用时置为 true，后续不再重复尝试 */
    private boolean geocodeUnavailable = false;

    public WeatherRepository(String cityName, String fallbackLabel) {
        this.cityName = (cityName == null || cityName.trim().isEmpty()) ? "沈阳" : cityName.trim();
        this.fallbackLabel = fallbackLabel;
        this.province = provinceOf(this.cityName);
        this.place = placeOf(this.cityName);
        this.client = new OkHttpClient.Builder()
                .connectTimeout(10, TimeUnit.SECONDS)
                .readTimeout(10, TimeUnit.SECONDS)
                .build();
        this.quickClient = new OkHttpClient.Builder()
                .connectTimeout(4, TimeUnit.SECONDS)
                .readTimeout(6, TimeUnit.SECONDS)
                .build();
    }

    /** 更换城市：重新拆分为省/市，下次 fetch 直接查新城市 */
    public void setCity(String city) {
        if (city == null || city.trim().isEmpty()) {
            return;
        }
        this.cityName = city.trim();
        this.province = provinceOf(this.cityName);
        this.place = placeOf(this.cityName);
        this.latitude = Double.NaN;
        this.longitude = Double.NaN;
        this.resolvedLabel = null;
        this.geocodeUnavailable = false;
    }

    /**
     * 直接指定地点和坐标（保留旧接口，兼容外部调用）。
     * 例如切到大连：setCity("辽宁省大连市", 38.9140, 121.6147)
     */
    public void setCity(String label, double lat, double lon) {
        this.cityName = label;
        this.province = provinceOf(label);
        this.place = placeOf(label);
        this.resolvedLabel = label;
        this.latitude = lat;
        this.longitude = lon;
    }

    /** 直接指定坐标（以后接入 GPS 时可用），label 为空则回退到城市名 */
    public void setCoordinates(double lat, double lon, String label) {
        this.latitude = lat;
        this.longitude = lon;
        this.resolvedLabel = label;
    }

    public String getCityName() {
        return cityName;
    }

    public void fetch(Callback callback) {
        callback.onError("离线体验版不访问天气服务");
    }

    // ======================= 主接口：接口盒子 =======================

    private WeatherInfo requestApiHz() throws Exception {
        HttpUrl url = HttpUrl.parse(APIHZ_HOST + APIHZ_PATH).newBuilder()
                .addQueryParameter("id", APIHZ_ID)
                .addQueryParameter("key", APIHZ_KEY)
                .addQueryParameter("sheng", province)
                .addQueryParameter("place", place)
                .build();
        JSONObject json = getJson(url, client);

        int code = json.optInt("code", 0);
        if (code != 200) {
            String msg = json.optString("msg", "天气接口返回错误");
            throw new ApiException(code, msg);
        }

        WeatherInfo info = new WeatherInfo();
        JSONObject now = json.optJSONObject("nowinfo");
        if (now == null) {
            now = json;
        }
        info.temperature = now.optDouble("temperature", Double.NaN);
        if (Double.isNaN(info.temperature)) {
            throw new IOException("天气数据缺少温度字段");
        }
        info.humidity = now.optInt("humidity", 0);
        info.apparentTemperature = now.optDouble("feelst", info.temperature);
        info.windDirection = now.optString("windDirection", "").trim();
        info.windScale = now.optString("windScale", "").trim();
        info.pressure = now.optInt("pressure", 0);
        info.latitude = json.optDouble("lat", Double.NaN);
        info.longitude = json.optDouble("lon", Double.NaN);
        double wind = now.optDouble("windSpeed", 0);
        // 接口返回 m/s，界面按 km/h 展示
        info.windSpeed = wind * 3.6;

        String weather1 = json.optString("weather1", "").trim();
        String weather2 = json.optString("weather2", "").trim();
        if (!weather2.isEmpty() && !weather2.equals(weather1)) {
            info.weatherText = weather1 + "转" + weather2;
        } else {
            info.weatherText = weather1;
        }
        info.weatherCode = codeOf(info.weatherText);
        info.day = isDaytime();
        info.updatedAt = formatUptime(now.optString("uptime", ""));
        info.cityLabel = buildLabel(json.optString("sheng", province), json.optString("shi", place));

        // 接口自带今日最高/最低温：wd1 最高、wd2 最低
        double max = optDouble(json.optString("wd1", ""));
        double min = optDouble(json.optString("wd2", ""));
        if (!Double.isNaN(max) && !Double.isNaN(min)) {
            Daily today = new Daily();
            today.date = "today";
            today.max = max;
            today.min = min;
            today.code = codeOf(weather1);
            info.daily.add(today);
        }

        // 接口只给当天；若连当天都没有，再用 Open-Meteo 尝试补 3 天预报
        if (info.daily.isEmpty()) {
            attachDailyForecast(info);
        }
        return info;
    }

    private static double optDouble(String text) {
        if (text == null || text.trim().isEmpty()) {
            return Double.NaN;
        }
        try {
            return Double.parseDouble(text.trim());
        } catch (NumberFormatException e) {
            return Double.NaN;
        }
    }

    /** "2026/11/08 20:10" -> "20:10" */
    private static String formatUptime(String uptime) {
        if (uptime == null) {
            return "";
        }
        int space = uptime.lastIndexOf(' ');
        String time = space >= 0 ? uptime.substring(space + 1) : uptime;
        return time.length() >= 5 ? time.substring(0, 5) : time;
    }

    /** 用 Open-Meteo 补 3 天预报，失败不影响当前天气 */
    private void attachDailyForecast(WeatherInfo info) {
        try {
            HttpUrl url = HttpUrl.parse(WEATHER_HOST + WEATHER_PATH).newBuilder()
                    .addQueryParameter("latitude", String.format(Locale.US, "%.4f", DEFAULT_LATITUDE))
                    .addQueryParameter("longitude", String.format(Locale.US, "%.4f", DEFAULT_LONGITUDE))
                    .addQueryParameter("daily", "temperature_2m_max,temperature_2m_min,weather_code")
                    .addQueryParameter("forecast_days", "3")
                    .addQueryParameter("timezone", "Asia/Shanghai")
                    .build();
            JSONObject json = getJson(url, quickClient);
            parseDaily(json, info);
        } catch (Exception e) {
            Log.d(TAG, "daily forecast unavailable: " + e.getMessage());
        }
    }

    // ======================= 兜底：Open-Meteo =======================

    private WeatherInfo requestOpenMeteo() throws Exception {
        if (Double.isNaN(latitude) || Double.isNaN(longitude)) {
            resolveLocationWithFallback();
        }
        WeatherInfo info = null;
        Exception lastError = null;
        for (int attempt = 0; attempt < 2 && info == null; attempt++) {
            try {
                info = requestOpenMeteoWeather();
            } catch (Exception e) {
                lastError = e;
                if (attempt == 0) {
                    sleepQuietly(600);
                }
            }
        }
        if (info == null) {
            throw lastError != null ? lastError : new IOException("天气数据为空");
        }
        if (info.cityLabel == null || info.cityLabel.isEmpty()) {
            info.cityLabel = resolvedLabel != null ? resolvedLabel : cityName;
        }
        return info;
    }

    /**
     * 先尝试用城市名解析坐标；当前网络下该接口不可用时，
     * 自动回退到配置的默认坐标（辽宁沈阳），保证室外天气仍然可用。
     */
    private void resolveLocationWithFallback() {
        if (!geocodeUnavailable) {
            try {
                resolveCity();
                return;
            } catch (Exception e) {
                geocodeUnavailable = true;
                Log.w(TAG, "geocode unavailable, fallback to default coordinates: " + e.getMessage());
            }
        }
        latitude = DEFAULT_LATITUDE;
        longitude = DEFAULT_LONGITUDE;
        resolvedLabel = fallbackLabel;
    }

    private void resolveCity() throws Exception {
        HttpUrl url = HttpUrl.parse(GEO_HOST + GEO_PATH).newBuilder()
                .addQueryParameter("name", cityName)
                .addQueryParameter("count", "1")
                .addQueryParameter("language", "zh")
                .addQueryParameter("format", "json")
                .build();
        JSONObject json = getJson(url, client);
        JSONArray results = json.optJSONArray("results");
        if (results == null || results.length() == 0) {
            throw new IOException("未找到城市：" + cityName);
        }
        JSONObject first = results.getJSONObject(0);
        latitude = first.optDouble("latitude", DEFAULT_LATITUDE);
        longitude = first.optDouble("longitude", DEFAULT_LONGITUDE);
        resolvedLabel = buildCityLabel(first);
    }

    private WeatherInfo requestOpenMeteoWeather() throws Exception {
        HttpUrl url = HttpUrl.parse(WEATHER_HOST + WEATHER_PATH).newBuilder()
                .addQueryParameter("latitude", String.format(Locale.US, "%.4f", latitude))
                .addQueryParameter("longitude", String.format(Locale.US, "%.4f", longitude))
                .addQueryParameter("current",
                        "temperature_2m,relative_humidity_2m,apparent_temperature,is_day,weather_code,wind_speed_10m,wind_direction_10m")
                .addQueryParameter("daily", "temperature_2m_max,temperature_2m_min,weather_code")
                .addQueryParameter("forecast_days", "3")
                .addQueryParameter("timezone", "Asia/Shanghai")
                .build();
        JSONObject json = getJson(url, client);
        JSONObject current = json.getJSONObject("current");

        WeatherInfo info = new WeatherInfo();
        info.temperature = current.getDouble("temperature_2m");
        info.humidity = current.getInt("relative_humidity_2m");
        info.apparentTemperature = current.getDouble("apparent_temperature");
        info.weatherCode = current.getInt("weather_code");
        info.weatherText = describe(info.weatherCode);
        info.day = current.optInt("is_day", 1) == 1;
        info.windSpeed = current.optDouble("wind_speed_10m", 0);
        info.windDirection = windDirectionText(current.optDouble("wind_direction_10m", Double.NaN));
        info.windScale = "";
        info.pressure = 0;
        info.latitude = latitude;
        info.longitude = longitude;
        String time = current.optString("time", "");
        info.updatedAt = time.length() >= 16 ? time.substring(11, 16) : time;
        info.cityLabel = resolvedLabel;
        parseDaily(json, info);
        return info;
    }

    private static void parseDaily(JSONObject json, WeatherInfo info) {
        JSONObject daily = json.optJSONObject("daily");
        if (daily == null) {
            return;
        }
        JSONArray times = daily.optJSONArray("time");
        JSONArray maxs = daily.optJSONArray("temperature_2m_max");
        JSONArray mins = daily.optJSONArray("temperature_2m_min");
        JSONArray codes = daily.optJSONArray("weather_code");
        if (times == null || maxs == null || mins == null) {
            return;
        }
        int count = Math.min(times.length(), Math.min(maxs.length(), mins.length()));
        for (int i = 0; i < count; i++) {
            Daily d = new Daily();
            d.date = times.optString(i, "");
            d.max = maxs.optDouble(i, 0);
            d.min = mins.optDouble(i, 0);
            d.code = codes != null ? codes.optInt(i, 0) : 0;
            info.daily.add(d);
        }
    }

    // ======================= 通用工具 =======================

    private static JSONObject getJson(HttpUrl url, OkHttpClient http) throws Exception {
        Request request = new Request.Builder().url(url).get().build();
        Response response = http.newCall(request).execute();
        try {
            if (!response.isSuccessful() || response.body() == null) {
                throw new IOException("HTTP " + response.code());
            }
            return new JSONObject(response.body().string());
        } finally {
            response.close();
        }
    }

    private static void sleepQuietly(long millis) {
        try {
            Thread.sleep(millis);
        } catch (InterruptedException ignored) {
            Thread.currentThread().interrupt();
        }
    }

    private static boolean isDaytime() {
        int hour = java.util.Calendar.getInstance().get(java.util.Calendar.HOUR_OF_DAY);
        return hour >= 6 && hour < 18;
    }

    /** 风向角度 -> 中文风向（Open-Meteo 兜底时使用） */
    private static String windDirectionText(double degree) {
        if (Double.isNaN(degree)) {
            return "";
        }
        String[] names = {"北风", "东北风", "东风", "东南风", "南风", "西南风", "西风", "西北风"};
        int index = (int) Math.round(((degree % 360) + 360) % 360 / 45.0) % 8;
        return names[index];
    }

    /** 中文天气 -> 通用天气代码（用于图标与兜底文案） */
    private static int codeOf(String text) {
        if (text == null) {
            return 3;
        }
        String t = text.trim();
        if (t.isEmpty()) {
            return 3;
        }
        if (t.contains("雷")) {
            return 95;
        }
        if (t.contains("雪")) {
            if (t.contains("大")) {
                return 75;
            }
            if (t.contains("中")) {
                return 73;
            }
            return 71;
        }
        if (t.contains("雨")) {
            if (t.contains("大") || t.contains("暴")) {
                return 65;
            }
            if (t.contains("中")) {
                return 63;
            }
            return 61;
        }
        if (t.contains("雾") || t.contains("霾")) {
            return 45;
        }
        if (t.contains("阴")) {
            return 3;
        }
        if (t.contains("多云") || t.contains("云")) {
            return 2;
        }
        if (t.contains("晴")) {
            return 0;
        }
        return 3;
    }

    /** 把地理编码结果的 “辽宁 + 沈阳” 拼成 “辽宁省沈阳市” */
    private static String buildCityLabel(JSONObject result) {
        String admin1 = result.optString("admin1", "").trim();
        String admin2 = result.optString("admin2", "").trim();
        String name = result.optString("name", "").trim();

        String province = admin1;
        if (!province.isEmpty()
                && !province.endsWith("省")
                && !province.endsWith("市")
                && !province.endsWith("自治区")
                && !province.endsWith("特别行政区")) {
            province = province + "省";
        }

        String city = admin2;
        if (city.isEmpty()) {
            city = name;
            if (!city.isEmpty() && !city.endsWith("市") && !city.endsWith("州") && !city.endsWith("地区")) {
                city = city + "市";
            }
        }

        if (province.isEmpty()) {
            return city;
        }
        if (city.isEmpty() || province.contains(city)) {
            return province;
        }
        return province + city;
    }

    /** 把 “辽宁 + 沈阳” 拼成 “辽宁省沈阳市” 这样的完整地名 */
    private static String buildLabel(String province, String place) {
        String p = province == null ? "" : province.trim();
        String c = place == null ? "" : place.trim();
        if (p.isEmpty()) {
            return c;
        }
        if (!p.endsWith("省") && !p.endsWith("市") && !p.endsWith("自治区") && !p.endsWith("特别行政区")) {
            p = p + "省";
        }
        if (c.isEmpty() || p.contains(c)) {
            return p;
        }
        if (!c.endsWith("市") && !c.endsWith("州") && !c.endsWith("地区")) {
            c = c + "市";
        }
        return p + c;
    }

    /** 城市 -> 省（接口盒子要求传省份，传城市名时自动映射） */
    private static String provinceOf(String city) {
        String c = normalizeCity(city);
        if (c.isEmpty()) {
            return "辽宁";
        }
        if (c.contains("辽宁") || c.equals("沈阳") || c.equals("大连") || c.equals("鞍山")
                || c.equals("抚顺") || c.equals("本溪") || c.equals("丹东") || c.equals("锦州")
                || c.equals("营口") || c.equals("阜新") || c.equals("辽阳") || c.equals("盘锦")
                || c.equals("铁岭") || c.equals("朝阳") || c.equals("葫芦岛")) {
            return "辽宁";
        }
        String[][] table = {
                {"北京", "北京"}, {"上海", "上海"}, {"天津", "天津"}, {"重庆", "重庆"},
                {"广州", "广东"}, {"深圳", "广东"}, {"珠海", "广东"}, {"佛山", "广东"}, {"东莞", "广东"},
                {"成都", "四川"}, {"绵阳", "四川"}, {"杭州", "浙江"}, {"宁波", "浙江"},
                {"南京", "江苏"}, {"苏州", "江苏"}, {"武汉", "湖北"}, {"西安", "陕西"},
                {"哈尔滨", "黑龙江"}, {"长春", "吉林"}, {"济南", "山东"}, {"青岛", "山东"},
                {"郑州", "河南"}, {"长沙", "湖南"}, {"福州", "福建"}, {"厦门", "福建"},
                {"合肥", "安徽"}, {"南昌", "江西"}, {"太原", "山西"}, {"石家庄", "河北"},
                {"昆明", "云南"}, {"贵阳", "贵州"}, {"南宁", "广西"}, {"海口", "海南"},
                {"兰州", "甘肃"}, {"西宁", "青海"}, {"银川", "宁夏"}, {"乌鲁木齐", "新疆"},
                {"拉萨", "西藏"}, {"呼和浩特", "内蒙古"}
        };
        for (String[] row : table) {
            if (c.contains(row[0])) {
                return row[1];
            }
        }
        return "辽宁";
    }

    /** 城市 -> 具体地点（去掉“省/市”后缀，接口盒子要求不带后缀） */
    private static String placeOf(String city) {
        String c = normalizeCity(city);
        if (c.isEmpty()) {
            return "沈阳";
        }
        if (c.equals("辽宁") || c.equals("辽宁省")) {
            return "沈阳";
        }
        return c;
    }

    private static String normalizeCity(String city) {
        if (city == null) {
            return "";
        }
        String c = city.trim();
        c = c.replace("中国", "");
        c = c.replace("省", "").replace("市", "");
        return c.trim();
    }

    /** WMO 天气代码 -> 中文描述（Open-Meteo 兜底时使用） */
    public static String describe(int code) {
        switch (code) {
            case 0:
                return "晴";
            case 1:
                return "大部晴朗";
            case 2:
                return "多云";
            case 3:
                return "阴";
            case 45:
            case 48:
                return "雾";
            case 51:
            case 53:
            case 55:
                return "毛毛雨";
            case 56:
            case 57:
                return "冻毛毛雨";
            case 61:
                return "小雨";
            case 63:
                return "中雨";
            case 65:
                return "大雨";
            case 66:
            case 67:
                return "冻雨";
            case 71:
                return "小雪";
            case 73:
                return "中雪";
            case 75:
                return "大雪";
            case 77:
                return "米雪";
            case 80:
            case 81:
                return "阵雨";
            case 82:
                return "强阵雨";
            case 85:
            case 86:
                return "阵雪";
            case 95:
                return "雷阵雨";
            case 96:
            case 99:
                return "雷暴伴冰雹";
            default:
                return "未知天气";
        }
    }

    /** 天气代码 -> 图标资源 */
    public static int iconRes(int code, boolean day) {
        if (code <= 1) {
            return day ? R.drawable.ic_weather_sun : R.drawable.ic_weather_moon;
        }
        if (code == 2 || code == 3) {
            return R.drawable.ic_weather_cloud;
        }
        if (code == 45 || code == 48) {
            return R.drawable.ic_weather_fog;
        }
        if ((code >= 51 && code <= 67) || (code >= 80 && code <= 82)) {
            return R.drawable.ic_weather_rain;
        }
        if ((code >= 71 && code <= 77) || code == 85 || code == 86) {
            return R.drawable.ic_weather_snow;
        }
        if (code >= 95) {
            return R.drawable.ic_weather_thunder;
        }
        return R.drawable.ic_weather_cloud;
    }
}
