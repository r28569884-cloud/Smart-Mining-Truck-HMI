# 可选的 IoTDA 设备模拟器

仅需查看车况和灯控页面时，使用[后台的本机模拟](../README.md)，无需运行此目录的模拟器。

`simulator.py` 会直接访问云端，使用设备侧 MQTTS。需要私下核对目标设备、设置 `MINE_DEVICE_NODE` 并显式传入 `--host` 与 `--key`。设备凭据文件和日志均保存在仓库之外。实车在线时不要用同一设备身份启动模拟器。

[测试与接入说明](../setup.md) · [离线测试](test_simulator.py)
