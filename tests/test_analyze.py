import json
from pathlib import Path

from zbj_spider.analyze import analyze, cluster_duplicates
from zbj_spider.config import load_backend_profile, load_config
from zbj_spider.models import Demand
from zbj_spider.report import render_markdown, summarize


def _load_sample() -> list[Demand]:
    raw = json.loads((Path(__file__).resolve().parents[1] / "examples" / "sample_demands.json").read_text(encoding="utf-8"))
    return [Demand.model_validate(x) for x in raw]


def test_duplicate_cluster():
    items = _load_sample()
    groups = cluster_duplicates(items, 0.82)
    sizes = sorted(len(v) for v in groups.values())
    assert max(sizes) >= 2


def test_fake_and_priority():
    cfg = load_config()
    profile = load_backend_profile()
    items = _load_sample()
    scores = analyze(items, profile, cfg.analysis.model_dump())
    by_title = {s.title: s for s in scores}
    meituan = by_title["做个美团外卖APP，支持千万级并发，预算5000"]
    assert meituan.verdict == "疑似伪需求"
    assert meituan.fake_score >= 0.45
    api = by_title["企业进销存对接现有 ERP，补采购入库与库存预警接口"]
    assert api.backend_related
    assert api.verdict in {"优先", "可投"}
    logo = by_title["LOGO 征集 企业标志设计"]
    assert logo.verdict == "非主业"


def test_summary_and_markdown():
    cfg = load_config()
    profile = load_backend_profile()
    items = _load_sample()
    scores = analyze(items, profile, cfg.analysis.model_dump())
    summary = summarize(items, scores)
    assert summary["total"] == 15
    assert summary["fake_count"] >= 1
    md = render_markdown(items, scores, summary)
    assert "样本摘要" in md
    assert "行业分布" in md
