"""安全帽三态判定（成员3 第一份成果）。

输入：helmet3.onnx 的检测框列表（label ∈ {helmet, head, person}），原图像素坐标。
输出：WORN（已佩戴）/ SUSPECTED_NO_HELMET（疑似未戴，供安全员复核）/ UNKNOWN（无法判断）。

判定原则（对应实施方案第 3 节与任务书）：
  1. 固定检查区、一次只安排一名人员入位；出现多人、目标缺失、遮挡/贴边、证据冲突
     一律 UNKNOWN，不硬判。
  2. 标注语义：戴了标 helmet、没戴才标 head（互斥）；模型可能同时输出两者，
     head 与 helmet 的 IoU > 0.4 视为同一顶帽子的重复检出，抑制“未戴”计数。
  3. 头盔必须“戴在头上”才算 WORN：头盔框中心落在 person 框上部区域（默认前 35% 高度），
     或在水平方向覆盖头部。拿在手里/身侧的头盔不算已戴。
  4. person 框只用于辅助定位，不等于裸头：只见 person 框 → UNKNOWN，不报未戴。
  5. 连续 3 个独立采样帧结论一致才上报；重复 sampleSeq 只记一次；不一致返回 UNKNOWN。
  6. 结论只作安全员复核提示，不能单凭佩戴结果发车（发车由通道状态 + 司机确认决定）。
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .monitor import iou
from .types import Detection

WORN = "WORN"
SUSPECTED_NO_HELMET = "SUSPECTED_NO_HELMET"
UNKNOWN = "UNKNOWN"
RESULT_ENUM = (WORN, SUSPECTED_NO_HELMET, UNKNOWN)


@dataclass
class HelmetConfig:
    conf_min: float = 0.30          # 与 helmet3.onnx 端侧阈值一致
    iou_cover: float = 0.40         # 与 AdasMonitor.IOU_DEDUP 一致
    upper_frac: float = 0.35        # 头盔中心位于 person 框上部该比例内才算“戴在头上”
    min_head_px: float = 12.0       # 头部框最小像素高，过小视为不可判
    edge_margin: float = 2.0        # 目标框贴图像边缘阈值（像素），贴边视为截断/遮挡
    zone: tuple | None = None       # 固定检查区 (x1, y1, x2, y2)；None 表示全画面


@dataclass
class HelmetDecision:
    state: str
    reason: str
    evidence: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {"state": self.state, "reason": self.reason, "evidence": self.evidence}


def _inside_zone(det: Detection, zone) -> bool:
    if zone is None:
        return True
    x1, y1, x2, y2 = zone
    return x1 <= det.cx() <= x2 and y1 <= det.cy() <= y2


def _touches_person_top_region(hm: Detection, person: Detection, cfg: HelmetConfig) -> bool:
    """头盔框中心是否落在 person 框上部（头肩区域）。"""
    low = person.y1 + cfg.upper_frac * person.h()
    margin_x = 0.10 * person.w()
    return (person.x1 - margin_x) <= hm.cx() <= (person.x2 + margin_x) and hm.cy() <= low


def _covers_head(hm: Detection, hd: Detection, cfg: HelmetConfig) -> bool:
    if iou(hd, hm) > cfg.iou_cover:
        return True
    # 模型框略大/略小时：头盔中心落在头部框（略放宽）内也算覆盖
    mx = 0.25 * hd.w()
    my = 0.25 * hd.h()
    return (hd.x1 - mx) <= hm.cx() <= (hd.x2 + mx) and (hd.y1 - my) <= hm.cy() <= (hd.y2 + my)


def decide_helmet(dets, img_size=None, cfg: HelmetConfig | None = None) -> HelmetDecision:
    """单帧三态判定。img_size=(w, h) 用于贴边截断检查（可选）。"""
    cfg = cfg or HelmetConfig()
    zone = cfg.zone
    use = [d for d in dets if d.confidence >= cfg.conf_min and _inside_zone(d, zone)]
    persons = [d for d in use if d.label == "person"]
    heads = [d for d in use if d.label == "head"]
    helmets = [d for d in use if d.label == "helmet"]
    ev = {"person": len(persons), "head": len(heads), "helmet": len(helmets)}

    # 0. 贴边/截断 → 不可判
    if img_size is not None:
        w, h = img_size
        for d in persons + heads + helmets:
            if (d.x1 <= cfg.edge_margin or d.y1 <= cfg.edge_margin
                    or d.x2 >= w - cfg.edge_margin or d.y2 >= h - cfg.edge_margin):
                return HelmetDecision(UNKNOWN, "目标贴图像边缘，可能被截断或遮挡，请调整取景", ev)

    # 1. 多人 → 不可判
    if len(persons) >= 2:
        return HelmetDecision(UNKNOWN, "画面检出多人（%d 名），请单人进入检查区" % len(persons), ev)

    # 2. 已识别人：检查佩戴关系
    if len(persons) == 1:
        p = persons[0]
        if len(heads) >= 2 or len(helmets) >= 2:
            return HelmetDecision(UNKNOWN, "检出多个头部/头盔框（可能存在遮挡或他人入镜）", ev)
        head_covered = [hd for hd in heads if any(_covers_head(hm, hd, cfg) for hm in helmets)]
        bare_heads = [hd for hd in heads if hd not in head_covered]
        worn = [hm for hm in helmets
                if any(_covers_head(hm, hd, cfg) for hd in heads) or _touches_person_top_region(hm, p, cfg)]
        handheld = [hm for hm in helmets if hm not in worn]

        if not heads and not helmets:
            return HelmetDecision(UNKNOWN, "只见人员框，未见头部或安全帽，无法判断", ev)
        if len(worn) == 1 and not bare_heads and not handheld:
            # 头部框存在但被头盔覆盖（重复检出抑制）也算已佩戴
            if heads and not head_covered:
                return HelmetDecision(UNKNOWN, "头盔与头部框位置冲突，证据不一致", ev)
            return HelmetDecision(WORN, "检出 1 个位于头部区域的安全帽框，判定已佩戴", ev)
        if len(bare_heads) == 1 and not worn:
            if handheld:
                return HelmetDecision(
                    SUSPECTED_NO_HELMET,
                    "头部裸露且安全帽框不在头部（疑似手持），疑似未戴，请安全员复核", ev)
            return HelmetDecision(SUSPECTED_NO_HELMET, "检出 1 个未遮挡的头部框且无安全帽覆盖，疑似未戴，请安全员复核", ev)
        if len(bare_heads) >= 1 and worn:
            return HelmetDecision(UNKNOWN, "同时存在已戴与裸露头部证据，请人工复核", ev)
        if len(bare_heads) == 0 and worn and handheld:
            return HelmetDecision(UNKNOWN, "头部已戴帽但另有额外头盔框，请人工复核", ev)
        if not worn and handheld:
            return HelmetDecision(UNKNOWN, "安全帽框不在头部区域（疑似手持），未见裸露头部，无法确认佩戴", ev)
        return HelmetDecision(UNKNOWN, "未检出可用于判断的头部/安全帽证据", ev)

    # 3. 无人员框
    if len(heads) == 0 and len(helmets) == 0:
        return HelmetDecision(UNKNOWN, "画面内无有效目标", ev)
    if len(heads) == 1 and len(helmets) == 0:
        if heads[0].h() < cfg.min_head_px:
            return HelmetDecision(UNKNOWN, "头部框过小，无法判断", ev)
        return HelmetDecision(SUSPECTED_NO_HELMET, "检出裸露头部框且无安全帽框（未见人员框，建议复核）", ev)
    if len(heads) == 0 and len(helmets) == 1:
        # 测试包 OUT-05 实测发现：固定检查区正面戴帽半身像时 helmet3 可能只输出 1 个 helmet 框
        # （不输出 head/person）。在已提供图像尺寸、且头盔框中心位于画面上半部（头肩区域）时，
        # 可按固定检查区“一人入镜”的前提判定 WORN；画面下半部或缺少尺寸时仍保守返回 UNKNOWN。
        hm = helmets[0]
        if img_size is not None and hm.cy() <= 0.5 * img_size[1]:
            return HelmetDecision(WORN, "固定检查区内仅检出 1 个位于画面上部的安全帽框，无裸头/多余头盔证据，判定已佩戴", ev)
        return HelmetDecision(UNKNOWN, "仅检出安全帽框，缺少人员/头部对应关系，无法确认佩戴", ev)
    if len(heads) == 1 and len(helmets) == 1:
        if _covers_head(helmets[0], heads[0], cfg):
            return HelmetDecision(WORN, "安全帽框覆盖头部框，判定已佩戴", ev)
        return HelmetDecision(SUSPECTED_NO_HELMET, "头部框裸露，安全帽框在其外（疑似手持），请安全员复核", ev)
    return HelmetDecision(UNKNOWN, "检出多个头部/头盔目标，无法确认对应关系", ev)


class HelmetCycle:
    """一轮检查（同一 checkId）：按 sampleSeq 去重，连续 required 帧一致才给稳定结论。"""

    def __init__(self, check_id: str, required_frames: int = 3) -> None:
        self.check_id = check_id
        self.required_frames = required_frames
        self.frames: dict[int, HelmetDecision] = {}
        self.duplicates: list[int] = []

    def add(self, sample_seq: int, decision: HelmetDecision) -> bool:
        """加入一帧。重复 sampleSeq 返回 False 且不覆盖原记录。"""
        if sample_seq in self.frames:
            self.duplicates.append(sample_seq)
            return False
        self.frames[sample_seq] = decision
        return True

    def stable_result(self):
        """返回 (state 或 None, 说明)。不足帧数返回 (None, ...)；冲突返回 (UNKNOWN, ...)。"""
        if len(self.frames) < self.required_frames:
            return None, "等待独立采样帧 %d/%d" % (len(self.frames), self.required_frames)
        seqs = sorted(self.frames)[-self.required_frames:]
        states = [self.frames[s].state for s in seqs]
        if len(set(states)) == 1:
            return states[0], "连续 %d 个独立采样帧结论一致（seq=%s）" % (self.required_frames, seqs)
        return UNKNOWN, "连续 %d 帧结论不一致（%s），按证据冲突返回未知" % (self.required_frames, "/".join(states))