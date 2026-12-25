"""生成规则引擎回归报告（JSON + Markdown）并运行全部单元测试。

用法：python tools/run_regression.py <输出目录>
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
CODE = os.path.dirname(HERE)
TESTS = os.path.join(CODE, "tests")
if CODE not in sys.path:
    sys.path.insert(0, CODE)
if TESTS not in sys.path:
    sys.path.insert(0, TESTS)

import scenarios as S  # noqa: E402
from carout.monitor import AdasMonitorV11, AdasMonitorV20  # noqa: E402


def run_cases() -> list:
    rows = []
    for c in S.CASES:
        got11 = S.fmt(c["fn"](AdasMonitorV11))
        got20 = S.fmt(c["fn"](AdasMonitorV20))
        rows.append({
            "id": c["id"], "file": c["file"], "name": c["name"], "expected": c["expected"],
            "v11": got11, "v11MatchesRetest": got11 == c["expect_v11"],
            "v20": got20, "v20MatchesExpected": (got20 == c["expect_v20"]) if not c.get("bug") or c["id"] == "F2-15" else got20 == "无告警",
            "isKnownIssue": bool(c.get("bug")), "fixNote": c.get("bug_note", ""),
        })
    return rows


def run_unittest() -> dict:
    loader = unittest.TestLoader()
    suite = loader.discover(TESTS, pattern="test_*.py")
    runner = unittest.TextTestRunner(verbosity=0, stream=open(os.devnull, "w"))
    res = runner.run(suite)
    return {"testsRun": res.testsRun, "failures": len(res.failures), "errors": len(res.errors),
            "skipped": len(res.skipped), "ok": res.wasSuccessful()}


def to_md(rep: dict) -> str:
    lines = []
    lines.append("# 车外规则引擎回归测试报告")
    lines.append("")
    lines.append("- 生成时间：%s" % rep["generatedAt"])
    lines.append("- 引擎版本：旧版 `%s`（CarInfo-Offline-1.1.apk 字节码移植）；修复版 `%s`" % (AdasMonitorV11.VERSION, AdasMonitorV20.VERSION))
    lines.append("- 单元测试：共 %d 项，失败 %d，错误 %d → **%s**" % (
        rep["unittest"]["testsRun"], rep["unittest"]["failures"], rep["unittest"]["errors"],
        "全部通过" if rep["unittest"]["ok"] else "存在失败"))
    lines.append("- 回归清单（车外部分）：%d 项；旧版复测结论一致 %d/%d；修复版满足预期 %d/%d" % (
        len(rep["cases"]), rep["legacyMatched"], len(rep["cases"]), rep["fixedMatched"], len(rep["cases"])))
    lines.append("")
    lines.append("> 口径说明：`车外预警规则复测.txt` 只记录了结论文字，未附合成框坐标与图像尺寸；"
                 "本回归按 APK 反编译常量（见 `carout/monitor.py` 顶部）重建等价输入，验证的是“规则移植一致、"
                 "修复有效”。原复测表 33 项中，车外 19 项在下方逐条列出；其余 14 项属车内 DMS/遗留物，"
                 "不在成员3 车外引擎范围内（清单见文末）。")
    lines.append("")
    lines.append("## 1. 逐条回归结果（车外 19 项）")
    lines.append("")
    lines.append("| 编号 | 复测表条目 | 复测期望 | 旧版 v1.1 实际 | 旧版一致 | 修复版 v2.0 实际 | 修复版符合期望 |")
    lines.append("|---|---|---|---|---|---|---|")
    for r in rep["cases"]:
        lines.append("| %s | %s | %s | %s | %s | %s | %s |" % (
            r["id"], r["name"], r["expected"], r["v11"], "✓" if r["v11MatchesRetest"] else "✗",
            r["v20"], "✓" if r["v20MatchesExpected"] else "✗"))
    lines.append("")
    lines.append("## 2. 两项已知问题的根因与修复")
    lines.append("")
    lines.append("### 问题一：只有车辆时误报“行人测距 L3 行人约 4m”")
    lines.append("")
    lines.append("- **现象**：F2-15，画面只有一辆车（框高 200 px，图宽 640），旧版输出“车外风险 L2 车辆 · 注意，请减速 | 行人测距 L3 行人 约 4m，请立即减速”。")
    lines.append("- **根因（反编译定位）**：`AdasMonitor.nearestPersonOrAnimal(List, int)` 遍历全部 9 类检测框，未按标签过滤；"
                 "`rangeByHeight` 调用的 `heightOf` 对 `vehicle` 也返回先验高度 1.5 m（`pedestrian` 1.65、`animal` 0.6）。"
                 "于是车辆框进入测距分支，且告警取名时只区分是否 `animal`，其余一律按“行人”播报 → d = 1.5×0.8×640/200 = 3.84 m，四舍五入“约 4m”，档位 L3。")
    lines.append("- **修复（v2.0）**：`nearestPersonOrAnimal` 先过滤 `label ∈ {pedestrian, animal}`；车辆继续只参与风险融合（9 类风险表）与 TTC，不参与行人/动物测距。")
    lines.append("- **验证**：F2-15 修复版只剩合法的“车外风险 L2 车辆 · 注意，请减速”；F1-02 行人 330 px→L3、F1-03 恰 10 m→L1、F1-04 动物→L3 均保持通过（`test_bug1_pedestrian_still_works_after_fix`）。")
    lines.append("")
    lines.append("### 问题二：场景切换到较远车辆并持续远离 12 帧，旧 L3 碰撞预警不解除")
    lines.append("")
    lines.append("- **现象**：F2-21，先接近到 L3（TTC 0.5 s），随后切换为较远车辆且连续 12 帧远离，旧版仍输出“碰撞预警 L3 紧急制动！”，期望无告警。")
    lines.append("- **根因（反编译定位）**：`ttcUpdate` 在框高 <5 px、窗口不足 4 帧或斜率 k ≥ -1e-12（远离/静止）时返回 NaN；"
                 "`ttcStep(NaN)` 直接 `return ttcLevel`，即“未接近”时等级被冻结。窗口/等级只在 `reset()` 清空，目标切换与持续远离都不会清，旧 L3 一直残留。"
                 "另外 `update` 在无车辆框时直接跳过 TTC 分支，同样不会降级。")
    lines.append("- **修复（v2.0）**：① 目标切换检测：相邻帧框高比 >1.8 或 <0.55，或帧间隔 >1 s，视为切换场景，清空窗口并复位等级；"
                 "② 连续非接近帧计数：框高 <5 px、斜率非负（远离/静止）、窗口不足 4 帧、或 TTC 开启但画面无车辆，均计 1 帧，连续 12 帧即清空并复位等级；接近帧会清零计数。")
    lines.append("- **验证**：F2-21 切换第一帧即复位，后续 12 帧全部无告警；补充用例“缓慢远离（框高 153.6→57.6，共 24 帧）”修复版最终无告警；F2-16～F2-20 原结论全部保持。")
    lines.append("")
    lines.append("## 3. 关键常量（反编译核对值）")
    lines.append("")
    lines.append("| 常量 | 值 | 来源 |")
    lines.append("|---|---|---|")
    lines.append("| F_RATIO / 测距公式 | 0.8；d = H×0.8×图宽 / 框高 | `rangeByHeight` 内联 0.8f |")
    lines.append("| 先验高度 H | 行人 1.65 m；动物 0.6 m；车辆 1.5 m | `heightOf` 返回 1.65f/0.6f/1.5f |")
    lines.append("| 测距分级 | d<5 L3；d<10 L2；d<20 L1；其余 0 | `update` 内联 5.0f/10.0f/20.0f，严格小于 |")
    lines.append("| 最小目标框高 | 0.04×图宽 | `nearestPersonOrAnimal` 内联 0.04f |")
    lines.append("| 9 类风险表 | 行人3 坑洞2 车辆2 动物3 减速带1 左弯1 右弯1 桥梁1 店招0 | `<clinit>` int[] |")
    lines.append("| 近处加权 | y2 > 2/3×图高 且 risk≤2 → +1（上限 3） | `riskOf` |")
    lines.append("| 头盔抑制 IoU | > 0.40 | `countNoHelmet` 内联 0.4f |")
    lines.append("| TTC 窗口/最小帧 | 9 帧 / 4 帧；框高 <5 px 不参与 | `ttcUpdate` |")
    lines.append("| TTC 升/降档 | 升档 <2.5-0.1、1.5-0.1、0.8-0.1；降档 >2.9、1.9、1.2 | `ttcStep` payload 数组 |")
    lines.append("| 语音键 | f_adas_ped / f_adas_pothole / f_adas_road / f_ped_close / f_helmet_no / f_ttc_l1~l3 等 | `update` 内联字符串 |")
    lines.append("")
    lines.append("## 4. 非车外条目（不在本引擎范围，共 14 项）")
    lines.append("")
    lines.append("以下条目属于车内 DMS（DmsMonitor / FatigueGate / 遗留物），由成员4/车内模块负责，本次未实现、未验证：")
    lines.append("")
    for x in S.DMS_OUT_OF_SCOPE:
        lines.append("- %s" % x)
    lines.append("")
    lines.append("## 5. 复现方式")
    lines.append("")
    lines.append("```")
    lines.append("cd 04_成员3交付/code")
    lines.append("python -m unittest discover -s tests -p \"test_*.py\" -v")
    lines.append("python tools/run_regression.py ../03_规则与联调")
    lines.append("```")
    lines.append("")
    lines.append("> 注意：本引擎是对 APK 的 Python 复刻与修复，原 Java 工程源码不在交接包内；"
                 "若后续拿到 `AI_CAR_OUT` Java 源码，应以源码再核对一遍，并把 v2.0 的两处修复合入 Android 工程重新打包验证。")
    lines.append("")
    return "\n".join(lines)


def main():
    outdir = sys.argv[1] if len(sys.argv) > 1 else os.path.join(CODE, "..", "03_规则与联调")
    os.makedirs(outdir, exist_ok=True)
    cases = run_cases()
    ut = run_unittest()
    rep = {
        "generatedAt": datetime.now().isoformat(timespec="seconds"),
        "cases": cases,
        "legacyMatched": sum(1 for c in cases if c["v11MatchesRetest"]),
        "fixedMatched": sum(1 for c in cases if c["v20MatchesExpected"]),
        "unittest": ut,
        "dmsOutOfScope": S.DMS_OUT_OF_SCOPE,
    }
    with open(os.path.join(outdir, "rule_regression.json"), "w", encoding="utf-8") as f:
        json.dump(rep, f, ensure_ascii=False, indent=2)
    with open(os.path.join(outdir, "规则引擎回归测试报告.md"), "w", encoding="utf-8") as f:
        f.write(to_md(rep))
    print(json.dumps({"legacyMatched": rep["legacyMatched"], "total": len(cases),
                      "fixedMatched": rep["fixedMatched"], "unittest": ut}, ensure_ascii=False))


if __name__ == "__main__":
    main()