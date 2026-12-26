# 车外、车内预警的本机联调

给接入安卓车机的成员使用。两个页面复用成员 2 的 [场景规则](../MineTruck-Backend/scene.py) 和 [HTTP 接口](../MineTruck-Backend/team_api.py)，每次启动自动建一趟仿真任务。无需云账号、模型、USB-CAN 或实训板即可先核对事件上报。

| 谁在测 | Windows 双击启动 | 页面 | 先看什么 |
| --- | --- | --- | --- |
| 成员 3 · 车外 | [01_exterior.cmd](01_exterior.cmd) | [打开车外页](http://127.0.0.1:5080/m3) | [安全帽三态、道路风险触发、升级和解除](exterior/) |
| 成员 4 · 车内 | [02_interior.cmd](02_interior.cmd) | [打开车内页](http://127.0.0.1:5080/m4) | [疲劳驾驶、交班遗留背包及安卓上报示例](interior/) |

1. [下载完整仓库](https://github.com/r28569884-cloud/Smart-Mining-Truck-HMI/archive/refs/heads/main.zip)，解压后进入 `backend/local-alerts`。保留旁边的 `MineTruck-Backend` 目录。推荐 Python 3.12，含 pip 和 venv。
2. 任选一个入口。首次运行会在本目录创建 `.venv`，按 [requirements.txt](../MineTruck-Backend/requirements.txt) 安装 Flask 和 Waitress 等依赖，需联网下载。自检通过后自动打开页面。组内离线 ZIP 的 `01_start.cmd` 只适用于各自的独立交付包。
3. 先试按钮注入，看活动风险出现、升级或解除。导出结果后再用安卓测试。实拍、合成回放与按钮测试要分开记录。页面只反映客户端提交的数据，不能用于证明模型识别准确率。
4. 当前进程只保留近期事件。退出前先导出，再按 Ctrl+C。两个入口与正式后台都占用本机 5080，**同一电脑一次只开一个**。不同电脑可以各自测试。

## 安卓连接

在自己的开发电脑上连接已授权的安卓测试机，确认只选中目标手机。有 Android SDK Platform Tools 时执行以下命令。

~~~text
adb devices
adb reverse tcp:5080 tcp:5080
~~~

预警模块使用 `http://127.0.0.1:5080`，车况与灯控的原地址保持不变。手机浏览器能打开页面只证明网络相通。请用 APK 实际发出事件，再对照电脑记录的事件编号与时间。结束后执行 `adb reverse --remove tcp:5080`，只清除本次映射。

本机调试只监听回环地址。真实上云的 5082 手机入口只提供车况、灯控和健康检查。正式跨端集成需要在授权的接口上另行联调，不能直接将本机免令牌测试服务暴露到局域网。

## 命令行自检

Windows 可在本目录执行 `01_exterior.cmd --check` 和 `02_interior.cmd --check`。使用已有 Python 虚拟环境也可以直接运行下列命令。

~~~text
python -m pip install -r ../MineTruck-Backend/requirements.txt
python -I -B -X utf8 exterior/run_local.py --check
python -I -B -X utf8 interior/run_local.py --check
~~~

去掉 `--check` 即启动相应页面。使用 `--no-browser` 只启动服务。请把测试导出、摄像素材与真实标识留在本机。
