"""生成 三组联调样例 校验报告（JSON + Markdown）。

用法：python tools/validate_fixture.py <三组联调样例.json> <输出目录>
"""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
CODE = os.path.dirname(HERE)
if CODE not in sys.path:
    sys.path.insert(0, CODE)

from carout.fixture import validate  # noqa: E402


def to_md(rep: dict) -> str:
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    lines = []
    lines.append("# 三组联调样例校验报告")
    lines.append("")
    lines.append("- 生成时间：%s" % now)
    lines.append("- 校验对象：`%s`" % rep["file"])
    if rep.get("legacyFile"):
        lines.append("- 旧组内样例（mock，snake_case）：`%s`" % rep["legacyFile"])
    lines.append("- 数据来源标注：`%s`（测试注入，不是实车/云端实测）" % rep["source"])
    lines.append("- 结论：**共 %d 项，通过 %d 项，未通过 %d 项**" % (rep["total"], rep["passed"], rep["failed"]))
    lines.append("")
    lines.append("> 说明：本报告校验的是样例 JSON 的业务规则一致性（遥测显示、灯光命令状态、视觉事件去重与迟到丢弃、"
                 "任务时间线/发车闸门、风险事件生命周期）。样例全部是 `test_fixture` 模拟数据，"
                 "不能作为模型精度、APK 实测或云端联调通过的证据。")
    lines.append("")
    lines.append("## 分组汇总")
    lines.append("")
    lines.append("| 分组 | 通过/总数 | 结论 |")
    lines.append("|---|---|---|")
    for g, s in rep["groups"].items():
        lines.append("| %s | %d/%d | %s |" % (g, s["pass"], s["total"], "通过" if s["pass"] == s["total"] else "有未通过"))
    lines.append("")
    lines.append("## 逐项结果")
    lines.append("")
    lines.append("| 编号 | 分组 | 校验项 | 期望 | 实际 | 结果 | 说明 |")
    lines.append("|---|---|---|---|---|---|---|")
    for c in rep["checks"]:
        lines.append("| %s | %s | %s | %s | %s | %s | %s |" % (
            c["id"], c["group"], c["item"].replace("|", "/"), c["expected"].replace("|", "/"),
            c["actual"].replace("|", "/"), "通过" if c["pass"] else "**未通过**", c["note"].replace("|", "/")))
    lines.append("")
    lines.append("## 视觉事件收/拒明细")
    lines.append("")
    lines.append("- 接收：%d 条" % rep["acceptedVisionEvents"])
    lines.append("- 拒绝：%d 条" % rep["rejectedVisionEvents"])
    for r in rep["rejectedDetail"]:
        ev = r["event"]
        lines.append("  - %s seq=%s source=%s result=%s → %s" % (
            ev.get("checkId"), ev.get("sampleSeq"), ev.get("source"), ev.get("result"), r["reason"]))
    lines.append("")
    lines.append("## 结论与待办")
    lines.append("")
    lines.append("1. `三组联调样例.json` 的遥测/灯光/视觉/时间线/风险共 %d 项检查结果见上表；旧 `组内联调样例.json` 的 4 条核对要点"
                 "（灯光模拟回读、PED-01 5.2 m 8 秒解除、FAT-01 无距离 10 秒解除、08:36 离线保留 08:30:00 且空值不为 0）"
                 "在 LEG-01～LEG-06 中逐条验证。" % rep["total"])
    lines.append("2. 三个 `CHECK` 轮次各只示范了第 3 帧 1 个采样帧；`VisionEventBoard` 的 3 帧稳定上报门槛需要"
                 "真实联调时每个检查轮次至少送 3 个独立 `sampleSeq`。")
    lines.append("3. 灯光约定的超时时间样例未给出，`evaluate_light` 默认 15 s（`timeout_s` 可调），需与成员1/成员2 联调时确认。")
    lines.append("4. 待实测项（需真实设备/环境）：Android 端 CarInfo-Offline-1.1.apk 安装与真机画面、云端在线遥测、"
                 "灯光真实下发回读、三组现场走查；本报告不替代这些实测。")
    lines.append("")
    return "\n".join(lines)


def main():
    if len(sys.argv) < 3:
        print(__doc__)
        sys.exit(2)
    src, outdir = sys.argv[1], sys.argv[2]
    legacy = sys.argv[3] if len(sys.argv) > 3 else None
    os.makedirs(outdir, exist_ok=True)
    rep = validate(src, legacy)
    rep["generatedAt"] = datetime.now().isoformat(timespec="seconds")
    with open(os.path.join(outdir, "fixture_validation.json"), "w", encoding="utf-8") as f:
        json.dump(rep, f, ensure_ascii=False, indent=2)
    with open(os.path.join(outdir, "三组联调样例校验报告.md"), "w", encoding="utf-8") as f:
        f.write(to_md(rep))
    print("total=%d passed=%d failed=%d" % (rep["total"], rep["passed"], rep["failed"]))
    for c in rep["checks"]:
        if not c["pass"]:
            print("FAIL", c)


if __name__ == "__main__":
    main()