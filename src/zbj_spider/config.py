from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field


ROOT = Path(__file__).resolve().parents[2]


class SiteConfig(BaseModel):
    hall_url: str = "https://www.zbj.com/xq/"
    login_url: str = "https://account.zbj.com/login"
    task_host: str = "https://task.zbj.com"
    search_url: str = "https://www.zbj.com/search/t/"


class SessionConfig(BaseModel):
    storage_state: str = "data/storage_state.json"
    cookies_file: str = "data/cookies.json"
    user_agent: str = (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    )


class CrawlConfig(BaseModel):
    min_delay: float = 2.0
    max_delay: float = 5.0
    timeout_ms: int = 45_000
    max_pages: int = 8
    page_size_hint: int = 30
    fetch_detail: bool = True
    headed: bool = True
    slow_mo_ms: int = 80


class FilterConfig(BaseModel):
    keywords: list[str] = Field(default_factory=list)
    min_budget: int | None = 2000
    max_budget: int | None = 200000
    modes: list[str] = Field(default_factory=lambda: ["招标"])
    hosted_only: bool = True
    categories: list[str] = Field(default_factory=list)


class OutputConfig(BaseModel):
    dir: str = "data/runs"
    encoding: str = "utf-8-sig"


class AnalysisConfig(BaseModel):
    commission_bid: float = 0.10
    commission_contest: float = 0.20
    hourly_rate: float = 200
    duplicate_title_threshold: float = 0.82
    min_desc_chars: int = 40


class AppConfig(BaseModel):
    site: SiteConfig = Field(default_factory=SiteConfig)
    session: SessionConfig = Field(default_factory=SessionConfig)
    crawl: CrawlConfig = Field(default_factory=CrawlConfig)
    filters: FilterConfig = Field(default_factory=FilterConfig)
    output: OutputConfig = Field(default_factory=OutputConfig)
    analysis: AnalysisConfig = Field(default_factory=AnalysisConfig)


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    out = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _deep_merge(out[key], value)
        else:
            out[key] = value
    return out


def load_yaml(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    with path.open(encoding="utf-8") as fh:
        return yaml.safe_load(fh) or {}


def load_config(path: str | Path | None = None) -> AppConfig:
    default_path = ROOT / "config" / "default.yaml"
    data = load_yaml(default_path)
    if path:
        data = _deep_merge(data, load_yaml(Path(path)))
    return AppConfig.model_validate(data)


def load_backend_profile(path: str | Path | None = None) -> dict[str, Any]:
    profile_path = Path(path) if path else ROOT / "config" / "backend_profile.yaml"
    return load_yaml(profile_path)


def resolve_path(raw: str | Path) -> Path:
    path = Path(raw)
    if not path.is_absolute():
        path = ROOT / path
    return path
