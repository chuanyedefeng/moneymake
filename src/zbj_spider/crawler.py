from __future__ import annotations

import random
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

from playwright.sync_api import Page, Response

from zbj_spider.config import AppConfig
from zbj_spider.models import Demand, dump_json
from zbj_spider.parsers import demands_from_json, looks_like_captcha, parse_listing_html
from zbj_spider.session import is_logged_in, launch_context, persist_session, wait_if_blocked


class DemandCrawler:
    def __init__(self, config: AppConfig, headed: bool | None = None):
        self.config = config
        self.headed = config.crawl.headed if headed is None else headed
        self._json_hits: list[tuple[str, Any]] = []

    def crawl(
        self,
        keywords: list[str] | None = None,
        min_budget: int | None = None,
        max_budget: int | None = None,
        modes: list[str] | None = None,
        hosted_only: bool | None = None,
        categories: list[str] | None = None,
        max_pages: int | None = None,
        fetch_detail: bool | None = None,
    ) -> list[Demand]:
        cfg = self.config
        keywords = keywords or cfg.filters.keywords or ["软件开发"]
        min_budget = cfg.filters.min_budget if min_budget is None else min_budget
        max_budget = cfg.filters.max_budget if max_budget is None else max_budget
        modes = cfg.filters.modes if modes is None else modes
        hosted_only = cfg.filters.hosted_only if hosted_only is None else hosted_only
        categories = cfg.filters.categories if categories is None else categories
        max_pages = cfg.crawl.max_pages if max_pages is None else max_pages
        fetch_detail = cfg.crawl.fetch_detail if fetch_detail is None else fetch_detail

        pw, browser, context = launch_context(cfg, headed=self.headed)
        page = context.new_page()
        page.on("response", self._on_response)
        collected: dict[str, Demand] = {}
        try:
            self._open_hall(page)
            if not is_logged_in(context):
                # 未登录也能看部分公开列表，但分页/筛选经常残缺
                pass
            for keyword in keywords:
                for demand in self._crawl_keyword(page, keyword, max_pages):
                    collected[demand.fingerprint()] = demand
            if fetch_detail:
                self._enrich_details(page, list(collected.values()))
            persist_session(cfg, context)
        finally:
            browser.close()
            pw.stop()

        items = list(collected.values())
        return apply_filters(
            items,
            min_budget=min_budget,
            max_budget=max_budget,
            modes=modes,
            hosted_only=hosted_only,
            categories=categories,
        )

    def _open_hall(self, page: Page) -> None:
        page.goto(self.config.site.hall_url, wait_until="domcontentloaded", timeout=self.config.crawl.timeout_ms)
        wait_if_blocked(page, self.headed)
        page.wait_for_timeout(1200)

    def _crawl_keyword(self, page: Page, keyword: str, max_pages: int) -> list[Demand]:
        items: list[Demand] = []
        self._json_hits.clear()
        self._try_search_ui(page, keyword)
        self._sleep()
        for page_no in range(1, max_pages + 1):
            if page_no > 1:
                if not self._goto_next_page(page, keyword, page_no):
                    break
                self._sleep()
            wait_if_blocked(page, self.headed)
            html = page.content()
            if looks_like_captcha(html):
                wait_if_blocked(page, self.headed)
                html = page.content()
            parsed = parse_listing_html(html, source_keyword=keyword, page=page_no)
            for url, payload in self._json_hits:
                parsed.extend(demands_from_json(payload, keyword=keyword, page=page_no))
            self._json_hits.clear()
            if not parsed:
                # 再试一次历史 URL
                fallback = f"https://task.zbj.com/page{page_no}.html?{urlencode({'kw': keyword})}"
                try:
                    page.goto(fallback, wait_until="domcontentloaded", timeout=self.config.crawl.timeout_ms)
                    wait_if_blocked(page, self.headed)
                    parsed = parse_listing_html(page.content(), source_keyword=keyword, page=page_no)
                except Exception:
                    parsed = []
            if not parsed:
                break
            items.extend(parsed)
        return items

    def _try_search_ui(self, page: Page, keyword: str) -> None:
        selectors = [
            "input[placeholder*='搜索']",
            "input[placeholder*='需求']",
            "input[type='search']",
            "input[name='kw']",
            "input[name='k']",
            ".search-input input",
            "#search",
        ]
        for sel in selectors:
            loc = page.locator(sel).first
            try:
                if loc.count() and loc.is_visible():
                    loc.click()
                    loc.fill("")
                    loc.type(keyword, delay=40)
                    loc.press("Enter")
                    page.wait_for_timeout(1500)
                    return
            except Exception:
                continue
        page.goto(
            f"{self.config.site.hall_url}?kw={keyword}",
            wait_until="domcontentloaded",
            timeout=self.config.crawl.timeout_ms,
        )

    def _goto_next_page(self, page: Page, keyword: str, page_no: int) -> bool:
        next_selectors = [
            "text=下一页",
            "a[rel='next']",
            ".pagination .next",
            "li.next a",
            f"a:has-text('{page_no}')",
        ]
        for sel in next_selectors:
            loc = page.locator(sel).first
            try:
                if loc.count() and loc.is_visible():
                    loc.click()
                    page.wait_for_timeout(1200)
                    return True
            except Exception:
                continue
        # URL 翻页兜底
        candidates = [
            f"https://www.zbj.com/xq/?kw={keyword}&page={page_no}",
            f"https://task.zbj.com/page{page_no}.html?kw={keyword}",
        ]
        for url in candidates:
            try:
                resp = page.goto(url, wait_until="domcontentloaded", timeout=self.config.crawl.timeout_ms)
                if resp and resp.ok:
                    return True
            except Exception:
                continue
        return False

    def _enrich_details(self, page: Page, items: list[Demand], limit: int = 40) -> None:
        for demand in items[:limit]:
            if not demand.url:
                continue
            try:
                page.goto(demand.url, wait_until="domcontentloaded", timeout=self.config.crawl.timeout_ms)
                wait_if_blocked(page, self.headed)
                html = page.content()
                if looks_like_captcha(html):
                    continue
                text = page.inner_text("body")[:4000]
                if len(text) > len(demand.description):
                    demand.description = text[:1500]
                blob = page.content()
                if "已托管" in blob:
                    demand.hosted = True
                if not demand.mode:
                    if "比稿" in blob:
                        demand.mode = "比稿"
                    elif "招标" in blob:
                        demand.mode = "招标"
            except Exception:
                continue
            self._sleep()

    def _on_response(self, response: Response) -> None:
        url = response.url
        ctype = (response.headers.get("content-type") or "").lower()
        if "json" not in ctype and not any(x in url for x in ("search", "task", "demand", "xq", "hall")):
            return
        if response.status != 200:
            return
        try:
            data = response.json()
        except Exception:
            return
        if isinstance(data, (dict, list)):
            self._json_hits.append((url, data))

    def _sleep(self) -> None:
        lo = self.config.crawl.min_delay
        hi = max(lo, self.config.crawl.max_delay)
        time.sleep(random.uniform(lo, hi))


