"""车外识别与测距 —— 纯 Python 规则引擎与联调事件校验（成员3）。

模块划分：
  carout.types    检测框 / 告警数据结构
  carout.monitor  v3.0 双道路模型预警，保留 v1.1 与 v2.0 用于回归对照
  carout.helmet   安全帽三态判定（WORN / SUSPECTED_NO_HELMET / UNKNOWN）与三帧确认
  carout.events   三组联调：遥测、灯光命令、视觉事件去重/迟到、任务发车、风险事件
  carout.fixture  三组联调样例.json 的自动校验

依赖：仅 Python 标准库。ONNX 推理脚本另见 code/tools/。
"""

from .monitor import AdasMonitorV30, AdasMonitorV20, AdasMonitorV11

__version__ = "3.0.0"
