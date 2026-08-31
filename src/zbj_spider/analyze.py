from __future__ import annotations

import re
from difflib import SequenceMatcher
from typing import Any

from zbj_spider.models import Demand, DemandScore


def _norm(text: str) -> str:
    text = text.lower()
    text = re.sub(r"[\s\-_,.，。！？、；：\"'`~()（）【】\[\]《》]", "", text)
    return text


def classify_industry(demand: Demand, profile: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    blob = " ".join([demand.title, demand.category, demand.description, " ".join(demand.tags)])
    industries = profile.get("industries") or {}
    best_name = "其他"
    best_meta: dict[str, Any] = {
        "hours": [16, 80],
        "difficulty": "中",
        "typical_budget": [2000, 30000],
    }
    best_hits = 0
    for name, meta in industries.items():
        hits = sum(1 for kw in meta.get("keywords") or [] if kw.lower() in blob.lower())
        if hits > best_hits:
            best_hits = hits
            best_name = name
            best_meta = meta
    return best_name, best_meta


def is_backend_related(demand: Demand, profile: dict[str, Any]) -> bool:
    blob = " ".join([demand.title, demand.category, demand.description]).lower()
    for meta in (profile.get("industries") or {}).values():
        if any(kw.lower() in blob for kw in meta.get("keywords") or []):
            return True
    extra = ["python", "java", "golang", "php", "接口", "后端", "服务器", "数据库", "mysql", "redis"]
    if any(k in blob for k in extra):
        return True
    return bool(re.search(r"(?<![a-z])go(?![a-z])", blob))


def fake_signals(demand: Demand, profile: dict[str, Any], analysis: dict[str, Any], industry_meta: dict[str, Any]) -> tuple[float, list[str]]:
    reasons: list[str] = []
    score = 0.0
    desc = demand.description or ""
    title = demand.title or ""
    blob = f"{title} {desc}"
    min_desc = int(analysis.get("min_desc_chars") or 40)

    if len(desc.strip()) < min_desc:
        score += 0.22
        reasons.append("描述过短，像询价贴或占位贴")

    hard_no = profile.get("hard_no_keywords") or []
    hits = [kw for kw in hard_no if kw in blob]
    if hits:
        score += min(0.45, 0.15 * len(hits))
        reasons.append("含高风险话术：" + "、".join(hits[:3]))

    typical = industry_meta.get("typical_budget") or [3000, 50000]
    if demand.budget is not None:
        if demand.budget < typical[0] * 0.4:
            score += 0.28
            reasons.append(f"预算 {demand.budget:.0f} 远低于该类目合理下限 {typical[0]}")
        if demand.budget < 1000 and any(k in blob for k in ("APP", "ERP", "商城", "直播", "高并发")):
            score += 0.25
            reasons.append("复杂系统配极低预算")

    if any(k in blob for k in ("参考美团", "参考淘宝", "参考抖音", "对标京东")) and len(desc) < 200:
        score += 0.2
        reasons.append("对标大厂却无功能清单")

    if demand.mode == "比稿" and is_backend_related(demand, profile):
        score += 0.18
        reasons.append("软件开发走比稿，容易变成白嫖方案")

    if demand.hosted is False:
        score += 0.12
        reasons.append("未托管赏金")

    if demand.bid_count and demand.bid_count >= 30 and (demand.budget or 0) <= 3000:
        score += 0.1
        reasons.append("低预算高投标，价格战")

    return min(score, 1.0), reasons


def cluster_duplicates(demands: list[Demand], threshold: float) -> dict[str, list[Demand]]:
    groups: dict[str, list[Demand]] = {}
    leaders: list[Demand] = []
    for item in demands:
        title = _norm(item.title)
        if not title:
            continue
        matched = None
        for leader in leaders:
            if item.employer and leader.employer and item.employer == leader.employer:
                sim = SequenceMatcher(None, title, _norm(leader.title)).ratio()
                if sim >= threshold - 0.08:
                    matched = leader
                    break
            sim = SequenceMatcher(None, title, _norm(leader.title)).ratio()
            desc_sim = 0.0
            if item.description and leader.description:
                desc_sim = SequenceMatcher(None, _norm(item.description[:180]), _norm(leader.description[:180])).ratio()
            if sim >= threshold or desc_sim >= threshold:
                matched = leader
                break
        if matched is None:
            leaders.append(item)
            groups[item.fingerprint()] = [item]
        else:
            groups[matched.fingerprint()].append(item)
    return groups


def estimate_win_prob(demand: Demand, fake_score: float, duplicate_size: int) -> float:
    base = 0.10
    if demand.hosted:
        base += 0.03
    if demand.mode == "招标":
        base += 0.02
    if demand.mode == "比稿":
        base -= 0.04
    if demand.bid_count:
        base *= 8 / (8 + demand.bid_count)
    base *= 1 - 0.5 * fake_score
    if duplicate_size >= 3:
        base *= 0.6
    return max(0.01, min(0.25, base))


def score_demand(
    demand: Demand,
    profile: dict[str, Any],
    analysis: dict[str, Any],
    duplicate_group: str | None,
    duplicate_size: int,
) -> DemandScore:
    industry, meta = classify_industry(demand, profile)
    backend = is_backend_related(demand, profile)
    hours = meta.get("hours") or [16, 80]
    fake_score, reasons = fake_signals(demand, profile, analysis, meta)
    if duplicate_size >= 3:
        fake_score = min(1.0, fake_score + 0.2)
        reasons.append(f"疑似批量重复发布，同组 {duplicate_size} 条")
    elif duplicate_size == 2:
        fake_score = min(1.0, fake_score + 0.08)
        reasons.append("标题/描述高度相似，可能重复发帖")

    mode = demand.mode or ""
    commission = float(analysis.get("commission_contest") if mode == "比稿" else analysis.get("commission_bid") or 0.1)
    hourly = float(profile.get("hourly_rate") or analysis.get("hourly_rate") or 200)
    budget = demand.budget
    net = None
    ev = None
    roi = None
    win = estimate_win_prob(demand, fake_score, duplicate_size)
    hours_mid = (hours[0] + hours[1]) / 2
    if budget:
        net = budget * (1 - commission)
        ev = net * win - hourly * hours_mid * 0.15  # 投标沟通按 15% 工时计沉没成本
        if hours_mid:
            roi = (net / hours_mid) if win > 0 else 0

    verdict = "放弃"
    if not backend:
        verdict = "非主业"
    elif fake_score >= 0.45:
        verdict = "疑似伪需求"
    elif fake_score < 0.22 and budget and roi and roi >= hourly * 0.8:
        verdict = "优先"
    elif fake_score < 0.35 and budget and budget >= (meta.get("typical_budget") or [2000])[0] * 0.6:
        verdict = "可投"

    notes = "；".join(reasons[:4])
    return DemandScore(
        task_id=demand.task_id,
        title=demand.title,
        url=demand.url,
        industry=industry,
        backend_related=backend,
        difficulty=str(meta.get("difficulty") or "中"),
        hours_low=int(hours[0]),
        hours_high=int(hours[1]),
        fake_score=round(fake_score, 3),
        fake_reasons=reasons,
        duplicate_group=duplicate_group,
        duplicate_size=duplicate_size,
        win_prob=round(win, 3),
        commission=commission,
        net_if_win=None if net is None else round(net, 2),
        expected_value=None if ev is None else round(ev, 2),
        hourly_roi=None if roi is None else round(roi, 2),
        verdict=verdict,
        notes=notes,
    )


def analyze(demands: list[Demand], profile: dict[str, Any], analysis: dict[str, Any]) -> list[DemandScore]:
    threshold = float(analysis.get("duplicate_title_threshold") or 0.82)
    groups = cluster_duplicates(demands, threshold)
    owner: dict[str, tuple[str, int]] = {}
    for gid, members in groups.items():
        for m in members:
            owner[m.fingerprint()] = (gid, len(members))
    scores = []
    for demand in demands:
        gid, size = owner.get(demand.fingerprint(), (demand.fingerprint(), 1))
        scores.append(score_demand(demand, profile, analysis, gid, size))
    return scores
