# 成员 4 · 车内安全与遗留物

本轮交付 `fatigue_yolo11_baseline_2026-12-25` 的训练与导出材料。入口：[模型与 Android 接入](../../models/interior/) · [数据来源与划分](data_source.md) · [训练与评估报告](evaluation/README.md) · [对照测试与误报](scenario_results.md) · [联调事件样例](examples/)。

| 对照 | 当前结论 |
|---|---|
| 正常眨眼与持续闭眼 | 旧版平板观察到持续闭眼触发，睁眼后在录屏结束前未观察到解除。新模型真机未测；独立测试版 Java 规则回放复现了 100 ms 眨眼误报。 |
| 带包离开与遗留背包、取回后解除 | 独立测试版 Java 规则回放中，带包离开未报，留包满 10 秒触发，取走后解除；实机未测。 |

## 复现

以下从 `training/interior/` 运行。记录环境为 Python `3.11.18`、PyTorch `2.8.0+cu128`、CUDA `12.8`、Ultralytics `8.4.257`。先在独立 Python 3.11 环境安装匹配本机驱动的 PyTorch。与记录对应的 NVIDIA CUDA 12.8 版本：

```shell
python -m pip install torch==2.8.0 torchvision==0.23.0 --index-url https://download.pytorch.org/whl/cu128
python -m pip install -r requirements-gpu.txt
```

1. 从组内合法渠道取得 `Smok-phone-andsono` 数据，放在相对目录 `datasets/Smok-phone-andsono/`。查看数据结构与来源：[数据说明](data_source.md)。第一条只审计，第二条生成清洗副本及本机 `data.yaml`：

   ```shell
   python scripts/prepare_smok_yolo.py
   python scripts/prepare_smok_yolo.py --copy
   ```

   也可指定 `--source`、`--output`；[数据配置模板](configs/smok_phone_andsono.yaml)用于手工配置已准备好的数据，使用前应把 `path` 改成处理后数据的绝对路径。留在本地的 `datasets/` 和 `runs/` 均已被项目 `.gitignore` 忽略。

2. [训练参数 YAML](configs/fatigue_yolo11_baseline.yaml)记录本轮实际设置，由下面的命令传入训练脚本。可先在命令末尾加 `--dry-run` 检查参数和 CUDA 环境：

   ```shell
   python scripts/train_yolo.py --data datasets/smok_phone_andsono/data.yaml --model yolo11n.pt --project runs --name fatigue_yolo11_baseline --epochs 30 --imgsz 320 --batch 8 --device 0 --workers 2 --patience 10 --seed 42
   ```

3. 用本机生成的 `best.pt` 运行独立测试集评估并导出 ONNX：

   ```shell
   python -c "from ultralytics import YOLO; YOLO('runs/fatigue_yolo11_baseline/weights/best.pt').val(data='datasets/smok_phone_andsono/data.yaml', split='test', imgsz=320, batch=8, device=0, plots=True, project='runs', name='fatigue_yolo11_test_eval')"
   python scripts/export_onnx.py --weights runs/fatigue_yolo11_baseline/weights/best.pt --output runs/onnx --imgsz 320 --opset 17 --simplify
   ```

   导出脚本生成 `runs/onnx/best.onnx` 和对应导出记录。原始 `best.pt` 单独私交组长。发布用 `fatigue_yolo11_baseline_best.onnx` 及文件校验值见[模型目录](../../models/interior/)。

`rules/fatigue_gate.py` 和 `rules/left_item_rule.py` 是纯 Python 规则参考；其保持和解除行为与 Android 版本的区别见[接入说明](../../models/interior/)。界面告警、真实上报与模型评估分别验收。
