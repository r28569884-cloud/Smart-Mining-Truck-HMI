# 成员 3 · 车外模型

**安卓端从这里开始**　[下载三个 v3.0 ONNX、查看类别和阈值、核对预警规则](android/)。接入时请保留旧版模型用于对照。

本目录放置车外目标检测与安全帽检测 ONNX。共 5 个文件：
- **课程交接包已有模型（2 个）**：`adas9.onnx`、`helmet3.onnx`，与 `CarInfo-Offline-1.1.apk` 的 `assets/` 同名文件哈希一致，**不是成员 3 训练的**；
- **成员 3 用四包真实数据自训模型（3 个，v3.0，2026-12-25）**：`helmet11.onnx`、`road_user11.onnx`、`road_hazard11.onnx`，训练/评估记录在 [../../training/exterior/](../../training/exterior/)。原生 `best.pt` 按仓库要求保留在本机，未上传。

## 1. 模型文件与校验值

| 文件 | 大小 (B) | SHA-256 | 来源 | 用途 |
| --- | ---: | --- | --- | --- |
| `adas9.onnx` | 12,145,604 | `f52bfd6fa7af8f0f69180e3cf4aef0959a5c206f7f59a7aacf905b577b914121` | 课程包原模型 | 道路目标 9 类（行人/坑洞/车辆/动物等） |
| `helmet3.onnx` | 12,140,805 | `cccaffaa883a6d534a6fcdcee1a17e4281e91359555f0d07923487aec107c94d` | 课程包原模型 | 安全帽 3 类（helmet/head/person） |
| **`helmet11.onnx`** | 10,539,072 | `22f117769baef952605dce7c02321d4a2ab04f359ff50a41cfaa931a4eb0e954` | **v3.0 真实数据自训**（YOLO11n） | 安全帽 3 类（与 helmet3 顺序一致） |
| **`road_user11.onnx`** | 10,541,057 | `de7601325d281abe6930ee3cc4323e9708a7690b7e5ddbaba722f69b95f3d2a4` | **v3.0 真实数据自训**（YOLO11n） | 道路目标 5 类（含 bicycle/motorcycle 两轮车） |
| **`road_hazard11.onnx`** | 10,538,098 | `180e78b4079bd130c45f87be78b34472f69540a566e6b156b5688ce3128f5a45` | **v3.0 真实数据自训**（YOLO11n） | 路障/坑洞 2 类（**roadblock 样本全部是交通锥，不是落石**） |

> `adas9.onnx` / `helmet3.onnx` 与 APK `CarInfo-Offline-1.1.apk`（`com.chongqing.carinfo.offline` v1.1，versionCode 2，minSdk 30，仅 arm64-v8a）的 `assets/` 文件哈希一致；APK 本体 201 MB 超过仓库单文件限制且未获再发布授权，**未上传仓库**。

## 2. 类别编号与顺序

### adas9.onnx（nc=9，输出 4+9=13 通道）
| classId | 标签 | 中文 | 风险基数 ADAS_RISK |
| --- | --- | --- | --- |
| 0 | pedestrian | 行人 | 3 |
| 1 | pothole | 坑洞 | 2 |
| 2 | vehicle | 车辆 | 2 |
| 3 | animal | 动物 | 3 |
| 4 | speed_breaker | 减速带 | 1 |
| 5 | left_hand_curve | 左弯道 | 1 |
| 6 | right_hand_curve | 右弯道 | 1 |
| 7 | bridge_ahead | 桥梁 | 1 |
| 8 | name_board | 店招 | 0 |

### helmet3.onnx / helmet11.onnx（nc=3，输出 4+3=7 通道，顺序完全一致）
| classId | 标签 | 含义 |
| --- | --- | --- |
| 0 | helmet | 安全帽 |
| 1 | head | 裸头（未戴） |
| 2 | person | 人员 |

### road_user11.onnx（nc=5，输出 4+5=9 通道，v3.0 自训）
| classId | 标签 | 中文 | test 集 P / R / mAP50 |
| --- | --- | --- | --- |
| 0 | pedestrian | 行人 | 0.630 / 0.266 / 0.343 |
| 1 | bicycle | 自行车 | 0.760 / 0.656 / 0.706 |
| 2 | motorcycle | 摩托车（合并 motorcycle+scooter+motorbike） | 0.844 / 0.789 / 0.868 |
| 3 | vehicle | 车辆（car/bus/truck/van/threewheel） | 0.818 / 0.792 / 0.841 |
| 4 | animal | 动物（ADAS animal + 马路 sheep） | 1.000 / 0.000 / 0.023（测试仅 3 框且被判成行人） |

