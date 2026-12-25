# 车外预警回放 · 48 秒

[下载无声 MP4](https://raw.githubusercontent.com/r28569884-cloud/Smart-Mining-Truck-HMI/main/models/exterior/android/samples/replay.mp4) · [13 张图的原始识别结果](images.csv) · [96 个时间点的框和事件](replay.csv) · [安卓接入](../)

本目录的图片由 AI 生成，人物为虚构角色。视频以每张图 2 秒的方式硬切，分辨率 418×418，10 fps，无音轨、字幕或预画的检测框。仅供离线接入测试。不能用来证明真实车辆运动、识别准确率、实距、碰撞时长或安全放行。

## 最快验证

1. 先打开安卓道路页 `ROAD` 模式，在电脑上播放原视频，让固定的手机后摄像头对准画面。能直接解码原视频时，优先用原帧。保持 1 秒内至少有两次有效推理。
2. 看 6 至 12 秒。远处摩托车出现后触发 L2，换成近景后升到 L3，空路后解除。两次提示沿用同一个事件编号，持续显示期间无需逐帧播报。
3. 复位后切到 `HELMET` 单独回放 28 至 44 秒。对照下表记录真实结果。切换页面或重播前清空旧状态。不可把同一张静态图多次推理当作不同现场采样。

## 逐段对照

下表是电脑按每 500 ms 取一个视频帧的实测。Android 屏摄的时间和分数允许有差异。每段之后均有空路用于观察解除。

| 视频秒数 | 对应 PNG | 模式 | 这次回放所见 |
| --- | --- | --- | --- |
| 0–2 | [空路](09-empty.png) | ROAD | 无目标 |
| 2–6 | [自行车](02-bicycle.png) | ROAD | 2.5 秒 L3，5 秒解除 |
| 6–12 | [远处摩托车](12-motorcycle-far.png) → [近景](03-motorcycle.png) | ROAD | 6.5 秒 L2，8 秒升 L3，11 秒解除 |
| 12–16 | [车辆](04-vehicle.png) | ROAD | 12.5 秒 L3，15 秒解除。静态画面不代表前车正在接近 |
| 16–20 | [行人](01-pedestrian.png) | ROAD | 16.5 秒行人 L3，19 秒解除。路障模型还给出重叠锥桶框，合并规则只保留行人提示 |
| 20–24 | [交通锥](05-roadblock.png) | ROAD | 20.5 秒 L3，23 秒解除。不能据此判定能识别落石 |
| 24–28 | [坑洞](06-pothole.png) | ROAD | 24.5 秒 L3，27 秒解除。置信度接近阈值，屏摄时可能漏检 |
| 28–32 | [安全帽](07-helmet.png) | HELMET | 固定单人模式 29 秒确认已佩戴。默认保守模式仅有一个帽框时显示无法判断 |
| 32–40 | [工人一](10-worker.png) · [工人二](11-worker.png) | HELMET | 33、37 秒分别提示疑似未佩戴，空路恢复未知 |
| 40–44 | [裸头背影](08-head.png) | HELMET | 漏检，保持无法判断 |
| 44–48 | [野猪](13-animal.png) | ROAD | 误判为行人，44.5 秒触发，47 秒解除。动物检测未通过 |

跨场景误报请保留。道路模型在安全帽特写中也可能报行人、摩托车或路障。检查安全帽时只启用 `HELMET`，不要把两个模式混为同一项测试。

## 复跑

从仓库根目录进入 `models/exterior/android`。已有 JDK 8 或更新版本时，用 PowerShell 可直接复跑 Java 规则，无需安装 Android SDK、Python 或加载 ONNX。

```powershell
$out = New-Item -ItemType Directory -Force -Path .\build\replay
javac -encoding UTF-8 -d $out.FullName java/ExteriorAlerts.java java/ExteriorHelmet.java java/ExteriorTtc.java tests/HelmetTest.java tests/ReplayTest.java
java -cp $out.FullName com.chongqing.carinfo.dms.HelmetTest
java -cp $out.FullName com.chongqing.carinfo.dms.ReplayTest samples/replay.csv
```

本次安全帽边界测试通过 83 个断言，Java 使用电脑端输出框，与 Python 规则逐行对照，96 次采样的道路事件和固定单人安全帽状态一致，共 27 次道路事件变化，末帧全部解除。这验证了规则一致性，误报也计入变化次数。

如需重新运行三个模型，使用完整仓库、Python 3.10+、NumPy、Pillow 和 OpenCV（本次 4.13.0）。在同一目录执行下列命令，结果写入独立目录。

```powershell
python tests/replay.py --out build/recomputed
java -cp $out.FullName com.chongqing.carinfo.dms.ReplayTest build/recomputed/replay.csv
```

`images.csv` 是原 PNG 的逐模型输出。`replay.csv` 来自视频解码帧，每行同时运行三路，便于离线对照。框字段用 `标签:置信度:x1:y1:x2:y2`，事件用 `事件编号:状态:级别`，多条用竖线分隔。固定单人列只用于对应场景。接口样例、屏摄结果和现场实测请分开记录。
