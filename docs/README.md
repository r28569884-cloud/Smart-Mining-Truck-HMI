# 第二组技术文档与联调记录

[12 月 27 日第一组对接与 v3.2 平板实测](member2/bench-20261227.md) · [主板、云端与平板报文对照](../backend/MineTruck-Backend/examples/tablet32/)

[12 月 26 日实训板与安卓联调记录](member2/bench-20261226.md) · [后台 2.1 部署](../backend/MineTruck-Backend/BENCH.md) · [车外和车内预警测试](../backend/local-alerts/)

| 模块 | 资料 | 本组核对项 |
| --- | --- | --- |
| 安卓车机 | [集成说明](../android/) · [模拟响应](../examples/) | 在线与过期数据、车灯确认、预警出现和解除 |
| 华为云与后台 | [启动和复测](../backend/setup.md) · [设备核验](vehicle.md) | 设备别名、采样时间、属性与命令回读 |
| 车外识别与测距 | [规则与评估](../training/exterior/) · [事件样例](../training/exterior/examples/) | 佩戴三态、目标类别、测距误差及风险事件 |
| 车内安全预警 | [训练与评估](../training/interior/) · [模型说明](../models/interior/) | 眨眼与持续闭眼、带包离开与背包遗留 |

## 后台接口与历史案例

[接口与安卓调用](member2/interface.md) · [字段与命令](member2/fields.md) · [设计与模拟结果](member2/design.md) · [现场填写表](member2/checklist.csv) · [旧版接口](member2/legacy.md)

## 后台 2.1 换机及目标板复测表

由本组记录安卓显示、后台回读和现场观察。一次操作对应一个请求编号，实测后再填写。

| 日期与版本 | 操作 | 请求编号 | 后台新采样与灯态 | 安卓显示 | 实体灯 | 结果与脱敏证据 |
| --- | --- | --- | --- | --- | --- | --- |
| 待安排 | 开灯 | 待填 | 待核对 | 待核对 | 待核对 | 待测 |
| 待安排 | 关灯 | 待填 | 待核对 | 待核对 | 待核对 | 待测 |

模拟结果单独保存在[离线案例](../examples/member2/)中。上传实测证据前去除账号、设备身份、私有网络信息及人像。

[返回第二组首页](../README.md)
