# 版本与 AI 使用记录

> 按任务书"回报格式：交版本、证据和待验证项。保留 AI 提问和修改记录"整理。本文件如实记录每一版的变更、证据文件、以及 AI 辅助的具体环节与人工核验方式。

## 1. 版本流水

| 版本 | 日期 | 主要内容 | 新增/更新证据 | 状态 |
|---|---|---|---|---|
| v0.1 | 2026-12-25 上午 | 读任务书与交接包；用 androguard 4.1.4 反编译 APK `classes2.dex`，导出 `YoloDetector`、`AdasMonitor`、`AdasController` 字节码全文（工作区 `*_dump.txt`） | 反编译导出文本；关键常量摘录进 `carout/monitor.py` 注释 | 完成 |
| v0.2 | 2026-12-25 下午 | 写规则引擎 `carout/{types,monitor,helmet,events,fixture}.py`：V1.1 逐条移植、V2.0 修两处缺陷、头盔三态 + `HelmetCycle`、联调事件板/任务板/风险事件/危险区 | 39 项单测通过；车外 19 项回归：旧版 19/19 一致、修复版 19/19 符合预期 | 完成 |
| v0.3 | 2026-12-25 傍晚 | 写并运行 `tools/{inspect_models,onnx_common,run_onnx_images,validate_fixture,run_regression}.py`；核对 ONNX/APK 元信息与 assets 哈希；跑 4 张参考图并出标注图 | `02_模型对照实测/*`；`03_规则与联调/{规则引擎回归测试报告.md,rule_regression.json,三组联调样例校验报告.md,fixture_validation.json}`（48/48） | 完成 |
| v0.4 | 2026-12-25 18:31 | 训练环境验证：运行交接包自检脚本，另装 pyyaml 6.0.5 / onnx 1.23.2 / onnxruntime 1.23.2 / onnxslim 到 `torch_env_soft` | `01_环境验证/训练环境自检_输出.txt` | 完成 |
| v0.5 | 2026-12-25 18:40–18:57 | 训练脚本套件：`common/convert_voc/convert_labelme/split_dataset/train_yolo11/eval_yolo11/export_onnx/make_smoke_dataset` + `configs/*`；生成合成 40 图，3 轮试训、评估、导出 ONNX、3.12 推理复核 | `04_训练与试训/*`（`小样本试训记录.md`、`runs/helmet_smoke`、`eval_smoke`、`exports`、`train_smoke_log.txt`） | 完成（仅链路自检） |
| v0.6 | 2026-12-25 19:00 后 | VOC/LabelMe 转换与分组划分用边界样例集成验证；修 3 处脚本问题（import 路径、相对缺口划分、eval 的 numpy 真值判断）与 1 处 docstring 拼写；补 `export_onnx.py` 说明 | `04_训练与试训/数据转换与划分验证记录.md`、`脚本集成测试/*` | 完成 |
| v0.7 | 2026-12-25 19:20 | `tools/make_charts.py` 生成 4 张图表与 TTC 仿真 JSON（用 V11/V20 真实引擎跑 10 fps 场景） | `05_图表/*.png`、`ttc_simulation.json` | 完成 |
| v2.0 | 2026-12-25 晚 | 文档定稿（当时的交付版；其中训练/图表仅为 40 张合成图链路自检） | 当时产物；**v3.0 已删除合成试训数据与图表** | 已被 v3.0 取代 |
| v2.1 | 2026-12-25 21:50–22:05 | 四包真实数据解压到 `<raw>`，逐文件清点；写 `prepare_real_datasets.py` 完成 VOC/COCO/YOLO/LabelMe 转换、MD5 合并、dHash 近重簇分组，`split_dataset.py` 重划三套数据 | `04_训练与试训/数据清点/*`、`真实数据转换与划分记录.md` | 完成 |
| v3.0 | 2026-12-25 22:05–22:50 | 真实数据训练 helmet11(25轮)/road_user11(18轮)/road_hazard11(20轮)；test 集评估；导出三个 ONNX 并做 80 图 PT 一致性；生成真实测试集证据（三态/纯车初筛/两车/路障）；重绘 3/4/5 号图表；重建测试包 xlsx、证据目录与回传 zip；全部文档改为真实数字；删除全部合成试训产物 | `runs/*`、`eval_*`、`exports/*`、`真实测试集证据/*`、`05_图表/*`、`06_文档/*`、`07_回填表格/训练数据清单_回填.csv`、`..\成员3_车外识别与测距_测试包\交给组长\*`、`..\成员3_Anafivea_测试回传_20261225.zip` | 历史训练交付版 |
| v3.2 | 2026-12-26 | 在成员1 `CarInfoPhone` 基线上接入三个自训 ONNX（ROAD 双模型 + HELMET 单模型）；新写 `ExteriorReporter` 上报本机后台 `hazard-events`/`vision-events`，修道路事件与检查轮次耦合问题；新增合成回放联调页与合并说明/测试证据 | `08_安卓接入实测/`（`测试结果.md`、`测试截图/`、`后台最终state_cursor27.json`、`后台请求日志.txt`、`源码改动/`） | 安卓接入实测记录（真机待测） |
| v3.2 平板实测补交 | 2026-12-27 | 按 12-27 GitHub 补交清单新建 `09_v3.2平板实测/`：汇总安全帽/摩托车/自行车/行人测试与预警触发解除；PC 回放补自行车/路障/野兽；旧模拟器记录不冒充平板后摄拍屏/矿区实拍，行人两点测距未测如实登记；未改模型 | `09_v3.2平板实测/{README.md,01_安全帽与道路目标测试记录.csv,02_行人两点测距记录.csv,03_补测清单.csv}` | **当前补交记录（平板后摄/矿区/两点实距未测）** |

