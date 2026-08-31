from __future__ import annotations

import json
import re
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


_MONEY_RE = re.compile(r"([\d,.]+)\s*万?")
_ID_RE = re.compile(r"/(?:task/)?(\d{5,})/?")


def parse_money(raw: Any) -> float | None:
    if raw is None:
        return None
    if isinstance(raw, (int, float)):
        return float(raw)
    text = str(raw).replace(",", "").replace("¥", "").replace("￥", "").strip()
    if not text or "议价" in text or "面议" in text:
        return None
    match = _MONEY_RE.search(text)
    if not match:
        return None
    value = float(match.group(1))
    if "万" in str(raw):
        value *= 10_000
    return value


def extract_task_id(url: str | None) -> str | None:
    if not url:
        return None
    match = _ID_RE.search(url)
    return match.group(1) if match else None


class Demand(BaseModel):
    task_id: str | None = None
    title: str = ""
    url: str = ""
    budget: float | None = None
    budget_text: str = ""
    description: str = ""
    category: str = ""
    tags: list[str] = Field(default_factory=list)
    mode: str = ""
    hosted: bool | None = None
    city: str = ""
    employer: str = ""
    employer_id: str = ""
    published_at: str = ""
    bid_count: int | None = None
    status: str = ""
    source_keyword: str = ""
    page: int | None = None
    extra: dict[str, Any] = Field(default_factory=dict)
    crawled_at: str = Field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))

    def fingerprint(self) -> str:
        return self.task_id or self.url or f"{self.title}|{self.budget}"


class DemandScore(BaseModel):
    task_id: str | None = None
    title: str = ""
    url: str = ""
    industry: str = "其他"
    backend_related: bool = False
    difficulty: str = "中"
    hours_low: int = 16
    hours_high: int = 80
    fake_score: float = 0.0
    fake_reasons: list[str] = Field(default_factory=list)
    duplicate_group: str | None = None
    duplicate_size: int = 1
    win_prob: float = 0.08
    commission: float = 0.10
    net_if_win: float | None = None
    expected_value: float | None = None
    hourly_roi: float | None = None
    verdict: str = "观望"
    notes: str = ""


def demand_from_mapping(raw: dict[str, Any], **overrides: Any) -> Demand:
    url = str(
        raw.get("url")
        or raw.get("link")
        or raw.get("href")
        or raw.get("taskUrl")
        or raw.get("pcUrl")
        or ""
    )
    if url.startswith("//"):
        url = "https:" + url
    title = str(raw.get("title") or raw.get("name") or raw.get("taskName") or "").strip()
    budget_raw = (
        raw.get("budget")
        or raw.get("price")
        or raw.get("amount")
        or raw.get("bounty")
        or raw.get("minPrice")
        or raw.get("hopePrice")
    )
    desc = str(
        raw.get("description")
        or raw.get("desc")
        or raw.get("summary")
        or raw.get("content")
        or raw.get("demandDesc")
        or ""
    ).strip()
    task_id = str(
        raw.get("task_id")
        or raw.get("id")
        or raw.get("taskId")
        or extract_task_id(url)
        or ""
    ) or None
    tags = raw.get("tags") or raw.get("demandTags") or []
    if isinstance(tags, str):
        tags = [part.strip() for part in re.split(r"[,/，、]", tags) if part.strip()]
    data = {
        "task_id": task_id,
        "title": title,
        "url": url,
        "budget": parse_money(budget_raw),
        "budget_text": str(budget_raw or ""),
        "description": desc,
        "category": str(raw.get("category") or raw.get("cateName") or raw.get("className") or ""),
        "tags": list(tags),
        "mode": str(raw.get("mode") or raw.get("tradeMode") or raw.get("typeName") or ""),
        "hosted": raw.get("hosted") if "hosted" in raw else raw.get("isHosted"),
        "city": str(raw.get("city") or raw.get("area") or raw.get("region") or ""),
        "employer": str(raw.get("employer") or raw.get("employerName") or raw.get("userName") or ""),
        "employer_id": str(raw.get("employer_id") or raw.get("employerId") or raw.get("userId") or ""),
        "published_at": str(raw.get("published_at") or raw.get("pubTime") or raw.get("createTime") or ""),
        "bid_count": _as_int(raw.get("bid_count") or raw.get("bidCount") or raw.get("worksCount")),
        "status": str(raw.get("status") or raw.get("stateName") or ""),
        "extra": {k: v for k, v in raw.items() if k not in {"description", "desc", "content"}},
    }
    data.update(overrides)
    return Demand.model_validate(data)


def _as_int(value: Any) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(re.sub(r"\D", "", str(value)) or 0)
    except ValueError:
        return None


def dump_json(path, items: list[BaseModel]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = [item.model_dump() for item in items]
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
