from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

from zbj_spider.models import Demand, DemandScore


def summarize(demands: list[Demand], scores: list[DemandScore]) -> dict[str, Any]:
    budgeted = [d.budget for d in demands if d.budget]
    by_ind: dict[str, list[DemandScore]] = defaultdict(list)
    budget_by_ind: dict[str, list[float]] = defaultdict(list)
    score_map = {(s.task_id, s.title): s for s in scores}
    for demand, score in zip(demands, scores):
        by_ind[score.industry].append(score)
        if demand.budget:
            budget_by_ind[score.industry].append(demand.budget)

    def median(values: list[float]) -> float | None:
        if not values:
            return None
        data = sorted(values)
        n = len(data)
        mid = n // 2
        return data[mid] if n % 2 else round((data[mid - 1] + data[mid]) / 2, 2)

    verdicts: dict[str, int] = defaultdict(int)
    for s in scores:
        verdicts[s.verdict] += 1

    dup_groups = {s.duplicate_group for s in scores if s.duplicate_size >= 2}

    return {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "total": len(demands),
        "with_budget": len(budgeted),
        "budget_avg": round(sum(budgeted) / len(budgeted), 2) if budgeted else None,
        "budget_median": median(budgeted),
        "backend_count": sum(1 for s in scores if s.backend_related),
        "fake_count": verdicts.get("疑似伪需求", 0),
        "fake_ratio": round(verdicts.get("疑似伪需求", 0) / len(scores), 3) if scores else 0,
        "duplicate_groups": len(dup_groups),
        "verdict_counts": dict(verdicts),
        "industry_counts": {k: len(v) for k, v in sorted(by_ind.items(), key=lambda x: -len(x[1]))},
        "industry_avg_budget": {
            k: round(sum(v) / len(v), 2) for k, v in budget_by_ind.items() if v
        },
        "priority": [s.model_dump() for s in scores if s.verdict == "优先"][:20],
        "consider": [s.model_dump() for s in scores if s.verdict == "可投"][:20],
        "avoid": [s.model_dump() for s in scores if s.verdict == "疑似伪需求"][:20],
        "_score_map_size": len(score_map),
    }


def render_markdown(
    demands: list[Demand],
    scores: list[DemandScore],
    summary: dict[str, Any],
    qualitative_path: Path | None = None,
) -> str:
    lines: list[str] = []
    lines.append("# 猪八戒需求抓取分析报告")
    lines.append("")
    lines.append(f"生成时间：{summary.get('generated_at')}")
    lines.append("")
    lines.append("## 1. 样本摘要")
    lines.append("")
    lines.append("| 指标 | 数值 |")
    lines.append("| --- | --- |")
    lines.append(f"| 需求条数 | {summary['total']} |")
    lines.append(f"| 有预算条数 | {summary['with_budget']} |")
    lines.append(f"| 预算均值 | {summary['budget_avg']} |")
    lines.append(f"| 预算中位数 | {summary['budget_median']} |")
    lines.append(f"| 后端相关 | {summary['backend_count']} |")
    lines.append(f"| 疑似伪需求 | {summary['fake_count']}（占比 {summary['fake_ratio']}） |")
    lines.append(f"| 疑似重复组 | {summary['duplicate_groups']} |")
    lines.append("")
    lines.append("### 判定分布")
    lines.append("")
    for k, v in summary.get("verdict_counts", {}).items():
        lines.append(f"- {k}：{v}")
    lines.append("")
    lines.append("## 2. 行业分布")
    lines.append("")
    lines.append("| 行业 | 条数 | 平均预算 |")
    lines.append("| --- | --- | --- |")
    avgs = summary.get("industry_avg_budget") or {}
    for name, count in (summary.get("industry_counts") or {}).items():
        lines.append(f"| {name} | {count} | {avgs.get(name, '-')} |")
    lines.append("")
    lines.append("## 3. 建议优先跟进")
    lines.append("")
    priority = summary.get("priority") or summary.get("consider") or []
    if not priority:
        lines.append("本轮没有进入「优先」的单，可看「可投」或放宽预算下限。")
        lines.append("")
        priority = summary.get("consider") or []
    for item in priority[:12]:
        lines.append(
            f"- **{item.get('title')}**｜预算折合时薪约 {item.get('hourly_roi')}｜"
            f"伪需求分 {item.get('fake_score')}｜{item.get('url')}"
        )
        if item.get("notes"):
            lines.append(f"  - {item['notes']}")
    lines.append("")
    lines.append("## 4. 建议放弃 / 疑似伪需求")
    lines.append("")
    avoid = summary.get("avoid") or []
    if not avoid:
        lines.append("本轮未打上「疑似伪需求」。仍建议人工看描述是否可验收。")
    for item in avoid[:15]:
        lines.append(f"- {item.get('title')}｜分 {item.get('fake_score')}｜{item.get('notes')}")
    lines.append("")
    lines.append("## 5. 怎么读这些分数")
    lines.append("")
    lines.append("- **伪需求分** 综合了描述长度、预算/复杂度错配、比稿、未托管、批量重复。")
    lines.append("- **期望收益** 不是承诺能赚到的钱，而是：中标净额 × 估计中标率 − 投标沟通沉没成本。")
    lines.append("- 平台规则会变，抽成默认招标 10%、比稿 20%，请按自己店铺费率改配置。")
    lines.append("")
    if qualitative_path and qualitative_path.exists():
        lines.append("定性调研（不依赖当次抓取）见 `docs/市场调研.md`。")
        lines.append("")
    return "\n".join(lines) + "\n"


def write_report(path: Path, markdown: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(markdown, encoding="utf-8")