> 版本号说明：规则引擎内部版本 `carout-1.1-legacy` 对应 APK 1.1 行为，`carout-2.0-fixed` 对应修复版；对外统一以 **v2.0** 标识本次交付。

## 2. AI 使用记录（工具 / 用途 / 人工核验）

| 环节 | AI 做了什么 | 人工/客观核验方式 | 结论 |
|---|---|---|---|
| 交接包阅读 | 读取任务书 docx 转文本、`00_先看这里.txt`、试测指引、复测表、三组样例 JSON、两张 CSV 表头；梳理交付对象与未验证项 | 与原始文件逐条对照（`taskbook.txt` 等由脚本提取） | 采用 |
| APK 反编译 | 安装 androguard 并解析 `classes2.dex`，导出 `AdasMonitor`/`AdasController`/`YoloDetector` 字节码；摘取常量 | 常量表人工逐条对照字节码行号；用 4 张参考图输出反推（如 d=4.17→"约4m" L3）与教材界面吻合 | 采用 |
| 规则引擎代码 | 生成 Python 复刻与 V2.0 修复、头盔三态、事件板代码 | 39 项单元测试 + 19 项复测回归由脚本真实执行；V1.1 对复测表 19/19 一致，说明移植无偏差 | 采用 |
| 联调样例校验 | 生成 `fixture.py` 与 48 项断言 | 对 `三组联调样例.json` 原文逐项核对期望；输出逐项报告 | 采用 |
| ONNX 推理脚本 | 写 `onnx_common.py` 复刻 YoloDetector 预处理/后处理 | 以图11-8 框高 400px 计算 d=4.17 与告警文案一致；helmet 框坐标与置信度落盘可复查 | 采用 |
| 训练脚本套件 | 写转换/划分/训练/评估/导出脚本与合成数据生成器 | v2.0 时仅用 40 张合成图做链路自检，v3.0 已删除该产物 | 仅保留脚本；合成指标不再引用 |
| **v3.0 真实数据训练与证据** | 写 `prepare_real_datasets.py`、`real_data_evidence.py`、`helmet_crop_evidence.py`；执行真实清点/转换/划分/训练/评估/导出；根据人工复核修正“纯车辆反例”表述（708 张实为只标车不标人，5 张报警图均含真人） | 每个数字回溯到 JSON/CSV/日志：inventory.json、convert_report.json、split_report.json、results.csv、train_record.json、eval_report.json、*_export_record.json、真实测试集证据/*；纯车 5 张报警图逐张人工查看；`check_onnx_vs_pt.py` 复核一致性；测试包 xlsx 由 `build_test_package.py` 生成并回读检查 | 采用；弱项/缺样原样保留（行人召回26.6%、animal 0、落石0样本等） |
| 文档与图表 | 起草设计章节、交付文档、回填模板；matplotlib 绘图 | 文档中每个数字回溯到 JSON/CSV/日志；图表由脚本从真实结果文件生成，TTC 图由引擎实际状态序列绘制 | 采用 |
| **未采用 AI 的内容** | —— | 没有伪造任何实测数据、真机截图、精度指标或视频素材；未把教材烧录分数当模型输出；未把 `.pt` 改名 `.pth` | —— |

## 3. 用户提问与修改留痕（可追溯要点）

本会话的关键指令链（用户原始输入）：
1. `"<交接包根目录>" 帮我完成该项目` → 全量任务；
2. 过程中对 AI 产出问题的修正记录在对应证据文件：
   - 训练环境自检 → 发现缺 pyyaml/onnx/onnxruntime → 装入 `torch_env_soft`；
   - `eval_yolo11.py` 首次运行 `ValueError: truth value of an array...` → 修 numpy 真值判断并重跑；
   - `split_dataset.py` 小数据可能饿死 val/test → 改为相对缺口分配并复测；
   - `convert_*.py` 直接按路径运行报 `No module named 'common'` → 补 `sys.path`；
   - `make_charts.py` 首次 TTC 仿真框高超出画面触发 V20 提前复位 → 调整场景参数（真实 TTC=4 s、第 38 帧切远处静止车）重新生成，结果写入 `ttc_simulation.json`；
   - GitHub release 下载 `yolo11n.pt` 卡死 → 镜像下载并本地传参，同时预置 `Arial.ttf`；清理 `.part` 残留。

## 4. 证据文件索引（验收时可逐一点开）

| 主张 | 证据文件 |
|---|---|
| 环境可用 | `01_环境验证/训练环境自检_输出.txt`、`04_训练与试训/真实数据训练与评估报告.md` |
| 模型/APK 事实 | `02_模型对照实测/models_apk_meta.json`、`detections_summary.json`、`vis_*.jpg` |
| 规则正确性 | `03_规则与联调/规则引擎回归测试报告.md`、`rule_regression.json` |
| 联调样例 48/48 | `03_规则与联调/三组联调样例校验报告.md`、`fixture_validation.json` |
| 脚本集成验证 | `04_训练与试训/数据转换与划分验证记录.md`、`脚本集成测试/` |
| 训练/评估/导出（真实数据） | `04_训练与试训/runs/{helmet_yolo11,road_user_yolo11,road_hazard_yolo11}/`、`eval_helmet|eval_road_user|eval_road_hazard/`、`exports/*.onnx` |
| 图表与仿真 | `05_图表/*.png`（01/02 规则图表，03/04/05 真实训练/测试/划分图表）、`05_图表/ttc_simulation.json`、`code/tools/make_charts.py` |
| 未验证项 | `06_文档/待验证项与协作清单.md`、`07_回填表格/联调记录_回填.csv`（状态列） |
| **真实数据清点/划分** | `04_训练与试训/数据清点/数据清点报告.md`、`inventory.json`、`inventory_summary.csv`、`class_counts.csv`、`prepare_summary.json`、`*_source/convert_report.json`、`split_report.json`、`split_manifest.csv` |
| **真实训练/评估/导出** | `04_训练与试训/真实数据训练与评估报告.md`、`runs/*`、`eval_*`、`exports/*`、`训练日志/*`、`数据清点/onnx_consistency/*` |
| **真实测试集证据** | `04_训练与试训/真实测试集证据/*`（helmet_confusion.json、helmet_realcrop_*、pure_vehicle_fp.json、road_user_test_eval.json、road_hazard_test_eval.json、examples/*） |
| **测试包与回传 zip** | `..\成员3_车外识别与测距_测试包\交给组长\成员3_测试记录.xlsx`、`01_测试证据/*`、`02_测试样本与评估/*`、`..\成员3_Anafivea_测试回传_20261225.zip` |

## 5. 复跑入口（任何人拿到交付目录即可验证）

```powershell
cd "training/exterior/code"
# 39 项单测（3.12 或 torch 环境均可，纯标准库）
<本地Python3.12>\python.exe -m unittest discover -s tests -p "test_*.py" -v
# 19 项车外回归 + 报告
<本地Python3.12>\python.exe tools\run_regression.py ..\03_规则与联调
# 48 项三组样例校验报告
<本地Python3.12>\python.exe tools\validate_fixture.py "<交接包根目录>\02_三组联调\三组联调样例.json" ..\03_规则与联调 "<交接包根目录>\组内联调样例.json"
# 图表（base anaconda 有 matplotlib）
<base_python>\python.exe -X utf8 tools\make_charts.py
```