def apply_filters(
    items: list[Demand],
    min_budget: int | None = None,
    max_budget: int | None = None,
    modes: list[str] | None = None,
    hosted_only: bool | None = False,
    categories: list[str] | None = None,
) -> list[Demand]:
    out: list[Demand] = []
    mode_set = {m for m in (modes or []) if m and m != "不限"}
    cat_set = [c.lower() for c in (categories or []) if c]
    for item in items:
        if min_budget is not None and item.budget is not None and item.budget < min_budget:
            continue
        if max_budget is not None and item.budget is not None and item.budget > max_budget:
            continue
        if hosted_only and item.hosted is False:
            continue
        if mode_set and item.mode and item.mode not in mode_set:
            continue
        if cat_set:
            blob = " ".join([item.category, item.title, " ".join(item.tags)]).lower()
            if not any(c in blob for c in cat_set):
                continue
        out.append(item)
    return out


def write_run(items: list[Demand], out_dir: Path) -> dict[str, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / "demands.json"
    csv_path = out_dir / "demands.csv"
    dump_json(json_path, items)
    _write_csv(csv_path, items)
    return {"json": json_path, "csv": csv_path}


def _write_csv(path: Path, items: list[Demand]) -> None:
    import csv

    fields = [
        "task_id",
        "title",
        "url",
        "budget",
        "budget_text",
        "category",
        "mode",
        "hosted",
        "city",
        "employer",
        "published_at",
        "bid_count",
        "source_keyword",
        "description",
    ]
    with path.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        for item in items:
            row = item.model_dump()
            writer.writerow({k: row.get(k) for k in fields})
