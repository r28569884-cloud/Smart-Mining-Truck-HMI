"""车外识别与测距 —— 纯 Python 规则引擎与联调事件校验（成员3）。

模块划分：
  carout.types    检测框 / 告警数据结构
  carout.monitor  AdasMonitor 规则移植：v1.1 原版（对应 APK 反编译字节码）+ v2.0 修复版
  carout.helmet   安全帽三态判定（WORN / SUSPECTED_NO_HELMET / UNKNOWN）与三帧确认
  carout.events   三组联调：遥测、灯光命令、视觉事件去重/迟到、任务发车、风险事件
  carout.fixture  三组联调样例.json 的自动校验

依赖：仅 Python 标准库。ONNX 推理脚本另见 code/tools/。
"""

__version__ = "1.0.0"