# SmartCockpit 字段与命令对照

本表用于接线组、车机端和大屏端核对大小写与类型。属性名保留组内物模型的拼写。实车对接前请核对实际部署的模型。

**首轮只联调车况和灯控。** 命令名与参数名均为 `Light`，值为 `ON` 或 `OFF`。状态回读使用 `lampSt`。同一模型的 `LampST` 是另一项属性。命令表仅供核对字段。

## 18 个属性

| 属性 | 类型 | 含义 | 单位 |
| --- | --- | --- | --- |
| `Temp` | int | 温度 | ℃ |
| `Humi` | int | 湿度 | ％RH |
| `Lumi` | int | 亮度 | Nits |
| `carSpd` | int | 车速 | KM/H |
| `btrNum` | int | 动力电池剩余电量 | ％ |
| `doorSt` | string | 车门 | — |
| `egnSt` | string | 汽车引擎状态 | — |
| `elecST` | int | 百公里平均耗电度数 | ° |
| `wheelSt` | string | 汽车胎压 | — |
| `fenDegree` | string | 风档 | — |
| `tempDegree` | string | 冷暖 | — |
| `condiStr` | string | 空调AC | — |
| `demiStr` | string | 前除雾 | — |
| `faceStr` | string | 吹面吹足 | — |
| `carstaStr` | string | Vue3事件 | — |
| `traffic` | string | V2X之交通 | — |
| `LampST` | string | 汽车大灯 | — |
| `lampSt` | string | 车灯状态 | — |

## 12 条命令

| 命令名 | 参数名 | 参数类型 | 枚举 |
| --- | --- | --- | --- |
| `Fen` | degree | int | — |
| `wheelprssure` | degree | int | — |
| `ACon` | AC | string | ON、OFF |
| `CycleIn` | CycleIn | string | ON、OFF |
| `backn` | backn | string | ON、OFF |
| `Light` | Light | string | ON、OFF |
| `door` | door | string | ON、OFF |
| `Temp` | degree | int | — |
| `Vue3` | carstate | int | — |
| `Trafficvoice` | variety | string | ENGIN、CRASH、CONTRL、BLOCK |
| `CarSpeed` | speed | string | ADD、DEC |
| `enGin` | engin | string | ON、OFF |

[七项车况和灯控契约](interface.md) · [17 项离线字段转换](../../backend/离线字段转换.py)
