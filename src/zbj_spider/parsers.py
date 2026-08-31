from __future__ import annotations

import json
import re
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from bs4 import BeautifulSoup

from zbj_spider.models import Demand, demand_from_mapping, extract_task_id, parse_money


TASK_LIKE_KEYS = {
    "title",
    "taskname",
    "taskid",
    "demandname",
    "bounty",
    "hopeprice",
    "minprice",
}


def build_search_urls(base_hall: str, keyword: str, page: int, extra: dict[str, Any] | None = None) -> list[str]:
    """兼容历史任务大厅和新需求页的查询形态。"""
    extra = extra or {}
    params = {"kw": keyword, "k": keyword, "page": str(page), **{k: str(v) for k, v in extra.items()}}
    urls = [
        _with_query("https://www.zbj.com/xq/", params),
        _with_query("https://task.zbj.com/", params),
        f"https://task.zbj.com/page{page}.html?{urlencode({'kw': keyword, **extra})}",
        _with_query("https://www.zbj.com/search/t/", {"kw": keyword, "page": str(page)}),
    ]
    # 去重且保序
    seen: set[str] = set()
    out: list[str] = []
    for url in urls:
        if url not in seen:
            seen.add(url)
            out.append(url)
    return out


def _with_query(url: str, params: dict[str, str]) -> str:
    parsed = urlparse(url)
    current = dict(parse_qsl(parsed.query, keep_blank_values=True))
    current.update({k: v for k, v in params.items() if v not in (None, "")})
    return urlunparse(parsed._replace(query=urlencode(current)))


def parse_listing_html(html: str, source_keyword: str = "", page: int | None = None) -> list[Demand]:
    soup = BeautifulSoup(html, "lxml")
    items: list[Demand] = []
    items.extend(_parse_demand_cards(soup, source_keyword, page))
    items.extend(_parse_search_items(soup, source_keyword, page))
    items.extend(_parse_generic_cards(soup, source_keyword, page))
    items.extend(_parse_embedded_json(html, source_keyword, page))
    return _dedupe(items)


def looks_like_captcha(html: str) -> bool:
    text = html or ""
    needles = ["拖动滑块继续访问", "请完成安全验证", "此页面被限速了"]
    return any(n in text for n in needles)


def looks_like_login(html: str, url: str = "") -> bool:
    if "account.zbj.com/login" in url:
        return True
    return "欢迎登录" in (html or "") and "password" in (html or "").lower()


def _parse_demand_cards(soup: BeautifulSoup, keyword: str, page: int | None) -> list[Demand]:
    out: list[Demand] = []
    for card in soup.select(".demand-card, .result-search-item, [class*='demand-card']"):
        title_el = (
            card.select_one("a.prevent-defalut-link")
            or card.select_one("a.prevent-default-link")
            or card.select_one("a[href*='task']")
            or card.select_one("h4")
            or card.select_one("a[href]")
        )
        title = ""
        href = ""
        if title_el:
            title = (title_el.get("title") or title_el.get_text(" ", strip=True) or "").strip()
            href = title_el.get("href") or ""
        if not title:
            body = card.select_one("[title]")
            if body:
                title = (body.get("title") or "").strip()
                href = href or body.get("href") or ""
        desc_el = card.select_one(".demand-card-desc, .pub-desc, [class*='desc']")
        price_el = card.select_one(".demand-price, .price, [class*='price']")
        time_el = card.select_one(".card-pub-time, [class*='time']")
        tag_els = card.select(".demand-tags i, .demand-foot-tags span, [class*='tag']")
        bid_el = None
        for span in card.select("span"):
            if "参与" in span.get_text():
                bid_el = span
                break
        hosted = None
        blob = card.get_text(" ", strip=True)
        if "已托管" in blob or "托管" in blob:
            hosted = True
        mode = _guess_mode(blob)
        item = Demand(
            task_id=extract_task_id(href),
            title=title,
            url=_abs_url(href),
            budget=parse_money(price_el.get_text() if price_el else ""),
            budget_text=(price_el.get_text(" ", strip=True) if price_el else ""),
            description=desc_el.get_text(" ", strip=True) if desc_el else "",
            tags=[t.get_text(strip=True) for t in tag_els if t.get_text(strip=True)],
            mode=mode,
            hosted=hosted,
            published_at=time_el.get_text(" ", strip=True) if time_el else "",
            bid_count=_digits(bid_el.get_text() if bid_el else None),
            source_keyword=keyword,
            page=page,
        )
        if item.title or item.url:
            out.append(item)
    return out