### road_hazard11.onnx（nc=2，输出 4+2=6 通道，v3.0 自训）
| classId | 标签 | 说明 | test 集 P / R / mAP50 |
| --- | --- | --- | --- |
| 0 | roadblock | **训练样本全部为 traffic_cone 交通锥**，四包无落石/岩石样本，不能当落石模型 | 0.868 / 0.790 / 0.844 |
| 1 | pothole | 坑洞（马路 classic + ADAS pothole） | 0.637 / 0.346 / 0.428 |

### helmet11.onnx 指标与说明（v3.0 自训）
- test 集 750 图 / 3755 框：总体 P 0.948 / R 0.565 / mAP50 0.615 / mAP50-95 0.386；helmet mAP50 0.917 / R 0.853，head 0.905 / R 0.841，**person 0.025 / R 0（仅 77 测试框，基本没学会；三态规则不依赖 person 也可判）**。
- 与 helmet3 类顺序/输出形状完全一致，可直接被现有 `YoloDetector` 加载；但未在 Android 真机验证。

> **端侧替换注意**：`road_user11` 有 5 类、`road_hazard11` 只有 2 类，与 `adas9` 的 9 类不同。若要替换，成员1 必须同步修改 Java 类别名数组、`ADAS_RISK` 表与输出通道（4+5=9 / 4+2=6），再重打包并复跑回归。`road_user11` 的 pedestrian 召回仅 26.6%、animal 几乎不可用，**不建议直接替换端侧主模型**；`road_hazard11` 不能识别落石。详见 `training/exterior/06_文档/给成员1_接口与模型交付.md` 第 11 节与 `06_文档/待验证项与协作清单.md` V-17。

> 类别名也写入 ONNX `metadata.names`，可用 `session.get_modelmeta().custom_metadata_map["names"]` 核对。

## 3. 输入尺寸、通道顺序与归一化（5 个模型一致）

| 项 | 值 |
| --- | --- |
| 输入名 | `images` |
| 输入形状 | `[1, 3, 320, 320]` float32，静态 batch=1 |
| 预处理缩放 | `scale = min(320/W, 320/H)`；`new_w = max(1, round(W*scale))`，`new_h` 同理 |
| 补边 | 居中补边到 320×320，填充色 RGB(114,114,114)；`padX=(320-new_w)/2`，`padY=(320-new_h)/2` |
| 颜色与通道顺序 | RGB → float ÷255 → CHW（NCHW） |
| 导出参数 | opset 12、simplify=True、dynamic=False、nms=False（stride 32） |

与 APK `YoloDetector` 反编译参数一致；PC 复刻见 `training/exterior/code/tools/onnx_common.py`。

## 4. 输出张量与后处理

- 输出名：`output0`
- 形状：`[1, 4+nc, 2100]`（adas9 `[1,13,2100]`；helmet3/helmet11 `[1,7,2100]`；road_user11 `[1,9,2100]`；road_hazard11 `[1,6,2100]`；2100 = 40²+20²+10² 三个尺度）。**模型内不含 NMS**。
- 后处理：
  1. 每个 anchor 取类别分最高者作为 `conf` 与 `classId`；
  2. 阈值：`conf < 0.30` 丢弃（`CONF_TH = 0.3`）；
  3. 框反算原图：`x1=(cx-0.5*bw-padX)/scale`，`y1=(cy-0.5*bh-padY)/scale`，`x2=(cx+0.5*bw-padX)/scale`，`y2=(cy+0.5*bh-padY)/scale`；
  4. **逐类别** NMS：按置信度降序贪心，同类别且 `IoU > 0.45` 抑制（`IOU_TH = 0.45`）。
- ONNX 与 PyTorch 一致性抽检（各 80 张 test 图，conf 0.30、IoU≥0.5）：helmet11 99.13%、road_user11 99.19%（ONNX 侧 100%）、road_hazard11 100%；记录在 `training/exterior/04_训练与试训/exports/*_export_record.json` 与 `数据清点/onnx_consistency/`。

## 5. 阈值与规则参数（APK 实值；V1.1 → V2.0 两处修复）

