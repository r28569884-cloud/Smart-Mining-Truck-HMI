# 启动、换机与离线复测

本页侧重双客户端模拟与应用侧配置。实训板连接安卓手机请按[后台 2.1 部署步骤](MineTruck-Backend/BENCH.md)操作。单测车内外预警请看[本机联调](local-alerts/)。

## 本机准备

Windows 使用 Python 3.11 至 3.13。从仓库的 backend 目录打开 PowerShell 后运行下列命令。默认只监听本机。默认数据库在当前用户的 MineTruckLab 数据目录，模拟、云端分别保存。仿真场景和最近 200 条回执只保留在当前进程内，重启后应创建新任务。联调需单进程，所有客户端访问同一台电脑。

~~~powershell
cd MineTruck-Backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -B -X utf8 app.py --team examples/team.example.json --port 5080 --team-ui --open
~~~

两个角色的路径为 /team?client=android 和 /team?client=dashboard。角色标识只用于记录来源。默认界面 / 保留旧版六类预警和作业阶段演示。请勿混用两套预警格式。联调接口由同一 Flask 后台提供。

## 在测试局域网中连接车机

先停掉单机进程。在隔离的测试局域网中由服务维护人在同一窗口执行。手机请改用电脑的私网地址。环境变量中的临时令牌只通过私下途径交给本次测试终端，不要写进源码、截图或压缩包。

~~~powershell
$ip = Read-Host '输入后台电脑的私网 IPv4 地址'
$env:MINE_API_TOKEN = python -c "import secrets; print(secrets.token_urlsafe(32))"

.\.venv\Scripts\python.exe -B -X utf8 app.py --team examples/team.example.json --listen $ip --port 5080 --ttl 60 --team-ui
~~~

若测试网页需要跨源访问后台，可在启动前将 `MINE_DASHBOARD_ORIGIN` 设置为其准确来源（协议、主机和端口，末尾无斜线）。仅同源时不用设置。客户端用 Authorization 请求头携带 Bearer 后跟空格和临时令牌。开发服务使用 HTTP 且组内令牌为共享读写权限，只用于受控测试网络，勿暴露公网。演示结束后 Ctrl+C 并运行 Remove-Item Env:MINE_API_TOKEN。不要对外分发本机虚拟环境。

## 云端与局域网分开验收

默认只跑模拟。服务接入真实云端前需由设备维护人在本机核对实际设备与授权，不能只靠公开仓库启动。公开版沿用原网关对北京四区域的限制。设备凭据只给授权的设备程序，应用凭据只给后台。示例 IAM 权限文件中的资源值是占位符。

1. 用完整测试依赖安装 SDK，按下文“复跑本机测试”的第一条命令执行。将 [cloud.example.json](MineTruck-Backend/examples/cloud.example.json) 复制到**整个仓库之外**。在私有副本中填写应用接入域名（不含协议与端口）、实例 ID、项目 ID 和完整设备 ID。`deviceAlias`、`vehicleId` 只使用可公开的别名，若传入 `--team`，两边的别名必须相同。
2. 在本机用 `MINE_DEVICE_NODE` 指定目标设备标识码。公开示例默认设备别名为 `DEMO-DEVICE-01`，业务车号为 `TRUCK-01`。后台始终核对完整设备 ID 后缀。不要把真实值填进源码、样例或提交记录。
3. 下例只读设备与影子，临时 IAM 令牌由程序隐藏输入。使用专用用户 CSV 时，改用 `--key-csv` 并在本机配置 `MINE_IAM_USER`。凭据方式只选一种。使用应用云接口提供服务时还要设置临时 `MINE_API_TOKEN`。启用正式灯控前先在现场核对设备身份与执行环境。

~~~powershell
$env:MINE_DEVICE_NODE = Read-Host '输入授权设备标识码'
$config = Read-Host '输入仓库外的私有配置文件路径'
.\.venv\Scripts\python.exe -B -X utf8 app.py --cloud $config --ask-iam --probe
~~~


**云端工具会访问真实服务。** `cloud_demo.py` 会在检查设备离线后启动模拟车。`monitor.py` 同样会启动模拟车，5082 页面仅供只读监看。这些工具都要求显式传入仓库外的 `--key` 文件，Windows 监看脚本从本机 `MINE_DEVICE_KEY_FILE` 读取文件路径。不要让实车和模拟器使用同一个在线身份。分享屏幕时避开临时令牌和任何私有参数。

## 另一台电脑复测

1. 在第二台电脑解压，核对 Python、依赖和端口。启动前确认没有旧版服务。若已装旧版，建议先在新演示账户测试。记录电脑、服务维护人、网络提供人和时间，不记录密钥。
2. 按上面步骤启动。GET /api/v1/health 应返回 team_version 为 2.0。另一端核对同车号、同时间与七项单位。真实地址只在参与联调的设备之间私下确认。局域网网络、端口及网页跨源策略由现场人员按学校要求确认。
3. 先在联网状态下取得最新车况。现场由网络负责人断开外网，保留局域网。刷新后若网关报错，/api/hmi/latest 应返回 503、stale=true、最后采样时间或 null。检查 /api/mine/state 能读取，事件能回执，仿真来源可辨且灯控不会误报。外网恢复后等新上报并核对，不能把旧回报补判为成功。
4. 在[现场检查表](../docs/member2/checklist.csv)的本地副本记录证据。公开前移除个人信息和真实设备标识。同机模拟未覆盖换机、实际断外网和手机连接。

## 复跑本机测试

已进入 MineTruck-Backend 后再执行。完整依赖下包含后台、设备模拟器和离线串口转换。只装基础依赖时有 4 项 SDK 合约测试跳过。脚本另开临时回环端口，无需云账号。最后一条命令运行给定离线样例，不连接串口。

~~~powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-cloud.txt -r ..\MineTruck-IoTDA\requirements.txt
.\.venv\Scripts\python.exe -B -X utf8 -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -B -X utf8 -m unittest discover -s ..\MineTruck-IoTDA -p test_simulator.py
.\.venv\Scripts\python.exe -B -X utf8 examples\replay_team.py --save "$env:TEMP\team-$(Get-Date -Format yyyyMMdd-HHmmss).json"
.\.venv\Scripts\python.exe -B -X utf8 ..\离线字段转换.py
~~~