def _parse_search_items(soup: BeautifulSoup, keyword: str, page: int | None) -> list[Demand]:
    out: list[Demand] = []
    for card in soup.select(".service-card-wrap"):
        # 服务卡片不是需求，跳过
        continue
    for a in soup.select("a[href*='task.zbj.com/'], a[href*='/xq/'], a[href*='/task/']"):
        href = a.get("href") or ""
        title = (a.get("title") or a.get_text(" ", strip=True)).strip()
        if not title or len(title) < 4:
            continue
        parent = a.find_parent(["div", "li", "article"]) or a
        text = parent.get_text(" ", strip=True)
        item = Demand(
            task_id=extract_task_id(href),
            title=title,
            url=_abs_url(href),
            budget=parse_money(text),
            budget_text=text[:80],
            description=text[:500],
            source_keyword=keyword,
            page=page,
            hosted="托管" in text,
            mode=_guess_mode(text),
        )
        out.append(item)
    return out


def _parse_generic_cards(soup: BeautifulSoup, keyword: str, page: int | None) -> list[Demand]:
    out: list[Demand] = []
    for card in soup.select("[class*='task-item'], [class*='demand-item'], [class*='list-item']"):
        link = card.select_one("a[href]")
        if not link:
            continue
        title = (link.get("title") or link.get_text(" ", strip=True)).strip()
        if not title:
            continue
        text = card.get_text(" ", strip=True)
        out.append(
            Demand(
                task_id=extract_task_id(link.get("href")),
                title=title,
                url=_abs_url(link.get("href")),
                budget=parse_money(text),
                description=text[:800],
                source_keyword=keyword,
                page=page,
                mode=_guess_mode(text),
                hosted="托管" in text,
            )
        )
    return out


def _parse_embedded_json(html: str, keyword: str, page: int | None) -> list[Demand]:
    out: list[Demand] = []
    for match in re.finditer(r"<script[^>]*>(.*?)</script>", html, re.S | re.I):
        body = match.group(1)
        if "task" not in body.lower() and "demand" not in body.lower():
            continue
        for blob in _extract_json_blobs(body):
            out.extend(demands_from_json(blob, keyword, page))
    return out


def demands_from_json(payload: Any, keyword: str = "", page: int | None = None) -> list[Demand]:
    records = _find_record_lists(payload)
    items: list[Demand] = []
    for rec in records:
        if not isinstance(rec, dict):
            continue
        item = demand_from_mapping(rec, source_keyword=keyword, page=page)
        if item.title or item.task_id:
            items.append(item)
    return items


def _find_record_lists(payload: Any) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []

    def walk(node: Any) -> None:
        if isinstance(node, list):
            dicts = [x for x in node if isinstance(x, dict)]
            if dicts and any(_looks_like_task(x) for x in dicts[:8]):
                found.extend(dicts)
            for x in node:
                walk(x)
        elif isinstance(node, dict):
            if _looks_like_task(node):
                found.append(node)
            for v in node.values():
                walk(v)

    walk(payload)
    return found


def _looks_like_task(node: dict[str, Any]) -> bool:
    keys = {str(k).lower() for k in node}
    return bool(keys & TASK_LIKE_KEYS) and ("title" in keys or "taskname" in keys or "name" in keys)


def _extract_json_blobs(text: str) -> list[Any]:
    blobs: list[Any] = []
    for pattern in (
        r"window\.__INITIAL_STATE__\s*=\s*(\{.*?\});",
        r"window\.__NUXT__\s*=\s*(\{.*?\});",
    ):
        m = re.search(pattern, text, re.S)
        if m:
            try:
                blobs.append(json.loads(m.group(1)))
            except json.JSONDecodeError:
                pass
    # 粗暴扫描大段 JSON
    for m in re.finditer(r"(\{[^{}]{200,}\})", text):
        try:
            blobs.append(json.loads(m.group(1)))
        except json.JSONDecodeError:
            continue
    return blobs


def _guess_mode(text: str) -> str:
    if "比稿" in text or "交稿" in text:
        return "比稿"
    if "招标" in text:
        return "招标"
    if "雇佣" in text or "购买服务" in text:
        return "雇佣"
    return ""


def _abs_url(href: str | None) -> str:
    if not href:
        return ""
    if href.startswith("//"):
        return "https:" + href
    if href.startswith("/"):
        return "https://task.zbj.com" + href
    return href


def _digits(text: str | None) -> int | None:
    if not text:
        return None
    m = re.search(r"\d+", text)
    return int(m.group()) if m else None


def _dedupe(items: list[Demand]) -> list[Demand]:
    seen: set[str] = set()
    out: list[Demand] = []
    for item in items:
        key = item.fingerprint()
        if not key or key in seen:
            continue
        seen.add(key)
        out.append(item)
    return out
