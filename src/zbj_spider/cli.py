from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.table import Table

from zbj_spider.analyze import analyze
from zbj_spider.config import ROOT, load_backend_profile, load_config, resolve_path
from zbj_spider.crawler import DemandCrawler, write_run
from zbj_spider.models import Demand, DemandScore, dump_json
from zbj_spider.report import render_markdown, summarize, write_report
from zbj_spider.session import interactive_login

app = typer.Typer(add_completion=False, help="猪八戒需求大厅调研爬虫")
console = Console()


def _config(config: Optional[Path]) -> tuple:
    cfg = load_config(config)
    profile = load_backend_profile()
    return cfg, profile


@app.command()
def login(
    config: Optional[Path] = typer.Option(None, "--config", "-c", help="YAML 配置文件"),
    timeout: int = typer.Option(300, help="等待你在浏览器里完成登录的秒数"),
) -> None:
    """打开登录页。请用扫码或账号密码+验证码自行登录，脚本只保存 Cookie。"""
    cfg, _ = _config(config)
    console.print("即将打开猪八戒登录页。请在浏览器里完成登录（含滑块/短信）。")
    path = interactive_login(cfg, timeout_s=timeout)
    console.print(f"[green]已保存登录态[/green] {path}")


@app.command()
def crawl(
    keyword: list[str] = typer.Option(None, "--keyword", "-k", help="可重复，例如 -k 小程序 -k Python"),
    min_budget: Optional[int] = typer.Option(None, help="最低预算"),
    max_budget: Optional[int] = typer.Option(None, help="最高预算"),
    mode: list[str] = typer.Option(None, "--mode", help="招标 / 比稿 / 雇佣"),
    hosted_only: Optional[bool] = typer.Option(None, help="只要已托管"),
    pages: Optional[int] = typer.Option(None, "--pages", "-p", help="每个关键词最多翻页"),
    headed: bool = typer.Option(True, help="显示浏览器，方便处理滑块"),
    no_detail: bool = typer.Option(False, help="不进详情页"),
    do_login: bool = typer.Option(False, "--login", help="抓取前先走一遍交互登录"),
    config: Optional[Path] = typer.Option(None, "--config", "-c"),
    out: Optional[Path] = typer.Option(None, "--out", help="输出目录"),
) -> None:
    """按关键词和预算等条件抓取需求列表。"""
    cfg, profile = _config(config)
    if do_login:
        interactive_login(cfg)
    crawler = DemandCrawler(cfg, headed=headed)
    items = crawler.crawl(
        keywords=keyword or None,
        min_budget=min_budget,
        max_budget=max_budget,
        modes=mode or None,
        hosted_only=hosted_only,
        max_pages=pages,
        fetch_detail=not no_detail,
    )
    out_dir = resolve_path(out or cfg.output.dir)
    from datetime import datetime

    run_dir = out_dir / datetime.now().strftime("%Y%m%d-%H%M%S")
    paths = write_run(items, run_dir)
    scores = analyze(items, profile, cfg.analysis.model_dump())
    dump_json(run_dir / "scores.json", scores)
    summary = summarize(items, scores)
    (run_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    md = render_markdown(items, scores, summary, ROOT / "docs" / "市场调研.md")
    write_report(run_dir / "report.md", md)
    _print_table(items, scores)
    console.print(f"[green]已写入[/green] {paths['json']}  共 {len(items)} 条")
    console.print(f"分析报告 {run_dir / 'report.md'}")


@app.command()
def analyze_file(
    path: Path = typer.Argument(..., exists=True, help="demands.json"),
    config: Optional[Path] = typer.Option(None, "--config", "-c"),
    out: Optional[Path] = typer.Option(None, "--out"),
) -> None:
    """对已有 JSON 做伪需求/行业/ROI 分析。"""
    cfg, profile = _config(config)
    raw = json.loads(path.read_text(encoding="utf-8"))
    items = [Demand.model_validate(x) for x in raw]
    scores = analyze(items, profile, cfg.analysis.model_dump())
    summary = summarize(items, scores)
    out_dir = Path(out) if out else path.parent
    dump_json(out_dir / "scores.json", scores)
    (out_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    md = render_markdown(items, scores, summary, ROOT / "docs" / "市场调研.md")
    write_report(out_dir / "report.md", md)
    _print_table(items, scores)
    console.print(f"[green]报告[/green] {out_dir / 'report.md'}")


@app.command("demo-report")
def demo_report(
    config: Optional[Path] = typer.Option(None, "--config", "-c"),
) -> None:
    """用 examples/sample_demands.json 生成示例分析，不访问网站。"""
    sample = ROOT / "examples" / "sample_demands.json"
    analyze_file(sample, config=config, out=ROOT / "reports" / "sample")


def _print_table(items: list[Demand], scores: list[DemandScore]) -> None:
    table = Table(title=f"需求 {len(items)} 条")
    table.add_column("判定", width=8)
    table.add_column("预算", justify="right")
    table.add_column("行业", width=12)
    table.add_column("伪需求", justify="right")
    table.add_column("标题")
    by_title = {s.title: s for s in scores}
    for item in items[:25]:
        s = by_title.get(item.title)
        table.add_row(
            s.verdict if s else "-",
            f"{item.budget:.0f}" if item.budget else "-",
            s.industry if s else "-",
            f"{s.fake_score:.2f}" if s else "-",
            item.title[:40],
        )
    console.print(table)


def main() -> None:
    app()


if __name__ == "__main__":
    app()