- 风险融合：`ADAS_RISK=[3,2,2,3,1,1,1,1,0]`；框底边 `y2 > 2/3×图高` 且 `risk ≤ 2` → risk+1（上限 3）。
- 测距：`d = H × 0.8 × 图宽 / 框高`，`H`：行人 1.65 m、动物 0.6 m（车辆 1.5 m 只用于风险与 TTC）；`d<5` L3、`d<10` L2、`d<20` L1（严格小于）；框高 `<0.04×图宽` 不参与；距离文本按 `%.0f` 取整米。**V2.0 修复**：只允许 pedestrian/animal 进入测距（旧版未过滤标签，纯车辆会误报“行人测距 L3 约 4m”）。
- 碰撞预警 TTC：车辆框高滑窗 9 帧、最少 4 帧、框高 <5 px 不参与；`u=1000/h` 对时间最小二乘，斜率 `k ≥ -1e-12` 返回 NaN；升档 `<2.4/<1.4/<0.7`，降档 `>2.9/>1.9/>1.2`；**V2.0 修复**：框高比 >1.8 或 <0.55、帧间隔 >1 s 立即复位；连续 12 帧未接近（含无车辆）清除并回 L0。
- 头盔：APK 1.1 仅计数未戴（head 未被 helmet 覆盖，IoU>0.4 抑制），**没有三态**；成员 3 在规则层实现三态（WORN / SUSPECTED_NO_HELMET / UNKNOWN）与 3 帧稳定确认，规则见 `training/exterior/README.md` 与 `training/exterior/code/carout/helmet.py`。合入 Android 需在 Java 侧重写。

## 6. 包内模型预期结果（本机实测，供端侧复现对照）

环境：Python 3.12 + onnxruntime 1.31.0，conf 0.30、逐类 NMS IoU 0.45、320 居中补灰 114；完整数据见 `training/exterior/02_模型对照实测/detections_summary.json`。**参考图来自教材且已烧录标注框/文字，仅作接口与界面一致性对照，不作为精度指标；图片未上传仓库。**

| 图（尺寸） | adas9 检出 | helmet3 检出 | 规则输出（V2.0 与 V1.1 同） |
| --- | --- | --- | --- |
| 图11-8_行人（1265×948） | pedestrian 0.3083，框 [341.60, 335.28, 513.00, 735.24]，框高 ≈400 px | 无 | 车外风险 L3「行人 · 危险，请减速避让」+ 行人测距 L3「行人 约 4m，请立即减速」（1.65×0.8×1265/399.96≈4.17 m） |
| 教材_行人参考（1265×948） | pedestrian 0.6135，框 [850.00, 401.68, 1020.72, 842.13] | 无 | 同上两条 L3，约 4m |
| 图11-9_桥梁（1265×948） | 无检出（bridge 最高分 0.0204） | 无 | 无告警；与 `模型实测.txt` 记录的 BRIDGE 0.88 不一致，待未烧录原图或第一组模型复核 |
| 图11-10_工地安全帽（416×415） | 无 | helmet×5：0.7638 / 0.5005 / 0.4474 / 0.3933 / 0.3392；无 person/head | 无告警；三态 = UNKNOWN（有框贴边） |

## 7. 测距功能的标定条件、适用范围与误差

- **标定条件**：单目前视相机固定机位、镜头不推拉；仅使用图像宽度 W（像素）与检测框高度 h（像素）；无需相机内参，先验高度表见上。APK 内联系数 0.8。
- **适用范围**：仅对 `pedestrian`、`animal` 输出测距（`vehicle` 仅参与风险与 TTC）；框高 `<0.04×图宽` 视为不可靠不输出；输出分级 <5/10/20 m。适合粗粒度分级提示，不能当测距仪。
- **误差特性**：`d ∝ 1/h`，框高误差被放大为约 `Δh/h` 的相对误差，距离越远越敏感。图宽 1280、行人、框高少测 2 px 时：5 m 处误差约 5%、10 m 约 10%、20 m 约 20%；少测 5 px 时 20 m 处可达 50% 以上（曲线见 `training/exterior/05_图表/01_行人测距曲线与误差.png`）。
- **实测边界（诚实标注）**：**固定机位两个已知距离的真实测量值与估算值对比尚未完成**（缺真机/现场条件），当前只有教材参考图上的公式核对；模板见 `training/exterior/07_回填表格/距离实测记录模板.csv`。贴边、遮挡、低置信时应将距离留空，不硬算。

## 8. 相关文件

- 模型元信息与 APK 哈希：`models_apk_meta.json`
- 真实数据训练与评估报告：`training/exterior/04_训练与试训/真实数据训练与评估报告.md`
- 导出记录：`training/exterior/04_训练与试训/exports/{helmet11,road_user11,road_hazard11}_export_record.json`
- 给安卓端接口与修法：`training/exterior/06_文档/给成员1_接口与模型交付.md`
- 模型对照实测报告：`training/exterior/06_文档/模型对照实测报告.md`
- 自训导出脚本：`training/exterior/code/training/export_onnx.py`

[训练与评估](../../training/exterior/) · [上传指南](../../CONTRIBUTING.md)
